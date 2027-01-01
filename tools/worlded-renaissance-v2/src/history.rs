//! An undo unit owns the state before an operation. Redo swaps states,
//! never reruns brushes, random variants or GUID allocation.
use crate::{document::Document, map::Map};
use anyhow::{ensure, Context, Result};
use std::collections::VecDeque;
use std::time::SystemTime;

const CAPACITY: usize = 64;

struct Entry {
    refresh: std::collections::BTreeSet<u32>,
    label: String,
    time: SystemTime,
    map: Map,
}
#[derive(Default)]
pub struct History {
    past: VecDeque<Entry>,
    future: Vec<Entry>,
    transaction: Option<Entry>,
    revision: u64,
}

impl History {
    pub(crate) fn reset(&mut self) {
        let revision = self.revision + 1;
        *self = Self {
            revision,
            ..Default::default()
        };
    }
    pub fn revision(&self) -> u64 {
        self.revision
    }
    pub fn in_transaction(&self) -> bool {
        self.transaction.is_some()
    }
    pub fn actions(&self) -> impl DoubleEndedIterator<Item = (&str, SystemTime)> {
        self.past.iter().map(|e| (e.label.as_str(), e.time))
    }
    pub fn next_redo(&self) -> Option<&str> {
        self.future.last().map(|e| e.label.as_str())
    }
    pub(crate) fn before_save(&self, m: &Map, a: &mut crate::assets::Assets) -> Result<Self> {
        let mut convert = |e: &Entry| -> Result<Entry> {
            Ok(Entry {
                refresh: e.refresh.clone(),
                label: e.label.clone(),
                time: e.time,
                map: e.map.relative_to(m, a)?,
            })
        };
        Ok(Self {
            past: self.past.iter().map(&mut convert).collect::<Result<_>>()?,
            future: self.future.iter().map(convert).collect::<Result<_>>()?,
            transaction: None,
            revision: self.revision + 1,
        })
    }
    // A module prototype persists independently of the map undo stack.
    // Rebuild inherited values lazily when the user visits an older state.
    pub(crate) fn prototype_changed(&mut self, id: u32) {
        for entry in self.past.iter_mut().chain(&mut self.future) {
            entry.refresh.insert(id);
        }
        self.revision += 1;
    }
    pub(crate) fn after_save(&mut self, m: &Map) {
        for entry in self.past.iter_mut().chain(&mut self.future) {
            entry.map.use_saved_disk(m);
        }
    }
    fn push(&mut self, entry: Entry) {
        self.future.clear();
        if self.past.len() == CAPACITY {
            self.past.pop_front();
        }
        self.past.push_back(entry);
        self.revision += 1;
    }
}

impl Document {
    fn before(&self, label: String) -> Result<Entry> {
        let map = self.map.as_ref().context("No active map")?.checkpoint();
        Ok(Entry {
            map,
            refresh: Default::default(),
            label,
            time: SystemTime::now(),
        })
    }

    fn restore(&mut self, map: Map) {
        self.map = Some(map);
        self.renderer = Default::default();
        self.view.placement = None;
        self.view.terrain_preview = None;
        self.view.hidden = None;
        self.view.preview = None;
        self.view.facade = None;
        self.view.hover = None;
    }

    pub fn begin_transaction(&mut self, label: impl Into<String>) -> Result<()> {
        ensure!(!self.history.in_transaction(), "Transaction already open");
        self.history.transaction = Some(self.before(label.into())?);
        Ok(())
    }

    pub fn set_house_plot(&mut self, sector: Option<[u32; 2]>) -> Result<()> {
        ensure!(
            !self.history.in_transaction(),
            "Finish the edit before choosing a plot"
        );
        if let Some(plot) = sector {
            ensure!(self.campaign(), "Open the Arcanum campaign");
            self.map
                .as_mut()
                .context("No active map")?
                .check_plot(&mut self.assets, plot)?;
        }
        self.view.plot = sector;
        Ok(())
    }
    fn check_locks(&mut self, entry: &mut Entry) -> Result<()> {
        if let Some(plot) = self.view.plot {
            self.map
                .as_mut()
                .context("No active map")?
                .check_plot(&mut self.assets, plot)?;
        }
        let locks = self.view.locks;
        if locks.any() {
            let changes = self
                .map
                .as_mut()
                .context("No active map")?
                .changes_since(&mut entry.map, &mut self.assets)?;
            if let Some(c) = changes.iter().find(|c| locks.has(c.layer)) {
                anyhow::bail!(
                    "Locked layer · {}. No changes were applied.",
                    c.layer.name()
                );
            }
        }
        Ok(())
    }
    pub fn commit_transaction(&mut self) -> Result<()> {
        let mut entry = self.history.transaction.take().context("No transaction")?;
        if let Err(e) = self.check_locks(&mut entry) {
            self.restore(entry.map);
            self.history.revision += 1;
            return Err(e);
        }
        self.history.push(entry);
        Ok(())
    }
    pub fn rollback(&mut self) -> Result<()> {
        let entry = self.history.transaction.take().context("No transaction")?;
        self.restore(entry.map);
        self.history.revision += 1;
        Ok(())
    }

    /// The edit may only change the current map. Publishing files and changing
    /// documents are separate operations and never run inside this closure.
    pub fn edit_map<T>(
        &mut self,
        label: impl Into<String>,
        edit: impl FnOnce(
            &mut Map,
            &mut crate::assets::Assets,
            &mut crate::map::ground::Ground,
        ) -> Result<T>,
    ) -> Result<T> {
        let mut before = self.before(label.into())?;
        match edit(
            self.map.as_mut().unwrap(),
            &mut self.assets,
            &mut self.ground,
        ) {
            Ok(value) => {
                if !self.history.in_transaction() {
                    if let Err(error) = self.check_locks(&mut before) {
                        self.restore(before.map);
                        return Err(error);
                    }
                    self.history.push(before);
                } else {
                    self.history.revision += 1;
                }
                Ok(value)
            }
            Err(error) => {
                self.restore(before.map);
                Err(error)
            }
        }
    }

    pub fn undo(&mut self) -> Result<()> {
        self.travel(false)
    }
    pub fn redo(&mut self) -> Result<()> {
        self.travel(true)
    }
    fn travel(&mut self, forward: bool) -> Result<()> {
        ensure!(
            !self.history.in_transaction(),
            "Finish the transaction first"
        );
        if let Some(plot) = self.view.plot {
            if let Some(entry) = if forward {
                self.history.future.last_mut()
            } else {
                self.history.past.back_mut()
            } {
                entry
                    .map
                    .check_plot(&mut self.assets, plot)
                    .context("Release the house plot before restoring edits outside it")?;
            }
        }
        if let Some(entry) = if forward {
            self.history.future.last_mut()
        } else {
            self.history.past.back_mut()
        } {
            for &id in &entry.refresh {
                entry.map.invalidate_prototype(&mut self.assets, id)?;
            }
            entry.refresh.clear();
        }
        let mut entry = if forward {
            self.history.future.pop().context("Nothing to redo")?
        } else {
            self.history.past.pop_back().context("Nothing to undo")?
        };
        let current = self.map.as_ref().context("No active map")?.checkpoint();
        self.restore(std::mem::replace(&mut entry.map, current));
        if forward {
            self.history.past.push_back(entry);
        } else {
            self.history.future.push(entry);
        }
        self.history.revision += 1;
        Ok(())
    }
}
