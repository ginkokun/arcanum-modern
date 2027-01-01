//! WorldEd viewport. Coordinates refer to the drawable client area, in pixels.
use crate::assets::{Assets, Sprite};
use crate::map::layers::{Layer, LayerMask};
use crate::map::{drag::Selection, lighting::Light, Map, Object};
use anyhow::Result;
use std::collections::{HashMap, HashSet};
use std::io::{BufWriter, Write};
use std::path::Path;

#[derive(Clone, Debug)]
pub struct View {
    pub locks: LayerMask,
    pub plot: Option<[u32; 2]>,
    pub focus: Option<Layer>,
    pub dim: bool,
    pub logical: bool,
    pub width: usize,
    pub height: usize,
    pub x: i32,
    pub y: i32,
    /// Pixel displacement between discrete tile steps while scrolling.
    pub shift: (i32, i32),
    pub top_down: bool,
    /// Width of one square in top-down mode. Isometric art is always 1:1.
    pub zoom: i32,
    pub ambient: bool,
    pub lights: bool,
    /// Colors use 0x00RRGGBB, the same order as the DIB.
    pub indoor: u32,
    pub outdoor: u32,
    pub tiles: bool,
    pub roofs: bool,
    pub scripts: bool,
    pub jumps: bool,
    pub waypoints: bool,
    pub objects: bool,
    pub walls: bool,
    pub portals: bool,
    pub scenery: bool,
    pub items: bool,
    pub critters: bool,
    pub blockers: bool,
    pub sectors: bool,
    pub grid: bool,
    pub game_window: bool,
    pub crosshair: bool,
    pub hover: Option<(i32, i32)>,
    pub(crate) highlight: Option<Object>,
    pub(crate) terrain_preview: Option<crate::map::ground::Plan>,
    pub placement: Option<crate::map::Placement>,
    pub(crate) scenery_preview: Vec<Object>,
    pub hidden: Option<Selection>,
    pub preview: Option<Selection>,
    pub facade: Option<crate::map::eraser::Facade>,
}

impl Default for View {
    fn default() -> Self {
        Self {
            locks: LayerMask::default(),
            plot: None,
            focus: None,
            dim: false,
            logical: false,
            width: 0,
            height: 0,
            x: 0,
            y: 0,
            shift: (0, 0),
            top_down: false,
            zoom: 42,
            ambient: true,
            lights: true,
            indoor: 0xffffff,
            outdoor: 0xffffff,
            tiles: true,
            roofs: true,
            scripts: true,
            jumps: true,
            waypoints: true,
            objects: true,
            walls: true,
            portals: true,
            scenery: true,
            items: true,
            critters: true,
            blockers: true,
            sectors: true,
            grid: false,
            game_window: false,
            crosshair: false,
            hover: None,
            highlight: None,
            terrain_preview: None,
            placement: None,
            scenery_preview: vec![],
            hidden: None,
            preview: None,
            facade: None,
        }
    }
}

impl View {
    pub fn size(&self) -> i32 {
        self.zoom.clamp(12, 64)
    }

    fn center(&self) -> (i32, i32) {
        (
            (self.width / 2) as i32 + self.shift.0,
            (self.height / 2) as i32 + self.shift.1,
        )
    }

    // location_xy gives the top left of an 80x40 bounding rectangle. The
    // tile at the origin has its top vertex at the center of the viewport.
    pub fn origin(&self, x: i32, y: i32) -> (i32, i32) {
        let (cx, cy) = self.center();
        let (dx, dy) = (x - self.x, y - self.y);
        if self.top_down {
            let z = self.size();
            (cx - dx * z - z / 2, cy + dy * z - z / 2)
        } else {
            (cx + 40 * (dy - dx - 1), cy + 20 * (dx + dy))
        }
    }

    pub fn pick(&self, px: i32, py: i32) -> (i32, i32) {
        let (cx, cy) = self.center();
        let (dx, dy) = (px - cx, py - cy);
        let (x, y) = if self.top_down {
            let z = self.size();
            (-(dx + z / 2).div_euclid(z), (dy + z / 2).div_euclid(z))
        } else {
            (
                (dy - (dx >> 1)).div_euclid(40),
                (dy + (dx >> 1)).div_euclid(40),
            )
        };
        (self.x.saturating_add(x), self.y.saturating_add(y))
    }

    pub fn layer(&mut self, layer: Layer) -> &mut bool {
        use Layer::*;
        match layer {
            Terrain => &mut self.tiles,
            Walls => &mut self.walls,
            Portals => &mut self.portals,
            Roofs => &mut self.roofs,
            Scenery => &mut self.scenery,
            Objects => &mut self.items,
            Critters => &mut self.critters,
            Lights => &mut self.lights,
            Scripts => &mut self.scripts,
            Jumps => &mut self.jumps,
            Collision => &mut self.blockers,
            Sectors => &mut self.sectors,
        }
    }
    fn dimmed(&self, l: Layer) -> bool {
        self.dim && self.focus.is_some_and(|f| f != l)
    }
    pub(crate) fn visible_object(&self, o: &Object) -> bool {
        if !self.logical {
            return self.visible(o.art);
        }
        let layer = Layer::object(o.kind);
        self.objects
            && (self.focus.is_none_or(|f| f == layer) || self.dim)
            && match layer {
                Layer::Walls => self.walls,
                Layer::Portals => self.portals,
                Layer::Objects => self.items,
                Layer::Critters => self.critters,
                _ => self.scenery,
            }
    }
    fn visible(&self, art: u32) -> bool {
        self.objects
            && match art >> 28 {
                1 => self.walls,
                2 | 12 | 13 => self.critters,
                3 => self.portals,
                6 => self.items,
                _ => self.scenery,
            }
    }

    // The light palette callback also applies to pictures in object sheets.
    // Inventory icons and interface graphics keep their unmodified palette.
    pub(crate) fn art_color(&self, id: u32) -> impl Fn(u32) -> u32 {
        let mode = if self.ambient {
            match id >> 28 {
                0 | 11 => self.tint(id),
                1..=4 | 7 | 10 | 12 | 13 => Blend::Tint(self.outdoor),
                6 if id & 0x3000 == 0 => Blend::Tint(self.outdoor),
                _ => Blend::Copy,
            }
        } else {
            Blend::Copy
        };
        move |p| mode.pixel(p, 0)
    }

