//! World terrain names, individual brush tiles and prototype thumbnails use
//! three distinct sets of numbers in a module.
use crate::{
    assets::{Assets, Sprite},
    map::palette_prototype,
};
use anyhow::{ensure, Context, Result};
use std::collections::BTreeMap;

#[path = "prototype_art.rs"]
mod prototype_art;
pub use prototype_art::{appearances, property_appearances};

const TYPES: &str = "art/tile/tilename.mes";

pub fn terrains(assets: &mut Assets) -> Vec<(u32, String)> {
    let Ok(table) = assets.table("terrain/terrain.mes") else {
        return Vec::new();
    };
    table
        .range(0..32)
        .map(|(&id, label)| (id as u32, label.trim_end_matches("/b").trim().to_owned()))
        .collect()
}

pub fn tile_types(assets: &mut Assets) -> Vec<(u32, String)> {
    let Ok(table) = assets.table(TYPES) else {
        return Vec::new();
    };
    table
        .range(0..400)
        .filter_map(|(&id, label)| {
            let id = id as u32;
            if id % 100 >= 64 {
                return None;
            }
            Some((id, label.get(..3)?.to_owned()))
        })
        .collect()
}

// Each hundreds group has six-bit material indices. Base tiles use the same
// material on both sides of their transition mask.
fn base_tile(kind: u32) -> Option<u32> {
    let n = kind % 100;
    if kind >= 400 || n >= 64 {
        return None;
    }
    let outdoor = kind < 200;
    let flippable = kind % 200 < 100;
    Some(n << 22 | n << 16 | 15 << 12 | u32::from(outdoor) << 8 | (u32::from(flippable) * 0xc0))
}

pub fn tiles(assets: &mut Assets, terrain: u32) -> Vec<u32> {
    let Some(base) = base_tile(terrain) else {
        return Vec::new();
    };
    let Some(name) = assets
        .table(TYPES)
        .ok()
        .and_then(|table| table.get(&(terrain as i32)))
        .and_then(|s| s.get(..3))
        .map(str::to_owned)
    else {
        return Vec::new();
    };
    let mut variants = Vec::new();
    for (number, letter) in ('a'..='h').enumerate() {
        if assets.contains(&format!("art/tile/{name}bse0{letter}.art")) {
            variants.push(base | (number as u32) << 9);
        }
    }
    if base & 0xc0 == 0xc0 {
        for i in 0..variants.len() {
            variants.push(variants[i] | 1);
        }
    }
    variants
}

// Original tool IDs are independent of their positions in the five tabs.
// WorldEd 1.0.7.4, 0x405640 uses object kinds, not the type of the ART file.
pub fn tool_kind(tool: usize) -> Option<u32> {
    Some(match tool {
        2 => 3,
        8 => 16,
        9 => 2,
        10 => 5,
        13 => 7,
        15 => 14,
        17 => 6,
        18 => 9,
        19 => 8,
        20 => 13,
        22 => 11,
        23 => 10,
        24 => 17,
        _ => return None,
    })
}

fn category_table(assets: &Assets) -> &'static str {
    if assets.contains("oemes/category.mes") {
        "oemes/category.mes"
    } else {
        "mes/category.mes"
    }
}

pub fn categories(assets: &mut Assets, tool: usize) -> Vec<(u32, String)> {
    let Some(kind) = tool_kind(tool) else {
        return Vec::new();
    };
    let Ok(table) = assets.table(category_table(assets)) else {
        return Vec::new();
    };
    // Include row zero of each family, as in 004057B0 with -unassigned.
    let base = 1000 * kind as i32;
    table
        .range(base..base + 1000)
        .map(|(&id, name)| (id as u32, name.clone()))
        .collect()
}

pub fn art_choices(assets: &mut Assets, tool: usize) -> Vec<(u32, String)> {
    let (path, range) = match tool {
        4 => ("art/wall/structure.mes", 1000..1256),
        6 => ("art/light/light.mes", 0..512),
        12 => ("art/facade/facadename.mes", 0..512),
        _ => return Vec::new(),
    };
    let Ok(table) = assets.table(path) else {
        return Vec::new();
    };
    let choices: Vec<_> = table
        .range(range)
        .map(|(&id, name)| (id as u32, name.clone()))
        .collect();
    choices
        .into_iter()
        .filter_map(|(id, name)| {
            let art = match tool {
                4 => 0x10000000 | ((id - 1000) << 20),
                6 if assets.contains(&format!("art/light/{name}.art")) => 0x90000000 | id << 19,
                12 if assets.contains(&format!("art/facade/facwalk.{id:02x}")) => {
                    0xb0000000 | (id & 255) << 17 | (id & 256) << 19
                }
                _ => return None,
            };
            Some((art, name))
        })
        .collect()
}

