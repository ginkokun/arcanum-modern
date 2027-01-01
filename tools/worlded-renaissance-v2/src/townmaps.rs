//! WorldEd 004142E0 (all maps) and 00409B90 (one sector's town).
use super::{maps, valid_name, Map, SIDE};
use crate::{
    assets::Assets,
    render::{Renderer, View},
};
use anyhow::{ensure, Context, Result};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs,
    path::Path,
};

type Sectors = BTreeMap<(i32, i32), i32>;

// 004142E0 asks the overwrite question separately. No generates only
// missing plans. Declining the final warning cancels the entire command.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum Prompt {
    Start,
    Overwrite,
    Replace,
}
impl Prompt {
    pub(crate) fn offsets(self) -> (usize, usize) {
        match self {
            Self::Start => (0x1790d0, 0x17904c),
            Self::Overwrite => (0x179040, 0x179010),
            Self::Replace => (0x178ffc, 0x178f88),
        }
    }
}

pub(crate) fn progress_text(data: &[u8], index: usize, count: usize) -> String {
    let template = data
        .get(0x17718c..)
        .and_then(|b| std::ffi::CStr::from_bytes_until_nul(b).ok())
        .and_then(|s| s.to_str().ok())
        .filter(|s| s.contains("%d"))
        .unwrap_or("Generating townmap images.\n\nSaving %d of %d...");
    template
        .replacen("%d", &index.to_string(), 1)
        .replacen("%d", &count.to_string(), 1)
}

fn sectors(map: &mut Map, assets: &mut Assets) -> Result<Sectors> {
    let mut ids = map.explicit.clone();
    ids.extend(
        map.sectors
            .iter()
            .filter_map(|(&id, s)| s.as_ref().is_ok_and(|s| s.dirty).then_some(id)),
    );
    let mut result = Sectors::new();
    for id in ids {
        let (x, y) = ((id & 0x3ffffff) as i32, (id >> 26) as i32);
        if !(0..map.width / SIDE).contains(&x) || !(0..map.height / SIDE).contains(&y) {
            continue;
        }
        let key = map.sector(assets, x, y)?.properties(false).townmap;
        if key != 0 {
            result.insert((x, y), key);
        }
    }
    Ok(result)
}

fn name(raw: &str) -> Result<&str> {
    let end = raw
        .find("[w:")
        .or_else(|| raw.find("[W:"))
        .unwrap_or(raw.len());
    let name = raw[..end].trim_end();
    ensure!(valid_name(name), "invalid town map name {name:?}");
    Ok(name)
}

// 00409D40 expands each edge in sequence. A disconnected group bearing the
// same ID must not inflate the bounds of the town under the cursor.
#[derive(Debug)]
struct Layout {
    x: i32,
    y: i32,
    side: usize,
    origin_id: i32,
}

impl Layout {
    fn new(index: &Sectors, seed: (i32, i32)) -> Result<Self> {
        let id = index
            .get(&seed)
            .context("No townmap specified for starting sector")?;
        let (mut left, mut top) = seed;
        let (mut right, mut bottom) = seed;
        let matches = |x, y| index.get(&(x, y)) == Some(id);
        loop {
            let before = (left, top, right, bottom);
            while (top..=bottom).any(|y| matches(right + 1, y)) {
                right += 1;
            }
            while (left..=right).any(|x| matches(x, top - 1)) {
                top -= 1;
            }
            while (top..=bottom).any(|y| matches(left - 1, y)) {
                left -= 1;
            }
            while (left..=right).any(|x| matches(x, bottom + 1)) {
                bottom += 1;
            }
            if before == (left, top, right, bottom) {
                break;
            }
        }
        let w = right - left + 1;
        let span = w.max(bottom - top + 1);
        // TMI v2 stores a signed 32-bit image count in the engine's tile cache.
        ensure!(span <= 2317, "townmap too large");
        Ok(Self {
            x: left * SIDE + w * 32,
            y: top * SIDE + (2 * span - w) * 32,
            side: span as usize * 20,
            origin_id: index.get(&(left, top)).copied().unwrap_or(0),
        })
    }

