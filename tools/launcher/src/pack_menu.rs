use super::*;
use crate::text::megabytes;
use crate::{Patch, View};
use std::sync::atomic::Ordering;

const PENDING: u8 = 0;
const CANCELLED: u8 = 1;
const SELECTING: u8 = 2;

/// A language that is installed together with the patch: without it, its pack does not fit.
#[derive(Clone, Debug, PartialEq)]
pub struct PatchLanguage {
    pub id: String,
    pub name: String,
    /// What it adds to the download, if that is known.
    pub size: Option<u64>,
    /// Chosen in the list, which says why it does not fit yet. Otherwise it is the language of
    /// the system.
    pub picked: Option<String>,
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct LanguageChoice {
    pub id: String,
    pub title: String,
    pub state: String,
    pub download: bool,
    /// Of the installed pack.
    pub version: Option<String>,
    /// The version that can replace it.
    pub update: Option<String>,
    pub unavailable: Option<String>,
    patch: Option<PatchLanguage>,
    /// The environment has chosen, so the pack is only installed.
    only_install: bool,
}

impl LanguageChoice {
    pub fn command(&self) -> String {
        if self.id.is_empty() {
            "language".into()
        } else {
            let kind = if self.patch.is_some() { "patch" } else if self.unavailable.is_some() { "info" } else if self.only_install { "install" } else if self.download { "download" } else { "local" };
            format!("pick:{kind}:{}", self.id)
        }
    }

    /// An older window sends no "pick:patch:". It takes such a row for an explanation.
    pub fn forget_patch(&mut self) {
        self.patch = None;
    }

    /// The installed version does not fit, and the next one does.
    pub fn outdated(&self) -> bool {
        self.update.is_some() && self.unavailable.is_some()
    }

    /// The row that leads to the page of an older window.
    pub fn manages(&self) -> bool {
        self.id.is_empty()
    }