// 00404B50 / 00404D90 count structures. 00404BA0 / 00404E00 step
// through the sparse 9-bit facade IDs, then seek the next walk file.
pub fn step_art(
    tool: usize,
    entries: &[(u32, String)],
    current: usize,
    forward: bool,
    fast: bool,
) -> Option<usize> {
    let art = entries.get(current)?.0;
    let count = entries.len();
    if !fast {
        return Some((current + if forward { 1 } else { count - 1 }) % count);
    }
    if tool == 4 {
        if count <= 10 {
            return None;
        }
        // WorldEd resumes on the second entry when advancing past the end.
        return Some(if !forward {
            (current + count - 10) % count
        } else if current + 10 >= count {
            current + 11 - count
        } else {
            current + 10
        });
    }
    use crate::assets::facade_index as number;
    let at = number(art);
    let start = if forward {
        if at + 10 > 511 {
            at + 10 - 511
        } else {
            at + 10
        }
    } else {
        (at + 502) % 512
    };
    if forward {
        Some(
            entries
                .iter()
                .position(|v| number(v.0) >= start)
                .unwrap_or(0),
        )
    } else {
        Some(
            entries
                .iter()
                .rposition(|v| number(v.0) <= start)
                .unwrap_or(count - 1),
        )
    }
}

// WorldEd 0x402780 reads the structure's indexed BMP rather than a wall piece.
pub fn structure_preview(assets: &mut Assets, art: u32) -> Result<Sprite> {
    ensure!(art >> 28 == 1, "invalid wall art");
    let id = 1000 + ((art >> 20) & 255) as i32;
    let name = assets
        .table("art/wall/structure.mes")?
        .get(&id)
        .context("missing wall label")?;
    let path = format!("art/wall/{name}.bmp");
    let bmp = assets.read(&path)?;
    let field = |at: usize| -> Result<u32> {
        Ok(u32::from_le_bytes(
            bmp.get(at..at + 4)
                .context("truncated BMP header")?
                .try_into()?,
        ))
    };
    ensure!(
        bmp.starts_with(b"BM") && field(14)? == 40 && field(26)? == 0x00080001 && field(30)? == 0,
        "expected uncompressed indexed BMP"
    );
    let width = field(18)? as usize;
    let height = field(22)? as usize;
    let start = field(10)? as usize;
    ensure!(
        (1..=4096).contains(&width) && (1..=4096).contains(&height) && start >= 54 + 1024,
        "invalid BMP dimensions or palette"
    );
    let stride = width.next_multiple_of(4);
    let bytes = bmp
        .get(start..)
        .and_then(|b| b.get(..height * stride))
        .context("truncated BMP rows")?;
    let mut palette = [0; 256];
    for (i, color) in palette.iter_mut().enumerate() {
        *color = field(54 + 4 * i)? | 0xff000000;
    }
    let pixels = bytes
        .chunks_exact(stride)
        .rev()
        .flat_map(|row| row[..width].iter().map(|&i| palette[i as usize]))
        .collect();
    Ok(Sprite {
        width,
        height,
        center_x: (width / 2) as i32,
        center_y: (height / 2) as i32,
        pixels,
    })
}

#[derive(Clone, Debug, serde::Serialize)]
pub struct Proto {
    pub internal: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub alias: String,
    #[serde(skip)]
    description: i32,
    #[serde(skip)]
    search_text: String,
    pub id: u32,
    pub name: String,
    pub art: u32,
    pub preview: u32,
    pub base_art: u32,
    pub kind: u32,
    pub category_id: u32,
    pub category: String,
}

fn description_path(kind: u32, entry: i32) -> &'static str {
    if kind == 11 {
        "mes/gamekey.mes"
    } else if entry < 30000 {
        "mes/description.mes"
    } else {
        "mes/gamedesc.mes"
    }
}

impl Proto {
    pub(crate) fn index_names(&mut self) {
        self.search_text = crate::landmarks::fold(&format!(
            "#{} {} {} {} {}",
            self.id, self.name, self.alias, self.internal, self.category
        ));
    }
    pub fn matches(&self, query: &str) -> bool {
        query
            .split_whitespace()
            .all(|word| self.search_text.contains(word))
    }
    pub fn tool(&self) -> Option<usize> {
        (0..26).find(|&t| tool_kind(t) == Some(self.kind))
    }
}