    fn header(&self) -> Vec<u8> {
        let n = self.side as i32;
        // The two unused padding fields were uninitialized stack bytes on x86.
        [
            2,
            0,
            self.origin_id,
            n * 256,
            n * 128,
            n,
            n,
            0,
            self.x,
            self.y,
            0.25f32.to_bits() as i32,
            0,
        ]
        .into_iter()
        .flat_map(i32::to_le_bytes)
        .collect()
    }

    fn view(&self, i: usize) -> View {
        View {
            x: self.x,
            y: self.y,
            width: 256,
            height: 128,
            shift: (
                (self.side as i32 - 2 * (i % self.side) as i32 - 1) * 128,
                (self.side as i32 - 2 * (i / self.side) as i32 - 1) * 64,
            ),
            scripts: false,
            blockers: false,
            jumps: false,
            sectors: false,
            ..View::default()
        }
    }

    fn intersects(view: &View, index: &Sectors, id: i32) -> bool {
        [(-256, -128), (511, -128), (511, 255), (-256, 255)]
            .into_iter()
            .any(|(x, y)| {
                let (x, y) = view.pick(x, y);
                index.get(&(x >> 6, y >> 6)) == Some(&id)
            })
    }
}

// 005509E0..00550FF0: TIG's fixed-point NeuQuant pass. Each 64x32 image
// is trained independently in bottom-up scan order using a 499 pixel stride.
fn palette(pixels: &[u32]) -> [u32; 256] {
    let mut net: [[i32; 3]; 256] = std::array::from_fn(|i| [i as i32 * 16; 3]);
    let mut freq = [256i32; 256];
    let mut bias = [0i32; 256];
    let mut alpha = 1024;
    let mut radius = 2048;
    for step in 0..pixels.len() {
        let color = pixels[step * 499 % pixels.len()];
        let c = [
            color as u8 as i32 * 16,
            (color >> 8) as u8 as i32 * 16,
            (color >> 16) as u8 as i32 * 16,
        ];
        let (mut nearest, mut winner) = (0, 0);
        let (mut min, mut adjusted) = (i32::MAX, i32::MAX);
        for (i, p) in net.iter().enumerate() {
            let d = (p[0] - c[0]).abs() + (p[1] - c[1]).abs() + (p[2] - c[2]).abs();
            if d < min {
                min = d;
                nearest = i;
            }
            let weighted = d - (bias[i] >> 12);
            if weighted < adjusted {
                adjusted = weighted;
                winner = i;
            }
            let decay = freq[i] >> 10;
            freq[i] -= decay;
            bias[i] += decay * 1024;
        }
        freq[nearest] += 64;
        bias[nearest] -= 65536;
        let r = (radius >> 6) as usize;
        let first = winner.saturating_sub(r.saturating_sub(1));
        let end = (winner + r.saturating_sub(1) + 1).min(256);
        for (i, color) in net.iter_mut().enumerate().take(end).skip(first) {
            let d = i.abs_diff(winner);
            let weight = if d == 0 {
                256
            } else {
                ((r * r - d * d) * 256 / (r * r)) as i32
            };
            for (p, value) in color.iter_mut().zip(c) {
                *p += (value - *p) * (alpha * weight) / 262144;
            }
        }
        if (step + 1) % (pixels.len() / 100) == 0 {
            alpha -= alpha / 30;
            radius -= radius / 30;
        }
    }
    net.map(|[b, g, r]| u32::from_le_bytes([(b >> 4) as u8, (g >> 4) as u8, (r >> 4) as u8, 0]))
}

// 00550B00 / 00550C10. NeuQuant indexes by green. The selection sort
// and the order of visiting equally close entries determine the actual
// palette index, including the index used for black on an empty image.
struct ColorIndex {
    entries: [(u32, u8); 256],
    start: [usize; 256],
}

