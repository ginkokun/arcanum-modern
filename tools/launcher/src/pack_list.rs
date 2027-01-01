//! What the list of languages does besides choosing one: it updates and removes packs, asks for
//! newer ones, and takes them from ZIP files. An older window has a page for that instead.
use super::*;
use crate::text::megabytes;
use crate::View;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::SystemTime;

/// How much of a pack is there. The download counts, and the window looks.
#[derive(Clone, Debug, Default)]
pub struct Loading {
    done: Arc<AtomicU64>,
    total: Arc<AtomicU64>,
}

impl PartialEq for Loading {
    fn eq(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.done, &other.done)
    }
}

impl Loading {
    /// `total` is what the server says, or nothing. It is only shown.
    pub fn begin(&self, total: u64) {
        self.done.store(0, Ordering::Relaxed);
        self.total.store(total, Ordering::Relaxed);
    }

    pub fn add(&self, bytes: u64) {
        self.done.fetch_add(bytes, Ordering::Relaxed);
    }

    fn numbers(&self) -> (u64, u64) {
        (self.done.load(Ordering::Relaxed), self.total.load(Ordering::Relaxed))
    }

    pub fn percent(&self) -> i32 {
        let (done, total) = self.numbers();
        if total == 0 { 0 } else { (done.min(total) as f64 * 100.0 / total as f64) as i32 }
    }

    pub fn amount(&self, language: &str) -> Option<String> {
        let (done, total) = self.numbers();
        let size = |bytes| megabytes(language, bytes);
        match (done, total) {
            (0, _) => None,
            (_, 0) => Some(size(done)),
            _ => Some(localized(language, "%s sur %s", "%s of %s")
                .replacen("%s", &size(done.min(total)), 1)
                .replacen("%s", &size(total), 1)),
        }
    }
}

/// The ZIP files in the folder of the packs, while the player puts them there.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Zips {
    pub open: bool,
    pub files: Vec<ZipFile>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct ZipFile {
    pub name: String,
    /// Changes while the file is still being copied.
    stamp: (u64, Option<SystemTime>),
    pub check: ZipCheck,
}

#[derive(Clone, Debug, PartialEq)]
pub enum ZipCheck {
    /// Was there for the first time, or has changed.
    New,
    Waiting,
    Fits,
    /// The reason.
    No(String),
}

#[cfg(test)]
pub fn test_zips() -> Vec<ZipFile> {
    [("a.zip", ZipCheck::Fits), ("b.zip", ZipCheck::No("Not a language pack".into()))]
        .map(|(name, check)| ZipFile { name: name.into(), stamp: (0, None), check })
        .into()
}

#[derive(Debug, PartialEq)]
enum Job {
    Refresh,
    Update(String),
    /// Without choosing it, which the environment has done.
    Install(String),
    Remove(String),
    Import(String),
}

impl Job {
    fn loads(&self) -> bool {
        matches!(self, Self::Update(_) | Self::Install(_))
    }
}

/// What came of it: a name in front of the words, and the words.
struct Told {
    warning: bool,
    name: String,
    fr: &'static str,
    en: &'static str,
}

fn told(warning: bool, fr: &'static str, en: &'static str) -> Told {
    Told { warning, name: String::new(), fr, en }
}

impl PackPage {
    /// Only what a row in the list offers.
    fn job(&self, command: &str, zips: &Zips) -> Option<Job> {
        let row = |id: &str| self.picker_choices.iter().find(|row| row.id == id);
        if command == "pack:refresh" {
            return Some(Job::Refresh);
        }
        if let Some(id) = command.strip_prefix("pick:install:") {
            return row(id).filter(|row| row.command() == command).map(|_| Job::Install(id.into()));
        }
        let (kind, value) = command.strip_prefix("pack:")?.split_once(':')?;
        match kind {
            "update" => row(value)?.update.as_ref().map(|_| Job::Update(value.into())),
            "remove" => row(value)?.version.as_ref().map(|_| Job::Remove(value.into())),
            "import" => {
                let name = String::from_utf8(hex::decode(value).ok()?).ok()?;
                let fits = |file: &ZipFile| file.name == name && file.check == ZipCheck::Fits;
                zips.files.iter().any(fits).then_some(Job::Import(name))
            }
            _ => None,
        }
    }
}

