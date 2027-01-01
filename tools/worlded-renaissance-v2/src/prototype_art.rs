//! Alternate appearances for the currently selected prototype (00404F70).
//! The prototype ID, inventory picture and world sprite are independent.
use super::{Assets, Proto};
use std::collections::HashMap;

fn candidates(aid: u32) -> Vec<u32> {
    let mut result = Vec::new();
    match aid >> 28 {
        4 | 7 => {
            let base = aid & 0xf00007c0;
            result.extend((0..512).map(|n| base | n << 19));
        }
        3 => {
            for n in 0..512 {
                for side in 0..2 {
                    result.push(0x30000000 | n << 19 | side << 10);
                }
            }
        }
        12 => result.extend((0..32).map(|n| 0xc0001800 | n << 23)),
        13 => result.extend((0..256).map(|n| 0xd0001800 | n << 20)),
        2 => {
            for armor in 0..9 {
                for body in 0..5 {
                    for sex in 0..2 {
                        result.push(0x20000000 | sex << 27 | body << 24 | armor << 20 | 3 << 11);
                    }
                }
            }
        }
        6 => {
            let ty = aid & 15;
            let coverage = aid >> 14 & 7;
            let class = aid >> 6 & 15;
            let last = if ty == 2 && coverage == 0 { 15 } else { class };
            let count = if ty < 2 || (ty == 2 && coverage == 0) {
                20
            } else {
                1000
            };
            for sub in class..=last {
                result.extend(
                    (0..count).map(|n| 0x60001000 | n << 17 | coverage << 14 | sub << 6 | ty),
                );
            }
        }
        _ => {}
    }
    result
}

// 00471E10 and 00472050 skip missing files and unavailable palettes.
// Repeated file names for different body types retain distinct art IDs.
pub fn appearances(assets: &mut Assets, p: &Proto) -> Vec<(u32, String)> {
    let aid = match p.kind {
        2 | 3 => {
            let ty = if p.kind == 2 { 7 } else { 4 };
            if p.base_art >> 28 == ty {
                p.base_art
            } else {
                ty << 28
            }
        }
        16 => 0x20000000,
        5..=7 | 9..=11 | 13 | 14 => {
            let ty = p.kind - 5;
            let mask = if ty == 2 { 0x1c3c0 } else { 0x3c0 };
            0x60001000 | (p.base_art & mask) | ty
        }
        _ => return Vec::new(),
    };
    property_appearances(assets, aid)
}