impl ColorIndex {
    fn new(colors: &[u32; 256]) -> Self {
        let mut entries: [(u32, u8); 256] = std::array::from_fn(|i| (colors[i], i as u8));
        let mut start = [255; 256];
        let (mut green, mut first) = (0, 0);
        for i in 0..256 {
            let mut selected = i;
            for j in i + 1..256 {
                if entries[j].0 & 0xff00 < entries[selected].0 & 0xff00 {
                    selected = j;
                }
            }
            entries.swap(i, selected);
            let next = (entries[i].0 >> 8 & 255) as usize;
            if next != green {
                start[green] = (first + i) / 2;
                start[green + 1..next].fill(i);
                first = i;
                green = next;
            }
        }
        start[green] = (first + 255) / 2;
        Self { entries, start }
    }

    fn nearest(&self, pixel: u32) -> u8 {
        let green = pixel >> 8 & 255;
        let start = self.start[green as usize];
        let (mut left, mut right) = (start, start);
        let (mut best, mut found) = (u32::MAX, 0);
        while left != 0 || right != 256 {
            for forward in [true, false] {
                let i = if forward {
                    if right == 256 {
                        continue;
                    }
                    right += 1;
                    right - 1
                } else {
                    if left == 0 {
                        continue;
                    }
                    left -= 1;
                    left
                };
                let (c, index) = self.entries[i];
                let g = c >> 8 & 255;
                if (if forward {
                    g.saturating_sub(green)
                } else {
                    green.saturating_sub(g)
                }) >= best
                {
                    if forward {
                        right = 256;
                    } else {
                        left = 0;
                    }
                    continue;
                }
                let distance = g.abs_diff(green)
                    + (c & 255).abs_diff(pixel & 255)
                    + (c >> 16).abs_diff(pixel >> 16);
                if distance < best {
                    best = distance;
                    found = index;
                    if best == 0 {
                        return found;
                    }
                }
            }
        }
        found
    }
}

fn bitmap(pixels: &[u32]) -> Vec<u8> {
    debug_assert_eq!(pixels.len(), 2048);
    let mut out = Vec::with_capacity(3126);
    out.extend(b"BM");
    for word in [
        3126u32, 0, 1078, 40, 64, 32, 0x80001, 0, 0, 2880, 2880, 0, 0,
    ] {
        out.extend(word.to_le_bytes());
    }
    let colors = palette(pixels);
    for c in colors {
        out.extend(c.to_le_bytes());
    }
    let search = ColorIndex::new(&colors);
    let mut indices = HashMap::new();
    for &pixel in pixels {
        let idx = indices
            .entry(pixel)
            .or_insert_with(|| search.nearest(pixel));
        out.push(*idx);
    }
    out
}

fn downsample(frame: &[u32]) -> Vec<u32> {
    // 0040A160 -> 0053E420 -> 005375A0. The unfiltered 4:1 blit
    // samples at destination pixel centers. BMP scan lines run bottom-up.
    debug_assert_eq!(frame.len(), 256 * 128);
    frame
        .chunks_exact(256 * 4)
        .rev()
        .flat_map(|rows| rows[512..768].chunks_exact(4).map(|p| p[2]))
        .collect()
}

// 0040A850 inspects the upper-left reference pixel in video memory.
// The scan lines have already been reversed for the BMP by this point.
fn has_detail(pixels: &[u32]) -> bool {
    let first = pixels[31 * 64];
    pixels.iter().any(|&p| p != 0 && p != 255 && p != first)
}

pub(crate) fn generated(name: &str, file: &str) -> bool {
    file.strip_prefix(name).is_some_and(|suffix| {
        suffix == ".tmi"
            || suffix
                .strip_suffix(".bmp")
                .is_some_and(|v| v.len() >= 6 && v.bytes().all(|c| c.is_ascii_digit()))
    })
}

fn directory(path: &Path) -> Result<()> {
    if !path.try_exists()? {
        fs::create_dir(path)?;
    }
    let meta = fs::symlink_metadata(path)?;
    ensure!(
        meta.is_dir() && !meta.is_symlink(),
        "invalid output directory {}",
        path.display()
    );
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        ensure!(
            meta.file_attributes() & 0x400 == 0,
            "output directory is a reparse point"
        );
    }
    Ok(())
}

struct Generator<'a, F> {
    root: &'a Path,
    renderer: Renderer,
    progress: F,
}

