//! Inventory selector, shared between both desktop presentations.
use crate::{
    assets::Assets,
    map::instances::{
        inventory::{fits_equipment, Item},
        Instance,
    },
    palette,
};
use anyhow::{ensure, Result};
use std::collections::BTreeMap;
pub(crate) struct Entry {
    pub(crate) kind: u32,
    pub(crate) text: String,
    pub(crate) slots: Vec<i32>,
}

pub(crate) struct Dialog {
    pub(crate) critter: bool,
    pub(crate) types: Vec<(u32, String)>,
    pub(crate) catalog: BTreeMap<u32, Entry>,
    pub(crate) items: Vec<Item>,
}

impl Dialog {
    pub(crate) fn new(
        assets: &mut Assets,
        prototypes: &[palette::Proto],
        kind: u32,
        items: &[Item],
    ) -> Result<Self> {
        ensure!(matches!(kind, 2 | 16), "invalid inventory owner type");
        let critter = kind == 16;
        let types = assets
            .table("oemes/itemtype.mes")?
            .range(0..10)
            .map(|(&id, name)| (id as u32 + 5, name.clone()))
            .collect();
        let mut catalog = BTreeMap::new();
        for p in prototypes.iter().filter(|p| (5..=14).contains(&p.kind)) {
            let slots = if critter && matches!(p.kind, 5 | 7 | 14) {
                Instance::prototype(assets, p.id)
                    .map(|child| {
                        (1000..=1008)
                            .filter(|&s| fits_equipment(&child, s))
                            .collect()
                    })
                    .unwrap_or_default()
            } else {
                Vec::new()
            };
            catalog.insert(
                p.id,
                Entry {
                    kind: p.kind,
                    text: format!("{} ({})", p.name, p.id),
                    slots,
                },
            );
        }
        Ok(Self {
            critter,
            types,
            catalog,
            items: items.to_vec(),
        })
    }
    pub(crate) fn free_slot(&self, index: usize) -> Option<i32> {
        let item = self.items.get(index)?;
        self.catalog
            .get(&item.proto)?
            .slots
            .iter()
            .copied()
            .find(|&slot| !self.items.iter().any(|i| i.slot == slot))
    }
}
