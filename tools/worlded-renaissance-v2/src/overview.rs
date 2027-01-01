//! North-up navigation. A local view shows three sectors across at tile
//! resolution. Keep its origin fixed throughout a drag, even across a border.
use super::*;
use crate::assets::Assets;
use std::collections::HashMap;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
struct Bounds {
    x: i32,
    y: i32,
    w: i32,
    h: i32,
}

impl Bounds {
    fn new((width, height): Tile, (x, y): Tile, full: bool) -> Self {
        let w = if full { width } else { width.min(192) };
        let h = if full { height } else { height.min(192) };
        Self {
            x: ((x / 64 - 1) * 64).clamp(0, width - w),
            y: ((y / 64 - 1) * 64).clamp(0, height - h),
            w,
            h,
        }
    }
    fn project(self, (x, y): Tile) -> egui::Vec2 {
        vec2(
            1. - (x - self.x) as f32 / self.w as f32 - 0.5 / self.w as f32,
            ((y - self.y) as f32 + 0.5) / self.h as f32,
        )
    }
    fn pick(self, uv: egui::Vec2) -> Tile {
        (
            self.x + self.w - 1 - ((uv.x * self.w as f32) as i32).clamp(0, self.w - 1),
            self.y + ((uv.y * self.h as f32) as i32).clamp(0, self.h - 1),
        )
    }
}

#[derive(Default)]
pub(super) struct Overview {
    full: bool,
    drag: Option<Bounds>,
    key: Option<(std::time::Instant, u64, Bounds, bool)>,
    texture: Option<TextureHandle>,
    colors: HashMap<u32, Option<u32>>,
}

fn average(a: &mut Assets, art: u32) -> Option<u32> {
    let sprite = a.tile(art).ok()?;
    let (mut r, mut g, mut b, mut n) = (0u64, 0u64, 0u64, 0u64);
    for &p in sprite.pixels.iter().step_by(7) {
        let [alpha, red, green, blue] = p.to_be_bytes();
        if alpha != 0 {
            r += red as u64;
            g += green as u64;
            b += blue as u64;
            n += 1;
        }
    }
    let lift = |v: u64| (v * 7 / (n * 4)).min(255) as u32;
    (n > 0).then(|| lift(r) << 16 | lift(g) << 8 | lift(b))
}

impl Overview {
    fn local(&mut self, m: &mut map::Map, a: &mut Assets, b: Bounds) -> egui::ColorImage {
        let colors = render::terrain_colors(a).unwrap_or([0x263645; 32]);
        let mut data = vec![0; (b.w * b.h) as usize];
        let index = |x: i32, y: i32| ((y - b.y) * b.w + b.w - 1 - (x - b.x)) as usize;
        if self.colors.len() > 4096 {
            self.colors.clear();
        }
        let mut remaining = 256;
        for sy in b.y / 64..(b.y + b.h) / 64 {
            for sx in b.x / 64..(b.x + b.w) / 64 {
                let base = colors[(m.terrain(sx, sy).unwrap_or(0) >> 11) as usize];
                for y in sy * 64..sy * 64 + 64 {
                    for x in sx * 64..sx * 64 + 64 {
                        let p = &mut data[index(x, y)];
                        *p = base;
                        let Some(art) = m.tile(a, x, y) else { continue };
                        if art >> 28 == 11 {
                            *p = 0x9b8b79;
                            continue;
                        }
                        // Mirrored and randomized variants share a swatch.
                        let swatch = art & !0xe01;
                        if remaining > 0 && !self.colors.contains_key(&swatch) {
                            self.colors.insert(swatch, average(a, art));
                            remaining -= 1;
                        }
                        if let Some(Some(rgb)) = self.colors.get(&swatch) {
                            *p = *rgb;
                        }
                        if m.roof(a, x, y).is_some() {
                            *p = 0x995640;
                        }
                    }
                }
                for obj in m.objects(a, sx, sy) {
                    if !(b.x..b.x + b.w).contains(&obj.x) || !(b.y..b.y + b.h).contains(&obj.y) {
                        continue;
                    }
                    let p = &mut data[index(obj.x, obj.y)];
                    match obj.kind {
                        0 => *p = 0xdfcdb5,
                        1 => *p = 0x5cf3d9,
                        16 => *p = 0xff994c,
                        _ => {}
                    }
                }
            }
        }
        pixels(b.w as usize, b.h as usize, &data)
    }
}