impl<F: FnMut(&str, usize, usize)> Generator<'_, F> {
    fn write(
        &mut self,
        map: &mut Map,
        assets: &mut Assets,
        index: &Sectors,
        seed: (i32, i32),
        name: &str,
        (indoor, outdoor): (u32, u32),
    ) -> Result<()> {
        let layout = Layout::new(index, seed)?;
        let id = index[&seed];
        let base = self.root.join("townmap");
        let target = base.join(name);
        fs::create_dir_all(self.root)?;
        directory(&base)?;
        if target.try_exists()? {
            directory(&target)?;
        }
        let stage = base.join(format!(".townmap-{}", std::process::id()));
        fs::create_dir(&stage)?;
        let result = (|| -> Result<()> {
            let count = layout.side * layout.side;
            let mut files = HashSet::new();
            for i in 0..count {
                (self.progress)(name, i, count);
                let view = View {
                    indoor,
                    outdoor,
                    ..layout.view(i)
                };
                let mut pixels = if Layout::intersects(&view, index, id) {
                    downsample(self.renderer.draw_townmap(map, assets, &view))
                } else if i == 0 {
                    vec![0; 2048]
                } else {
                    continue;
                };
                // 0040A850 suppresses the empty cells. Index zero always exists.
                if !has_detail(&pixels) {
                    if i != 0 {
                        continue;
                    }
                    pixels.fill(0);
                }
                let filename = format!("{name}{i:06}.bmp");
                fs::write(stage.join(&filename), bitmap(&pixels))?;
                files.insert(filename.to_lowercase());
            }
            let tmi = format!("{name}.tmi");
            fs::write(stage.join(&tmi), layout.header())?;
            if !target.try_exists()? {
                fs::rename(&stage, &target)?;
            } else {
                // Publish metadata last. Leave all unrelated files alone.
                for entry in fs::read_dir(&stage)? {
                    let entry = entry?;
                    if entry.file_name() != tmi.as_str() {
                        fs::rename(entry.path(), target.join(entry.file_name()))?;
                    }
                }
                fs::rename(stage.join(&tmi), target.join(&tmi))?;
                let prefix = name.to_lowercase();
                for entry in fs::read_dir(&target)? {
                    let entry = entry?;
                    let file = entry.file_name().to_string_lossy().to_lowercase();
                    let numbered = file.ends_with(".bmp") && generated(&prefix, &file);
                    if numbered && !files.contains(&file) && entry.file_type()?.is_file() {
                        fs::remove_file(entry.path())?;
                    }
                }
                fs::remove_dir(&stage)?;
            }
            (self.progress)(name, count, count);
            Ok(())
        })();
        if result.is_err() {
            let _ = fs::remove_dir_all(&stage);
        }
        result.with_context(|| target.display().to_string())
    }
}

pub fn generate(
    assets: &mut Assets,
    module_dir: &Path,
    overwrite: bool,
    progress: impl FnMut(&str, usize, usize),
) -> Result<usize> {
    if !assets.contains("rules/townmap.mes") {
        return Ok(0);
    }
    let source = maps(assets)?;
    generate_maps(assets, module_dir, overwrite, progress, source)
}