    fn answers(&self, command: &str) -> bool {
        self.command() == command || (self.patch.is_some() && command == format!("pick:info:{}", self.id))
    }
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct PackPage {
    pub open: bool,
    pub working: bool,
    /// Packs are changed, not only listed.
    pub job: bool,
    pub confirm: bool,
    pub index: usize,
    pub id: String,
    pub command: String,
    pub text: String,
    pub action: String,
    pub language: String,
    pub picker_open: bool,
    pub picker_pending: bool,
    pub picker_choices: Vec<LanguageChoice>,
    pub picker_title: String,
    /// The language in use, without the caption.
    pub picker_name: String,
    /// The environment decides, not the player.
    pub picker_fixed: bool,
    pub picker_status: String,
    pub picker_selected: String,
    /// Why the language is not the one that was saved.
    pub(super) picker_problem: String,
    /// The language that is on its way.
    pub picker_coming: String,
    /// The line in the list: what goes on, what came of it, or what to do. True for a warning.
    pub note: (bool, String),
}

#[derive(Clone, Default)]
pub(super) struct Entry {
    pub(super) id: String,
    title: String,
    pub(super) detail: String,
    action: String,
    pub command: &'static str,
}

impl Store {
    pub(super) fn options(&self) -> Vec<Entry> {
        let lang = self.language();
        let tr = |fr: &str, en: &str| localized(&lang, fr, en);
        let select = tr("Choisir", "Select");
        let mut options = Vec::new();
        let files = names(&self.dir);
        let mut seen = std::collections::HashSet::new();
        let published = self.catalogue.packs.iter().map(|p| &p.meta.locale)
            .filter(move |id| seen.insert(*id));
        let local = files
            .iter()
            .filter(|id| valid_locale(id) && self.releases(id).next().is_none());
        for id in published.chain(local) {
            if id == "fr" && self.edition == "fr" && !self.dir.join(id).exists()
                && self.catalogue.packs.iter().any(|p| p.meta.locale != "fr")
            {
                continue;
            }
            let mut item = Entry {
                id: id.clone(),
                title: id.clone(),
                ..Entry::default()
            };
            let installed = self.local(id);
            let mut installed_problem = None;
            if let Ok(pack) = &installed {
                item.title = pack.meta.name.clone();
                item.detail = format!("{} {}", tr("Installé", "Installed"), pack.meta.version);
                if let Err(e) = self.compatible(&pack.meta) {
                    let reason = e.to_string();
                    item.detail += &format!(" · {reason}");
                    installed_problem = Some(reason);
                } else {
                    item.action = select.clone();
                    item.command = "select";
                }
            } else if !installed.as_ref().is_err_and(|e| {
                e.downcast_ref::<io::Error>()
                    .is_some_and(|e| e.kind() == io::ErrorKind::NotFound)
            }) && self.dir.join(id).exists()
            {
                item.detail = tr("Pack invalide", "Invalid pack");
            }
            if let Some((p, requirements)) = self.release_choice(id) {
                item.title = p.meta.name.clone();
                if !item.detail.is_empty() {
                    item.detail += " · ";
                }
                item.detail += &format!("{} {}", tr("Disponible", "Available"), p.meta.version);
                if let Err(e) = requirements {
                    let reason = e.to_string();
                    if installed_problem.as_deref() != Some(&reason) {
                        item.detail += &format!(" · {reason}");
                    }
                } else if let Ok(pack) = installed {
                    if newer(&pack.meta.version, &p.meta.version) {
                        // Keep the installed version selectable offline.
                        if item.command == "select" {
                            options.push(item.clone());
                        }
                        item.action = tr("Mettre à jour", "Update");
                        item.command = "download";
                    }
                } else {
                    item.action = tr("Installer", "Install");
                    item.command = "download";
                }
            }
            options.push(item);
        }
        for file in files {
            if file.to_ascii_lowercase().ends_with(".zip") && !file.contains(['\r', '\n']) {
                options.push(Entry {
                    id: file.clone(),
                    title: file,
                    detail: tr("Archive locale", "Local archive"),
                    action: tr("Importer", "Import"),
                    command: "import",
                });
            }
        }
        options
    }
}

impl App {
    pub fn pack_command(self: &Arc<Self>, cmd: &str) {
        // The UI can open Languages just as startup finishes. Claim the
        // worker in the same critical section that checks readiness.
        let mut start = None;
        self.set(|view| {
            let page = &mut view.pack;
            if page.working {
                return;
            }
            if cmd == "close" {
                page.open = false;
                page.picker_open = false;
                page.confirm = false;
                return;
            }
            if view.phase.has_offer() || view.phase.fatal() {
                return;
            }
            page.open = true;
            page.picker_open = false;
            if !view.ready && !self.preview {
                return;
            }
            page.working = true;
            page.job = matches!(cmd, "apply" | "remove");
            page.action.clear();
            if cmd == "open" {
                page.index = 0;
            }
            let lang = if page.language.is_empty() {
                &self.language
            } else {
                &page.language
            };
            page.text = localized(lang, "Vérification des langues…", "Checking languages…");
            start = Some((page.clone(), view.installed.clone()));
        });
        let Some((mut page, engine)) = start else {
            return;
        };
        let app = self.clone();
        let command = cmd.to_owned();
        std::thread::spawn(move || {
            if page.job {
                app.wait_for_turn();
            }
            match Store::open(&app.root, &engine) {
                Ok(mut store) => {
                    store.catalogue_url = app.source.get().map(|source| source.catalogue.clone());
                    page.render(&app, &mut store, &command)
                }
                Err(err) => page.text = err.to_string(),
            }
            // The next list looks again.
            page.picker_choices.clear();
            page.working = false;
            page.job = false;
            app.set(|v| v.pack = page);
        });
    }
}

impl PackPage {
    fn render(&mut self, app: &App, s: &mut Store, cmd: &str) {
        s.cache();
        let lang = s.load_labels();
        let mut options = s.options();
        let len = options.len();
        self.index = match cmd {
            "next" => self.index + 1,
            "previous" => self.index + len - 1,
            _ => self.index,
        } % len;
        let item = &options[self.index];
        let mut status = String::new();
        let confirmed = std::mem::take(&mut self.confirm);
        if !matches!(cmd, "open" | "next" | "previous")
            && (self.id != item.id || self.command != item.command)
        {
            status = localized(
                &lang,
                "Liste modifiée, choisissez à nouveau.",
                "List changed. Please select again.",
            );
        } else if matches!(cmd, "apply" | "remove" | "refresh") {
            s.checked = None;
            status = if app.preview || game_running(&s.root) {
                localized(&lang, "Modification indisponible", "Changes unavailable")
            } else {
                self.language = lang.clone();
                self.change(s, item, cmd, confirmed)
                    .unwrap_or_else(|e| {
                        app.record(format!("language pack: {e:#}"));
                        format!("{}: {e:#}", localized(&lang, "Échec", "Failed"))
                    })
            };
            s.cache();
            s.load_labels();
            let updated = s.options();
            self.index = updated
                .iter()
                .position(|o| o.id == item.id)
                .unwrap_or_default();
            options = updated;
        }
        let item = &options[self.index];
        self.id = item.id.clone();
        self.command = item.command.to_owned();
        self.language = s.language();
        self.update_picker(s, false);
        self.action = if item.command == "select" {
            localized(&lang, "Installé", "Installed")
        } else if item.action.is_empty() {
            localized(&lang, "Indisponible", "Unavailable")
        } else {
            item.action.clone()
        };
        let active = localized(&self.language, "Actif", "Active");
        let hint = localized(
            &self.language,
            "Import ZIP : déposez le fichier dans modern-ui/language-packs/",
            "ZIP import: place the file in modern-ui/language-packs/",
        );
        self.text = format!(
            "{} / {}    {}    ·    {active}: {}\r\n{}\r\n{hint}\r\n{status}",
            self.index + 1,
            options.len(),
            item.title,
            self.language,
            item.detail
        );
    }

