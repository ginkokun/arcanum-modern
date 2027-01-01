//! The runtime publishes a bounded snapshot at frame boundaries. Reloads
//! cross the same boundary, independently of any changes to the base map.
use super::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Event {
    pub id: i32,
    pub attachment: i32,
    pub line: i32,
    pub condition: u32,
    pub passed: bool,
    pub action: u32,
    pub flags: u32,
    pub counters: u32,
    pub locals: [i32; 10],
}

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Trace {
    pub reload: i32,
    pub revision: u32,
    pub sequence: u32,
    pub events: Vec<Event>,
    globals: Vec<i32>,
    flags: Vec<u32>,
}
impl Trace {
    pub fn global(&self, i: usize) -> Option<i32> {
        self.globals.get(i).copied()
    }
    pub fn flag(&self, i: usize) -> Option<bool> {
        self.flags.get(i / 32).map(|w| w & (1 << (i % 32)) != 0)
    }
}

#[derive(Default)]
pub(super) struct Bridge {
    pub trace: Option<Arc<Trace>>,
    pending: BTreeMap<i32, Vec<u8>>,
    stamp: Option<std::time::SystemTime>,
    error: Option<String>,
}
impl Bridge {
    fn queue(&mut self, id: i32, bytes: Vec<u8>) -> Result<()> {
        ensure!(
            (1..=99999).contains(&id),
            "Script ID must be between 1 and 99999"
        );
        let info = crate::native::inspect_script(&bytes)?;
        ensure!(info.lines <= 65536, "Script too large for live reload");
        ensure!(
            self.pending.values().map(Vec::len).sum::<usize>() + bytes.len() <= 16 * 1024 * 1024,
            "Reload queue is full"
        );
        self.pending.insert(id, bytes);
        self.error = None;
        Ok(())
    }
    pub(super) fn exchange(&mut self, dir: &Path) {
        let snapshot = dir.join(".worlded-trace");
        if let Ok(meta) = snapshot.metadata() {
            let stamp = meta.modified().ok();
            if (stamp.is_none() || self.stamp != stamp) && meta.len() <= 128 * 1024 {
                if let Some(trace) = fs::read(snapshot)
                    .ok()
                    .and_then(|b| serde_json::from_slice::<Trace>(&b).ok())
                {
                    if trace.globals.len() == 2000
                        && trace.flags.len() == 100
                        && trace.events.len() <= 96
                    {
                        self.trace = Some(Arc::new(trace));
                        self.stamp = stamp;
                    }
                }
            }
        }
        let dest = dir.join(".worlded-reload");
        if !self.pending.is_empty() && !dest.exists() {
            if let Some((id, bytes)) = self.pending.pop_first() {
                let write = || -> Result<()> {
                    use std::io::Write;
                    let mut file = tempfile::NamedTempFile::new_in(dir)?;
                    file.write_all(&id.to_le_bytes())?;
                    file.write_all(&bytes)?;
                    file.persist_noclobber(dest)?;
                    Ok(())
                };
                if let Err(e) = write() {
                    self.error = Some(format!("Script #{id} not sent: {e}"));
                }
            }
        }
    }
}

impl Player {
    pub fn trace(&self) -> Result<Option<Arc<Trace>>> {
        let b = self.state.bridge.lock().unwrap();
        if let Some(ref error) = b.error {
            bail!("{error}");
        }
        Ok(b.trace.clone())
    }
    pub fn reload(&self, d: &mut Document, id: i32, source: Option<&str>) -> Result<()> {
        ensure!(self.running(), "Start a test first");
        ensure!((1..=99999).contains(&id), "Invalid script ID");
        d.assets.refresh_scripts(&d.root, &d.module)?;
        let current = d
            .assets
            .script_path(id)
            .map(|p| d.assets.read(&p))
            .transpose()?;
        let bytes = if let Some(source) = source {
            crate::compiler::compile(source, current.as_deref().unwrap_or_default())?.bytes
        } else {
            current.context("No compiled script found")?
        };
        self.reload_bytes(id, bytes)
    }
    pub(crate) fn reload_bytes(&self, id: i32, bytes: Vec<u8>) -> Result<()> {
        ensure!(self.running(), "Start a test first");
        self.state.bridge.lock().unwrap().queue(id, bytes)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn trace_keeps_last_complete_snapshot_and_serializes_reloads() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let dir = temp.path();
        let mut b = Bridge::default();
        let mut flags = vec![0u32; 100];
        flags[1] = 0x80000001;
        let trace = Trace {
            revision: 1,
            reload: 4,
            sequence: 0,
            events: vec![],
            globals: vec![-10; 2000],
            flags,
        };
        fs::write(dir.join(".worlded-trace"), serde_json::to_vec(&trace)?)?;
        assert!(b.queue(0, crate::native::empty_script()).is_err());
        assert!(b.queue(7, vec![0; 8]).is_err());
        for id in [5, 6] {
            b.queue(id, crate::native::empty_script())?;
        }
        b.exchange(dir);
        fs::write(dir.join(".worlded-trace"), b"{")?;
        b.exchange(dir);
        let t = b.trace.as_ref().unwrap();
        assert_eq!(t.flag(63), Some(true));
        assert_eq!(t.flag(32), Some(true));
        assert_eq!(t.flag(62), Some(false));
        assert_eq!(t.global(1999), Some(-10));
        assert_eq!(t.global(2000), None);
        let file = dir.join(".worlded-reload");
        assert_eq!(fs::read(&file)?[..4], 5i32.to_le_bytes());
        fs::remove_file(&file)?;
        b.exchange(dir);
        assert_eq!(fs::read(&file)?[..4], 6i32.to_le_bytes());
        Ok(())
    }
}