    fn tint(&self, tile: u32) -> Blend {
        let shift = if tile >> 28 == 11 { 25 } else { 8 };
        let color = if tile & (1 << shift) == 0 {
            self.indoor
        } else {
            self.outdoor
        };
        if self.top_down || !self.ambient || color == 0xffffff {
            Blend::Copy
        } else {
            Blend::Tint(color)
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Blend {
    Copy,
    Tint(u32),
    Add(u32),
    Multiply,
    Alpha(u8),
}

impl Blend {
    fn object(obj: &Object) -> Self {
        // object_setup_blit overrides the usual blend for disabled objects.
        if obj.flags & 1 != 0 {
            Self::Add(0xff0000)
        } else if obj.flags & 2 != 0 {
            Self::Add(0x00ff00)
        } else if obj.flags & 0x10000000 != 0 {
            Self::Add(0x0080ff)
        } else if obj.blit_flags & 0x10 != 0 || obj.art & 0xf0000100 == 0xe0000100 {
            Self::Add(0xffffff)
        } else if obj.blit_flags & 0x40 != 0 {
            Self::Multiply
        } else if obj.blit_flags & 0x100 != 0 {
            Self::Alpha(obj.blit_alpha as u8)
        } else {
            Self::Copy
        }
    }

    fn pixel(self, src: u32, dst: u32) -> u32 {
        let channel = |shift: u32| {
            let s = (src >> shift) & 255;
            let d = (dst >> shift) & 255;
            match self {
                Self::Copy => s,
                Self::Tint(color) => s * ((color >> shift) & 255) / 255,
                Self::Add(mask) => (d + s * ((mask >> shift) & 255) / 255).min(255),
                Self::Multiply => d * s / 255,
                Self::Alpha(a) => (d * (256 - u32::from(a)) + s * u32::from(a)) >> 8,
            }
        };
        (channel(16) << 16) | (channel(8) << 8) | channel(0)
    }
}

#[derive(Default)]
struct Frame {
    pixels: Vec<u32>,
    width: i32,
    height: i32,
}

impl Frame {
    fn clear(&mut self, view: &View) {
        self.width = view.width as i32;
        self.height = view.height as i32;
        self.pixels.resize(view.width * view.height, 0);
        self.pixels.fill(0x0000ff);
    }

    fn rect(&mut self, x: i32, y: i32, w: i32, h: i32, color: u32) {
        let left = x.max(0);
        let right = (x + w).min(self.width);
        if left >= right {
            return;
        }
        for row in y.max(0)..(y + h).min(self.height) {
            let base = row * self.width;
            self.pixels[(base + left) as usize..(base + right) as usize].fill(color);
        }
    }

    fn outline(&mut self, x: i32, y: i32, w: i32, h: i32, color: u32) {
        self.rect(x, y, w, 1, color);
        self.rect(x, y + h - 1, w, 1, color);
        self.rect(x, y, 1, h, color);
        self.rect(x + w - 1, y, 1, h, color);
    }

    fn tile_outline(&mut self, view: &View, x: i32, y: i32, color: u32) {
        let (px, py) = view.origin(x, y);
        if view.top_down {
            self.outline(px, py, view.size(), view.size(), color);
        } else {
            for line in 0..40 {
                let inset = (line.min(39 - line)) * 2;
                self.rect(px + 38 - inset, py + line, 2, 1, color);
                self.rect(px + 40 + inset, py + line, 2, 1, color);
            }
        }
    }

    /// Draw a clipped, color-keyed frame. The DIB ignores its alpha byte.
    fn blit(&mut self, art: &Sprite, x: i32, y: i32, w: i32, h: i32, blend: Blend) {
        let left = x.max(0);
        let right = x.saturating_add(w).min(self.width);
        if left >= right || h <= 0 || art.width == 0 || art.height == 0 {
            return;
        }
        for py in y.max(0)..y.saturating_add(h).min(self.height) {
            let src = (py - y) as usize * art.height / h as usize * art.width;
            let begin = (py * self.width + left) as usize;
            let dst = &mut self.pixels[begin..begin + (right - left) as usize];
            let sx = (left - x) as usize;
            if w as usize == art.width && blend == Blend::Copy {
                for (d, &s) in dst.iter_mut().zip(&art.pixels[src + sx..]) {
                    if s >> 24 != 0 {
                        *d = s & 0x00ffffff;
                    }
                }
            } else {
                for (i, d) in dst.iter_mut().enumerate() {
                    let s = art.pixels[src + (sx + i) * art.width / w as usize];
                    if s >> 24 != 0 {
                        *d = blend.pixel(s, *d);
                    }
                }
            }
        }
    }

    fn shade(
        &mut self,
        art: &Sprite,
        (x, y, w, h): (i32, i32, i32, i32),
        pixel: impl Fn(i32, i32, u32, u32) -> u32,
    ) {
        if w <= 0 || h <= 0 || art.width == 0 || art.height == 0 {
            return;
        }
        for py in y.max(0)..y.saturating_add(h).min(self.height) {
            let v = py - y;
            let row = v as usize * art.height / h as usize * art.width;
            for px in x.max(0)..x.saturating_add(w).min(self.width) {
                let u = px - x;
                let src = art.pixels[row + u as usize * art.width / w as usize];
                if src >> 24 != 0 {
                    let dst = &mut self.pixels[(py * self.width + px) as usize];
                    *dst = pixel(u, v, src, *dst);
                }
            }
        }
    }
}

// The top-down view samples a slightly inset diamond to avoid transparent
// corners. These are the sampling bands from tile.c, sub_4D7AC0.
fn overhead(art: Sprite, size: i32) -> Sprite {
    let scale = match size {
        12..=15 => 0.65,
        16..=23 => 0.70,
        24..=31 => 0.80,
        32..=39 => 0.90,
        40..=47 => 0.91,
        48..=55 => 0.92,
        56..=59 => 0.93,
        60..=61 => 0.94,
        _ => 0.95,
    };
    let z = f64::from(size);
    let mut pixels = Vec::with_capacity((size * size) as usize);
    for y in 0..size {
        for x in 0..size {
            let sx = (40.0 + (f64::from(x + y + 2) - z) * 40.0 * scale / z) as usize;
            let sy = (20.0 + f64::from(y - x) * 20.0 * scale / (z - 1.0)) as usize;
            // An 80-pixel TIG buffer contains only 78 pixels of tile art.
            // At high zoom, round edge samples inward to the last texel.
            let sx = if art.width == 78 && art.height == 40 {
                let half = 2 * sy.min(39 - sy);
                sx.clamp(38 - half, 39 + half)
            } else {
                sx
            };
            let pixel = if sx < art.width && sy < art.height {
                art.pixels[sy * art.width + sx]
            } else {
                0
            };
            pixels.push(pixel);
        }
    }
    Sprite {
        width: size as usize,
        height: size as usize,
        center_x: size / 2,
        center_y: size / 2,
        pixels,
    }
}

#[derive(Default)]
struct Artwork {
    frames: HashMap<u32, Option<Sprite>>,
    waypoint_frames: Option<u32>,
    masks: HashMap<u32, Vec<u64>>,
    bytes: usize,
    size: Option<i32>,
}

impl Artwork {
    fn opaque(&self, id: u32, sprite: &Sprite, i: usize) -> bool {
        if let Some(bits) = self.masks.get(&id) {
            return bits
                .get(i / 64)
                .is_some_and(|word| word & (1 << (i % 64)) != 0);
        }
        sprite.pixels.get(i).is_some_and(|p| p >> 24 != 0)
    }
    fn get(&mut self, assets: &mut Assets, id: u32) -> Option<&Sprite> {
        let entry = self.frames.entry(id).or_insert_with(|| {
            let mut mask = Vec::new();
            let pickable = !matches!(id >> 28, 0 | 9 | 11);
            let mut art = assets
                .sprite_with_mask(id, pickable.then_some(&mut mask))
                .ok()?;
            if !mask.is_empty() {
                self.bytes += mask.len() * 8;
                self.masks.insert(id, mask);
            }
            if let Some(size) = self.size.filter(|_| matches!(id >> 28, 0 | 11)) {
                art = overhead(art, size);
            }
            self.bytes += art.pixels.len() * 4;
            Some(art)
        });
        entry.as_ref()
    }
}

#[derive(Default)]
pub struct Renderer {
    pickable: Vec<Object>,
    roof_ids: HashMap<(i32, i32), u32>,
    lights: Vec<Light>,
    frame: Frame,
    art: Artwork,
    lighting: LightGrid,
}

// light_draw samples all sources on the same 40 x 20 pixel lattice. Keep
// the bright and dark buffers separate until the ambient value is known.
#[derive(Clone, Copy, Default)]
struct Sample {
    bright: u32,
    dark: u32,
}

impl Sample {
    fn apply(self, base: u32) -> u32 {
        let lit = Blend::Add(0xffffff).pixel(self.bright, base);
        let channel =
            |shift: u32| ((lit >> shift) & 255).saturating_sub((self.dark >> shift) & 255);
        channel(16) << 16 | channel(8) << 8 | channel(0)
    }
}

// 005282A4..00528355 and 0052882A..00528A37. The software
// blitter stores each step as a float, but accumulates colours in
// registers. Only the green and blue on the right edge are spilled
// into the single-precision scratch buffer between scan lines.
#[derive(Clone, Copy)]
struct Ramp {
    value: [f64; 3],
    step: [f64; 3],
}
impl Ramp {
    fn new(a: [f64; 3], b: [f64; 3], extent: i32, skip: i32, right: bool) -> Self {
        let delta: [f64; 3] = std::array::from_fn(|i| (b[i] - a[i]) / f64::from(extent));
        let step = delta.map(|v| f64::from(v as f32));
        let value = std::array::from_fn(|i| {
            let first = if i == 0 && !right { step[i] } else { delta[i] };
            a[i] + first * f64::from(skip)
        });
        Self { value, step }
    }
    fn advance(&mut self) {
        for (c, s) in self.value.iter_mut().zip(self.step) {
            *c += s;
        }
    }
    fn round_edge(&mut self) {
        for c in &mut self.value[1..] {
            *c = f64::from(*c as f32);
        }
    }
    fn rgb(&self) -> u32 {
        let [r, g, b] = self.value.map(|x| x as u8);
        u32::from_be_bytes([0, r, g, b])
    }
}
fn gradient_tile(frame: &mut Frame, tile: &Sprite, left: i32, top: i32, colors: [[u32; 3]; 3]) {
    let rgb = |c: u32| [16, 8, 0].map(|n| ((c >> n) & 255u32) as f64);
    for row in 0..2 {
        let y0 = top + 20 * row as i32;
        let y1 = (y0 + 20).min(frame.height);
        if y0 >= frame.height || y1 <= 0 {
            continue;
        }
        for col in 0..2 {
            let x0 = left + 39 * col as i32;
            let x1 = (x0 + 39).min(frame.width);
            if x0 >= frame.width || x1 <= 0 {
                continue;
            }
            let edge = |i: usize| {
                Ramp::new(
                    rgb(colors[row][i]),
                    rgb(colors[row + 1][i]),
                    20,
                    (-y0).max(0),
                    i != col,
                )
            };
            let mut l = edge(col);
            let mut r = edge(col + 1);
            for y in y0.max(0)..y1 {
                r.round_edge();
                let mut ramp = Ramp::new(l.value, r.value, 39, (-x0).max(0), false);
                for x in x0.max(0)..x1 {
                    let pixel = tile.pixels[((y - top) * 78 + x - left) as usize];
                    if pixel >> 24 != 0 {
                        frame.pixels[(y * frame.width + x) as usize] =
                            Blend::Tint(ramp.rgb()).pixel(pixel, 0);
                    }
                    ramp.advance();
                }
                l.advance();
                r.advance();
            }
        }
    }
}

#[derive(Default)]
struct LightGrid {
    sources: Vec<(Light, i32, i32)>,
    left: i32,
    top: i32,
    cols: i32,
    rows: i32,
    samples: Vec<Sample>,
    active: bool,
}

impl LightGrid {
    fn reset(&mut self, view: &View) {
        self.active = false;
        self.sources.clear();
        if !view.lights || !view.ambient || view.top_down {
            return;
        }
        let (cx, cy) = view.center();
        self.left = cx.rem_euclid(40) - 320;
        self.top = cy.rem_euclid(20) - 320;
        self.cols = (view.width as i32 + 640) / 40 + 2;
        self.rows = (view.height as i32 + 640) / 20 + 2;
        self.samples
            .resize((self.cols * self.rows) as usize, Sample::default());
        self.samples.fill(Sample::default());
    }

    fn add(&mut self, view: &View, light: Light, art: &Sprite) {
        if light.flags & 1 != 0 {
            return;
        }
        let (x, y) = view.origin(light.x, light.y);
        let x = (x + 40 - art.center_x).saturating_add(light.offset_x);
        let y = (y + 20 - art.center_y).saturating_add(light.offset_y);
        if x > self.left + self.cols * 40
            || y > self.top + self.rows * 20
            || x < self.left - art.width as i32
            || y < self.top - art.height as i32
        {
            return;
        }
        let tint = Blend::Tint(light.tint(view.indoor, view.outdoor));
        self.sources.push((light, x, y));
        let col0 = ((x - self.left + 39) / 40).max(0);
        let row0 = ((y - self.top + 19) / 20).max(0);
        for row in row0..self.rows {
            let sy = (self.top + row * 20 - y) as usize;
            if sy >= art.height {
                break;
            }
            for col in col0..self.cols {
                let sx = (self.left + col * 40 - x) as usize;
                if sx >= art.width {
                    break;
                }
                let pixel = art.pixels[sy * art.width + sx];
                if pixel >> 24 == 0 {
                    continue;
                }
                let sample = &mut self.samples[(row * self.cols + col) as usize];
                let dst = if light.flags & 2 != 0 {
                    &mut sample.dark
                } else {
                    &mut sample.bright
                };
                *dst = Blend::Add(0xffffff).pixel(tint.pixel(pixel, 0), *dst);
                self.active = true;
            }
        }
    }

    fn sample(&self, x: i32, y: i32, base: u32) -> u32 {
        let col = (x - self.left).div_euclid(40);
        let row = (y - self.top).div_euclid(20);
        if col < 0 || row < 0 || col >= self.cols || row >= self.rows {
            return base;
        }
        self.samples[(row * self.cols + col) as usize].apply(base)
    }

    // 00473CC0. Objects sample the exact light pixel at their anchor,
    // unlike ground tiles which interpolate the lower-resolution grid.
    fn object(&self, view: &View, cache: &Artwork, x: i32, y: i32, blend: Blend) -> Blend {
        if self.sources.is_empty() {
            return blend;
        }
        let mut color = blend.pixel(0xffffff, 0);
        for &(lamp, left, top) in &self.sources {
            let Some(Some(sprite)) = cache.frames.get(&lamp.art) else {
                continue;
            };
            let sx = x.wrapping_sub(left) as usize;
            let sy = y.wrapping_sub(top) as usize;
            if sx >= sprite.width || sy >= sprite.height {
                continue;
            }
            let pixel = sprite.pixels[sy * sprite.width + sx];
            if pixel >> 24 != 0 {
                let tint = Blend::Tint(lamp.tint(view.indoor, view.outdoor));
                color = illuminate(color, tint.pixel(pixel, 0), lamp.flags);
            }
        }
        Blend::Tint(color)
    }

    // light.c sub_4DC210: sample the sloping foot of the wall, accepting
    // only sources in front of this face. All pixels in a column share a tint.
    fn wall(
        &self,
        view: &View,
        cache: &Artwork,
        obj: &Object,
        base: Blend,
        left: i32,
        width: usize,
    ) -> Vec<u32> {
        let rot = (obj.art >> 11) & 6;
        let (x, y) = view.origin(obj.x, obj.y);
        let (x, y, dir) = match rot {
            0 => (x + 40, y, 1),
            2 => (x + 40, y + 39, -1),
            4 => (x, y + 20, 1),
            _ => (x, y + 20, -1),
        };
        let y = y + (left - x) * dir;
        let mut columns = vec![base.pixel(0xffffff, 0); width];
        for &(lamp, lx, ly) in &self.sources {
            let facing = match rot {
                0 => lamp.x >= obj.x,
                2 => lamp.y > obj.y,
                4 => lamp.x > obj.x,
                _ => lamp.y >= obj.y,
            };
            if !facing {
                continue;
            }
            let Some(Some(sprite)) = cache.frames.get(&lamp.art) else {
                continue;
            };
            if lx >= left + width as i32 || left >= lx.saturating_add(sprite.width as i32) {
                continue;
            }
            let tint = Blend::Tint(lamp.tint(view.indoor, view.outdoor));
            for (i, column) in columns.iter_mut().enumerate() {
                let sx = (left + i as i32 - lx) as usize;
                let sy = (y + (i as i32 / 2) * dir - ly) as usize;
                if sx >= sprite.width || sy >= sprite.height {
                    continue;
                }
                let pixel = sprite.pixels[sy * sprite.width + sx];
                if pixel >> 24 != 0 {
                    *column = illuminate(*column, tint.pixel(pixel, 0), lamp.flags);
                }
            }
        }
        columns
    }

    fn tile(&self, frame: &mut Frame, tile: &Sprite, px: i32, py: i32, blend: Blend) {
        let width = tile.width as i32;
        let left = px + (80 - width) / 2;
        let mut fallback = blend;
        if self.active && width == 78 && tile.height == 40 {
            let base = if let Blend::Tint(c) = blend {
                c
            } else {
                0xffffff
            };
            let colors: [[u32; 3]; 3] = std::array::from_fn(|j| {
                std::array::from_fn(|i| self.sample(px + i as i32 * 40, py + j as i32 * 20, base))
            });
            let first = colors[0][0];
            if colors.iter().flatten().any(|&v| v != first) {
                gradient_tile(frame, tile, left, py, colors);
                return;
            }
            fallback = if first == 0xffffff {
                Blend::Copy
            } else {
                Blend::Tint(first)
            };
        }
        frame.blit(tile, left, py, width, tile.height as i32, fallback);
    }
}

#[derive(Clone, Copy)]
struct Bounds {
    x0: i32,
    y0: i32,
    x1: i32,
    y1: i32,
}

impl Bounds {
    fn new(map: &Map, view: &View) -> Self {
        // Include art whose hot spot is outside the viewport.
        let pad = if view.top_down { 1 } else { 256 };
        let (w, h) = (view.width as i32, view.height as i32);
        Self {
            x0: view.pick(w + pad, -pad).0.max(0),
            y0: view.pick(-pad, -pad).1.max(0),
            x1: view.pick(-pad, h + pad).0.min(map.width - 1),
            y1: view.pick(w + pad, h + pad).1.min(map.height - 1),
        }
    }

    fn contains(self, x: i32, y: i32) -> bool {
        (self.x0..=self.x1).contains(&x) && (self.y0..=self.y1).contains(&y)
    }

    fn sectors(self) -> impl Iterator<Item = (i32, i32)> {
        (self.y0 / 64..=self.y1 / 64)
            .flat_map(move |sy| (self.x0 / 64..=self.x1 / 64).map(move |sx| (sx, sy)))
    }
}

pub(crate) struct Difference {
    pub pixels: Vec<u32>,
    pub changed: usize,
}
impl Renderer {
    pub(crate) fn difference(
        &mut self,
        before: &mut Map,
        after: &mut Map,
        a: &mut Assets,
        v: &View,
    ) -> Difference {
        let mut pixels = self.draw(before, a, v).to_vec();
        let mut changed = 0;
        for (old, &new) in pixels.iter_mut().zip(self.draw(after, a, v)) {
            *old = if *old == new {
                Blend::Tint(0x505050).pixel(new, 0)
            } else {
                changed += 1;
                Blend::Alpha(105).pixel(0xffaf18, new)
            };
        }
        Difference { pixels, changed }
    }
    // 0045D340 uses the object bounds even when its anchor lies beneath
    // a roof. Only the roof pixel at the cursor can intercept the click.
    pub(crate) fn visible_objects(&self) -> &[Object] {
        &self.pickable
    }
    pub fn hit(&self, v: &View, px: i32, py: i32) -> Option<Object> {
        self.hit_except(v, px, py, None)
    }

    // 00411C80 temporarily excludes the dragged item type for picking.
    pub fn hit_except(&self, v: &View, px: i32, py: i32, excluded: Option<u32>) -> Option<Object> {
        if v.top_down {
            return None;
        }
        if v.roofs && v.focus.is_none_or(|f| f == Layer::Roofs) {
            let (x, y) = v.pick(px, py + 120);
            if let Some(&id) = self.roof_ids.get(&(x & !3, y & !3)) {
                if self.roof_pixel(v, (x, y), id, px, py) {
                    return None;
                }
            }
        }
        let mut cleared_tile = None;
        self.pickable.iter().rev().copied().find(|o| {
            if v.dimmed(Layer::object(o.kind))
                || excluded == Some(o.kind)
                || cleared_tile == Some((o.x, o.y))
                || !self.hit_pixel(v, px, py, o)
            {
                return false;
            }
            if o.kind == 0 && o.type_flags & 6 != 0 {
                cleared_tile = Some((o.x, o.y));
                return false;
            }
            true
        })
    }

    pub(crate) fn stack(&self, v: &View, px: i32, py: i32) -> Vec<Object> {
        if v.top_down {
            return vec![];
        }
        self.pickable
            .iter()
            .rev()
            .filter(|o| self.hit_pixel(v, px, py, o))
            .copied()
            .collect()
    }
    fn hit_pixel(&self, v: &View, px: i32, py: i32, o: &Object) -> bool {
        self.opaque_pixel(v, px, py, o).is_some()
    }
    fn opaque_pixel(&self, v: &View, px: i32, py: i32, o: &Object) -> Option<()> {
        let sprite = self.art.frames.get(&o.art)?.as_ref()?;
        let (x, y) = v.origin(o.x, o.y);
        let scale = |p: i32| scale_size(o, p);
        let (w, h) = (scale(sprite.width as i32), scale(sprite.height as i32));
        let u = px.checked_sub(
            (x + 40)
                .saturating_add(o.offset_x)
                .saturating_sub(scale(sprite.center_x)),
        )?;
        let t = py.checked_sub(
            (y + 20)
                .saturating_add(o.offset_y)
                .saturating_add(wading(o))
                .saturating_sub(scale(sprite.center_y)),
        )?;
        if !(0..w).contains(&u) || !(0..h).contains(&t) {
            return None;
        }
        // 0045D340 divides by the original percentage, even if the
        // bounding rectangle rounded to a different aspect ratio.
        let percent = if o.flags & 0x80 != 0 {
            o.scale >> 1
        } else {
            o.scale
        };
        if percent <= 0 {
            return None;
        }
        let unscale = |n: i32| (n as f32 / (percent as f32 * 0.01)).round_ties_even() as usize;
        let (u, t) = (unscale(u), unscale(t));
        if u >= sprite.width
            || t >= sprite.height
            || !self.art.opaque(o.art, sprite, t * sprite.width + u)
        {
            return None;
        }
        Some(())
    }

    // 00473AD0 tests the actual light shape, including off-center sources.
    pub fn light_at(&self, v: &View, px: i32, py: i32) -> Option<Light> {
        if v.top_down {
            return None;
        }
        self.lights.iter().rev().copied().find(|l| {
            let Some(Some(s)) = self.art.frames.get(&l.art) else {
                return false;
            };
            let (x, y) = v.origin(l.x, l.y);
            let u = (px as i64 - x as i64 - 40 + s.center_x as i64 - l.offset_x as i64) as usize;
            let t = (py as i64 - y as i64 - 20 + s.center_y as i64 - l.offset_y as i64) as usize;
            u < s.width && t < s.height && s.pixels[t * s.width + u] >> 24 != 0
        })
    }

    /// Overview from the terrain table, without loading every sector.
    pub fn minimap(
        &mut self,
        map: &mut Map,
        assets: &mut Assets,
        view: &View,
        width: usize,
        height: usize,
    ) -> Vec<u32> {
        let colors = terrain_colors(assets).unwrap_or([0xff0000; 32]);
        let mut frame = Frame::default();
        frame.clear(&View {
            width,
            height,
            ..View::default()
        });
        for (i, pixel) in frame.pixels.iter_mut().enumerate() {
            let (x, y) = minimap_pick(map, (i % width) as i32, (i / width) as i32, width, height);
            let (sx, sy) = (x / 64, y / 64);
            *pixel = terrain_pixel(map, &colors, sx, sy);
        }
        // 00402B70 marks two samples per axis before the horizontal flip.
        let x = frame.width
            - 1
            - ((i64::from(view.x / 64) * i64::from(frame.width)) / i64::from(map.width / 64))
                as i32;
        let y = ((i64::from(view.y / 64) * i64::from(frame.height)) / i64::from(map.height / 64))
            as i32;
        frame.rect(x - 1, y, 2, 2, 0xff0000);
        frame.pixels
    }

    pub fn draw(&mut self, map: &mut Map, assets: &mut Assets, view: &View) -> &[u32] {
        if let Some(focus) = view.focus {
            let mut v = view.clone();
            for layer in Layer::ALL {
                if layer == focus {
                    *v.layer(layer) = true;
                } else if !v.dim {
                    *v.layer(layer) = false;
                }
            }
            if focus != Layer::Critters {
                v.waypoints = false;
            }
            if v.dim && focus != Layer::Roofs {
                v.roofs = false;
            }
            if v.dim && focus != Layer::Collision {
                v.blockers = false;
            }
            return self.draw_layers(map, assets, &v, false);
        }
        self.draw_layers(map, assets, view, false)
    }

    pub(crate) fn draw_townmap(
        &mut self,
        map: &mut Map,
        assets: &mut Assets,
        view: &View,
    ) -> &[u32] {
        self.draw_layers(map, assets, view, true)
    }

    fn draw_layers(
        &mut self,
        map: &mut Map,
        assets: &mut Assets,
        view: &View,
        townmap: bool,
    ) -> &[u32] {
        self.pickable.clear();
        self.roof_ids.clear();
        self.lights.clear();
        self.frame.clear(view);
        let size = view.top_down.then(|| view.size());
        if self.art.size != size
            || self.art.bytes > 128 * 1024 * 1024
            || self.art.frames.len() > 16384
        {
            self.art = Artwork {
                size,
                ..Artwork::default()
            };
        }
        let bounds = Bounds::new(map, view);
        if bounds.x1 < bounds.x0 || bounds.y1 < bounds.y0 {
            return &self.frame.pixels;
        }

        let mut objects = Vec::new();
        let mut blocking = HashSet::new();
        self.lighting.reset(view);
        let lit = view.lights && view.ambient && !view.top_down;
        let mut hidden = if townmap { None } else { view.hidden };
        let preview = if townmap || view.top_down {
            None
        } else {
            view.preview
        };
        for (sx, sy) in bounds.sectors() {
            if lit {
                for light in map.lights(assets, sx, sy) {
                    if hidden == Some(Selection::Light(light)) {
                        hidden = None;
                        continue;
                    }
                    if light.flags & 1 == 0 {
                        self.lights.push(light);
                    }
                    self.source(view, assets, light);
                }
            }
            for &obj in map.objects(assets, sx, sy) {
                if hidden == Some(Selection::Object(obj)) {
                    hidden = None;
                    continue;
                }
                // 00409C80 keeps walls, portals, containers and scenery.
                if townmap && (obj.kind >= 4 || obj.flags & 0x103 != 0) {
                    continue;
                }
                if lit && obj.light_art >> 28 == 9 && obj.flags & 3 == 0 {
                    self.source(
                        view,
                        assets,
                        Light {
                            x: obj.x,
                            y: obj.y,
                            offset_x: obj.offset_x,
                            offset_y: obj.offset_y,
                            flags: obj.light_flags,
                            art: obj.light_art,
                            color: obj.light_color,
                        },
                    );
                }
                if !bounds.contains(obj.x, obj.y) {
                    continue;
                }
                if view.blockers && obj.blocking {
                    blocking.insert((obj.x, obj.y));
                }
                if view.visible_object(&obj)
                    && obj.flags & 0x200 == 0
                    && (!view.top_down || obj.art >> 28 == 1)
                {
                    objects.push(obj);
                }
            }
        }
        let mut brush = None;
        if !townmap && !view.top_down {
            use crate::map::Placement;
            let moving = match preview {
                Some(Selection::Light(l)) => Some(Placement::Light(l)),
                Some(Selection::Object(o)) => Some(Placement::Object(o, None)),
                _ => None,
            };
            match view.placement.or(moving) {
                Some(Placement::Light(light)) if lit => self.source(view, assets, light),
                Some(Placement::Object(obj, _)) => {
                    if lit && obj.light_art >> 28 == 9 && obj.flags & 3 == 0 {
                        self.source(
                            view,
                            assets,
                            Light {
                                x: obj.x,
                                y: obj.y,
                                offset_x: obj.offset_x,
                                offset_y: obj.offset_y,
                                flags: obj.light_flags,
                                art: obj.light_art,
                                color: obj.light_color,
                            },
                        );
                    }
                    if view.blockers && obj.blocking {
                        blocking.insert((obj.x, obj.y));
                    }
                    if view.visible_object(&obj) {
                        brush = Some(obj);
                    }
                }
                _ => {}
            }
        }
        self.ground(map, assets, view, bounds, &blocking);
        if view.top_down {
            self.overhead_guides(view, bounds, &objects);
        } else {
            if !townmap {
                objects.extend(
                    view.scenery_preview
                        .iter()
                        .filter(|o| view.visible_object(o))
                        .copied(),
                );
            }
            order_objects(&mut objects, brush);
            self.objects(map, assets, view, objects);
            // 004856C9 draws patrols over objects and beneath roofs.
            if view.waypoints && !townmap && !map.patrols.visible.is_empty() {
                self.waypoints(map, assets, view, bounds);
            }
            if view.roofs {
                self.roofs(map, assets, view, bounds);
            }
        }
        if let Some(o) = view.highlight.filter(|o| bounds.contains(o.x, o.y)) {
            self.frame.tile_outline(view, o.x, o.y, 0x52fff1);
            if !view.top_down {
                self.highlight_object(view, o);
            }
        }
        if let Some((x, y)) = view.hover {
            if bounds.contains(x, y) {
                self.frame.tile_outline(view, x, y, 0xffff00);
            }
        }
        // 0040C5B0 and 004135D0: the game frame is 800x400 even if clipped.
        let left = (self.frame.width - 800).max(0) / 2;
        let top = (self.frame.height - 400).max(0) / 2;
        if view.game_window {
            self.frame.outline(left, top, 800, 400, 0xff0000);
        }
        if view.crosshair {
            self.frame.rect(left + 380, top + 200, 40, 1, 0xff0000);
            self.frame.rect(left + 400, top + 180, 1, 40, 0xff0000);
        }
        &self.frame.pixels
    }

    fn source(&mut self, view: &View, assets: &mut Assets, light: Light) {
        if light.flags & 1 != 0 || light.art >> 28 != 9 {
            return;
        }
        if let Some(art) = self.art.get(assets, light.art) {
            self.lighting.add(view, light, art);
        }
    }

    // 004815E0 / 00481720. All frames share the bounds and hot spot
    // of frame zero. The final frame repeats for longer patrols.
    fn waypoints(&mut self, map: &Map, assets: &mut Assets, view: &View, bounds: Bounds) {
        const BASE: u32 = 0x50000000 | (672 << 16);
        let count = *self
            .art
            .waypoint_frames
            .get_or_insert_with(|| assets.frame_count(BASE).unwrap_or(0).min(256));
        let Some(first) = self.art.get(assets, BASE) else {
            return;
        };
        let (w, h) = (first.width as i32, first.height as i32);
        let dx = 40 - first.center_x;
        let dy = 40 - (40 - h) / 2 - first.center_y;
        for path in &map.patrols.visible {
            for (i, &(x, y)) in path.points.iter().enumerate() {
                if !bounds.contains(x, y) {
                    continue;
                }
                let index = (i as u32).min(count.saturating_sub(1));
                if let Some(icon) = self.art.get(assets, BASE | index << 8) {
                    let (u, v) = view.origin(x, y);
                    self.frame
                        .blit(icon, u + dx, v + dy, w, h, Blend::Add(path.color));
                }
            }
        }
    }

    fn marker(
        &mut self,
        assets: &mut Assets,
        view: &View,
        position: (i32, i32),
        number: u32,
        blend: Blend,
    ) {
        let aid = 0x50000000 | ((number + u32::from(view.top_down)) << 16);
        let Some(icon) = self.art.get(assets, aid) else {
            return;
        };
        let (x, y) = position;
        if view.top_down {
            self.frame.blit(icon, x, y, view.size(), view.size(), blend);
        } else {
            let h = icon.height as i32;
            self.frame.blit(
                icon,
                x + 40 - icon.center_x,
                y + 40 - (40 - h) / 2 - icon.center_y,
                icon.width as i32,
                h,
                blend,
            );
        }
    }

    fn ground(
        &mut self,
        map: &mut Map,
        assets: &mut Assets,
        view: &View,
        bounds: Bounds,
        blocking: &HashSet<(i32, i32)>,
    ) {
        let (tw, th) = if view.top_down {
            (view.size(), view.size())
        } else {
            (80, 40)
        };
        for y in bounds.y0..=bounds.y1 {
            for x in bounds.x0..=bounds.x1 {
                let (px, py) = view.origin(x, y);
                if px <= -tw || py <= -th || px >= self.frame.width || py >= self.frame.height {
                    continue;
                }
                let overlay = view
                    .facade
                    .as_ref()
                    .zip(view.hover)
                    .and_then(|(f, center)| f.tile(center, x, y));
                let Some(id) = overlay
                    .or_else(|| view.terrain_preview.as_ref()?.tiles.get(&(x, y)).copied())
                    .or_else(|| map.tile(assets, x, y))
                else {
                    continue;
                };
                if view.tiles
                    && (view.top_down || !view.roofs || !covered(map, assets, x, y, id, false))
                {
                    if let Some(tile) = self.art.get(assets, id) {
                        if view.top_down {
                            self.frame.blit(
                                tile,
                                px,
                                py,
                                tw,
                                th,
                                if view.dimmed(Layer::Terrain) {
                                    Blend::Tint(0x606060)
                                } else {
                                    Blend::Copy
                                },
                            );
                        } else {
                            self.lighting.tile(
                                &mut self.frame,
                                tile,
                                px,
                                py,
                                if view.dimmed(Layer::Terrain) {
                                    Blend::Tint(0x606060)
                                } else {
                                    view.tint(id)
                                },
                            );
                        }
                    }
                }
                let jump = Some(Selection::Jump((x, y)));
                let script = Some(Selection::Script((x, y)));
                if view.jumps
                    && (view.preview == jump || (view.hidden != jump && map.has_jump(x, y)))
                {
                    self.marker(assets, view, (px, py), 350, Blend::Copy);
                }
                if view.scripts
                    && (view.preview == script
                        || (view.hidden != script && map.has_script(assets, x, y)))
                {
                    self.marker(assets, view, (px, py), 475, Blend::Copy);
                }
                if view.blockers {
                    let placed = map.blocked(assets, x, y);
                    let facade_block = id >> 28 == 11 && id & 1 == 0;
                    if placed
                        || facade_block
                        || blocking.contains(&(x, y))
                        || assets.tile_blocks(id)
                    {
                        self.marker(
                            assets,
                            view,
                            (px, py),
                            614,
                            Blend::Tint(if placed { 0xff0000 } else { 0x800000 }),
                        );
                    }
                }
                if view.grid {
                    self.frame.tile_outline(view, x, y, 0x444444);
                }
            }
        }
    }

    fn overhead_guides(&mut self, view: &View, bounds: Bounds, walls: &[Object]) {
        let frame = &mut self.frame;
        let z = view.size();
        if view.sectors {
            for (sx, sy) in bounds.sectors() {
                let (x, y) = view.origin(sx * 64 + 63, sy * 64);
                frame.outline(x, y, z * 64, z * 64, 0xffff00);
                frame.rect(x + z * 32 - z / 2 - 1, y - z, 2, 2 * z, 0xffff00);
                frame.rect(x - z, y + z * 32 - 1, 2 * z, 2, 0xffff00);
            }
        }
        for obj in walls {
            let (x, y) = view.origin(obj.x, obj.y);
            let (dx, dy, width, height) = match (obj.art >> 11) & 6 {
                0 => (z, 0, 2, z + 1),
                2 => (0, z, z + 1, 2),
                4 => (0, 0, 2, z + 1),
                _ => (0, 0, z + 1, 2),
            };
            frame.rect(x + dx, y + dy, width, height, 0xff0000);
        }
        if view.walls {
            let side = (z / 4).max(4);
            let offset = (z - side) / 2;
            for y in (bounds.y0..=bounds.y1).filter(|v| v % 4 == 2) {
                for x in (bounds.x0..=bounds.x1).filter(|v| v % 4 == 2) {
                    let (px, py) = view.origin(x, y);
                    frame.rect(px + offset, py + offset, side, side, 0xff0064);
                }
            }
        }
    }

    // Draw the hovered entry after roofs and foreground objects. Alpha
    // holes remain transparent even when several sprites share a tile.
    fn highlight_object(&mut self, view: &View, obj: Object) {
        let Some(Some(sprite)) = self.art.frames.get(&obj.art) else {
            return;
        };
        let (x, y) = view.origin(obj.x, obj.y);
        let scale = |v| scale_size(&obj, v);
        let left = (x + 40)
            .saturating_add(obj.offset_x)
            .saturating_sub(scale(sprite.center_x));
        let top = (y + 20)
            .saturating_add(obj.offset_y)
            .saturating_sub(scale(sprite.center_y))
            .saturating_add(wading(&obj));
        let w = scale(sprite.width as i32);
        let h = scale(sprite.height as i32);
        self.frame.shade(sprite, (left, top, w, h), |_, _, src, _| {
            Blend::Alpha(138).pixel(0x52fff1, src)
        });
    }

    fn objects(&mut self, map: &mut Map, assets: &mut Assets, view: &View, objects: Vec<Object>) {
        for obj in objects {
            let (px, py) = view.origin(obj.x, obj.y);
            let x = (px + 40).saturating_add(obj.offset_x);
            let y = (py + 20).saturating_add(obj.offset_y);
            if x < -256 || y < -256 || x > self.frame.width + 256 || y > self.frame.height + 256 {
                continue;
            }
            if self.art.get(assets, obj.art).is_none() {
                continue;
            }
            let sprite = self.art.frames[&obj.art].as_ref().unwrap();
            let scaled = |v| scale_size(&obj, v);
            let left = x.saturating_sub(scaled(sprite.center_x));
            let top = y
                .saturating_sub(scaled(sprite.center_y))
                .saturating_add(wading(&obj));
            let width = scaled(sprite.width as i32);
            let height = scaled(sprite.height as i32);
            if width <= 0
                || height <= 0
                || left >= self.frame.width
                || top >= self.frame.height
                || left <= -width
                || top <= -height
            {
                continue;
            }
            let ghost = obj.blit_flags & 0x100 != 0
                && obj.blit_alpha == 148
                && (matches!(view.placement,Some(crate::map::Placement::Object(brush,_)) if brush==obj)
                    || view.scenery_preview.contains(&obj));
            if !ghost {
                self.pickable.push(obj);
            }
            if view.roofs {
                if obj.kind == 0
                    && obj.type_flags & 6 != 0
                    && matches!(obj.art >> 11 & 6, 0 | 6)
                    && map
                        .roof(assets, obj.x, obj.y)
                        .is_some_and(|id| id & 0x3000 == 0x1000)
                {
                    continue;
                }
                let tile = map.tile(assets, obj.x, obj.y).unwrap_or(0x100);
                if covered(map, assets, obj.x, obj.y, tile, true) {
                    continue;
                }
            }
            let mut blend = if view.dimmed(Layer::object(obj.kind)) {
                Blend::Alpha(68)
            } else {
                Blend::object(&obj)
            };
            let mut columns = None;
            if blend == Blend::Copy
                && obj.flags & 0x100000 == 0
                && view.ambient
                && (view.indoor != 0xffffff
                    || view.outdoor != 0xffffff
                    || !self.lighting.sources.is_empty())
            {
                let (tx, ty, lx, ly) = light_anchor(view, &obj);
                let tile = if obj.kind == 0 && matches!((obj.art >> 11) & 6, 2 | 4) {
                    0x100
                } else {
                    map.tile(assets, tx, ty).unwrap_or(0x100)
                };
                let base = view.tint(tile);
                if obj.kind == 0 && !self.lighting.sources.is_empty() && width <= 16384 {
                    columns =
                        Some(
                            self.lighting
                                .wall(view, &self.art, &obj, base, left, width as usize),
                        );
                } else {
                    blend = self.lighting.object(view, &self.art, lx, ly, base);
                }
            }
            if obj.flags & 0x20000000 != 0 && matches!(blend, Blend::Copy | Blend::Tint(_)) {
                blend = Blend::Tint(blend.pixel(0x00ff00, 0));
            }
            let stone = obj.flags & 0x80000 != 0;
            let water = wading(&obj) != 0;
            let opacity = object_opacity(&obj);
            if columns.is_none() && !stone && !water && opacity.is_none() {
                self.frame.blit(sprite, left, top, width, height, blend);
                continue;
            }
            self.frame
                .shade(sprite, (left, top, width, height), |u, v, src, dst| {
                    let color = if stone { grayscale(src) } else { src };
                    let tint = columns
                        .as_ref()
                        .map_or(blend, |colors| Blend::Tint(colors[u as usize]));
                    let lit = tint.pixel(color, dst);
                    // 0045ACE0: only the submerged strip is translucent for
                    // standing sprites, while the entire flat sprite is submerged.
                    if water && (obj.flat || v >= height - 15) {
                        Blend::Alpha(92).pixel(lit, dst)
                    } else if let Some([a, b]) = opacity {
                        let alpha = lerp(a, b, u, width);
                        Blend::Alpha(alpha).pixel(lit, dst)
                    } else {
                        lit
                    }
                });
        }
        // Picking scans tiles in descending (y, x) order, independently of
        // the two flat/standing draw passes. Keep object order within a tile.
        self.pickable.sort_by_key(|o| (o.y, o.x));
    }

    // 0047F830 tests the opacity of the roof 120 pixels above its floor.
    pub fn roof_at(
        &self,
        v: &View,
        m: &mut Map,
        a: &mut Assets,
        px: i32,
        py: i32,
    ) -> Option<(i32, i32)> {
        if v.top_down || !v.roofs {
            return None;
        }
        let (x, y) = v.pick(px, py + 120);
        let id = m.roof(a, x, y)?;
        if id >> 28 != 10 || id & 0x2000 != 0 {
            return None;
        }
        self.roof_pixel(v, (x, y), id, px, py).then_some((x, y))
    }

    fn roof_pixel(&self, v: &View, (x, y): (i32, i32), id: u32, px: i32, py: i32) -> bool {
        let Some(Some(s)) = self.art.frames.get(&id) else {
            return false;
        };
        let (u, w) = v.origin((x & !3) + 2, (y & !3) + 2);
        let i = (px - u + 120 + s.center_x) as usize;
        let j = (py - w + 200 + s.center_y) as usize;
        i < s.width && j < s.height && self.art.opaque(id, s, j * s.width + i)
    }

    fn roofs(&mut self, map: &mut Map, assets: &mut Assets, view: &View, bounds: Bounds) {
        // Roof pieces are anchored at (2,2) within each 4x4 block.
        let mut shades = None;
        for y in (bounds.y0 & !3..=bounds.y1).step_by(4) {
            for x in (bounds.x0 & !3..=bounds.x1).step_by(4) {
                let Some(id) = map.roof(assets, x, y) else {
                    continue;
                };
                if id >> 28 != 10 || id & (1 << 13) != 0 {
                    continue;
                }
                let (px, py) = view.origin(x + 2, y + 2);
                if let Some(roof) = self.art.get(assets, id) {
                    self.roof_ids.insert((x, y), id);
                    if id & 0x1000 != 0 {
                        let alpha =
                            roof_opacity(id, *shades.get_or_insert_with(|| roof_shades(assets)));
                        let (w, h) = (roof.width as i32, roof.height as i32);
                        let tint = view.tint(0x100);
                        self.frame.shade(
                            roof,
                            (px - 120 - roof.center_x, py - 200 - roof.center_y, w, h),
                            |u, v, src, dst| {
                                let a = lerp(alpha[0], alpha[1], u, w);
                                let b = lerp(alpha[3], alpha[2], u, w);
                                Blend::Alpha(lerp(a, b, v, h)).pixel(tint.pixel(src, 0), dst)
                            },
                        );
                        continue;
                    }
                    self.frame.blit(
                        roof,
                        px - 120 - roof.center_x,
                        py - 200 - roof.center_y,
                        roof.width as i32,
                        roof.height as i32,
                        view.tint(0x100),
                    );
                }
            }
        }
    }
}

// 00402780 caps the black tool panel at 2x. The larger Edit Light
// preview (00406FD0) allows any integral magnification.
fn preview_size(art: &Sprite, width: usize, height: usize, panel: bool) -> (i32, i32) {
    if art.width == 0 || art.height == 0 {
        return (0, 0);
    }
    let scale = (width as f64 / art.width as f64).min(height as f64 / art.height as f64);
    let scale = if scale <= 1.0 {
        scale
    } else if panel {
        scale.floor().min(2.)
    } else {
        scale.floor()
    };
    (
        (art.width as f64 * scale) as i32,
        (art.height as f64 * scale) as i32,
    )
}

/// Dialog 157 centers a tinted light over the system button-face color.
pub fn light_thumbnail(
    assets: &mut Assets,
    light: Light,
    view: &View,
    width: usize,
    height: usize,
    background: u32,
) -> Vec<u32> {
    let mut frame = Frame {
        width: width as i32,
        height: height as i32,
        pixels: vec![background; width * height],
    };
    if let Ok(art) = assets.sprite(light.art) {
        let (w, h) = preview_size(&art, width, height, background == 0);
        frame.blit(
            &art,
            (frame.width - w) / 2,
            (frame.height - h) / 2,
            w,
            h,
            Blend::Tint(light.tint(view.indoor, view.outdoor)),
        );
    }
    frame.pixels
}

pub fn minimap_pick(map: &Map, px: i32, py: i32, width: usize, height: usize) -> (i32, i32) {
    let sample = |p: i32, extent: usize, tiles: i32| {
        let extent = extent.max(1) as i64;
        let p = i64::from(p).clamp(0, extent - 1);
        // WM_LBUTTONUP in 00401D10 centers the chosen sector, not a tile
        // interpolated within it.
        (p * i64::from(tiles / 64) / extent) as i32 * 64 + 32
    };
    (
        sample(
            (width as i32).saturating_sub(1).saturating_sub(px),
            width,
            map.width,
        ),
        sample(py, height, map.height),
    )
}

pub(crate) fn terrain_colors(assets: &mut Assets) -> Result<[u32; 32]> {
    let table = assets.table("terrain/terrain.mes")?;
    let mut colors = [0xff0000; 32];
    for (index, color) in colors.iter_mut().enumerate() {
        if let Some(rgb) = table.get(&(100 + index as i32)) {
            let mut fields = rgb.split(',').map(|s| s.trim().parse::<u8>());
            if let (Some(Ok(r)), Some(Ok(g)), Some(Ok(b))) =
                (fields.next(), fields.next(), fields.next())
            {
                *color = u32::from_be_bytes([0, r, g, b]);
            }
        }
    }
    Ok(colors)
}

fn terrain_pixel(map: &Map, colors: &[u32; 32], sx: i32, sy: i32) -> u32 {
    let Some(cell) = map.terrain(sx, sy) else {
        return 0;
    };
    colors[usize::from(cell >> 11)]
}

/// One 24-bit pixel per terrain sector, in the same orientation as the overview.
pub fn export_terrain(path: &Path, map: &Map, assets: &mut Assets) -> Result<()> {
    let colors = terrain_colors(assets)?;
    let mut output = BufWriter::new(std::fs::File::create(path)?);
    write_terrain(&mut output, map, &colors)?;
    output.flush()?;
    Ok(())
}

fn write_terrain(output: &mut impl Write, map: &Map, colors: &[u32; 32]) -> Result<()> {
    let (width, height) = (map.width / 64, map.height / 64);
    let stride = (width * 3 + 3) & !3;
    let bytes = stride * height;
    let mut header = [0u8; 54];
    header[..2].copy_from_slice(b"BM");
    for (offset, value) in [
        (2, bytes + 54),
        (10, 54),
        (14, 40),
        (18, width),
        (22, height),
        (34, bytes),
    ] {
        header[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
    }
    header[26] = 1;
    header[28] = 24;
    output.write_all(&header)?;
    let mut row = vec![0; stride as usize];
    for y in (0..height).rev() {
        for (x, pixel) in (0..width).rev().zip(row.chunks_mut(3)) {
            pixel.copy_from_slice(&terrain_pixel(map, colors, x, y).to_le_bytes()[..3]);
        }
        output.write_all(&row)?;
    }
    Ok(())
}

fn grayscale(src: u32) -> u32 {
    let gray = (((src >> 16) & 255) * 77 + ((src >> 8) & 255) * 150 + (src & 255) * 28) / 255;
    gray * 0x010101
}

fn lerp(a: u8, b: u8, pos: i32, size: i32) -> u8 {
    ((i64::from(a) * i64::from(size - pos) + i64::from(b) * i64::from(pos)) / i64::from(size)) as u8
}

// 00461E70. Alpha ramps distinguish the two ends of a wall.
fn object_opacity(obj: &Object) -> Option<[u8; 2]> {
    if obj.flags & 3 != 0 || obj.blit_flags & 0x70 != 0 {
        return None;
    }
    if obj.kind == 0 {
        match obj.type_flags & 6 {
            2 => return Some([128, 255]),
            4 => return Some([255, 128]),
            6 => return Some([64, 64]),
            _ => {}
        }
    }
    (obj.flags & 0x240 != 0).then_some([128; 2])
}

fn scale_size(obj: &Object, value: i32) -> i32 {
    // 0045D920 rounds the scaled anchor and dimensions before halving.
    let value = (value as f32 * (obj.scale as f32 * 0.01)).round_ties_even() as i32;
    if obj.flags & 0x80 != 0 {
        value >> 1
    } else {
        value
    }
}

fn roof_shades(a: &mut Assets) -> [u8; 3] {
    let mut shades = [255, 200, 80];
    if let Ok(table) = a.table("art/roof/roofshade.mes") {
        for (i, v) in shades.iter_mut().enumerate() {
            if let Some(shade) = table.get(&(i as i32)).and_then(|s| s.trim().parse().ok()) {
                *v = shade;
            }
        }
    }
    shades
}

// 0047F0E0. Clockwise from the upper left corner of the original ART.
fn roof_opacity(id: u32, [full, partial, clear]: [u8; 3]) -> [u8; 4] {
    match (id >> 14 & 31) + 9 * (id & 1) {
        0 => [clear, partial, partial, clear],
        1 => [partial, full, partial, clear],
        2 => [clear, partial, full, partial],
        3 => [partial, full, full, partial],
        4 => [partial, partial, clear, clear],
        5 => [full, full, partial, partial],
        6 => [partial, partial, full, full],
        7 => [clear, clear, partial, partial],
        9 => [partial, clear, clear, partial],
        10 => [full, partial, clear, partial],
        11 => [partial, clear, partial, full],
        12 => [full, partial, partial, full],
        _ => [full; 4],
    }
}

// 0047FFD0 and the thirteen masks at 00580F3C. The mask origin is
// displaced by three tiles on each axis, even across a sector boundary.
fn roof_covers(roof: u32, x: i32, y: i32, object: bool) -> bool {
    const MASKS: [u16; 13] = [
        0x7700, 0x7777, 0xff00, 0xff77, 0x0777, 0x7fff, 0xffcc, 0xcc00, 0xffff, 0x0ccc, 0x0fff,
        0xcccc, 0xcfff,
    ];
    if roof >> 28 != 10 || roof & 0x2000 != 0 || (!object && roof & 0x1000 != 0) {
        return false;
    }
    let piece = ((roof >> 14) & 31) + 9 * (roof & 1);
    let bit = 4 * (y & 3) + (x & 3);
    MASKS
        .get(piece as usize)
        .is_some_and(|mask| mask & (1 << bit) != 0)
}

fn covered(m: &mut Map, a: &mut Assets, x: i32, y: i32, tile: u32, object: bool) -> bool {
    let exterior = if tile >> 28 == 11 {
        tile & 0x02000000 != 0
    } else {
        tile & 0x100 != 0
    };
    !exterior
        && m.roof(a, x + 3, y + 3)
            .is_some_and(|roof| roof_covers(roof, x + 3, y + 3, object))
}

// 00462F70. Water walkers keep their normal anchor.
fn wading(o: &Object) -> i32 {
    if o.flags & 0x60000 == 0x20000 {
        15
    } else {
        0
    }
}

fn illuminate(base: u32, value: u32, flags: u32) -> u32 {
    if flags & 2 != 0 {
        Sample {
            dark: value,
            bright: 0,
        }
        .apply(base)
    } else {
        Blend::Add(0xffffff).pixel(value, base)
    }
}

// 004774F0. Portals sample the midpoint of the wall face. For exterior
// faces the facing tile supplies the ambient color, not the doorway floor.
fn light_anchor(view: &View, obj: &Object) -> (i32, i32, i32, i32) {
    let (mut x, mut y) = (obj.x, obj.y);
    let (dx, dy) = if obj.kind == 1 {
        match (obj.art >> 11) & 6 {
            0 => (20, -10),
            2 => {
                y += 1;
                (-20, -10)
            }
            4 => {
                x += 1;
                (20, -10)
            }
            _ => (-20, -10),
        }
    } else {
        (obj.offset_x, obj.offset_y)
    };
    let (px, py) = view.origin(x, y);
    (
        x,
        y,
        (px + 40).saturating_add(dx),
        (py + 20).saturating_add(dy),
    )
}

// 0045ACE0 queues flat objects before standing objects. Within each
// group, use the same insertion rules as the sector object list.
fn order_objects(objects: &mut Vec<Object>, brush: Option<Object>) {
    let key = |o: &Object| (!o.flat, o.y, o.x);
    objects.sort_by_key(key);
    let mut start = 0;
    for i in 0..objects.len() {
        let next = objects[i];
        if i == 0
            || (objects[i - 1].flat, objects[i - 1].y, objects[i - 1].x)
                != (next.flat, next.y, next.x)
        {
            start = i;
            continue;
        }
        // Static records are already in sector-list order. Re-inserting
        // them would reverse stacked underlays and move reoriented walls.
        // Mobile files are appended separately when the sector is loaded.
        if !next.is_static() {
            let at = start + next.insertion_slot(&objects[start..i]);
            objects[at..=i].rotate_right(1);
        }
    }
    if let Some(obj) = brush {
        let start = objects.partition_point(|other| key(other) < key(&obj));
        let end = objects.partition_point(|other| key(other) <= key(&obj));
        let at = start + obj.insertion_slot(&objects[start..end]);
        objects.insert(at, obj);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sector_list_inserts_portal_after_wall_and_underlays_before_flats() {
        let wall = Object {
            kind: 0,
            art: 0x10000800,
            proto: 1,
            ..Default::default()
        };
        let portal = Object {
            kind: 1,
            art: 0x30002800,
            proto: 2,
            ..wall
        };
        let item = Object {
            kind: 3,
            art: 0x40000000,
            proto: 3,
            ..wall
        };
        let flat = Object {
            flat: true,
            proto: 4,
            ..item
        };
        let under = Object {
            type_flags: 0x200,
            proto: 5,
            ..flat
        };
        let second = Object { proto: 6, ..under };
        let mut objects = Vec::new();
        for obj in [wall, item, flat, portal, under, second] {
            objects.insert(obj.insertion_slot(&objects), obj);
        }
        let mobile = Object {
            kind: 2,
            proto: 7,
            offset_y: -40,
            ..item
        };
        objects.push(mobile);
        order_objects(&mut objects, None);
        assert_eq!(objects, [second, under, flat, mobile, wall, portal, item]);
        let mut reverse = vec![portal];
        order_objects(&mut reverse, Some(wall));
        assert_eq!(reverse, [wall, portal]);

        let turned = Object {
            art: 0x10002800,
            ..wall
        };
        let mut changed = vec![turned, item];
        order_objects(&mut changed, Some(under));
        assert_eq!(changed, [under, turned, item]);
    }

    #[test]
    fn roof_cutouts_and_faded_ground_are_independent() {
        let nw = 0xa0000000;
        assert!(!roof_covers(nw, 0, 1, true));
        assert!(roof_covers(nw, 0, 2, true));
        assert!(!roof_covers(nw, 3, 2, true));
        assert!(roof_covers(nw | 0x1000, 0, 2, true));
        assert!(!roof_covers(nw | 0x1000, 0, 2, false));
        assert!(!roof_covers(nw | 0x2000, 0, 2, true));
        assert_eq!(roof_opacity(nw | 0x11, [255, 200, 80]), [200, 80, 80, 200]);
        assert!(roof_covers(nw | 0x11, 2, 0, false));
        assert!(!roof_covers(nw | 0x11, 2, 3, false));
    }

    #[test]
    fn directional_portals_sample_the_correct_side_of_the_wall() {
        let view = View {
            x: 4,
            y: 5,
            ..View::default()
        };
        for (rotation, expected) in [
            (1, (4, 5, 20, 10)),
            (3, (4, 6, 20, 30)),
            (5, (5, 5, -20, 30)),
            (7, (4, 5, -20, 10)),
        ] {
            let obj = Object {
                kind: 1,
                art: 0x30000000 | (rotation << 11),
                x: 4,
                y: 5,
                ..Default::default()
            };
            assert_eq!(light_anchor(&view, &obj), expected);
        }
    }

    #[test]
    fn object_lighting_uses_the_light_pixel_between_grid_points() {
        let view = View {
            width: 80,
            height: 40,
            ..Default::default()
        };
        let mut grid = LightGrid::default();
        grid.reset(&view);
        let mut cache = Artwork::default();
        let light = Light {
            offset_x: 13,
            offset_y: -12,
            ..Default::default()
        };
        let art = Sprite {
            width: 1,
            height: 1,
            center_x: 0,
            center_y: 0,
            pixels: vec![0xff804010],
        };
        grid.add(&view, light, &art);
        cache.frames.insert(light.art, Some(art));
        assert!(!grid.active);
        let color = |x| {
            grid.object(&view, &cache, x, 28, Blend::Tint(0x040404))
                .pixel(0xffffff, 0)
        };
        assert_eq!(color(53), 0x844414);
        assert_eq!(color(52), 0x040404);
    }

    #[test]
    fn wall_opacity_and_sprite_flags() {
        let mut o = Object {
            kind: 0,
            type_flags: 2,
            ..Default::default()
        };
        assert_eq!(object_opacity(&o), Some([128, 255]));
        o.type_flags = 4;
        assert_eq!(object_opacity(&o), Some([255, 128]));
        o.type_flags = 6;
        assert_eq!(object_opacity(&o), Some([64, 64]));
        o.flags = 0x20000;
        assert_eq!(wading(&o), 15);
        o.flags |= 0x40000;
        assert_eq!(wading(&o), 0);
        assert_eq!(grayscale(0x00ff00), 0x969696);
        o.flags = 0x10000000;
        assert_eq!(Blend::object(&o).pixel(0x00ffff, 0), 0x0080ff);
    }

    #[test]
    fn panel_and_dialog_preview_scales() {
        let art = Sprite {
            width: 10,
            height: 12,
            center_x: 0,
            center_y: 0,
            pixels: vec![0; 120],
        };
        assert_eq!(preview_size(&art, 80, 60, true), (20, 24));
        assert_eq!(preview_size(&art, 80, 60, false), (50, 60));
        assert_eq!(preview_size(&art, 6, 6, false), (5, 6));
    }

    #[test]
    fn isometric_edges_select_correct_tile() {
        let v = View {
            width: 801,
            height: 601,
            x: 65,
            y: 66,
            ..View::default()
        };
        assert_eq!(v.origin(65, 66), (360, 300));
        assert_eq!(v.origin(66, 66), (320, 320));
        assert_eq!(v.origin(65, 67), (400, 320));
        // Two adjacent horizontal pixels map to a single half-step.
        assert_eq!(v.pick(400, 300), (65, 66));
        assert_eq!(v.pick(401, 300), (65, 66));
        assert_eq!(v.pick(402, 300), (64, 66));
        assert_eq!(v.pick(399, 300), (65, 65));
        assert_eq!(v.pick(400, 340), (66, 67));
        for y in 56..72 {
            for x in 56..72 {
                let (px, py) = v.origin(x, y);
                assert_eq!(v.pick(px + 40, py + 20), (x, y));
            }
        }
    }

    #[test]
    fn top_down_zoom_preserves_center_and_edges() {
        for zoom in 12..=64 {
            let v = View {
                width: 998,
                height: 469,
                x: 641,
                y: 375,
                top_down: true,
                zoom,
                ..View::default()
            };
            assert_eq!(v.pick(499, 234), (641, 375));
            let (left, top) = v.origin(639, 377);
            assert_eq!(v.pick(left, top), (639, 377));
            assert_eq!(v.pick(left + zoom - 1, top + zoom - 1), (639, 377));
            assert_eq!(v.pick(left + zoom, top + zoom), (638, 378));
            assert_eq!(v.pick(left - 1, top - 1), (640, 376));
        }
    }

    #[test]
    fn incremental_scroll_preserves_picking_in_both_views() {
        for top_down in [true, false] {
            let mut view = View {
                width: 811,
                height: 563,
                x: 66,
                y: 85,
                top_down,
                ..Default::default()
            };
            let previous = view.origin(65, 87);
            let tile = view.pick(227, 59);
            view.shift = (-17, 23);
            assert_eq!(view.origin(65, 87), (previous.0 - 17, previous.1 + 23));
            assert_eq!(view.pick(210, 82), tile);
        }
    }

    #[test]
    fn overhead_samples_inside_tile() {
        for zoom in 12..=64 {
            let mut art = Sprite {
                width: 78,
                height: 40,
                center_x: 39,
                center_y: 39,
                pixels: vec![0; 78 * 40],
            };
            for (row, line) in art.pixels.chunks_mut(78).enumerate() {
                let span = 2 * row.min(39 - row);
                line[38 - span..40 + span].fill(0xff010203);
            }
            let top = overhead(art, zoom);
            assert_eq!(top.pixels.len(), (zoom * zoom) as usize);
            assert!(top.pixels.iter().all(|&p| p == 0xff010203));
        }
    }

    #[test]
    fn clipping_transparency_and_scaling() {
        let mut frame = Frame::default();
        frame.clear(&View {
            width: 3,
            height: 2,
            ..View::default()
        });
        let sprite = Sprite {
            width: 2,
            height: 2,
            center_x: 1,
            center_y: 1,
            pixels: vec![0xffaabbcc, 0, 0xff112233, 0xffffffff],
        };
        frame.blit(&sprite, -1, -1, 4, 4, Blend::Copy);
        assert_eq!(
            frame.pixels,
            [0xaabbcc, 255, 255, 0x112233, 0xffffff, 0xffffff]
        );
        frame.blit(&sprite, 2, 0, 2, 2, Blend::Copy);
        assert_eq!(
            frame.pixels,
            [0xaabbcc, 255, 0xaabbcc, 0x112233, 0xffffff, 0x112233]
        );
        frame.blit(&sprite, -1, 0, 2, 2, Blend::Tint(0x800000));
        assert_eq!(frame.pixels[3], 0x800000);
    }

    #[test]
    fn editor_blending_uses_independent_channels() {
        let mut obj = Object {
            blit_flags: 0x10,
            ..Default::default()
        };
        assert_eq!(Blend::object(&obj).pixel(0xff0304fd, 0x010804), 0x040cff);
        obj.flags = 2;
        assert_eq!(Blend::object(&obj).pixel(0xff0304fd, 0x010804), 0x010c04);
        obj.flags = 1;
        assert_eq!(Blend::object(&obj).pixel(0xff0304fd, 0x010804), 0x040804);
        assert_eq!(Blend::Alpha(128).pixel(0x00ffff, 0xff00ff), 0x7f7fff);
        assert_eq!(Blend::Multiply.pixel(0x00ffff, 0xff00ff), 0x0000ff);
    }

    #[test]
    fn ambient_uses_tile_and_facade_location_bits() {
        let mut view = View {
            indoor: 0xabcdef,
            outdoor: 0x765432,
            ..View::default()
        };
        for (indoor, outdoor) in [(0, 0x100), (0xb0000000, 0xb2000000)] {
            assert_eq!(view.tint(indoor).pixel(0xffffff, 0), view.indoor);
            assert_eq!(view.tint(outdoor).pixel(0xffffff, 0), view.outdoor);
        }
        view.ambient = false;
        assert_eq!(view.tint(0).pixel(0xff102030, 0), 0x102030);
    }

    #[test]
    fn scaled_pick_rounds_sprite_coordinates_and_checks_row_bounds() {
        let v = View {
            x: 16,
            y: 20,
            width: 800,
            height: 600,
            ..Default::default()
        };
        let mut r = Renderer::default();
        let item = Object {
            art: 1,
            x: 16,
            y: 20,
            scale: 150,
            ..Default::default()
        };
        r.art.frames.insert(
            1,
            Some(Sprite {
                width: 3,
                height: 2,
                center_x: 1,
                center_y: 0,
                pixels: vec![0, u32::MAX, 0, u32::MAX, 0, 0],
            }),
        );
        r.pickable.push(item);
        // 1.5 -> 2, 4.5 -> 4. The first pixel to the right of
        // the left edge maps to column 1, not to column 0.
        assert_eq!(r.hit(&v, 398, 320), None);
        assert_eq!(r.hit(&v, 399, 320), Some(item));
        assert_eq!(r.hit(&v, 400, 320), Some(item));
        assert_eq!(r.hit(&v, 401, 320), None);
        assert_eq!(r.hit(&v, 398, 321), Some(item));
        r.pickable[0].scale = 300;
        // A rounded source column of 3 is outside this sprite.
        assert_eq!(r.hit(&v, 405, 320), None);
        r.pickable[0].flags = 0x80;
        assert_eq!(r.hit(&v, 400, 320), Some(r.pickable[0]));
    }

    #[test]
    fn transparent_pixels_select_the_object_behind_the_front_sprite() {
        let view = View {
            x: 16,
            y: 20,
            width: 800,
            height: 600,
            ..Default::default()
        };
        let rear = Object {
            art: 1,
            x: 16,
            y: 20,
            scale: 100,
            ..Default::default()
        };
        let front = Object {
            art: 2,
            kind: 5,
            ..rear
        };
        let mut r = Renderer {
            pickable: vec![rear, front],
            ..Default::default()
        };
        for (art, alpha) in [(1, 0xffffffff), (2, 0)] {
            r.art.frames.insert(
                art,
                Some(Sprite {
                    width: 2,
                    height: 1,
                    center_x: 1,
                    center_y: 90,
                    pixels: vec![alpha, 0xff000000],
                }),
            );
        }
        r.frame.width = 800;
        r.frame.height = 600;
        r.frame.pixels = vec![0; 800 * 600];
        r.highlight_object(&view, front);
        assert_eq!(r.frame.pixels[230 * 800 + 399], 0);
        assert_ne!(r.frame.pixels[230 * 800 + 400], 0);
        assert_eq!(r.hit(&view, 399, 230), Some(rear));
        assert_eq!(r.hit(&view, 400, 230), Some(front));
        assert_eq!(r.hit(&view, 401, 230), None);
        assert_eq!(r.hit_except(&view, 400, 230, Some(5)), Some(rear));
        r.pickable[1] = Object {
            kind: 0,
            type_flags: 2,
            ..front
        };
        assert_eq!(r.hit(&view, 400, 230), None);
        assert_eq!(r.hit(&view, 399, 230), Some(rear));
        r.pickable[1] = front;
        r.art.masks.insert(front.art, vec![1]);
        assert_eq!(r.hit(&view, 399, 230), Some(front));
        assert_eq!(r.hit(&view, 400, 230), Some(rear));
        r.pickable[1] = Object {
            kind: 0,
            type_flags: 2,
            ..front
        };
        assert_eq!(r.hit(&view, 399, 230), None);
        r.pickable.insert(
            0,
            Object {
                x: 15,
                offset_x: -40,
                offset_y: 20,
                ..rear
            },
        );
        assert_eq!(r.hit(&view, 399, 230), Some(r.pickable[0]));
        let lamp = Light {
            art: 2,
            x: 16,
            y: 20,
            offset_x: -12,
            offset_y: 6,
            ..Default::default()
        };
        r.lights.push(lamp);
        assert_eq!(r.light_at(&view, 387, 236), None);
        assert_eq!(r.light_at(&view, 388, 236), Some(lamp));
        assert_eq!(r.light_at(&view, 389, 236), None);
    }

    #[test]
    fn wall_accepts_only_light_on_its_facing_side() {
        let view = View::default();
        let obj = Object {
            art: 0x10000800,
            x: 1,
            y: 1,
            ..Default::default()
        };
        let mut grid = LightGrid::default();
        let mut cache = Artwork::default();
        let mut source = Light::default();
        cache.frames.insert(
            source.art,
            Some(Sprite {
                width: 2,
                height: 1,
                center_x: 0,
                center_y: 0,
                pixels: vec![0xffcc0000, 0xff008800],
            }),
        );
        grid.sources.push((source, 0, 40));
        assert_eq!(grid.wall(&view, &cache, &obj, Blend::Tint(0), 0, 2), [0, 0]);
        source.x = 1;
        grid.sources.push((source, 0, 40));
        assert_eq!(
            grid.wall(&view, &cache, &obj, Blend::Tint(0), 0, 2),
            [0xcc0000, 0x008800]
        );
    }

    #[test]
    fn light_grid_applies_darkness_after_saturating_and_interpolates() {
        let view = View {
            width: 80,
            height: 40,
            indoor: 0xff0000,
            outdoor: 0x008000,
            ..View::default()
        };
        let mut grid = LightGrid::default();
        grid.reset(&view);
        let art = Sprite {
            width: 1,
            height: 1,
            center_x: 0,
            center_y: 0,
            pixels: vec![0xffffffff],
        };
        let mut light = Light {
            flags: 8,
            offset_y: -20,
            ..Light::default()
        };
        grid.add(&view, light, &art);
        light.flags = 16;
        grid.add(&view, light, &art);
        light.flags = 2;
        light.color = 0x2000ff;
        grid.add(&view, light, &art);
        light.flags = 1;
        grid.add(&view, light, &art);
        assert_eq!(grid.sample(40, 20, 0x102030), 0xdfa000);
        assert_eq!(grid.sample(80, 20, 0x102030), 0x102030);
        let tile = Sprite {
            width: 78,
            height: 40,
            center_x: 39,
            center_y: 39,
            pixels: vec![0xffffffff; 78 * 40],
        };
        let mut frame = Frame::default();
        frame.clear(&view);
        grid.tile(&mut frame, &tile, 0, 0, Blend::Tint(0x102030));
        assert_eq!(frame.pixels[20 * 80 + 40], 0xdfa000);
        // The blue step is -48 / 20 rounded to single precision.
        // At row ten the accumulator sits just below 24.
        assert_eq!(frame.pixels[10 * 80 + 40], 0x776017);
        // Rounding the horizontal accumulator at each pixel changes
        // both sides of the centre seam.
        assert_eq!(frame.pixels[13 * 80 + 21], 0x554a1f);
        assert_eq!(frame.pixels[10 * 80 + 39], 0x745e18);
        assert_eq!(frame.pixels[15 * 80 + 53], 0x776017);
        grid.reset(&view);
        assert_eq!(grid.sample(40, 20, 0x102030), 0x102030);
    }

    #[test]
    fn terrain_bmp_pads_each_scan_line() -> Result<()> {
        let info = crate::map::MapInfo {
            id: 0,
            name: "Test".into(),
            x: 0,
            y: 0,
        };
        let map = Map::new(info, 192, 128, 3)?;
        assert_eq!(minimap_pick(&map, 0, 0, 192, 128), (160, 32));
        assert_eq!(minimap_pick(&map, 191, 127, 192, 128), (32, 96));
        let mut colors = [0; 32];
        colors[3] = 0x123456;
        let mut bytes = Vec::new();
        write_terrain(&mut bytes, &map, &colors)?;
        assert_eq!(&bytes[..2], b"BM");
        assert_eq!(bytes.len(), 54 + 2 * 12);
        assert_eq!(&bytes[18..26], &[3, 0, 0, 0, 2, 0, 0, 0]);
        for row in bytes[54..].chunks(12) {
            assert_eq!(
                row,
                [0x56, 0x34, 0x12, 0x56, 0x34, 0x12, 0x56, 0x34, 0x12, 0, 0, 0]
            );
        }
        Ok(())
    }
}