// 00555700 / 00557770 filter each picture control by its own AID.
// An NPC can have a monster or unique model instead of a humanoid one.
pub fn property_appearances(assets: &mut Assets, aid: u32) -> Vec<(u32, String)> {
    let mut entries = Vec::new();
    let mut masks = HashMap::new();
    for art in candidates(aid) {
        let Ok(path) = assets.sprite_path(art) else {
            continue;
        };
        if !assets.contains(&path) {
            continue;
        }
        let mask = *masks.entry(path.clone()).or_insert_with(|| {
            let Ok(bytes) = assets.read(&path) else {
                return 0u8;
            };
            let Some(palettes) = bytes.get(12..28) else {
                return 0;
            };
            palettes
                .chunks_exact(4)
                .enumerate()
                .fold(0u8, |mask, (i, slot)| {
                    mask | (u8::from(slot != [0; 4]) << i)
                })
        });
        let file = path.rsplit(['/', '\\']).next().unwrap_or(&path);
        let label = file.rsplit_once('.').map_or(file, |(name, _)| name);
        for slot in 0..4 {
            if mask & (1 << slot) != 0 {
                entries.push((art | slot << 4, label.to_owned()));
            }
        }
    }
    entries
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        map::{Map, MapInfo},
        palette::{categories, group, objects, tool_kind},
    };
    use anyhow::{Context, Result};
    use std::{collections::BTreeSet, env, path::Path};

    #[test]
    fn property_art_uses_current_model_and_subclass() {
        for (art, count, first) in [
            (0x407804c0, 512, 0x400004c0),
            (0x70000040, 512, 0x70000040),
            (0x60004082, 1000, 0x60005082),
            (0xc2151800, 32, 0xc0001800),
            (0xd0000000, 256, 0xd0001800),
            (0x30000000, 1024, 0x30000000),
        ] {
            let ids = candidates(art);
            assert_eq!(ids.len(), count);
            assert_eq!(ids[0], first);
            assert!(ids.iter().all(|i| i >> 28 == art >> 28));
        }
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_prototype_lists() -> Result<()> {
        let root = env::var("WORLDED_GAME")?;
        let module = env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".into());
        let mut a = Assets::open(Path::new(&root), &module)?;
        let protos = objects(&mut a);
        let all: Vec<_> = a
            .list("proto/")
            .into_iter()
            .filter(|s| s.ends_with(".pro"))
            .collect();
        assert_eq!(all.len(), protos.len());
        let mut seen = BTreeSet::new();
        let mut art_groups = BTreeSet::new();
        let mut missing = Vec::new();
        for (tool, expected) in [
            (2, 45),
            (8, 497),
            (9, 38),
            (10, 0),
            (13, 251),
            (15, 148),
            (17, 4),
            (18, 88),
            (19, 1),
            (20, 68),
            (22, 3),
            (23, 84),
            (24, 8),
        ] {
            let kind = tool_kind(tool).unwrap();
            let full = categories(&mut a, tool);
            assert!(full.iter().any(|(id, _)| *id == kind * 1000));
            let mut total = 0;
            for (id, _) in &full {
                let entries: Vec<_> = group(&protos, kind, *id).collect();
                for p in &entries {
                    assert!(seen.insert(p.id));
                    if a.sprite(p.preview).is_err() {
                        missing.push((p.id, p.preview));
                    }
                    if art_groups.insert((kind, p.base_art & 0x1c7c0)) && !matches!(kind, 8 | 17) {
                        let arts = appearances(&mut a, p);
                        if arts.is_empty() {
                            eprintln!("empty art {kind} {} {:08x}", p.id, p.base_art);
                        }
                        for (art, _) in arts {
                            a.sprite(art).with_context(|| format!("{} {art:x}", p.id))?;
                        }
                    }
                }
                if *id == 2001 {
                    assert_eq!(entries.iter().map(|p| p.id).collect::<Vec<_>>(), [3044]);
                }
                if *id == 2000 {
                    assert_eq!(entries.len(), 23);
                }
                total += entries.len();
            }
            if expected == 0 {
                assert!(matches!(total, 115 | 150));
            } else {
                assert_eq!(total, expected, "kind {kind}");
            }
            assert_eq!(protos.iter().filter(|p| p.kind == kind).count(), total);
        }
        eprintln!(
            "{} accessible, missing art {} {:?}",
            seen.len(),
            missing.len(),
            &missing[..missing.len().min(12)]
        );
        let missing_ids = missing.iter().map(|(_, art)| *art).collect::<BTreeSet<_>>();
        assert!(missing_ids
            .iter()
            .all(|art| matches!(*art, 0x400004c0 | 0x21002000 | 0x22002000 | 0x23002000)));
        assert!(matches!(seen.len(), 1350 | 1385));
        for art in missing_ids {
            eprintln!("missing {art:08x} {:?}", a.sprite_path(art));
        }
        let mut m = Map::new(
            MapInfo {
                id: 1,
                name: "paint".into(),
                x: 32,
                y: 32,
            },
            64,
            64,
            0,
        )?;
        let mut placed = Vec::new();
        for (x, kind) in [(10, 2), (11, 3), (12, 5), (13, 8), (14, 16)] {
            let p = protos
                .iter()
                .find(|p| p.kind == kind && p.category_id % 1000 > 0)
                .unwrap();
            let choices = appearances(&mut a, p);
            eprintln!(
                "kind={kind} {} {:?} art={:x} {} options",
                p.id,
                p.name,
                p.base_art,
                choices.len()
            );
            let change = choices
                .iter()
                .find(|(art, _)| *art != p.preview && *art != p.base_art)
                .map(|p| p.0);
            if kind == 2 {
                assert_eq!(p.id, 3044);
                assert_eq!(choices.len(), 51);
                assert_eq!(property_appearances(&mut a, p.art), choices);
            }
            if kind != 8 {
                assert!(change.is_some());
            }
            let mut brush = m.prototype_brush(&mut a, p, change, 77)?;
            brush.position((x, 32), (-11, 7));
            m.commit_brush(&mut a, brush)?;
            let edit = m.instance(&mut a, x, 32)?;
            assert_eq!(edit.obj.proto, p.id);
            let offset = if kind == 16 { (0, 0) } else { (-11, 7) };
            assert_eq!((edit.obj.offset_x, edit.obj.offset_y), offset);
            assert_eq!((edit.get(3), edit.get(4)), offset);
            placed.push((x, edit.bytes()?));
            if kind == 8 {
                assert_eq!(edit.get(165), 77);
            } else if kind == 5 {
                assert_eq!(edit.get(93) as u32, change.unwrap());
                assert_eq!(edit.obj.art, p.art);
            } else {
                assert_eq!(edit.get(24) as u32, change.unwrap());
                assert_eq!(edit.obj.art, change.unwrap());
            }
        }
        let tmp = env::temp_dir().join(format!("worlded-art-test-{}", std::process::id()));
        std::fs::create_dir(&tmp)?;
        m.save(&tmp)?;
        a.index_map(&tmp, "paint")?;
        let mut reopened = Map::open(&mut a, m.info.clone())?;
        for (x, bytes) in placed {
            let restored = reopened.instance(&mut a, x, 32)?;
            assert_eq!(
                (restored.obj.offset_x, restored.obj.offset_y),
                if x == 14 { (0, 0) } else { (-11, 7) }
            );
            assert_eq!(restored.bytes()?, bytes);
        }
        std::fs::remove_dir_all(tmp)?;
        Ok(())
    }
}
