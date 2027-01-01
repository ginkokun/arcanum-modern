//! A live session publishes one named map. Agents work on a private copy
//! and may submit one candidate at a time. No host commands or paths are
//! accepted. The desktop rechecks the base revision, disk and layer locks.
use super::*;
use map::layers::{Change, Layer};
use serde::Serialize;
use std::{
    fs,
    io::Write,
    path::Path,
    time::{Duration, Instant},
};

const MAX_PACKET: u64 = 128 * 1024 * 1024;
#[derive(Serialize, Deserialize, Clone, PartialEq, Eq)]
struct Base {
    map: String,
    revision: u64,
    locks: Vec<Layer>,
    plot: Option<[u32; 2]>,
}
impl Base {
    fn new(d: &Document) -> Result<Self> {
        let m = d.map.as_ref().context("Open a map")?;
        ensure!(
            !d.untitled && !m.is_fresh(),
            "Save the new map before sharing it"
        );
        ensure!(!d.history.in_transaction(), "Finish the active edit first");
        Ok(Self {
            map: m.info.name.clone(),
            revision: d.history.revision(),
            locks: d.view.locks.list().collect(),
            plot: d.view.plot,
        })
    }
}
#[derive(Serialize, Deserialize)]
struct Packet {
    base: Base,
    center: Tile,
    id: String,
    title: String,
}
fn write(dir: &Path, file: &str, head: &Packet, data: &[u8], replace: bool) -> Result<()> {
    let mut tmp = tempfile::NamedTempFile::new_in(dir)?;
    serde_json::to_writer(&mut tmp, head)?;
    tmp.write_all(b"\n")?;
    tmp.write_all(data)?;
    ensure!(
        tmp.as_file().metadata()?.len() <= MAX_PACKET,
        "Map edits exceed 128 MiB"
    );
    let path = dir.join(file);
    if replace {
        tmp.persist(path)?;
    } else {
        tmp.persist_noclobber(path)
            .context("Another proposal is awaiting review")?;
    }
    Ok(())
}
fn read(path: &Path) -> Result<(Packet, Vec<u8>)> {
    let meta = path.symlink_metadata().context("Editor session closed")?;
    ensure!(
        meta.is_file() && meta.len() <= MAX_PACKET,
        "Invalid live packet"
    );
    let mut bytes = fs::read(path)?;
    let cut = bytes
        .iter()
        .take(4096)
        .position(|&b| b == b'\n')
        .context("Missing live header")?;
    let head: Packet = serde_json::from_slice(&bytes[..cut])?;
    ensure!(
        head.title.len() <= 180
            && !head.title.contains(char::is_control)
            && head.id.len() <= 64
            && head.id.bytes().all(|b| b.is_ascii_alphanumeric()),
        "Invalid proposal label"
    );
    bytes.drain(..=cut);
    Ok((head, bytes))
}

