use super::*;
use crate::{commands_api::Scatter, map::Object};
use egui::PointerState;

#[derive(Default)]
pub(in crate::portable) struct Brush {
    pub(super) active: bool,
    held: bool,
    points: Vec<Tile>,
    revision: Option<u64>,
    plan: Vec<Object>,
}
impl Brush {
    pub(in crate::portable) fn clear(&mut self, view: &mut render::View) -> bool {
        let changed = !view.scenery_preview.is_empty();
        view.scenery_preview.clear();
        self.held = false;
        self.points.clear();
        self.plan.clear();
        self.revision = None;
        changed
    }
    pub(super) fn controls(&mut self, ui: &mut Ui, settings: &mut Scatter, group: &str) -> bool {
        let before = settings.clone();
        let change = ui.checkbox(&mut self.active, "Scatter scenery").changed();
        if self.active {
            ui.label(if group.is_empty() {
                "Use starred scenery or this prototype".into()
            } else {
                format!("Use scenery in “{group}”")
            });
            ui.horizontal_wrapped(|ui| {
                ui.label("Radius");
                ui.add(egui::DragValue::new(&mut settings.radius).range(0..=16));
                ui.label("Spacing");
                ui.add(egui::DragValue::new(&mut settings.spacing).range(1..=16));
            });
            ui.horizontal_wrapped(|ui| {
                ui.label("Density");
                ui.add(
                    egui::DragValue::new(&mut settings.density)
                        .range(1..=100)
                        .suffix("%"),
                );
                ui.checkbox(&mut settings.rotate, "Rotate");
            });
            ui.horizontal_wrapped(|ui| {
                ui.label("Seed");
                ui.add(egui::DragValue::new(&mut settings.seed));
                if ui.button("Shuffle").clicked() {
                    settings.seed = settings.seed.wrapping_add(1);
                }
            });
        }
        change || *settings != before
    }
}
impl Editor {
    pub(super) fn scatter_input(&mut self, pos: Tile, mouse: &PointerState) -> Result<()> {
        let s = &mut self.studio;
        let b = &mut s.decor;
        let v = &mut self.d.view;
        let revision = self.d.history.revision();
        if mouse.primary_pressed() {
            b.held = true;
        }
        if b.points.last() != Some(&pos) || b.revision != Some(revision) {
            if !b.held || mouse.primary_pressed() {
                b.points.clear();
            }
            if b.points.last() != Some(&pos) {
                b.points.push(pos);
            }
            let group = s.prefs.groups.get(&s.shelf.group);
            let mut ids: Vec<_> = self
                .palette
                .protos
                .iter()
                .filter(|p| p.kind == 3 && group.unwrap_or(&s.prefs.favorites).contains(&p.id))
                .map(|p| p.id)
                .collect();
            if ids.is_empty() && group.is_none() {
                if let Some(&j) = self.palette.ids.get(self.palette.variant()) {
                    ids.push(self.palette.protos[j].id);
                }
            }
            ensure!(
                !ids.is_empty(),
                "Shift-click scenery to add it to the active collection"
            );
            let m = self.d.map.as_mut().context("No active map")?;
            b.plan = s.prefs.scatter.plan(
                m,
                &mut self.d.assets,
                &b.points,
                &ids,
                &self.palette.protos,
            )?;
            b.revision = Some(revision);
            v.placement = None;
            v.scenery_preview = b
                .plan
                .iter()
                .copied()
                .map(|mut o| {
                    o.blit_flags = 0x100;
                    o.blit_alpha = 148;
                    o
                })
                .collect();
            self.dirty = true;
        }
        if b.held && mouse.primary_released() {
            let items = std::mem::take(&mut b.plan);
            b.clear(v);
            let n = items.len();
            ensure!(
                n > 0,
                "No eligible tiles. Increase density or reduce spacing."
            );
            self.d.edit_map(format!("Paint scenery ({n})"), |m, a, _| {
                Scatter::apply(m, a, items)
            })?;
            self.status = format!("{n} scenery objects placed");
            self.dirty = true;
        }
        Ok(())
    }
}
