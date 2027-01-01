//! Guidance for authoring a single Edwin Harrow property.
use super::*;

#[derive(Default)]
pub(super) struct Guide {
    last: Option<u64>,
    sector: Option<[u32; 2]>,
    message: String,
    error: String,
}

pub(super) fn outline(v: &render::View, [sx, sy]: [u32; 2]) -> [Tile; 4] {
    let (x, y) = (sx as i32 * 64, sy as i32 * 64);
    [(x, y), (x + 64, y), (x + 64, y + 64), (x, y + 64)].map(|(x, y)| {
        let (u, w) = v.origin(x, y);
        (u + if v.top_down { v.size() } else { 40 }, w)
    })
}

impl Editor {
    fn frame_plot(&mut self, sector: [u32; 2]) {
        self.studio.cam.remember(&self.d);
        let v = &mut self.d.view;
        let size = v.width.min(v.height) as f32 * self.studio.cam.zoom;
        self.studio.cam.zoom = (size / (67.0 * 12.)).clamp(0.25, 4.);
        v.top_down = true;
        v.zoom = 12;
        self.d
            .center(sector[0] as i32 * 64 + 32, sector[1] as i32 * 64 + 32);
        self.dirty = true;
    }

    pub(super) fn house_guide(&mut self, ui: &mut Ui) {
        let m = self.d.map.as_ref().unwrap();
        let outside = m
            .info
            .name
            .eq_ignore_ascii_case(map::updates::housing::MAIN_MAP);
        let revision = self.d.history.revision();
        let guide = &mut self.studio.plot;
        let edited = m.has_edits();
        if guide.last != Some(revision) && !self.d.history.in_transaction() {
            guide.last = Some(revision);
            guide.sector = None;
            guide.error.clear();
            guide.message.clear();
            if edited && outside {
                let d = &mut self.d;
                let update = d
                    .map
                    .as_mut()
                    .unwrap()
                    .campaign_update(&mut d.assets, "housing.draft");
                match update.and_then(|u| Ok((u.house_sector()?, u.house_summary()))) {
                    Ok((sector, summary)) => {
                        guide.sector = Some(sector);
                        guide.message = summary;
                    }
                    Err(e) => guide.error = e.to_string(),
                }
            }
        }
        let current = [(self.d.view.x / 64) as u32, (self.d.view.y / 64) as u32];
        let plot = self.d.view.plot;
        let suggested = guide.sector.unwrap_or(current);
        let can_list = guide.sector.is_some();
        ui.heading("Edwin Harrow");
        if !outside {
            ui.label("Choose a plot on the outdoor map.");
            if ui.button("World map…").clicked() {
                self.open_atlas();
            }
            return;
        }
        ui.strong("1   Choose a plot");
        ui.horizontal_wrapped(|ui| {
            if ui
                .button("World map…")
                .on_hover_text("Double-click an empty sector to visit it")
                .clicked()
            {
                self.open_atlas();
            }
            if let Some(sector) = plot {
                if ui.button("Fit plot").clicked() {
                    self.frame_plot(sector);
                }
                if ui
                    .button("Release")
                    .on_hover_text("Keep all edits and lift the plot restriction")
                    .clicked()
                {
                    if let Err(e) = self.d.set_house_plot(None) {
                        self.status = e.to_string();
                    }
                    self.dirty = true;
                }
            } else if ui
                .button(format!("Use {}, {}", suggested[0], suggested[1]))
                .on_hover_text("Limit changes to this 64 × 64 sector")
                .clicked()
            {
                match self.d.set_house_plot(Some(suggested)) {
                    Ok(()) => self.frame_plot(suggested),
                    Err(e) => self.status = e.to_string(),
                }
            }
        });
        if let Some([x, y]) = self.d.view.plot {
            ui.label(format!("Plot {x}, {y}   ·   64 × 64"));
            ui.weak(format!(
                "X {}–{}   Y {}–{}",
                x * 64,
                x * 64 + 63,
                y * 64,
                y * 64 + 63
            ));
        } else {
            ui.weak("Keep the house and terrain transitions in one sector.");
        }
        for (step, tools) in [
            ("2   Build", [(4, "Room"), (5, "Door"), (11, "Window")]),
            ("3   Furnish", [(2, "Scenery"), (9, "Chest"), (8, "Guard")]),
        ] {
            ui.strong(step);
            ui.horizontal_wrapped(|ui| {
                for (id, label) in tools {
                    if ui
                        .selectable_label(self.palette.tool() == id, label)
                        .clicked()
                    {
                        self.tool(id);
                    }
                }
            });
        }
        ui.horizontal_wrapped(|ui| {
            ui.menu_button("Prefabs", |ui| {
                if let Err(e) = self.prefab_menu(ui) {
                    self.status = e.to_string();
                }
            });
            if ui.button("Check paths").clicked() {
                self.studio.bottom = 4;
                self.studio.prefs.bottom = true;
            }
        });
        ui.strong("4   List the property");
        if let Some(draft) = &self.studio.listing_draft {
            ui.label(format!("{}   ·   {} gold", draft.id, draft.price));
        }
        let guide = &self.studio.plot;
        if !guide.error.is_empty() {
            ui.colored_label(ui.visuals().error_fg_color, &guide.error);
        } else if !guide.message.is_empty() {
            ui.label(&guide.message);
        } else if !edited {
            ui.weak("Place an object to start a listing.");
        }
        if ui
            .add_enabled(can_list, egui::Button::new("Price, keys and guards…"))
            .clicked()
        {
            if let Err(e) = self.open_listing() {
                self.status = e.to_string();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn corners_bound_exactly_one_sector_in_both_projections() {
        for top_down in [true, false] {
            let v = render::View {
                top_down,
                x: 99,
                y: 165,
                shift: (9, -7),
                ..Default::default()
            };
            let [a, b, c, d] = outline(&v, [1, 2]);
            assert_eq!((a.0 + c.0, a.1 + c.1), (b.0 + d.0, b.1 + d.1));
            let (dx, dy) = if top_down { (-v.size(), 0) } else { (-40, 20) };
            assert_eq!((b.0 - a.0, b.1 - a.1), (64 * dx, 64 * dy));
            let (x, y) = v.origin(127, 191);
            assert_eq!(
                c,
                if top_down {
                    (x, y + v.size())
                } else {
                    (x + 40, y + 40)
                }
            );
        }
    }
}