pub(crate) struct Offer {
    pub title: String,
    pub map: Map,
    pub changes: Vec<Change>,
    id: String,
}
pub(crate) struct Host {
    folder: tempfile::TempDir,
    base: Base,
    poll: Instant,
    heartbeat: Instant,
    pub offer: Option<Offer>,
}
impl Host {
    pub fn start(d: &Document) -> Result<Self> {
        let inbox = crate::scripts::Inbox::new(&d.root, &d.module)?;
        Self::create(d, &inbox.0)
    }
    fn create(d: &Document, parent: &Path) -> Result<Self> {
        let folder = tempfile::Builder::new()
            .prefix("live-")
            .rand_bytes(16)
            .tempdir_in(parent)?;
        let mut host = Self {
            folder,
            base: Base::new(d)?,
            offer: None,
            poll: Instant::now(),
            heartbeat: Instant::now(),
        };
        host.publish(d)?;
        host.pulse()?;
        Ok(host)
    }
    pub fn name(&self) -> &str {
        self.folder.path().file_name().unwrap().to_str().unwrap()
    }
    fn pulse(&mut self) -> Result<()> {
        fs::write(self.folder.path().join("active"), [])?;
        self.heartbeat = Instant::now();
        Ok(())
    }
    fn publish(&self, d: &Document) -> Result<()> {
        let m = d.map.as_ref().unwrap();
        m.check_disk(&d.root.join("modules").join(&d.module))?;
        let head = Packet {
            base: self.base.clone(),
            center: (d.view.x, d.view.y),
            id: String::new(),
            title: String::new(),
        };
        write(self.folder.path(), "snapshot", &head, &m.draft()?, true)
    }
    fn finish(&mut self, id: String, outcome: &str) -> Result<()> {
        let p = self.folder.path();
        let reply = Packet {
            base: self.base.clone(),
            center: (0, 0),
            id,
            title: outcome.to_owned(),
        };
        write(p, &format!("decision-{}", reply.id), &reply, &[], true)?;
        fs::remove_file(p.join("proposal"))?;
        self.offer = None;
        Ok(())
    }
    pub fn decide(&mut self, d: &mut Document, accept: bool) -> Result<()> {
        let offer = self.offer.as_ref().context("No proposal")?;
        let id = offer.id.clone();
        if accept {
            ensure!(
                Base::new(d)? == self.base,
                "The map or locks changed. Request a fresh proposal."
            );
            let next = offer.map.checkpoint();
            next.check_disk(&d.root.join("modules").join(&d.module))?;
            d.edit_map(format!("Agent · {}", offer.title), move |m, _, _| {
                *m = next;
                Ok(())
            })?;
        }
        self.finish(id, if accept { "accepted" } else { "declined" })?;
        if accept {
            self.base = Base::new(d)?;
            self.publish(d)?;
        }
        Ok(())
    }
    pub fn tick(&mut self, d: &mut Document) -> Result<bool> {
        if self.poll.elapsed() < Duration::from_millis(200) || d.history.in_transaction() {
            return Ok(false);
        }
        self.poll = Instant::now();
        if self.heartbeat.elapsed() > Duration::from_secs(2) {
            self.pulse()?;
        }
        self.sync(d)
    }
    fn sync(&mut self, d: &mut Document) -> Result<bool> {
        let base = Base::new(d)?;
        ensure!(base.map == self.base.map, "Sharing stopped on map switch");
        let p = self.folder.path().join("proposal");
        if base != self.base {
            self.base = base;
            self.publish(d)?;
            if let Some(offer) = &self.offer {
                self.finish(offer.id.clone(), "stale")?;
                return Ok(true);
            }
        }
        if self.offer.is_some() || !p.try_exists()? {
            return Ok(false);
        }
        let (head, bytes) = read(&p)?;
        if head.base != self.base {
            self.finish(head.id, "stale")?;
            return Ok(false);
        }
        let mut map = d.saved_version()?.recover(&mut d.assets, &bytes)?;
        if let Some(plot) = d.view.plot {
            if map.check_plot(&mut d.assets, plot).is_err() {
                self.finish(head.id, "locked")?;
                return Ok(false);
            }
        }
        let changes = map.changes_since(d.map.as_mut().unwrap(), &mut d.assets)?;
        if changes.is_empty() || changes.iter().any(|c| d.view.locks.has(c.layer)) {
            self.finish(
                head.id,
                if changes.is_empty() {
                    "empty"
                } else {
                    "locked"
                },
            )?;
            return Ok(false);
        }
        self.offer = Some(Offer {
            title: head.title,
            id: head.id,
            map,
            changes,
        });
        Ok(true)
    }
}

