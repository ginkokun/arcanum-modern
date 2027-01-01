//! Resource names, map instances and SCR operands. No GUI dependencies.
use crate::{
    assets::Assets,
    map::{Map, MapInfo},
    native,
    operations::*,
    palette::Proto,
    scripts,
};
use anyhow::{ensure, Result};
use serde::Serialize;
use std::collections::{HashMap, HashSet};

#[derive(Clone, Debug, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Target {
    Map { name: String },
    Landmark { id: i32, x: i32, y: i32 },
    Tile { x: i32, y: i32 },
    Object { x: i32, y: i32, proto: u32 },
    Prototype { id: u32 },
    Script { id: i32 },
    Dialogue { id: i32 },
    Variable { id: i32, row: usize },
}
#[derive(Clone, Debug, Serialize)]
pub struct Hit {
    pub label: String,
    #[serde(flatten)]
    pub target: Target,
}

fn variable(s: &str) -> Option<(u8, i32)> {
    let (kind, n) = s.strip_suffix(')')?.split_once('(')?;
    let ty = match kind {
        "global" => 1,
        "flag" => 4,
        "counter" => 0,
        _ => return None,
    };
    Some((ty, n.parse().ok()?))
}
fn rows(script: &native::Script, wanted: (u8, i32)) -> Result<Vec<usize>> {
    let mut found = vec![];
    for row in 0..script.rows.len() {
        for part in 0..3 {
            let op = script.operation(row, part)?;
            let masks = if part == 0 {
                (&CONDITION_MASKS[..], &CONDITION_OBJECTS[..])
            } else {
                (&ACTION_MASKS[..], &ACTION_OBJECTS[..])
            };
            let Some(mask) = masks.0.get(op.opcode as usize) else {
                continue;
            };
            let args = mask & !masks.1[op.opcode as usize];
            if (0..8).any(|i| args & (1 << i) != 0 && (op.types[i], op.values[i]) == wanted) {
                found.push(row + 1);
                break;
            }
        }
    }
    Ok(found)
}

pub fn search(
    query: &str,
    maps: &[MapInfo],
    map: Option<&mut Map>,
    assets: &mut Assets,
    protos: &[Proto],
) -> Result<Vec<Hit>> {
    let query = query.trim().to_lowercase();
    ensure!(
        !query.is_empty() && query.len() <= 256,
        "Enter a search term of at most 256 bytes"
    );
    let terms: Vec<_> = query.split_whitespace().collect();
    let matches = |s: &str| {
        let lower = s.to_lowercase();
        terms.iter().all(|t| lower.contains(t))
    };
    let mut hits = vec![];
    let var = variable(&query);
    for r in scripts::catalog(assets).into_iter().filter(|r| r.active) {
        if let Some(v) = var {
            if let Ok(script) = assets.read(&r.path).and_then(|b| native::Script::parse(&b)) {
                for row in rows(&script, v)? {
                    hits.push(Hit {
                        label: format!("{} · line {row} · {query}", r.path),
                        target: Target::Variable { id: r.id, row },
                    });
                }
            }
        } else if matches(&format!("script {} {}", r.id, r.path)) {
            hits.push(Hit {
                label: r.path,
                target: Target::Script { id: r.id },
            });
        }
    }
    if var.is_some() {
        return Ok(hits);
    }
    for path in assets
        .list("dlg/")
        .into_iter()
        .filter(|p| p.ends_with(".dlg"))
    {
        if let Some(id) = scripts::number(std::path::Path::new(&path)) {
            if matches(&format!("dialogue {id} {path}")) {
                hits.push(Hit {
                    label: path,
                    target: Target::Dialogue { id },
                });
            }
        }
    }
    if maps
        .iter()
        .any(|m| m.name.eq_ignore_ascii_case(crate::landmarks::MAIN_MAP))
    {
        for p in crate::landmarks::list(assets).unwrap_or_default() {
            if p.matches(&query) {
                hits.push(Hit {
                    label: format!("World map · {}", p.label()),
                    target: Target::Landmark {
                        id: p.id,
                        x: p.x,
                        y: p.y,
                    },
                });
            }
        }
    }
    for m in maps {
        if matches(&format!("map {} {}", m.id, m.name)) {
            hits.push(Hit {
                label: format!("Map · {}", m.name),
                target: Target::Map {
                    name: m.name.clone(),
                },
            });
        }
    }
    let mut ids = HashSet::new();
    let names: HashMap<_, _> = protos.iter().map(|p| (p.id, &p.name)).collect();
    let folded = crate::landmarks::fold(&query);
    for p in protos {
        let kind = if p.kind == 16 { "NPC" } else { "object" };
        let label = format!("#{} · {} · {}", p.id, p.name, p.category);
        if p.matches(&folded) || matches(&format!("{label} {kind} {} {}", p.internal, p.alias)) {
            ids.insert(p.id);
            hits.push(Hit {
                label: format!("Prototype · {label}"),
                target: Target::Prototype { id: p.id },
            });
        }
    }
    if let Some(m) = map {
        if let Some((x, y)) = query
            .split_once(',')
            .and_then(|(x, y)| Some((x.trim().parse().ok()?, y.trim().parse().ok()?)))
        {
            if m.inside(x, y) {
                hits.insert(
                    0,
                    Hit {
                        label: format!("Go to {x}, {y}"),
                        target: Target::Tile { x, y },
                    },
                );
            }
        }
        let number = query.parse::<u32>().ok();
        if !ids.is_empty() || number.is_some() {
            for (sx, sy) in m.populated_sectors() {
                for o in m.checked_objects(assets, sx, sy)? {
                    if ids.contains(&o.proto) || number == Some(o.proto) {
                        let name = names.get(&o.proto).map_or("", |s| s.as_str());
                        hits.push(Hit {
                            label: format!(
                                "{} · #{} {name} · {}, {}",
                                if o.kind == 16 { "NPC" } else { "Object" },
                                o.proto,
                                o.x,
                                o.y
                            ),
                            target: Target::Object {
                                x: o.x,
                                y: o.y,
                                proto: o.proto,
                            },
                        });
                    }
                }
            }
        }
    }
    Ok(hits)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn search_actual_operands_not_unused_bytes() -> Result<()> {
        let mut script = native::Script::parse(&native::empty_script())?;
        script.rows = vec![[0; 132]];
        let op = ACTION_MASKS
            .iter()
            .enumerate()
            .find(|&(i, mask)| *mask & !ACTION_OBJECTS[i] != 0)
            .unwrap()
            .0;
        let slot = (ACTION_MASKS[op] & !ACTION_OBJECTS[op]).trailing_zeros() as usize;
        let mut operation = script.operation(0, 1)?;
        operation.opcode = op as u32;
        operation.types[slot] = 1;
        operation.values[slot] = 41;
        operation.values[7] = 7;
        script.set_operation(0, 1, &operation)?;
        assert_eq!(rows(&script, variable("global(41)").unwrap())?, [1]);
        assert!(rows(&script, (4, 41))?.is_empty());
        assert!(rows(&script, (0, 7))?.is_empty());
        Ok(())
    }
}