impl Editor {
    pub(super) fn overview(&mut self, ui: &mut Ui) {
        let d = &mut self.d;
        let Some(m) = &mut d.map else {
            return;
        };
        let nav = &mut self.studio.overview;
        ui.horizontal(|ui| {
            ui.selectable_value(&mut nav.full, false, "Nearby")
                .on_hover_text("Tiles, roofs, walls, portals and NPCs");
            ui.selectable_value(&mut nav.full, true, "Whole map")
                .on_hover_text("Base terrain and authored sectors");
        });
        let v = &d.view;
        let center = (v.x, v.y);
        if !ui.input(|i| i.pointer.primary_down()) {
            nav.drag = None;
        }
        let bounds = nav
            .drag
            .unwrap_or_else(|| Bounds::new((m.width, m.height), center, nav.full));
        let key = (m.opened, d.history.revision(), bounds, nav.full);
        if nav.key != Some(key) {
            let image = if nav.full {
                let colors = render::terrain_colors(&mut d.assets).unwrap_or([0x263645; 32]);
                let mut data = vec![0; 384 * 384];
                for (i, p) in data.iter_mut().enumerate() {
                    let (x, y) =
                        render::minimap_pick(m, (i % 384) as i32, (i / 384) as i32, 384, 384);
                    *p = colors[(m.terrain(x / 64, y / 64).unwrap_or(0) >> 11) as usize];
                }
                // Retain narrow authored areas even if a sector is smaller than a pixel.
                for (sx, sy) in m.populated_sectors() {
                    if !(0..m.width / 64).contains(&sx) || !(0..m.height / 64).contains(&sy) {
                        continue;
                    }
                    let project = |s: i32, dim: i32| (s as usize * 384) / (dim as usize / 64);
                    let x = project(sx, m.width);
                    let y = project(sy, m.height);
                    for row in y..project(sy + 1, m.height).max(y + 1) {
                        for col in x..project(sx + 1, m.width).max(x + 1) {
                            data[row * 384 + 383 - col] = 0x49b29e;
                        }
                    }
                }
                pixels(384, 384, &data)
            } else {
                nav.local(m, &mut d.assets, bounds)
            };
            update_texture(ui, &mut nav.texture, "overview", image);
            nav.key = Some(key);
        }
        let w = ui.available_width().clamp(100., 620.);
        let h = w * (bounds.h as f32 / bounds.w as f32).clamp(0.55, 1.25);
        let (area, r) = ui.allocate_exact_size(vec2(w, h), egui::Sense::click_and_drag());
        show_texture(ui, nav.texture.as_ref().unwrap(), area);
        let screen = |tile| area.min + area.size() * bounds.project(tile);
        let p = ui.painter().with_clip_rect(area.intersect(ui.clip_rect()));
        let (w, h) = (v.width as i32, v.height as i32);
        let points = [(0, 0), (w, 0), (w, h), (0, h)].map(|(x, y)| screen(v.pick(x, y)));
        for (size, color) in [(3_f32, Color32::BLACK), (1.5, Color32::YELLOW)] {
            p.add(egui::Shape::closed_line(
                points.to_vec(),
                egui::Stroke::new(size, color),
            ));
        }
        p.circle_filled(screen(center), 2.5, Color32::YELLOW);
        let pick = |pos: egui::Pos2| bounds.pick((pos - area.min) / area.size());
        if let Some(pos) = r
            .interact_pointer_pos()
            .filter(|_| r.clicked() || r.dragged())
        {
            if r.clicked() || r.drag_started() {
                self.studio.cam.remember(d);
            }
            if r.dragged() {
                self.studio.overview.drag = Some(bounds);
            }
            let (x, y) = pick(pos);
            d.center(x, y);
            self.dirty = true;
        }
        if let Some(pos) = r.hover_pos() {
            let (x, y) = pick(pos);
            r.on_hover_text(format!("{x}, {y}   ·   Sector {}, {}", x / 64, y / 64));
        }
    }
}

#[test]
fn overview_updates_after_an_undo() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let terrain = dir.path().join("data/terrain");
    std::fs::create_dir_all(&terrain)?;
    std::fs::write(terrain.join("terrain.mes"), b"{0}{grass}")?;
    let mut d = Document::open(dir.path(), "Fixture")?;
    d.blank()?;
    let b = Bounds::new((4096, 4096), (10, 20), false);
    let mut nav = Overview::default();
    let mut sample = |d: &mut Document| {
        nav.local(d.map.as_mut().unwrap(), &mut d.assets, b).pixels[20 * 192 + 181]
    };
    let base = sample(&mut d);
    d.edit_map("Tile", |m, a, _| m.set_tile(a, 10, 20, 0xb0000040))?;
    assert_eq!(sample(&mut d), Color32::from_rgb(0x9b, 0x8b, 0x79));
    d.undo()?;
    assert_eq!(sample(&mut d), base);
    Ok(())
}

#[test]
fn overview_keeps_east_on_the_right_and_clamps_drags() {
    for size in [(64, 128), (2048, 2048), (128000, 128000)] {
        for center in [(0, 0), (size.0 / 2, size.1 / 2), (size.0 - 1, size.1 - 1)] {
            for full in [false, true] {
                let b = Bounds::new(size, center, full);
                assert_eq!(b.pick(b.project(center)), center);
                assert_eq!(b.pick(vec2(-1., -1.)), (b.x + b.w - 1, b.y));
                assert_eq!(b.pick(vec2(1.5, 1.5)), (b.x, b.y + b.h - 1));
            }
        }
    }
}