pub(super) struct Client {
    dir: PathBuf,
    base: Base,
    pub before: Map,
    request: Option<String>,
}
impl Client {
    pub fn connect(d: &mut Document, name: &str) -> Result<Self> {
        ensure!(
            name.strip_prefix("live-")
                .is_some_and(|s| s.len() == 16 && s.bytes().all(|b| b.is_ascii_alphanumeric())),
            "Invalid session code"
        );
        let root = crate::scripts::Inbox::new(&d.root, &d.module)?.0;
        Self::open(d, root.join(name))
    }
    fn check(dir: &Path) -> Result<()> {
        ensure!(
            !dir.is_symlink()
                && dir
                    .join("active")
                    .metadata()
                    .and_then(|m| m.modified())
                    .ok()
                    .and_then(|t| t.elapsed().ok())
                    .is_some_and(|t| t.as_secs() < 30),
            "Session offline or expired"
        );
        Ok(())
    }
    fn open(d: &mut Document, dir: PathBuf) -> Result<Self> {
        Self::check(&dir)?;
        let (head, bytes) = read(&dir.join("snapshot"))?;
        ensure!(
            d.map.as_ref().is_none_or(|m| m.info.name == head.base.map),
            "This session is sharing another map"
        );
        d.load(&head.base.map)?;
        let m = d.map.as_ref().unwrap().recover(&mut d.assets, &bytes)?;
        let before = m.checkpoint();
        d.select(m, false);
        d.view.plot = head.base.plot;
        d.view.locks = Default::default();
        for l in &head.base.locks {
            d.view.locks.set(*l, true);
        }
        d.center(head.center.0, head.center.1);
        Ok(Self {
            dir,
            base: head.base,
            before,
            request: None,
        })
    }
    pub fn refresh(&self, d: &mut Document) -> Result<Self> {
        let mut next = Document::open(&d.root, &d.module)?;
        let client = Self::open(&mut next, self.dir.clone())?;
        d.select(next.map.take().unwrap(), false);
        d.assets = next.assets;
        d.view = next.view;
        d.maps = next.maps;
        Ok(client)
    }
    pub fn status(&self) -> Value {
        let state = if Self::check(&self.dir).is_err() {
            "offline".to_owned()
        } else if let Some(ref id) = self.request {
            read(&self.dir.join(format!("decision-{id}")))
                .ok()
                .filter(|(p, _)| &p.id == id)
                .map_or_else(|| "pending".to_owned(), |(p, _)| p.title)
        } else {
            "attached".to_owned()
        };
        json!({"base_revision":self.base.revision,"proposal":self.request,"state":state})
    }
    pub fn propose(&mut self, d: &mut Document, title: String) -> Result<Value> {
        Self::check(&self.dir)?;
        ensure!(
            !d.history.in_transaction(),
            "Commit the local transaction before submitting"
        );
        ensure!(
            title.len() <= 180 && !title.trim().is_empty() && !title.contains(char::is_control),
            "Use a short single-line title"
        );
        ensure!(
            read(&self.dir.join("snapshot"))?.0.base == self.base,
            "Stale map or locks. Reconnect before proposing"
        );
        let m = d.map.as_mut().context("No active map")?;
        ensure!(m.info.name == self.base.map, "Unexpected map");
        m.check_disk(&d.root.join("modules").join(&d.module))?;
        let changes = m.changes_since(&mut self.before, &mut d.assets)?;
        ensure!(!changes.is_empty(), "No changes to propose");
        let id = crate::guid()?
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect::<String>();
        let head = Packet {
            base: self.base.clone(),
            center: (d.view.x, d.view.y),
            id: id.clone(),
            title,
        };
        write(&self.dir, "proposal", &head, &m.draft()?, false)?;
        self.request = Some(id);
        Ok(json!({"attachment":self.status(),"changes":changes}))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn script(d: &mut Document, id: i32) -> Result<()> {
        Session::default().execute(
            d,
            serde_json::from_value(json!({"op":"set_script","id":id,"x":17,"y":32}))?,
        )?;
        Ok(())
    }
    fn installed(d: &mut Document) -> Result<Value> {
        Ok(Session::default().execute(
            d,
            serde_json::from_value(json!({"op":"inspect_region","x":17,"y":32}))?,
        )?["tiles"][0]["script"]["id"]
            .clone())
    }
    #[test]
    fn live_review_is_private_undoable_and_rechecks_locks_and_edits() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let data = temp.path().join("modules/Fixture/terrain");
        fs::create_dir_all(&data)?;
        fs::write(data.join("terrain.mes"), b"{0}{grass}")?;
        let open = || Document::open(temp.path(), "Fixture");
        let mut desktop = open()?;
        desktop.blank()?;
        desktop.map.as_mut().unwrap().set_start(64, 64)?;
        desktop.save(Some("Home"))?;
        script(&mut desktop, 190)?;
        let mut host = Host::create(&desktop, temp.path())?;
        let folder = host.folder.path().to_owned();
        let mut copy = open()?;
        let mut session = Session {
            attachment: Some(Client::open(&mut copy, folder.clone())?),
            ..Default::default()
        };
        assert_eq!(installed(&mut copy)?, 190);
        assert_eq!(
            session.execute(&mut copy, Command::ListChanges {})?,
            json!([])
        );
        assert!(session.execute(&mut copy, Command::SaveMap {}).is_err());
        let propose = || Command::ProposeChanges {
            title: "Tile trigger".into(),
        };
        let refresh = || Command::RefreshAttachment { discard: true };
        let status = |s: &Session| s.attachment.as_ref().unwrap().status()["state"].clone();
        assert!(session.execute(&mut copy, propose()).is_err());
        script(&mut copy, 121)?;
        session.execute(&mut copy, propose())?;
        assert!(session.execute(&mut copy, propose()).is_err());
        assert!(host.sync(&mut desktop)?);
        assert_eq!(installed(&mut desktop)?, 190);
        host.decide(&mut desktop, false)?;
        assert_eq!(status(&session), "declined");
        session.execute(&mut copy, propose())?;
        assert!(host.sync(&mut desktop)?);
        desktop.view.locks.set(Layer::Scripts, true);
        assert!(host.decide(&mut desktop, true).is_err());
        host.sync(&mut desktop)?;
        assert_eq!(status(&session), "stale");
        session.execute(&mut copy, refresh())?;
        assert!(script(&mut copy, 123).is_err());
        desktop.view.locks.set(Layer::Scripts, false);
        host.sync(&mut desktop)?;
        session.execute(&mut copy, refresh())?;
        script(&mut copy, 123)?;
        session.execute(&mut copy, propose())?;
        script(&mut desktop, 456)?;
        host.sync(&mut desktop)?;
        assert_eq!(status(&session), "stale");
        assert!(session.execute(&mut copy, propose()).is_err());
        session.execute(&mut copy, refresh())?;
        assert_eq!(installed(&mut copy)?, 456);
        script(&mut copy, 789)?;
        session.execute(&mut copy, propose())?;
        assert!(host.sync(&mut desktop)?);
        host.decide(&mut desktop, true)?;
        assert_eq!(status(&session), "accepted");
        assert_eq!(installed(&mut desktop)?, 789);
        desktop.undo()?;
        assert_eq!(installed(&mut desktop)?, 456);
        desktop.redo()?;
        assert_eq!(installed(&mut desktop)?, 789);
        drop(host);
        assert!(!folder.exists());
        assert_eq!(status(&session), "offline");
        Ok(())
    }
}