fn generate_maps(
    assets: &mut Assets,
    module_dir: &Path,
    overwrite: bool,
    progress: impl FnMut(&str, usize, usize),
    source: Vec<super::MapInfo>,
) -> Result<usize> {
    let names = assets.table("rules/townmap.mes")?.clone();
    let mut generator = Generator {
        root: module_dir,
        renderer: Renderer::default(),
        progress,
    };
    let mut seen = HashSet::new();
    let mut count = 0;
    for info in source {
        let mut map = Map::open(assets, info)?;
        let index = sectors(&mut map, assets)?;
        // 004142E0 opens each map via 0040DF00, which sets the map's
        // lighting to noon. A sector override is for the game, not this pass.
        let lighting = super::lighting::map_scheme(assets, &map.info.name, 0, 12)
            .unwrap_or((0xffffff, 0xffffff));
        for (&seed, id) in &index {
            let raw = names
                .get(id)
                .with_context(|| format!("unknown townmap {id}"))?;
            let name = name(raw)?;
            if !seen.insert(name.to_lowercase()) {
                continue;
            }
            if !overwrite
                && (module_dir.join("townmap").join(name).try_exists()?
                    || !assets.list(&format!("townmap/{name}/")).is_empty())
            {
                continue;
            }
            generator.write(&mut map, assets, &index, seed, name, lighting)?;
            count += 1;
        }
    }
    if overwrite {
        // 004142E0 clears the old plans. Only remove generated files and
        // only after every replacement succeeded. Keep custom illustrations.
        let base = module_dir.join("townmap");
        if base.try_exists()? || !assets.list("townmap/").is_empty() {
            directory(&base)?;
            for entry in fs::read_dir(&base)? {
                let entry = entry?;
                let town = entry.file_name().to_string_lossy().to_lowercase();
                if !entry.file_type()?.is_dir() || seen.contains(&town) {
                    continue;
                }
                let folder = entry.path();
                directory(&folder)?;
                let files = fs::read_dir(&folder)?.collect::<std::io::Result<Vec<_>>>()?;
                if !files.iter().any(|e| {
                    e.file_name().to_string_lossy().to_lowercase() == format!("{town}.tmi")
                }) {
                    continue;
                }
                for file in files {
                    let filename = file.file_name().to_string_lossy().to_lowercase();
                    if file.file_type()?.is_file() && generated(&town, &filename) {
                        fs::remove_file(file.path())?;
                    }
                }
                if fs::read_dir(&folder)?.next().is_none() {
                    fs::remove_dir(&folder)?;
                }
            }
            super::write_file(module_dir.join(".worlded-townmaps-replaced"), &[])?;
            if count == 0 {
                (generator.progress)("", 0, 0);
            }
        }
    }
    Ok(count)
}