    fn change(
        &mut self,
        s: &mut Store,
        item: &Entry,
        cmd: &str,
        confirmed: bool,
    ) -> Result<String> {
        let tr = |fr: &str, en: &str| localized(&self.language, fr, en);
        let id = &item.id;
        match cmd {
            "refresh" => s.refresh(10, &|| false)?,
            "remove" => {
                if s.local(id).is_err() {
                    return Ok(tr("Aucun pack à retirer", "No installed pack"));
                }
                if !confirmed {
                    self.confirm = true;
                    return Ok(tr(
                        "Cliquez à nouveau sur Retirer pour confirmer.",
                        "Click Remove again to confirm.",
                    ));
                }
                s.remove(id)?;
            }
            _ => {
                match item.command {
                    "select" => return Ok(tr("Déjà installé", "Already installed")),
                    "download" => s.download(id, &|| false)?,
                    "import" => {
                        let data = regular(&s.dir.join(id), PACK_LIMIT)?;
                        s.install(&data, None)?;
                        return Ok(tr(
                            "Importé. Choisissez la langue pour l’activer.",
                            "Imported. Select the language to activate it.",
                        ));
                    }
                    _ => return Ok(tr("Indisponible", "Unavailable")),
                }
            }
        }
        Ok(tr("Terminé", "Done"))
    }
}

impl PackPage {
    pub(super) fn update_picker(&mut self, store: &Store, with_choices: bool) {
        let lang = &self.language;
        let tr = |fr: &str, en: &str| localized(lang, fr, en);
        let requested = store.choice();
        let active = store.active();
        let base = if store.edition == "fr" { "Français" } else { "English" };
        let effective = match active.as_str() {
            "" => base.to_owned(),
            "legacy" => "Español".into(),
            id => store.local(id).map_or_else(
                |_| id.to_owned(),
                |pack| pack.meta.name.clone(),
            ),
        };
        let override_active = store.language_override.is_some();
        let local_spanish = !override_active && store.legacy_spanish_available();
        let saved_unavailable = !matches!(requested.as_str(), "auto" | "off")
            && active != requested;
        self.picker_selected = if override_active {
            String::new()
        } else {
            // Keep the shipped "off" token as an explicit return to the
            // original edition (not Automatic's legacy-Spanish fallback).
            match active.as_str() {
                "" => "off".into(),
                // The local Spanish choice uses the existing "auto" token,
                // never the managed catalogue row's "es" token.
                "legacy" if local_spanish => "auto".into(),
                "legacy" => String::new(),
                id => id.to_owned(),
            }
        };
        self.picker_problem = if override_active {
            tr(
                "ARCANUM_UI_LANGUAGE définit la langue.",
                "ARCANUM_UI_LANGUAGE controls the language.",
            )
        } else if saved_unavailable {
            let unavailable = tr("Langue enregistrée indisponible", "Saved language unavailable");
            format!("{requested}: {unavailable}")
        } else {
            String::new()
        };
        if self.picker_status.is_empty() && (with_choices || !override_active) {
            self.picker_status.clone_from(&self.picker_problem);
        }
        self.picker_name.clone_from(&effective);
        self.picker_fixed = override_active;
        let name = if override_active {
            format!("{effective} ({})", tr("Variable d’environnement", "Environment override"))
        } else {
            effective
        };
        self.picker_title = format!("{}: {}", tr("Langue du jeu", "Game language"), name);
        if !with_choices {
            return;
        }
        self.picker_choices.clear();
        // Nothing can be chosen then, and the packs can still be changed.
        let fixed = override_active.then(|| self.picker_problem.clone());
        self.picker_choices.push(LanguageChoice {
            id: "off".into(),
            title: base.into(),
            state: if self.picker_selected == "off" {
                tr("Sélectionné", "Selected")
            } else {
                tr("Version d’origine", "Original edition")
            },
            unavailable: fixed.clone(),
            ..Default::default()
        });
        if local_spanish {
            self.picker_choices.push(LanguageChoice {
                id: "auto".into(),
                title: tr("Espagnol (installation existante)", "Spanish (existing installation)"),
                state: if self.picker_selected == "auto" {
                    tr("Sélectionné", "Selected")
                } else {
                    tr("Installé", "Installed")
                },
                ..Default::default()
            });
        }
        for option in store.options() {
            if option.command == "import"
                || (option.id == store.edition
                    && option.command != "select"
                    && !store.dir.join(&option.id).exists())
                || self.picker_choices.iter().any(|entry| entry.id == option.id)
            {
                continue;
            }
            let (download, blocked) = match option.command {
                "select" => (false, None),
                "download" if !store.dir.join(&option.id).exists() => (true, None),
                "download" => (false, Some(tr(
                    "Le pack installé est invalide ou incompatible.",
                    "The installed pack is invalid or incompatible.",
                ))),
                _ => (false, Some(option.detail)),
            };
            let patch = blocked.as_ref().filter(|_| fixed.is_none()).and_then(|reason| {
                let (name, size) = store.with_patch(&option.id, &store.edition)?;
                Some(PatchLanguage { id: option.id.clone(), name, size, picked: Some(reason.clone()) })
            });
            let state = if option.id == self.picker_selected {
                tr("Sélectionné", "Selected")
            } else if download {
                let size = store.release_choice(&option.id).and_then(|(p, _)| pack_size(p));
                let size = size.map(|size| megabytes(lang, size) + " · ").unwrap_or_default();
                size + &tr("Télécharger", "Download")
            } else if blocked.is_some() {
                store.why_not(&option.id, lang)
            } else {
                tr("Installé", "Installed")
            };
            self.picker_choices.push(LanguageChoice {
                version: store.local(&option.id).ok().map(|pack| pack.meta.version.clone()),
                update: store.update_for(&option.id),
                id: option.id,
                title: option.title,
                state,
                download,
                unavailable: blocked.or(fixed.clone().filter(|_| !download)),
                patch,
                only_install: fixed.is_some(),
            });
        }
        self.picker_choices.push(LanguageChoice {
            title: tr("Gérer les langues…", "Manage languages…"),
            ..Default::default()
        });
    }
}

impl Store {
    fn is_for_another_edition(&self, locale: &str) -> bool {
        let local = self.local(locale).ok();
        let mut packs = self.releases(locale).map(|p| &p.meta).chain(local.iter().map(|p| &p.meta)).peekable();
        !self.edition.is_empty() && packs.peek().is_some() && !packs.any(|m| m.editions.contains(&self.edition))
    }

