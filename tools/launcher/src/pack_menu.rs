use super::*;
use std::sync::atomic::Ordering;

const PENDING: u8 = 0;
const CANCELLED: u8 = 1;
const SELECTING: u8 = 2;

#[derive(Clone, Debug, Default, PartialEq)]
pub struct LanguageChoice {
    pub id: String,
    pub title: String,
    pub download: bool,
    pub unavailable: bool,
    name: String,
}

impl LanguageChoice {
    pub fn command(&self) -> String {
        if self.unavailable {
            String::new()
        } else if self.id.is_empty() {
            "language".into()
        } else {
            format!("pick:{}:{}", if self.download { "download" } else { "local" }, self.id)
        }
    }
}


#[derive(Clone, Debug, Default, PartialEq)]
pub struct PackPage {
    pub open: bool,
    pub working: bool,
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
    pub picker_status: String,
    pub picker_selected: String,
    picker_generation: u64,
    picker_previous_kinds: Vec<(String, bool)>,
}

#[derive(Clone, Default)]
pub(super) struct Entry {
    id: String,
    title: String,
    detail: String,
    action: String,
    pub command: &'static str,
}

impl Store {
    pub(super) fn options(&self) -> Vec<Entry> {
        let lang = self.language();
        let tr = |fr: &str, en: &str| localized(&lang, fr, en);
        let select = tr("Choisir", "Select");
        let mut options = vec![
            Entry {
                id: "auto".into(),
                title: tr("Automatique", "Automatic"),
                detail: tr(
                    "Suit la langue du jeu installé.",
                    "Follow the installed game language.",
                ),
                action: select.clone(),
                command: "select",
            },
            Entry {
                id: "off".into(),
                title: tr("Désactivé", "Disabled"),
                detail: tr(
                    "Conserver les packs sur le disque.",
                    "Keep the packs on disk.",
                ),
                action: select.clone(),
                command: "select",
            },
        ];
        let files = names(&self.dir);
        let published = self.catalogue.packs.iter().map(|p| &p.meta.locale);
        let local = files
            .iter()
            .filter(|id| valid_locale(id) && self.release(id).is_none());
        for id in published.chain(local) {
            if id == "fr" && self.edition == "fr" && !self.dir.join(id).exists() {
                continue;
            }
            let mut item = Entry {
                id: id.clone(),
                title: id.clone(),
                ..Entry::default()
            };
            let installed = self.local(id);
            if let Ok(pack) = &installed {
                item.title = pack.meta.name.clone();
                item.detail = format!("{} {}", tr("Installé", "Installed"), pack.meta.version);
                if let Err(e) = self.compatible(&pack.meta) {
                    item.detail += &format!(" · {e}");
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
            if let Some(p) = self.release(id) {
                item.title = p.meta.name.clone();
                if !item.detail.is_empty() {
                    item.detail += " · ";
                }
                item.detail += &format!("{} {}", tr("Disponible", "Available"), p.meta.version);
                if let Err(e) = self.compatible(&p.meta) {
                    item.detail += &format!(" · {e}");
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
            match Store::open(&app.root, &engine) {
                Ok(mut store) => page.render(&app, &mut store, &command),
                Err(err) => page.text = err.to_string(),
            }
            page.working = false;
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
                self.change(app, s, item, cmd, confirmed)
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
        self.action = if item.action.is_empty() {
            "—".into()
        } else {
            item.action.clone()
        };
        let mode = if s.language_override.is_some() {
            LANGUAGE.into()
        } else {
            s.choice()
        };
        let active = localized(&self.language, "Actif", "Active");
        let hint = localized(
            &self.language,
            "Import ZIP : déposez le fichier dans modern-ui/language-packs/",
            "ZIP import: place the file in modern-ui/language-packs/",
        );
        self.text = format!(
            "{} / {}    {}    ·    {active}: {} ({mode})\r\n{}\r\n{hint}\r\n{status}",
            self.index + 1,
            options.len(),
            item.title,
            self.language,
            item.detail
        );
    }

    fn change(
        &mut self,
        app: &App,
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
                    "select" => s.select(id)?,
                    "download" => {
                        s.download(id, &|| false)?;
                        s.select(id)?;
                    }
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
                if id == "es" && s.legacy_marker {
                    if let Err(e) = s.migrate_spanish(&|| false) {
                        app.record(format!("Spanish cleanup: {e:#}"));
                    }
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
        self.picker_selected = requested.clone();
        let name = if store.language_override.is_some() {
            self.picker_selected.clear();
            tr("Variable d’environnement", "Environment override")
        } else {
            match requested.as_str() {
                "auto" => tr("Automatique", "Automatic"),
                "off" => tr("Désactivé", "Disabled"),
                other if store.active() == other => store.local(other).map_or_else(
                    |_| other.to_owned(),
                    |pack| pack.meta.name.clone(),
                ),
                other => {
                    let fallback = match store.language().as_str() {
                        "fr" => "Français",
                        "es" => "Español",
                        _ => "English",
                    };
                    self.picker_selected.clear();
                    if self.picker_status.is_empty() {
                        let unavailable = tr("Langue enregistrée indisponible", "Saved language unavailable");
                        self.picker_status = format!("{other}: {unavailable}");
                    }
                    format!("{fallback} ({})", tr("secours", "fallback"))
                }
            }
        };
        self.picker_title = format!("{}: {}", tr("Langue du jeu", "Game language"), name);
        if !with_choices {
            return;
        }
        self.picker_choices = vec![Self::manage_choice(&self.language)];
        if store.language_override.is_some() {
            self.picker_status = tr(
                "ARCANUM_UI_LANGUAGE définit la langue.",
                "ARCANUM_UI_LANGUAGE controls the language.",
            );
        } else {
            for option in store.options() {
                let download = match option.command {
                    "select" => false,
                    "download" if !store.dir.join(&option.id).exists() => true,
                    _ => continue,
                };
                if self.picker_choices.iter().any(|entry| entry.id == option.id) {
                    continue;
                }
                let name = option.title;
                let title = if download {
                    format!("{name} · {}", tr("Télécharger et choisir", "Download & select"))
                } else {
                    name.clone()
                };
                self.picker_choices.push(LanguageChoice {
                    id: option.id, name, title, download, unavailable: false,
                });
            }
        }
    }

    fn manage_choice(language: &str) -> LanguageChoice {
        LanguageChoice {
            title: localized(language, "Gérer les langues…", "Manage languages…"),
            ..Default::default()
        }
    }

    fn merge_picker_choices(&mut self, next: Vec<LanguageChoice>) {
        for current in &mut self.picker_choices {
            if !next.iter().any(|row| row.id == current.id) {
                current.unavailable = true;
                current.title = format!(
                    "{} · {}",
                    current.name,
                    localized(&self.language, "Indisponible", "Unavailable"),
                );
            }
        }
        for row in next {
            if let Some(current) = self.picker_choices.iter_mut().find(|e| e.id == row.id) {
                if current.download != row.download {
                    self.picker_previous_kinds.push((current.id.clone(), current.download));
                }
                *current = row;
            } else {
                self.picker_choices.push(row);
            }
        }
    }

    fn picker_command(&self, kind: &str, id: &str) -> Option<(bool, String)> {
        let requested = match kind {
            "local" => false,
            "download" => true,
            _ => return None,
        };
        let row = self.picker_choices.iter().find(|row| {
            !row.id.is_empty() && row.id == id && !row.unavailable
        })?;
        (row.download == requested
            || self.picker_previous_kinds.iter().any(|(old, download)| old == id && *download == requested))
            .then(|| (row.download, row.id.clone()))
    }
}

impl App {
    pub(super) fn game_language_cancelled(&self) -> bool {
        self.stopped() || self.language_selection.load(Ordering::Acquire) == CANCELLED
    }

    pub(super) fn begin_game_language_selection(&self) -> bool {
        self.language_selection
            .compare_exchange(PENDING, SELECTING, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
    }

    fn current_picker(&self, generation: u64) -> bool {
        let view = self.state.lock().unwrap();
        !self.stopped() && view.pack.picker_open && view.pack.picker_generation == generation
    }

    fn open_game_language_picker(self: &Arc<Self>) {
        let mut start = None;
        self.set(|view| {
            let page = &mut view.pack;
            if !view.ready || view.phase.has_offer() || view.phase.fatal() || self.preview
                || page.working || page.picker_open
            {
                return;
            }
            page.open = false;
            page.confirm = false;
            page.picker_open = true;
            page.picker_generation = page.picker_generation.wrapping_add(1);
            page.picker_choices = vec![PackPage::manage_choice(&page.language)];
            if std::env::var_os(LANGUAGE).is_none() {
                for (id, fr, en) in [
                    ("auto", "Automatique", "Automatic"),
                    ("off", "Désactivé", "Disabled"),
                ] {
                    let title = localized(&page.language, fr, en);
                    page.picker_choices.push(LanguageChoice {
                        id: id.into(),
                        name: title.clone(),
                        title,
                        ..Default::default()
                    });
                }
            }
            page.picker_previous_kinds.clear();
            page.picker_status = localized(
                &page.language, "Vérification des langues…", "Checking languages…",
            );
            start = Some((page.picker_generation, view.installed.clone()));
        });
        let Some((generation, engine)) = start else { return; };
        let app = self.clone();
        std::thread::spawn(move || {
            let result = app.load_picker_catalogues(generation, &engine);
            if let Err(e) = result {
                if app.current_picker(generation) {
                    app.record(format!("language catalogue discovery: {e:#}"));
                    app.picker_status(generation, |lang| localized(
                        lang,
                        "Catalogue indisponible. Les langues locales restent disponibles.",
                        "Could not check for more languages. Showing local choices.",
                    ));
                }
            }
        });
    }

    fn picker_status(&self, generation: u64, status: impl FnOnce(&str) -> String) {
        self.set(|view| {
            let page = &mut view.pack;
            if page.picker_open && page.picker_generation == generation {
                page.picker_status = status(&page.language);
            }
        });
    }

    fn publish_picker_catalogue(&self, generation: u64, store: &Store, discovering: bool) {
        let mut next = PackPage {
            language: store.language(),
            ..Default::default()
        };
        next.update_picker(store, true);
        self.set(|view| {
            let page = &mut view.pack;
            if !page.picker_open || page.picker_generation != generation {
                return;
            }
            page.picker_title = next.picker_title;
            page.picker_selected = next.picker_selected;
            page.merge_picker_choices(next.picker_choices);
            page.picker_status = if discovering {
                localized(&next.language, "Recherche d’autres langues…", "Looking for more languages…")
            } else {
                next.picker_status
            };
        });
    }

    fn load_picker_catalogues(&self, generation: u64, engine: &str) -> Result<()> {
        let mut store = Store::open(&self.root, engine)?;
        store.cache();
        if !self.current_picker(generation) {
            return Ok(());
        }
        let discover = store.language_override.is_none()
            && !self.picker_catalogue_attempted.swap(true, Ordering::AcqRel);
        #[cfg(test)]
        let discover = discover && self.picker_catalogue_fetch.is_some();
        self.publish_picker_catalogue(generation, &store, discover);
        if !discover || !self.current_picker(generation) {
            return Ok(());
        }
        #[cfg(test)]
        if let Some(fetch) = self.picker_catalogue_fetch.clone() {
            store.fetch = Box::new(move |url, limit, timeout, cancelled| {
                assert_eq!(url, catalogue_url());
                assert_eq!(limit, 1 << 20);
                assert_eq!(timeout, Duration::from_secs(5));
                fetch(cancelled)
            });
        }
        let data = store.fetch_catalogue(5, &|| !self.current_picker(generation))?;
        if !self.current_picker(generation) {
            return Ok(());
        }
        let next = catalogue(&data)?;
        ensure!(next == store.catalogue || next.revision > store.catalogue.revision, "stale catalogue");
        if next == store.catalogue {
            self.publish_picker_catalogue(generation, &store, false);
            return Ok(());
        }
        let staged = store.stage_write(&data)?;
        {
            // Serialize publication with explicit picks/management. Network and
            // validation of installed pack bytes stay off the UI state lock.
            let view = self.state.lock().unwrap();
            if self.stopped() || !view.pack.picker_open || view.pack.picker_generation != generation {
                return Ok(());
            }
            staged.persist(store.dir.join("catalogue.json")).map_err(|e| e.error)?;
        }
        store.catalogue = next;
        self.publish_picker_catalogue(generation, &store, false);
        Ok(())
    }

    pub fn game_language_command(self: &Arc<Self>, command: &str) {
        if command == "game-language" {
            self.open_game_language_picker();
            return;
        }
        let mut start = None;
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
                }
                return;
            }
            if command == "close-picker" && !page.picker_pending {
                page.picker_open = false;
                page.picker_choices.clear();
                page.picker_status.clear();
                return;
            }
            if page.working {
                return;
            }
            if !v.ready || v.phase.has_offer() || v.phase.fatal() || self.preview {
                return;
            }
            let Some((download, id)) = choice.and_then(|(kind, id)| page.picker_command(kind, id)) else {
                return;
            };
            if !page.picker_open {
                return;
            }
            page.open = false;
            page.confirm = false;
            page.picker_open = false;
            page.picker_pending = true;
            page.working = true;
            page.picker_status = localized(
                &page.language, "Vérification des langues…", "Checking languages…",
            );
            if download {
                page.picker_status = localized(
                    &page.language, "Téléchargement de la langue…", "Downloading language…",
                );
            }
            self.language_selection.store(PENDING, Ordering::Release);
            start = Some((page.clone(), v.installed.clone(), download, id));
        });
        let Some((mut page, engine, download, id)) = start else { return; };
        let app = self.clone();
        std::thread::spawn(move || {
            match Store::open(&app.root, &engine) {
                Ok(mut store) => {
                    let cancelled = || app.game_language_cancelled();
                    let result = store.choose_game_language(&id, download, &cancelled, || {
                        app.begin_game_language_selection()
                    });
                    if result.is_ok() && id == "es" && store.legacy_marker {
                        if let Err(e) = store.migrate_spanish(&|| app.stopped()) {
                            app.record(format!("Spanish cleanup: {e:#}"));
                        }
                    }
                    store.cache();
                    page.language = store.load_labels();
                    page.picker_status = match result {
                        Ok(()) => localized(&page.language, "Langue sélectionnée", "Language selected"),
                        Err(_) if app.language_selection.load(Ordering::Acquire) != SELECTING && cancelled() => {
                            localized(&page.language, "Téléchargement annulé", "Language change cancelled")
                        }
                        Err(e) => {
                            app.record(format!("language choice: {e:#}"));
                            format!("{}: {e:#}", localized(&page.language, "Échec", "Language change failed"))
                        }
                    };
                    page.update_picker(&store, page.picker_open);
                }
                Err(e) => {
                    page.picker_open = false;
                    page.picker_status = e.to_string();
                }
            }
            app.finish_game_language_picker(page, false);
        });
    }

    pub(super) fn finish_game_language_picker(&self, mut page: PackPage, opening: bool) {
        page.picker_pending = false;
        page.working = false;
        self.set(|v| {
            // Escape or an outside click can dismiss the list while its
            // worker is validating packs. Do not reopen from its snapshot.
            if opening && !v.pack.picker_open {
                page.picker_open = false;
                page.picker_choices.clear();
                page.picker_status.clear();
            }
            v.pack = page;
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn picker_kind_changes_by_stable_id_and_stale_ids_cannot_be_chosen() {
        let choice = |id: &str, download| LanguageChoice {
            id: id.into(), download, name: id.into(), title: id.into(), ..Default::default()
        };
        let mut page = PackPage::default();
        page.merge_picker_choices(vec![choice("", false), choice("es", false), choice("ru", true)]);
        assert!(page.picker_command("download", "es").is_none()); // never advertised
        page.merge_picker_choices(vec![choice("", false), choice("ru", false), choice("uk", true)]);
        assert_eq!(
            page.picker_choices.iter().map(|e| e.id.as_str()).collect::<Vec<_>>(),
            ["", "es", "ru", "uk"],
        );
        assert_eq!(page.picker_command("download", "ru"), Some((false, "ru".into())));
        assert!(page.picker_command("local", "es").is_none());
        assert_eq!(page.picker_choices[1].title, "es · Unavailable");
        assert!(page.picker_choices[1].command().is_empty());
        assert!(page.picker_command("local", "missing").is_none());
    }
}