impl Store {
    /// Why a file cannot be installed, in a few words. The same checks as when it is.
    pub(super) fn check_zip(&self, name: &str, language: &str) -> (ZipCheck, Option<anyhow::Error>) {
        let tr = |fr: &str, en: &str| ZipCheck::No(localized(language, fr, en));
        let unpacked = regular(&self.dir.join(name), PACK_LIMIT).and_then(|data| self.unpack(&data));
        let (_stage, hash, pack) = match unpacked {
            Ok(unpacked) => unpacked,
            Err(e) => {
                // The disk can be full, or the file locked. That says nothing about the pack.
                let disk = e.downcast_ref::<io::Error>().is_some_and(|e| {
                    !matches!(e.kind(), io::ErrorKind::InvalidData | io::ErrorKind::InvalidInput | io::ErrorKind::UnexpectedEof | io::ErrorKind::Other)
                });
                let check = if disk { tr("Échec", "Failed") } else { tr("Pas un pack de langue", "Not a language pack") };
                return (check, Some(e));
            }
        };
        if let Err(e) = self.compatible(&pack.meta) {
            return (ZipCheck::No(self.misfit(&pack.meta, language)), Some(e));
        }
        if let Err(e) = self.published(&pack.meta, &hash, None) {
            return (tr("Différent du pack publié", "Not the published pack"), Some(e));
        }
        let check = match self.local(&pack.meta.locale) {
            Ok(current) if newer(&pack.meta.version, &current.meta.version) => {
                tr("Plus ancien que l’actuel", "Older than installed")
            }
            Ok(current) if current.meta == pack.meta && current.files == pack.files => {
                tr("Déjà installé", "Already installed")
            }
            // Something else has the place of this language.
            Err(_) if self.dir.join(&pack.meta.locale).symlink_metadata().is_ok() => tr("Indisponible", "Unavailable"),
            _ => ZipCheck::Fits,
        };
        (check, None)
    }
}

impl View {
    fn watches_zips(&self) -> bool {
        self.zips.open && self.pack.picker_open && !self.pack.working
    }
}

impl App {
    pub fn list_command(self: &Arc<Self>, command: &str) {
        self.list_command_with_store(command, Store::open);
    }

    pub(super) fn list_command_with_store(
        self: &Arc<Self>,
        command: &str,
        open_store: impl FnOnce(&Path, &str) -> Result<Store> + Send + 'static,
    ) {
        let (mut start, mut folder) = (None, false);
        self.set(|v| {
            if !v.pack.picker_open || v.pack.working || !v.has_languages() || self.preview {
                return;
            }
            let asked = v.phase.offer().is_some();
            let page = &mut v.pack;
            let lang = page.language.clone();
            let tr = |fr: &str, en: &str| localized(&lang, fr, en);
            if command == "zip-folder" {
                v.zips.open = true;
                page.note = (false, tr(
                    "Placez le fichier dans le dossier : il apparaît ici.",
                    "Put the file in the opened folder: it appears here.",
                ));
                folder = true;
                return;
            }
            let Some(job) = page.job(command, &v.zips) else {
                page.note = (true, tr("Liste modifiée, choisissez à nouveau.", "List changed. Please select again."));
                return;
            };
            page.working = true;
            page.job = job != Job::Refresh;
            page.note = (false, tr("Vérification des langues…", "Checking languages…"));
            if let Job::Update(id) | Job::Install(id) = &job {
                // The field of the language shows it, and can cancel it.
                page.picker_open = false;
                page.picker_pending = true;
                page.picker_coming = page.picker_choices.iter().find(|row| row.id == *id).map_or_else(|| id.clone(), |row| row.title.clone());
                page.picker_status = tr("Téléchargement de la langue…", "Downloading language…");
                page.note = Default::default();
                v.zips = Zips::default();
                v.pack_update = None;
                self.begin_language_download();
            }
            start = Some((job, page.clone(), v.installed.clone(), asked));
        });
        if folder {
            self.open_zip_folder();
        }
        let Some((job, page, engine, asked)) = start else { return };
        let app = self.clone();
        std::thread::spawn(move || app.serve_list(job, page, &engine, asked, open_store));
    }