    /// The version that the list can put in the place of the installed one.
    fn update_for(&self, locale: &str) -> Option<String> {
        let current = self.local(locale).ok()?;
        let (next, requirements) = self.release_choice(locale)?;
        (requirements.is_ok() && newer(&current.meta.version, &next.meta.version)).then(|| next.meta.version.clone())
    }

    /// In a few words, why a language cannot be used.
    fn why_not(&self, locale: &str, language: &str) -> String {
        if self.is_for_another_edition(locale) {
            return localized(language, "Autre édition du jeu", "Not for this edition");
        }
        match self.local(locale) {
            Ok(pack) => self.misfit(&pack.meta, language),
            Err(_) if self.dir.join(locale).symlink_metadata().is_ok() => localized(language, "Pack invalide", "Invalid pack"),
            Err(_) => self.nearest_release(locale).map_or_else(
                || localized(language, "Indisponible", "Unavailable"),
                |p| self.misfit(&p.meta, language),
            ),
        }
    }

    /// The same conditions as in `compatible`, for a line of the list.
    pub(super) fn misfit(&self, m: &Meta, language: &str) -> String {
        let tr = |fr: &str, en: &str| localized(language, fr, en);
        if !self.edition.is_empty() && !m.editions.contains(&self.edition) {
            tr("Autre édition du jeu", "Not for this edition")
        } else if newer(&self.engine, &m.minimum) {
            tr("Renaissance %s requis", "Needs Renaissance %s").replacen("%s", &m.minimum, 1)
        } else if newer(&m.maximum, &self.engine) {
            tr("Trop ancien pour cette version", "Too old for this version")
        } else if self.edition.is_empty() {
            tr("Indisponible", "Unavailable")
        } else if m.uap == UAP && self.uap != UAP {
            tr("UAP 2.0.2 requis", "Needs UAP 2.0.2")
        } else if m.hotfix == HOTFIX && self.hotfix != HOTFIX {
            tr("Hotfixes 1.2.0 requis", "Needs Hotfixes 1.2.0")
        } else {
            tr("Indisponible", "Unavailable")
        }
    }
}

impl View {
    /// The list brings a language, which also answers the question about French.
    pub(super) fn language_comes(&self) -> bool {
        self.pack.picker_pending || self.pack.job
    }

