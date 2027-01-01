use super::*;
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::Write,
    time::{Duration, Instant},
};

const INTERVAL: Duration = Duration::from_secs(12);

#[derive(Default)]
pub(super) struct Copies {
    dir: Option<PathBuf>,
    session: String,
    files: BTreeMap<String, PathBuf>,
    previous: Vec<(String, PathBuf)>,
    next: Option<Instant>,
    error: String,
}

impl Copies {
    pub fn discard_session(&mut self) {
        for path in self.files.values() {
            let _ = fs::remove_file(path);
        }
        *self = Self::default();
    }
    pub fn showing(&self) -> bool {
        !self.previous.is_empty()
    }
    fn open(&mut self, prefs: &Path, d: &Document) -> Result<()> {
        let project = d.root.canonicalize()?.join("modules").join(&d.module);
        let key = format!(
            "{:x}",
            Sha256::digest(project.as_os_str().as_encoded_bytes())
        );
        let dir = prefs.with_file_name("recovery").join(key);
        fs::create_dir_all(&dir)?;
        let mut previous = Vec::new();
        for entry in fs::read_dir(&dir)? {
            let e = entry?;
            if !e.file_type()?.is_file() {
                continue;
            }
            let file = e.file_name();
            if let Some((_, name)) = file
                .to_str()
                .and_then(|s| s.strip_suffix(".draft"))
                .and_then(|s| s.split_once('-'))
            {
                if map::valid_name(name) {
                    previous.push((name.to_owned(), e.path()));
                }
            }
        }
        previous.sort_by_key(|(_, p)| p.metadata().and_then(|m| m.modified()).ok());
        self.previous = previous;
        self.session = format!("{:032x}", u128::from_le_bytes(crate::guid()?));
        self.dir = Some(dir);
        Ok(())
    }
    fn forget(&mut self, name: &str) {
        if let Some(p) = self.files.remove(name) {
            let _ = fs::remove_file(p);
        }
    }
    fn save(&mut self, map: &map::Map) -> Result<()> {
        let name = &map.info.name;
        if !map.has_edits() {
            self.forget(name);
            return Ok(());
        }
        let dir = self.dir.as_ref().context("No recovery folder")?;
        let path = dir.join(format!("{}-{name}.draft", self.session));
        let data = map.draft()?;
        if fs::read(&path).is_ok_and(|bytes| bytes == data) {
            return Ok(());
        }
        let mut file = tempfile::NamedTempFile::new_in(dir)?;
        file.write_all(&data)?;
        file.as_file().sync_all()?;
        file.persist(&path)?;
        self.files.insert(name.clone(), path);
        Ok(())
    }
}
impl Workspace {
    pub(in super::super) fn end_session(&mut self) {
        self.drafts.discard_session();
    }
    pub(in super::super) fn forget_draft(&mut self, name: &str) {
        self.drafts.forget(name);
    }
}
impl Editor {
    pub(super) fn recovery_tick(&mut self, ctx: &Ctx) {
        let s = &mut self.studio;
        let Some(prefs) = &s.path else {
            return;
        };
        if self.d.module.is_empty() {
            return;
        }
        let now = Instant::now();
        if s.drafts.next.is_some_and(|t| t > now) {
            return;
        }
        s.drafts.next = Some(now + INTERVAL);
        ctx.request_repaint_after(INTERVAL);
        let mut sync = || -> Result<()> {
            if s.drafts.dir.is_none() {
                s.drafts.open(prefs, &self.d)?;
                return Ok(());
            }
            if !self.d.history.in_transaction() {
                if let Some(m) = &self.d.map {
                    s.drafts.save(m)?;
                }
            }
            for tab in s.tabs.values() {
                s.drafts.save(&tab.map)?;
            }
            Ok(())
        };
        if let Err(e) = sync() {
            self.status = format!("Recovery copy failed: {e:#}");
        }
    }
    fn restore_copy(&mut self, name: &str, path: &Path) -> Result<()> {
        let bytes = fs::read(path)?;
        if self.d.map.as_ref().is_none_or(|m| m.info.name != name) {
            ensure!(
                !self.d.untitled || !self.d.map.as_ref().is_some_and(map::Map::has_edits),
                "Save the untitled map first"
            );
            if name == "untitled" {
                ensure!(
                    !self.d.map.as_ref().is_some_and(map::Map::has_edits),
                    "Save or reopen the current map first"
                );
                self.d.blank()?;
            } else {
                self.switch_map(name)?;
            }
        }
        self.d.edit_map("Recover changes", |m, a, _| {
            *m = m.recover(a, &bytes)?;
            Ok(())
        })?;
        self.d.renderer = Default::default();
        self.d.center(self.d.view.x, self.d.view.y);
        self.dirty = true;
        self.studio.drafts.save(self.d.map.as_ref().unwrap())?;
        Ok(())
    }
    pub(super) fn recovery_dialog(&mut self, ctx: &Ctx) {
        let Some((name, path)) = self.studio.drafts.previous.last().cloned() else {
            return;
        };
        let action=egui::Modal::new(egui::Id::new("recover_map")).show(ctx,|ui|{
            ui.set_max_width(450.);
            ui.heading("Recover unsaved changes?");
            ui.label(format!("{}  /  {name}",self.d.module));
            ui.label("A recovery copy was found. Restore opens it as an unsaved edit. If another editor is running, choose Later.");
            if !self.studio.drafts.error.is_empty(){ui.colored_label(ui.visuals().error_fg_color,&self.studio.drafts.error);}
            ui.horizontal(|ui|{
                if ui.button("Restore").clicked(){1}
                else if ui.button("Later").clicked(){2}
                else if ui.button("Discard copy").clicked(){3}
                else{0}
            }).inner
        }).inner;
        if action == 0 {
            return;
        }
        let mut result = || -> Result<()> {
            if action == 1 {
                self.restore_copy(&name, &path)?;
            }
            if action != 2 {
                fs::remove_file(&path)?;
            }
            Ok(())
        };
        match result() {
            Ok(()) => {
                self.studio.drafts.previous.pop();
                self.studio.drafts.error.clear();
            }
            Err(e) => self.studio.drafts.error = format!("{e:#}"),
        }
    }
}