    fn serve_list(
        &self,
        job: Job,
        mut page: PackPage,
        engine: &str,
        asked: bool,
        open_store: impl FnOnce(&Path, &str) -> Result<Store>,
    ) {
        if page.job {
            self.wait_for_turn();
        }
        let result = open_store(&self.root, engine).and_then(|mut store| {
            if let Some(source) = self.source.get() {
                store.catalogue_url = Some(source.catalogue.clone());
            }
            let result = self.carry_out_job(&mut store, &job);
            // What was changed is read again from the disk.
            store.cache();
            page.language = if asked { self.language.clone() } else { store.load_labels() };
            page.update_picker(&store, true);
            if asked {
                page.picker_choices.pop();
            }
            result
        });
        let tr = |fr: &str, en: &str| localized(&page.language, fr, en);
        let note = match result {
            Ok(told) => (told.warning, format!("{}{}", told.name, tr(told.fr, told.en))),
            Err(_) if job.loads() && self.language_download_cancelled() => {
                (false, tr("Téléchargement annulé", "Language change cancelled"))
            }
            Err(e) => {
                self.record(format!("language pack: {e:#}"));
                (true, format!("{}: {e:#}", tr("Échec", "Failed")))
            }
        };
        page.picker_pending = false;
        page.picker_coming.clear();
        page.working = false;
        page.job = false;
        self.set(|v| {
            v.loading = None;
            // The list can be closed meanwhile. What went wrong is then told below Play.
            page.picker_open = v.pack.picker_open;
            page.picker_status = if !page.picker_open && (job.loads() || note.0) { note.1.clone() } else { String::new() };
            page.note = if page.picker_open { note } else { Default::default() };
            if let Job::Remove(id) = &job {
                // It does not come with the patch any more, unless it is chosen again.
                if v.patch_language.as_ref().is_some_and(|l| l.id == *id) {
                    v.patch_language = None;
                }
            }
            // Another pack may fit now, or is there already.
            v.zips.files.iter_mut().for_each(|file| file.check = ZipCheck::New);
            v.pack = page;
        });
    }

    fn carry_out_job(&self, store: &mut Store, job: &Job) -> Result<Told> {
        if game_running(&self.root) {
            return Ok(told(true, "Modification indisponible", "Changes unavailable"));
        }
        match job {
            Job::Refresh => store.refresh(10, &|| self.stopped())?,
            Job::Remove(id) => {
                if store.local(id).is_err() {
                    return Ok(told(true, "Aucun pack à retirer", "No installed pack"));
                }
                store.remove(id)?;
            }
            Job::Import(name) => {
                let data = regular(&store.dir.join(name), PACK_LIMIT)?;
                store.install(&data, None)?;
                return Ok(told(
                    false,
                    "Importé. Choisissez la langue pour l’activer.",
                    "Imported. Select the language to activate it.",
                ));
            }
            Job::Update(id) | Job::Install(id) => {
                self.set(|v| v.loading = Some(store.loading.clone()));
                let (stage, meta) = store.stage_download(id, &|| self.game_language_cancelled(), || {})?;
                // From here on it is too late to cancel.
                ensure!(self.begin_game_language_selection(), "cancelled");
                let name = format!("{} {} · ", meta.name, meta.version);
                store.publish_install(stage, meta)?;
                return Ok(Told { warning: false, name, fr: "Installé", en: "Installed" });
            }
        }
        Ok(told(false, "Terminé", "Done"))
    }