/// An optional second installation supplies labels only. Always use the current
/// module for art, placement and saving, even if both installations share IDs.
pub fn alternate_names(
    prototypes: &mut [Proto],
    root: &std::path::Path,
    module: &str,
) -> Result<()> {
    let mut language = Assets::open(root, module)?;
    ensure!(
        language.contains("mes/description.mes"),
        "No game descriptions in this folder"
    );
    for p in prototypes {
        let file = description_path(p.kind, p.description);
        p.alias = language
            .table(file)
            .ok()
            .and_then(|table| table.get(&p.description))
            .map(|s| s.trim())
            .filter(|s| !s.is_empty() && !s.eq_ignore_ascii_case(&p.name))
            .unwrap_or_default()
            .to_owned();
        p.index_names();
    }
    Ok(())
}

pub fn group(prototypes: &[Proto], kind: u32, category: u32) -> impl Iterator<Item = &Proto> {
    prototypes
        .iter()
        .filter(move |p| p.kind == kind && p.category_id == category)
}
pub fn objects(assets: &mut Assets) -> Vec<Proto> {
    let mut entries = BTreeMap::new();
    let categories = category_table(assets);
    for path in assets.list("proto/") {
        let Some(stem) = path.strip_suffix(".pro") else {
            continue;
        };
        let Ok(bytes) = assets.read(&path) else {
            continue;
        };
        let Ok((style, preview, base_art)) = palette_prototype(&bytes) else {
            continue;
        };
        let id = style.proto;
        let kind = style.kind;
        let category_id = kind * 1000
            + if (0..1000).contains(&style.category) {
                style.category as u32
            } else {
                0
            };
        let category = assets
            .table(categories)
            .ok()
            .and_then(|table| table.get(&(category_id as i32)))
            .cloned()
            .unwrap_or_default();
        let descriptions = description_path(kind, style.description);
        let name = assets
            .table(descriptions)
            .ok()
            .and_then(|table| table.get(&style.description))
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| stem.split_once(" - ").map_or(stem, |(_, name)| name));
        entries.insert(
            id,
            Proto {
                internal: stem.trim_start_matches("proto/").to_owned(),
                alias: String::new(),
                search_text: String::new(),
                description: style.description,
                id,
                name: name.to_owned(),
                art: style.art,
                preview,
                base_art,
                kind,
                category_id,
                category,
            },
        );
    }
    entries
        .into_values()
        .map(|mut p| {
            p.index_names();
            p
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tile_groups_encode_location_and_flip_flags() {
        assert_eq!(base_tile(1), Some(0x0041f1c0));
        assert_eq!(base_tile(101), Some(0x0041f100));
        assert_eq!(base_tile(201), Some(0x0041f0c0));
        assert_eq!(base_tile(301), Some(0x0041f000));
        assert_eq!(base_tile(64), None);
        assert_eq!(base_tile(400), None);
    }

    #[test]
    fn tools_sharing_item_art_select_different_object_kinds() {
        assert_eq!(tool_kind(10), Some(5));
        assert_eq!(tool_kind(13), Some(7));
        assert_eq!(tool_kind(17), Some(6));
        assert_eq!(tool_kind(19), Some(8));
        for tool in [4, 5, 6, 7, 11, 12, 14] {
            assert_eq!(tool_kind(tool), None);
        }
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_palette() -> anyhow::Result<()> {
        let root = std::env::var("WORLDED_GAME")?;
        let module = std::env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".into());
        let mut assets = Assets::open(std::path::Path::new(&root), &module)?;
        let landscape = terrains(&mut assets);
        let materials = tile_types(&mut assets);
        assert!(!landscape.is_empty() && !materials.is_empty());
        let mut count = 0;
        for (kind, _) in &materials {
            let variants = tiles(&mut assets, *kind);
            assert!(!variants.is_empty());
            for id in variants {
                assets.tile(id)?;
                count += 1;
            }
        }
        let objects = objects(&mut assets);
        assert!(!objects.is_empty() && objects.windows(2).all(|pair| pair[0].id < pair[1].id));
        let weapon = objects
            .iter()
            .find(|p| p.id == 6163)
            .context("missing weapon")?;
        assert_eq!(weapon.kind, 5);
        assert_eq!((weapon.art >> 12) & 3, 0);
        assert_eq!((weapon.preview >> 12) & 3, 1);
        assets.sprite(weapon.preview)?;
        for tool in 0..26 {
            if let Some(kind) = tool_kind(tool) {
                let groups = categories(&mut assets, tool);
                assert!(groups.iter().all(|(id, _)| id / 1000 == kind));
                let selected: Vec<_> = objects
                    .iter()
                    .filter(|p| {
                        p.kind == kind
                            && groups
                                .iter()
                                .any(|(id, name)| p.category_id == *id && *name == p.category)
                    })
                    .collect();
                assert!(!selected.is_empty());
                assert_eq!(
                    selected.len(),
                    objects.iter().filter(|p| p.kind == kind).count()
                );
                eprintln!(
                    "tool {tool}, kind {kind}, {} categories, {} prototypes",
                    groups.len(),
                    selected.len()
                );
            }
        }
        for tool in [4, 6, 12] {
            let art = art_choices(&mut assets, tool);
            assert!(!art.is_empty());
            if tool == 6 {
                assert_eq!(art.len(), 26);
                for (id, _) in &art {
                    assets.sprite(*id)?;
                }
            }
            if tool == 12 {
                // Both facade IDs have the same low byte. The high bit
                // changes the number shown by the editor's interface font.
                let mut images = Vec::new();
                for id in [0xb0000000, 0xb8000000] {
                    let mut pixels = vec![0; 138 * 150];
                    crate::preview::panel_thumbnail(&mut assets, id, &mut pixels, 138, 150, 12);
                    assert!(pixels.iter().any(|&p| p != 0));
                    assert!(pixels[..138 * 42].iter().all(|&p| p == 0));
                    images.push(pixels);
                }
                assert_ne!(images[0], images[1]);
            }
            if tool == 4 {
                for (id, _) in &art {
                    let preview = structure_preview(&mut assets, *id)?;
                    assert_eq!((preview.width, preview.height), (120, 120));
                }
            }
            eprintln!("tool {tool}, {} art entries", art.len());
        }
        eprintln!(
            "{} terrains, {} types, {count} tiles, {} prototypes",
            landscape.len(),
            materials.len(),
            objects.len()
        );
        Ok(())
    }
}

#[test]
fn palette_steps_follow_original_wrap_and_missing_facades() {
    let structures = vec![(0, String::new()); 45];
    assert_eq!(step_art(4, &structures, 0, false, false), Some(44));
    assert_eq!(step_art(4, &structures, 44, true, false), Some(0));
    assert_eq!(step_art(4, &structures, 0, false, true), Some(35));
    assert_eq!(step_art(4, &structures, 35, true, true), Some(1));
    assert_eq!(step_art(4, &structures[..10], 5, false, true), None);
    let facades = [0u32, 2, 7, 9, 16, 27, 256, 300, 509].map(|n| {
        (
            0xb0000000 | ((n & 255) << 17) | ((n & 256) << 19),
            String::new(),
        )
    });
    assert_eq!(step_art(12, &facades, 0, true, true), Some(4));
    assert_eq!(step_art(12, &facades, 4, false, true), Some(1));
    assert_eq!(step_art(12, &facades, 6, true, true), Some(7));
    assert_eq!(step_art(12, &facades, 8, true, true), Some(3));
    assert_eq!(step_art(12, &facades, 0, false, true), Some(7));
}

#[cfg(test)]
mod label_tests {
    use super::*;
    #[test]
    fn search_combines_local_and_alternate_names_without_changing_prototype() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let data = dir.path().join("data/mes");
        std::fs::create_dir_all(&data)?;
        std::fs::write(data.join("description.mes"), b"{90}{Coffre verrouill\xe9}")?;
        let mut list = [Proto {
            internal: "003044-blue".into(),
            id: 3044,
            name: "Wood chest".into(),
            category: "Treasure".into(),
            category_id: 2002,
            kind: 2,
            art: 91,
            preview: 92,
            base_art: 93,
            alias: String::new(),
            search_text: String::new(),
            description: 90,
        }];
        alternate_names(&mut list, dir.path(), "Fixture")?;
        let p = &list[0];
        assert_eq!(p.name, "Wood chest");
        assert_eq!((p.art, p.preview, p.base_art), (91, 92, 93));
        assert_eq!(p.tool(), Some(9));
        assert!(p.matches("coffre 3044 verrouille chest blue treasure"));
        assert!(!p.matches("coffre 3045"));
        Ok(())
    }
}