    /// Whether the list can be used: after the start, and beside a question.
    pub(super) fn has_languages(&self) -> bool {
        let asked = self.question().is_some();
        (self.ready || asked) && (!self.phase.has_offer() || asked) && !self.phase.fatal()
    }
}

impl App {
    pub(super) fn game_language_cancelled(&self) -> bool {
        self.stopped() || self.language_selection.load(Ordering::Acquire) == CANCELLED
    }

    pub(super) fn begin_language_download(&self) {
        self.language_selection.store(PENDING, Ordering::Release);
    }

    /// Cancelled before it was too late.
    pub(super) fn language_download_cancelled(&self) -> bool {
        self.language_selection.load(Ordering::Acquire) != SELECTING && self.game_language_cancelled()
    }

    pub(super) fn begin_game_language_selection(&self) -> bool {
        self.language_selection
            .compare_exchange(PENDING, SELECTING, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
    }

    pub fn game_language_command(self: &Arc<Self>, command: &str) {
        self.game_language_command_with_store(command, Store::open);
    }

    pub(super) fn game_language_command_with_store(
        self: &Arc<Self>,
        command: &str,
        open_store: impl FnOnce(&Path, &str) -> Result<Store> + Send + 'static,
    ) {
        let (mut start, mut asked) = (None, false);
        let choice = command.strip_prefix("pick:").and_then(|s| s.split_once(':'));
        self.set(|v| {
            let page = &mut v.pack;
            if command == "cancel-picker" && page.picker_pending {
                if self.language_selection.compare_exchange(
                    PENDING, CANCELLED, Ordering::AcqRel, Ordering::Acquire,
                ).is_ok() {
                    page.picker_status = localized(
                        &page.language, "Annulation…", "Cancelling language change…",
                    );
                    v.loading = None;
                }
                return;
            }
            if command == "close-picker" && !page.picker_pending {
                page.picker_open = false;
                let note = std::mem::take(&mut page.note).1;
                // Play waits for what still goes on.
                page.picker_status = if page.working { note } else { String::new() };
                v.zips = Zips::default();
                return;
            }
            if page.working {
                return;
            }
            // Beside the question about a patch the list says which language comes with it.
            asked = v.question().is_some();
            if !v.has_languages() || self.preview {
                return;
            }
            let page = &mut v.pack;
            let mut coming = String::new();
            if choice.is_some() {
                let Some(row) = page.picker_open.then(|| page.picker_choices.iter().find(|row| row.answers(command))).flatten() else {
                    return;
                };
                if let Some(reason) = row.unavailable.clone() {
                    // This is an explanation, not a selection or download. The card of a patch
                    // that can bring the language has its own words, unless it tells of a failure.
                    let no_patch = matches!(v.patch, Patch::Unavailable(_) | Patch::Installed(_));
                    // An older window has no such card, and asks for the explanation.
                    let card = command.starts_with("pick:patch:") && (asked || !no_patch);
                    let patch = row.patch.clone().filter(|_| card);
                    let card = patch.is_some() && v.phase != Phase::PreparationFailed;
                    page.picker_open = false;
                    page.note = Default::default();
                    page.picker_status = if card { String::new() } else { reason };
                    v.patch_language = patch;
                    v.zips = Zips::default();
                    return;
                }
                coming.clone_from(&row.title);
            } else if command != "game-language" {
                return;
            }
            v.zips = Zips::default();
            page.note = Default::default();
            page.picker_coming = coming;
            page.open = false;
            page.confirm = false;
            page.picker_open = choice.is_none();
            page.picker_pending = choice.is_some();
            if choice.is_some() {
                v.pack_update = None;
                v.patch_language = None;
            }
            if choice.is_none() && !page.picker_choices.is_empty() {
                // It was prepared, or used before. Every choice is checked again.
                if asked {
                    page.picker_choices.retain(|row| !row.manages());
                }
                page.picker_status.clone_from(&page.picker_problem);
                return;
            }
            page.working = true;
            page.job = matches!(choice, Some(("download", _)));
            page.picker_status = localized(
                &page.language, "Vérification des langues…", "Checking languages…",
            );
            if let Some(("download", _)) = choice {
                page.picker_status = localized(
                    &page.language, "Téléchargement de la langue…", "Downloading language…",
                );
            }
            self.language_selection.store(PENDING, Ordering::Release);
            start = Some((page.clone(), v.installed.clone()));
        });
        let Some((page, engine)) = start else { return; };
        let app = self.clone();
        let choice = choice.map(|(kind, id)| (kind == "download", id.to_owned()));
        std::thread::spawn(move || app.serve_picker(page, &engine, choice, asked, open_store));
    }

    /// `choice`: whether it may be downloaded, and the language. `asked`: a question is open, and
    /// keeps its words.
    fn serve_picker(
        &self,
        mut page: PackPage,
        engine: &str,
        choice: Option<(bool, String)>,
        asked: bool,
        open_store: impl FnOnce(&Path, &str) -> Result<Store>,
    ) {
        let opening = choice.is_none();
        if page.job {
            self.wait_for_turn();
        }
        match open_store(&self.root, engine) {
            Ok(mut store) => {
                let cancelled = || self.game_language_cancelled();
                if matches!(choice, Some((true, _))) {
                    self.set(|v| v.loading = Some(store.loading.clone()));
                }
                let result = choice.map(|(download, id)| {
                    let result = store.choose_game_language(&id, download, &cancelled, || {
                        self.begin_game_language_selection()
                    });
                    if result.is_ok() && id == "es" && store.legacy_marker {
                        if let Err(e) = store.migrate_spanish(&|| self.stopped()) {
                            self.record(format!("Spanish cleanup: {e:#}"));
                        }
                    }
                    result
                });
                store.cache();
                // A choice also answers the question about French.
                let asked = asked && (store.choice() == "auto" || !self.drop_french_question());
                if !asked {
                    page.language = store.load_labels();
                } else if page.language.is_empty() {
                    page.language = self.language.clone();
                }
                page.picker_status = match result {
                    None => String::new(),
                    Some(Ok(())) => localized(&page.language, "Langue sélectionnée", "Language selected"),
                    Some(Err(_)) if self.language_download_cancelled() => {
                        localized(&page.language, "Téléchargement annulé", "Language change cancelled")
                    }
                    Some(Err(e)) => {
                        self.record(format!("language choice: {e:#}"));
                        self.miss_patch_language()
                            .unwrap_or_else(|| format!("{}: {e:#}", localized(&page.language, "Échec", "Language change failed")))
                    }
                };
                page.update_picker(&store, true);
                if asked {
                    // The languages have their own page, which comes after the answer.
                    page.picker_choices.pop();
                }
            }
            Err(e) => {
                page.picker_open = false;
                page.picker_choices.clear();
                page.picker_status = self.miss_patch_language().unwrap_or_else(|| e.to_string());
            }
        }
        self.finish_game_language_picker(page, opening);
    }

    /// False, if it is not asked.
    fn drop_french_question(&self) -> bool {
        let mut dropped = false;
        self.set(|v| {
            dropped = v.phase == Phase::OfferFrenchPack;
            if dropped {
                v.phase = Phase::Skipped;
            }
        });
        dropped
    }

    /// The language that was agreed to with the patch, which is there now. False, if there is none.
    pub fn install_patch_language(&self) -> bool {
        let mut start = None;
        self.set(|v| {
            let Some(language) = &v.patch_language else { return };
            let page = &mut v.pack;
            page.open = false;
            page.confirm = false;
            page.picker_open = false;
            page.picker_choices.clear();
            page.picker_status.clear();
            page.picker_pending = true;
            page.picker_coming.clone_from(&language.name);
            page.working = true;
            page.job = true;
            v.pack_update = None;
            v.percent = 0;
            self.language_selection.store(PENDING, Ordering::Release);
            start = Some((page.clone(), v.installed.clone(), language.id.clone()));
        });
        let Some((page, engine, id)) = start else { return false };
        self.serve_picker(page, &engine, Some((true, id)), false, Store::open);
        self.set(|v| v.patch_language = None);
        true
    }

    /// The patch stays without the language that was to come with it. The lines below Play tell
    /// so, and nothing has to be said beside them.
    fn miss_patch_language(&self) -> Option<String> {
        let name = self.snapshot().coming_language()?.name.clone();
        self.set(|v| v.pack_update = Some(PackUpdate::NotInstalled(name)));
        Some(String::new())
    }

    pub(super) fn finish_game_language_picker(&self, mut page: PackPage, opening: bool) {
        page.picker_pending = false;
        page.picker_coming.clear();
        page.working = false;
        page.job = false;
        self.set(|v| {
            v.loading = None;
            // Escape or an outside click can dismiss the list while its
            // worker is validating packs. Do not reopen from its snapshot.
            if opening && !v.pack.picker_open {
                page.picker_open = false;
                page.picker_status.clear();
            }
            v.pack = page;
        });
    }
}