    /// The list, before anybody opens it. All installed packs are read for it.
    pub fn prepare_list(&self) {
        let v = self.snapshot();
        if self.preview || v.pack.working || !v.pack.picker_choices.is_empty() {
            return;
        }
        let Ok(mut store) = Store::open(&self.root, &v.installed) else { return };
        store.cache();
        let mut page = v.pack;
        page.update_picker(&store, true);
        self.set(|v| {
            // The player can be faster.
            if !v.pack.working && v.pack.picker_choices.is_empty() && v.pack.language == page.language {
                v.pack.picker_choices = page.picker_choices;
                v.pack.picker_selected = page.picker_selected;
                v.pack.picker_problem = page.picker_problem;
            }
        });
    }

    fn open_zip_folder(self: &Arc<Self>) {
        let app = self.clone();
        std::thread::spawn(move || {
            let opened = directory(&app.root, "modern-ui/language-packs").and_then(|dir| {
                crate::mkdir(&dir)?;
                let dir = std::path::absolute(dir)?;
                ensure!(!cfg!(test) && crate::platform::open_url(dir.to_str().context("folder name")?), "no program opens folders");
                Ok(())
            });
            if let Err(e) = opened {
                app.record(format!("language pack folder: {e:#}"));
                app.set(|v| {
                    if v.zips.open && v.pack.picker_open && !v.pack.working {
                        v.pack.note = (false, localized(
                            &v.pack.language,
                            "Import ZIP : déposez le fichier dans modern-ui/language-packs/",
                            "ZIP import: place the file in modern-ui/language-packs/",
                        ));
                    }
                });
            }
        });
    }

    /// Looks for ZIP files while the list asks for them, and checks each one once.
    pub fn serve_zips(&self) {
        loop {
            let view = self.state.lock().unwrap();
            drop(self.changed.wait_while(view, |v| !self.stopped() && !v.watches_zips()).unwrap());
            if self.stopped() {
                return;
            }
            self.look_at_zips();
            let view = self.state.lock().unwrap();
            drop(self.changed.wait_timeout_while(view, Duration::from_secs(1), |v| !self.stopped() && v.watches_zips()).unwrap());
        }
    }

    pub(super) fn look_at_zips(&self) {
        let dir = self.root.join("modern-ui/language-packs");
        let found: Vec<_> = names(&dir)
            .into_iter()
            .filter(|name| name.to_ascii_lowercase().ends_with(".zip") && !name.contains(['\r', '\n']))
            .filter_map(|name| {
                let info = dir.join(&name).symlink_metadata().ok()?;
                Some((name, (info.len(), info.modified().ok())))
            })
            .collect();
        let mut next = None;
        self.set(|v| {
            if !v.watches_zips() {
                return;
            }
            let before = std::mem::take(&mut v.zips.files);
            v.zips.files = found
                .into_iter()
                .map(|(name, stamp)| {
                    let known = before.iter().find(|file| file.name == name && file.stamp == stamp);
                    // It has stayed the same since the last look, so it is complete.
                    let check = known.map_or(ZipCheck::New, |file| match &file.check {
                        ZipCheck::New => ZipCheck::Waiting,
                        check => check.clone(),
                    });
                    ZipFile { name, stamp, check }
                })
                .collect();
            next = v.zips.files.iter().find(|file| file.check == ZipCheck::Waiting).cloned();
            v.checks_zip = next.is_some();
        });
        let Some(file) = next else { return };
        let v = self.snapshot();
        let (check, reason) = match Store::open(&self.root, &v.installed) {
            Ok(store) => store.check_zip(&file.name, &v.pack.language),
            Err(e) => (ZipCheck::No(localized(&v.pack.language, "Échec", "Failed")), Some(e)),
        };
        if let Some(e) = reason {
            self.log(format!("language pack {}: {e:#}", file.name));
        }
        self.set(|v| {
            v.checks_zip = false;
            if let Some(known) = v.zips.files.iter_mut().find(|known| **known == file) {
                known.check = check;
            }
        });
    }

    /// The game can take the place of the launcher, and a half unpacked file would stay behind.
    pub fn leave_zips(&self) {
        self.set(|v| v.zips = Zips::default());
        let view = self.state.lock().unwrap();
        drop(self.changed.wait_timeout_while(view, Duration::from_secs(10), |v| v.checks_zip).unwrap());
    }
}