// 0040AAD0 renders the open map without changing the selected lighting.
pub fn generate_one(
    map: &mut Map,
    assets: &mut Assets,
    module_dir: &Path,
    x: i32,
    y: i32,
    view: &View,
    progress: impl FnMut(&str, usize, usize),
) -> Result<()> {
    let seed = (x >> 6, y >> 6);
    let index = sectors(map, assets)?;
    let id = index
        .get(&seed)
        .context("No townmap specified for starting sector")?;
    let raw = assets
        .table("rules/townmap.mes")?
        .get(id)
        .with_context(|| format!("unknown townmap {id}"))?;
    let name = name(raw)?.to_owned();
    Generator {
        root: module_dir,
        renderer: Renderer::default(),
        progress,
    }
    .write(
        map,
        assets,
        &index,
        seed,
        &name,
        (view.indoor, view.outdoor),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::map::{MapInfo, SectorProperties};

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_townmap() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let name = name(&a.table("rules/townmap.mes")?[&37])?.to_owned();
        let info = maps(&mut a)?
            .into_iter()
            .find(|m| m.name.eq_ignore_ascii_case(&name))
            .context("missing map for town 37")?;
        let mut map = Map::open(&mut a, info)?;
        let index = sectors(&mut map, &mut a)?;
        let (&seed, &id) = index.first_key_value().context("missing town sector")?;
        let (indoor, outdoor) = super::super::lighting::map_scheme(&mut a, &map.info.name, 0, 12)?;
        let layout = Layout::new(&index, seed)?;
        let header = a.read(&format!("townmap/{name}/{name}.tmi"))?;
        // The two unused padding fields differ between language editions.
        let expected = layout.header();
        assert_eq!(&header[..28], &expected[..28]);
        assert_eq!(&header[32..44], &expected[32..44]);
        let mut r = Renderer::default();
        let (mut samples, mut exact, mut equal_pixels, mut error, mut outliers) =
            (0, 0, 0, 0u64, 0);
        let mut empty = Vec::new();
        let decode = |bmp: &[u8], j: usize| {
            // Some editions repack each image with fewer palette entries.
            let data = u32::from_le_bytes(bmp[10..14].try_into().unwrap()) as usize;
            let at = 54 + 4 * bmp[data + j] as usize;
            u32::from_le_bytes(bmp[at..at + 4].try_into().unwrap()) & 0xffffff
        };
        for i in 0..layout.side * layout.side {
            let v = View {
                indoor,
                outdoor,
                ..layout.view(i)
            };
            let pixels = if Layout::intersects(&v, &index, id) {
                downsample(r.draw_townmap(&mut map, &mut a, &v))
            } else {
                vec![0; 2048]
            };
            let reference = a.read(&format!("townmap/{name}/{name}{i:06}.bmp")).ok();
            if i != 0 && !has_detail(&pixels) {
                if let Some(bmp) = reference {
                    assert!(
                        (0..2048).all(|j| decode(&bmp, j) == 0),
                        "omitted non-empty image {i}"
                    );
                    empty.push(i);
                }
                continue;
            }
            let reference = reference.with_context(|| format!("unexpected image {i}"))?;
            let bmp = bitmap(&pixels);
            if bmp == reference {
                exact += 1;
            }
            for j in 0..2048 {
                let wanted = decode(&reference, j);
                let actual = decode(&bmp, j);
                let diff = [0, 8, 16]
                    .iter()
                    .map(|&shift| ((actual >> shift) & 255u32).abs_diff((wanted >> shift) & 255u32))
                    .sum::<u32>();
                if diff == 0 {
                    equal_pixels += 1;
                }
                if diff > 100 {
                    outliers += 1;
                }
                error += u64::from(diff);
            }
            samples += 1;
        }
        println!("{samples} samples {exact} exact {equal_pixels} pixels / {} absolute error {error}, outliers {outliers}, empty {empty:?}",samples*2048);
        assert!(empty.is_empty() || empty == [184, 195, 226, 252]);
        assert_eq!(samples, 74);
        // The French patch also replaces the raster data. Its own
        // reference differs from English by 3.56 per RGB channel.
        if empty.is_empty() {
            assert!(exact >= 73 && outliers <= 2);
            assert!(error <= 6071);
        } else {
            assert!(outliers < 1200);
            assert!(error < 15 * samples * 2048);
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires stock Arcanum game data"]
    fn installed_generated_townmaps_match_editor() -> Result<()> {
        use sha2::{Digest, Sha256};
        // WorldEd 1.0.7.4, Tools 40181 on a module containing these
        // twelve maps, with no pre-existing townmaps. The shipped
        // Arcanum BMPs were generated with different settings.
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let source: Vec<_> = maps(&mut a)?
            .into_iter()
            .filter(|m| {
                matches!(
                    m.id + 4999,
                    5011 | 5012
                        | 5029
                        | 5030
                        | 5036
                        | 5037
                        | 5063
                        | 5064
                        | 5073
                        | 5077
                        | 5078
                        | 5080
                )
            })
            .collect();
        assert_eq!(source.len(), 12);
        let temp = tempfile::tempdir()?;
        assert_eq!(
            generate_maps(&mut a, temp.path(), true, |_, _, _| {}, source)?,
            14
        );
        let (count, plans) = plan_hashes(temp.path())?;
        let mut digest = Sha256::new();
        for plan in plans.values() {
            digest.update(plan);
        }
        assert_eq!(count, 698);
        assert_eq!(
            format!("{:x}", digest.finalize()),
            "f0a028dac31919b71ed5420c7d1b9963f95558cf01a14d749f5d561c0f10e989"
        );
        Ok(())
    }

    // TMI has two uninitialised padding words at offsets 28 and 44.
    // Hash all defined fields and the bitmap numbers and bytes in file order.
    fn plan_hashes(root: &Path) -> Result<(usize, BTreeMap<i32, [u8; 32]>)> {
        use sha2::{Digest, Sha256};
        let mut plans = BTreeMap::new();
        let mut count = 0;
        for dir in fs::read_dir(root.join("townmap"))? {
            let path = dir?.path();
            let name = path.file_name().unwrap().to_string_lossy();
            let header = fs::read(path.join(format!("{name}.tmi")))?;
            let id = i32::from_le_bytes(header[8..12].try_into()?);
            let mut plan = Sha256::new();
            plan.update(&header[..28]);
            plan.update(&header[32..44]);
            let mut images = BTreeMap::new();
            for entry in fs::read_dir(&path)? {
                let file = entry?.path();
                if file.extension().is_some_and(|ext| ext == "bmp") {
                    let i =
                        file.file_stem().unwrap().to_string_lossy()[name.len()..].parse::<u32>()?;
                    images.insert(i, file);
                }
            }
            count += images.len();
            for (i, file) in images {
                plan.update(i.to_le_bytes());
                plan.update(fs::read(file)?);
            }
            assert!(plans.insert(id, plan.finalize().into()).is_none());
        }
        Ok((count, plans))
    }

    #[test]
    #[ignore = "requires stock Arcanum game data"]
    fn installed_single_townmap_uses_preview_light() -> Result<()> {
        // Sector (32,32) specifies scheme 2. WorldEd 1.0.7.4 uses the
        // preview selected in 40158 for sector command 1083 in both cases.
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let info = maps(&mut a)?
            .into_iter()
            .find(|m| m.id + 4999 == 5036)
            .context("Stillwater Giants Cave")?;
        let mut map = Map::open(&mut a, info)?;
        for (scheme, expected, digest) in [
            (
                1,
                167,
                "2d3b720b03589b2852331d2971487a0c45205e791f77fc1816bf1870fc477473",
            ),
            (
                2,
                58,
                "e9f24c85d0151d8abae427adca3f6db0b79c3fad490b1ceeeb192a15431310b7",
            ),
        ] {
            let (indoor, outdoor) = crate::map::lighting::scheme(&mut a, scheme, 12)?;
            let view = View {
                indoor,
                outdoor,
                ..View::default()
            };
            let temp = tempfile::tempdir()?;
            generate_one(
                &mut map,
                &mut a,
                temp.path(),
                2080,
                2080,
                &view,
                |_, _, _| {},
            )?;
            let (count, plans) = plan_hashes(temp.path())?;
            assert_eq!(count, expected);
            assert_eq!(plans.len(), 1);
            let actual = format!(
                "{:x}",
                sha2::digest::Output::<sha2::Sha256>::from(plans[&102])
            );
            assert_eq!(actual, digest);
        }
        Ok(())
    }

    #[test]
    fn center_sampling_and_green_index_ties() {
        let mut frame = vec![0; 256 * 128];
        frame[2 * 256 + 2] = 0x123456;
        frame[126 * 256 + 254] = 0xabcdef;
        let small = downsample(&frame);
        assert_eq!(small[31 * 64], 0x123456);
        assert_eq!(small[63], 0xabcdef);
        assert!(has_detail(&small));
        let blank = bitmap(&vec![0; 2048]);
        assert!(blank[1078..].iter().all(|&i| i == 15));
        let search = ColorIndex::new(&[0x800000; 256]);
        assert_eq!(search.nearest(0x800000), 127);
    }

    #[test]
    fn rectangular_bounds_keep_the_top_vertex_and_skip_disconnected_groups() -> Result<()> {
        let index = Sectors::from([((3, 4), 7), ((3, 5), 7), ((3, 7), 7), ((4, 4), 8)]);
        let layout = Layout::new(&index, (3, 5))?;
        assert_eq!((layout.side, layout.x, layout.y), (40, 224, 352));
        assert_eq!(layout.view(0).origin(3 * 64 + 63, 4 * 64).0, 0);
        assert_eq!(layout.view(0).origin(3 * 64, 4 * 64).1, 0);
        assert_eq!(layout.view(41).origin(3 * 64 + 63, 4 * 64).0, -256);
        assert_eq!(layout.view(41).origin(3 * 64, 4 * 64).1, -128);
        let header = layout.header();
        assert_eq!(header.len(), 48);
        assert_eq!(header[8..12], 7i32.to_le_bytes());
        assert_eq!(header[40..44], 0.25f32.to_le_bytes());
        assert!(Layout::new(&index, (3, 6)).is_err());
        Ok(())
    }

    #[test]
    fn missing_corner_has_its_own_metadata_key() -> Result<()> {
        let index = Sectors::from([((4, 1), 2), ((4, 2), 2), ((3, 2), 2)]);
        let layout = Layout::new(&index, (4, 2))?;
        assert_eq!(layout.origin_id, 0);
        assert_eq!(name("City [W: 1]")?, "City");
        assert!(name("../save").is_err());
        assert!(name(r"..\save").is_err());
        assert!(name(".. [w:0]").is_err());
        Ok(())
    }

    #[test]
    fn indexed_bitmap_preserves_orientation_and_channels() {
        let mut frame = vec![0xff; 256 * 128];
        frame[..256 * 64].fill(0xff0000);
        let pixels = downsample(&frame);
        assert_eq!(pixels.len(), 2048);
        let bmp = bitmap(&pixels);
        assert_eq!(&bmp[0..2], b"BM");
        assert_eq!(bmp.len(), 3126);
        assert_eq!(bmp[28], 8);
        let color = |index: usize| {
            let at = 54 + 4 * bmp[1078 + index] as usize;
            u32::from_le_bytes(bmp[at..at + 4].try_into().unwrap())
        };
        assert!(color(0) & 255 >= 250);
        assert!(color(2047) >> 16 >= 250);
    }

    #[test]
    fn batch_generation_skips_existing_towns_and_preserves_unrelated_files() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-townmaps-{}", std::process::id()));
        fs::create_dir(&root)?;
        let module = root.join("modules/demo");
        fs::create_dir_all(module.join("rules"))?;
        fs::create_dir_all(module.join("terrain"))?;
        fs::write(module.join("terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(
            module.join("rules/townmap.mes"),
            b"{0}{none}{2}{City [w:1]}",
        )?;
        let mut assets = Assets::open(&root, "demo")?;
        let info = MapInfo {
            id: 0,
            name: "test".into(),
            x: 65,
            y: 65,
        };
        let mut map = Map::new(info, 128, 128, 0)?;
        map.set_sector_properties(
            &mut assets,
            65,
            65,
            SectorProperties {
                townmap: 2,
                ..Default::default()
            },
        )?;
        let mut last = (0, 0);
        generate_one(
            &mut map,
            &mut assets,
            &module,
            65,
            65,
            &View::default(),
            |_, i, n| last = (i, n),
        )?;
        assert_eq!(last, (400, 400));
        let folder = module.join("townmap/City");
        assert_eq!(fs::read(folder.join("City.tmi"))?.len(), 48);
        assert_eq!(fs::read(folder.join("City000000.bmp"))?.len(), 3126);
        fs::write(folder.join("City000399.bmp"), b"stale")?;
        fs::write(folder.join("manual.bmp"), b"keep")?;
        map.save(&module)?;
        fs::write(
            module.join("rules/maplist.mes"),
            b"{5000}{test, 65, 65, Type: START_MAP}",
        )?;
        let orphan = module.join("townmap/Old");
        fs::create_dir(&orphan)?;
        fs::write(orphan.join("Old.tmi"), [0; 48])?;
        fs::write(orphan.join("Old000000.bmp"), b"obsolete")?;
        fs::write(orphan.join("manual.bmp"), b"custom")?;
        Assets::pack_module(&root, "demo", false)?;
        let mut assets = Assets::open(&root, "demo")?;
        assert_eq!(generate(&mut assets, &module, false, |_, _, _| {})?, 0);
        assert!(folder.join("City000399.bmp").exists());
        assert_eq!(generate(&mut assets, &module, true, |_, _, _| {})?, 1);
        assert!(!folder.join("City000399.bmp").exists());
        assert_eq!(fs::read(folder.join("manual.bmp"))?, b"keep");
        assert!(!orphan.join("Old.tmi").exists());
        assert_eq!(fs::read(orphan.join("manual.bmp"))?, b"custom");
        Assets::pack_module(&root, "demo", true)?;
        fs::rename(&module, root.join("loose"))?;
        let packed = Assets::open(&root, "demo")?;
        assert!(packed.contains("townmap/City/City000000.bmp"));
        assert!(!packed.contains("townmap/City/City000399.bmp"));
        assert!(!packed.contains("townmap/Old/Old.tmi"));
        assert!(packed.contains("townmap/Old/manual.bmp"));
        assert!(!packed.contains(".worlded-townmaps-replaced"));
        fs::remove_dir_all(&root)?;
        Ok(())
    }
}
