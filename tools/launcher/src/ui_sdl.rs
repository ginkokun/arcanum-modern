use super::*;
use crate::{packs::{LanguageChoice, ZipCheck}, process_log::ProcessLog, text::pack_labels, window::{self, Lines}};
#[cfg(unix)]
use std::os::unix::fs::OpenOptionsExt;
#[cfg(target_os = "linux")]
use std::os::unix::process::ExitStatusExt;
use anyhow::ensure;
use std::{
    env, fs,
    io::{self, BufRead, BufReader, Read, Write},
    path::Path,
    process::{Child, Command, ExitStatus, Stdio},
    time::Duration,
};

const RENDERER: &str = "ArcanumModern/launcher/renaissance-launcher-ui";
const WEBSITE_URL: &str = "https://arcanum-renaissance.org/";

// Only the captions still drawn from C defaults, in tools/launcher-ui/main.c order.
const CHROME_LABELS: [&str; 8] = [
    "News",
    "Feedbacks",
    "Remove",
    "Refresh",
    "Older releases on GitHub",
    "Send",
    "Privacy",
    "You like it? Star it on GitHub!",
];
const LABEL_LIMIT: usize = 128;

fn renderer_labels(language: &str) -> String {
    // Preserve the established EN/FR/ES bytes. Game language and Cancel are
    // localized separately by the existing picker sidecar, not this extension.
    if matches!(language, "en" | "fr" | "es") {
        return String::new();
    }
    encode_labels(pack_labels(language, CHROME_LABELS))
}

fn encode_labels(labels: [Option<String>; 8]) -> String {
    let labels = labels.map(|label| {
        label
            .filter(|value| {
                value.len() <= LABEL_LIMIT
                    && !value.trim().is_empty()
                    && !value.contains(['\0', '\t', '\r', '\n'])
            })
            .unwrap_or_default()
    });
    if labels.iter().all(String::is_empty) {
        String::new()
    } else {
        format!("\tlabels-v1\t{}", labels.join("\t"))
    }
}

/// A short message instead of the window. An older window does not know how, and ends at once.
#[cfg(unix)]
pub fn tell(root: &Path, text: &str) -> Result<()> {
    let status = Command::new(root.join(RENDERER)).current_dir(root).args(["--message", text]).status()?;
    ensure!(status.success(), "{status}");
    Ok(())
}

pub fn show_launcher(app: &Arc<App>, prefs: Preferences) -> Result<()> {
    let driver = env::var("SDL_RENDER_DRIVER").unwrap_or_default();
    let forced = env::var("RENAISSANCE_LAUNCHER_SOFTWARE").as_deref() == Ok("1");
    show(app, prefs, &driver, forced)
}

fn show(app: &Arc<App>, prefs: Preferences, driver: &str, forced: bool) -> Result<()> {
    let mut log = ProcessLog::new(&app.root, "launcher-ui.log");
    let start = Instant::now();
    let video = env::var("SDL_VIDEO_DRIVER").unwrap_or_default();
    log.event(
        "start",
        &format!("ui=true video={video:?} renderer={driver:?}"),
    );
    let result = attempt(app, prefs.clone(), driver, forced, &log);
    #[cfg(target_os = "linux")]
    let mut result = result;
    #[cfg(target_os = "linux")]
    if !forced && driver.is_empty() {
        if let Ok(Some(status)) = &result {
            if matches!(status.signal(), Some(libc::SIGSEGV | libc::SIGABRT)) {
                log.event(
                    "fallback",
                    &format!(
                        "elapsed_ms={} error={status} renderer=software video=x11",
                        start.elapsed().as_millis()
                    ),
                );
                result = attempt(app, prefs, driver, true, &log);
            }
        }
    }
    let outcome = result.and_then(|status| {
        if let Some(status) = status {
            ensure!(status.success(), "{status}");
        }
        Ok(())
    });
    let error = outcome
        .as_ref()
        .err()
        .map_or_else(|| "<nil>".into(), ToString::to_string);
    log.event(
        "exit",
        &format!("elapsed_ms={} error={error}", start.elapsed().as_millis()),
    );
    outcome
}

impl Controls {
    // Wire format consumed by tools/launcher-ui/main.c. The last field may
    // span several lines and is intentionally not terminated with a newline.
    fn renderer_state(&self) -> String {
        let v = &self.view;
        let lang = &self.prefs.language;
        let mut status = status_text(v, lang);
        if self.auto_start() {
            status.push_str(&format!(" ({} s)", self.seconds_left()));
        }
        let (tab, heading, notes) = if let (true, Some(offer)) = (self.movie_sizes, &v.hd) {
            (3, String::new(), offer.rows(lang))
        } else if v.pack.open {
            (2, v.pack.action.clone(), v.pack.text.clone())
        } else if v.pack.picker_open {
            // A window with the new list has no page to lead to.
            let options = v.pack.picker_choices.iter().filter(|e| !(self.whole_list && e.manages())).map(|e| {
                let active = !e.manages() && e.id == v.pack.picker_selected;
                let title = e.title.replace(['\r', '\n', '\t'], " ");
                let state = e.state.replace(['\r', '\n', '\t'], " ");
                format!("{}\t{}{}\t{}", e.command(), if active { "* " } else { "" }, title, state)
            }).collect::<Vec<_>>().join("\n");
            (3, v.pack.picker_status.clone(), options)
        } else if self.feedback {
            let labels = format!("{}\n{}", self.feedback_label(), self.email_label());
            (1, self.tr("Feedbacks", "Feedbacks"), labels)
        } else {
            (0, v.heading(lang), v.notes(lang))
        };
        let language = match lang.as_str() {
            "fr" => 1,
            "es" => 2,
            _ => 0,
        };
        // Old renderers ignore the optional header suffix. All original fields stay put.
        let labels = if self.app.source.get().is_some_and(|s| s.repository.starts_with("https://github.com/")) {
            renderer_labels(lang)
        } else {
            let mut labels = pack_labels(lang, CHROME_LABELS);
            labels[4] = Some(self.tr("Versions précédentes", "Older releases"));
            labels[7] = Some(self.tr("Voir le projet", "Visit project"));
            encode_labels(labels)
        };
        let styles = if tab == 0 && notes == v.notes.text {
            v.notes.styles.as_str()
        } else {
            ""
        };
        let mut installed = self.tr("Version installée : ", "Installed version: ");
        // The space at the end is easily lost in the table of a pack.
        if installed.ends_with(':') {
            installed.push(' ');
        }
        format!(
            "{} {} {} {} {} {tab} {} {} {language}{styles}{labels}\n{status}\n{}{}\n{heading}\n{}\n{}\n{}",
            v.progress(),
            self.prefs.auto_play,
            // An older window has nothing else to try again with.
            !v.busy() && !v.phase.fatal() && !(self.tries_again && v.tells_of_the_game()),
            !v.busy(),
            v.phase.offer().map_or(u8::from(v.phase.has_offer()), |offer| offer.code()),
            u8::from(!COMMUNITY_URL.is_empty() && !self.app.preview),
            u8::from(self.sending.is_some()),
            installed,
            v.installed,
            v.play_label(lang),
            v.secondary_label(lang),
            notes.replace('\r', "")
        )
    }

    /// Everything that the window shows beyond `state`, which was just composed.
    fn window_state(&self, state: &str) -> String {
        let v = &self.view;
        let lang = &self.prefs.language;
        let flag = |on: bool| if on { "1" } else { "0" };
        let mut out = Lines::default();
        out.add("for", &[&format!("{:08x}", window::checksum(state))]);

        let slow = !v.ready && matches!(v.phase, Phase::Downloading | Phase::Verifying);
        let mut play = if slow || (!self.together && v.phase.has_offer()) { v.play_label(lang) } else { self.tr("Jouer", "Play") };
        if self.auto_start() {
            play.push_str(&format!(" · {}", self.seconds_left()));
        }
        out.add("play", &[&play, flag(slow)]);
        out.add("auto", &[&self.tr("Lancer le jeu automatiquement", "Launch the game automatically")]);
        let in_view = !self.feedback && self.shows_improvements();
        let (warning, first, mut second) = window::status_lines(v, lang, in_view, self.app.cancelled());
        if second.is_empty() && v.pack.picker_fixed {
            second = self.tr("ARCANUM_UI_LANGUAGE définit la langue.", "ARCANUM_UI_LANGUAGE controls the language.");
        }
        out.add("status", &[flag(warning), &first, &second]);
        // The window shows it where the lines above leave room.
        let advice = window::patch_advice(v, lang, in_view);
        if !advice.is_empty() {
            out.add("advice", &[&advice]);
        }
        if let Some(again) = v.again() {
            out.add("again", &[&self.tr("Réessayer", "Try again"), again.command()]);
        }

        let p = &v.pack;
        let selected = p.picker_choices.iter().find(|e| !e.id.is_empty() && e.id == p.picker_selected);
        out.add("language", &[
            &self.tr("Langue du jeu", "Game language"),
            match (&p.picker_coming, &p.picker_name) {
                (coming, _) if p.picker_pending && !coming.is_empty() => coming,
                (_, name) if name.is_empty() => "…",
                (_, name) => name,
            },
            &selected.map(LanguageChoice::command).unwrap_or_default(),
            flag(self.can_choose_language()),
        ]);
        out.add("languages", &[self.tr("Gérer les langues…", "Manage languages…").trim_end_matches('…')]);

        if p.picker_open {
            self.show_list(&mut out);
        }

        out.add("improvements", &[&self.tr("Améliorations", "Improvements")]);
        out.add("page", &[if self.shows_improvements() { "improvements" } else { "news" }]);
        // A window that reads this line says so, and is then shown all questions at once.
        let asked = u8::from(v.question().is_some()) + u8::from(v.hd_state == HdState::Asking);
        out.add("questions", &[&if asked == 0 { String::new() } else { asked.to_string() }]);
        // A window that reads this line answers with what is written, for the next time.
        out.add("draft", &[&self.draft]);
        crate::hd_offer::show(v, lang, &mut out);
        out.add_card("patch", &window::patch_card(v, self.patch, lang));
        // The name of each card in the answers of the window.
        if v.hd_state.can_install() {
            out.add("answer", &["hd", "hd"]);
        }
        window::show_patch_answers(v, lang, &mut out);

        let release_notes = self.tr("Notes de version", "Release notes");
        let none = v.notes.text.is_empty();
        let title = if none || v.tag.is_empty() { String::new() } else { format!("{release_notes} · {}", v.tag) };
        out.add("release-notes", &[&release_notes, &title]);
        // The window keeps the news while `state.txt` carries something else.
        let elsewhere = self.feedback || p.open || p.picker_open || v.notes(lang) != v.notes.text;
        if elsewhere || none {
            let empty = self.tr(
                "Les notes de la dernière release s’afficheront ici.",
                "The latest release notes will appear here.",
            );
            out.add("news", &[&v.notes.styles, if none { &empty } else { &v.notes.text }]);
        }
        for link in &v.notes.links {
            out.add("link", &[&link.start.to_string(), &link.end.to_string(), &link.url]);
        }
        out.0
    }

    /// The keys of the list, and what its rows offer besides choosing them.
    fn show_list(&self, out: &mut Lines) {
        let p = &self.view.pack;
        let flag = |on: bool| if on { "1" } else { "0" };
        let (mut warning, mut note) = p.note.clone();
        if note.is_empty() {
            // Update has taken the place of the words in such a row.
            let unfit = p.picker_choices.iter().filter(|e| e.outdated());
            note = unfit.map(|e| format!("{} {}: {}", e.title, e.version.as_deref().unwrap_or_default(), e.state)).collect::<Vec<_>>().join("\n");
            warning = !note.is_empty();
        }
        out.add("list", &[
            &self.tr("Actualiser", "Refresh"),
            &self.tr("Depuis un ZIP…", "From a ZIP…"),
            &self.tr("Annuler", "Cancel"),
            &note,
            flag(warning),
            flag(p.working),
        ]);
        for row in &p.picker_choices {
            let Some(version) = &row.version else { continue };
            let update = row.update.as_ref().map(|next| self.tr("Mettre à jour : %s", "Update to %s").replacen("%s", next, 1));
            let remove = format!("{}: {}", self.tr("Retirer", "Remove"), row.title);
            out.add("pack", &[&row.command(), &row.id, version, &update.unwrap_or_default(), &remove]);
        }
        for file in &self.view.zips.files {
            let state = match &file.check {
                ZipCheck::New | ZipCheck::Waiting => self.tr("Vérification des langues…", "Checking languages…"),
                ZipCheck::Fits => self.tr("Installer", "Install"),
                ZipCheck::No(reason) => reason.clone(),
            };
            let answer = format!("pack:import:{}", hex::encode(&file.name));
            out.add("zip", &[&answer, &file.name, &state, flag(file.check == ZipCheck::Fits)]);
        }
    }

    fn can_choose_language(&self) -> bool {
        let v = &self.view;
        // Nobody has to answer a question before choosing a language.
        let asked = self.together && v.question().is_some();
        (asked || (v.ready && !v.phase.has_offer())) && !v.busy() && !v.phase.fatal() && !self.app.preview
    }

    fn renderer_language(&self) -> String {
        let v = &self.view;
        let p = &v.pack;
        if let (Phase::OfferHd, Some(offer)) = (v.phase, &v.hd) {
            return format!(
                "{} 0\n{}\n\n",
                u8::from(offer.has_sizes()),
                self.tr("Options avancées", "Advanced")
            );
        }
        let title = if p.picker_title.is_empty() {
            self.tr("Langue du jeu", "Game language")
        } else {
            p.picker_title.clone()
        };
        let mut status = p.picker_status.replace(['\r', '\n'], " ");
        let loaded = v.loading.as_ref().and_then(|l| l.amount(&self.prefs.language));
        if let (true, false, Some(amount)) = (p.picker_pending, status.is_empty(), loaded) {
            status.push_str(&format!(" {amount}"));
        }
        format!("{} {}\n{}\n{}\n{}", u8::from(self.can_choose_language()), u8::from(p.picker_pending),
            title.replace(['\r', '\n'], " "),
            status,
            self.tr("Annuler", "Cancel"))
    }

    fn renderer_action(&mut self, action: &str) {
        if let Some(fields) = action.strip_prefix("feedback:") {
            if let Some((body, email)) = decode_feedback(fields) {
                self.send(body, email);
            }
            return;
        }
        if let Some(text) = action.strip_prefix("draft:") {
            if let Some(text) = decode_text(text) {
                crate::save_draft(&self.app.root, &text);
            }
            return;
        }
        if let Some(level) = action.strip_prefix("window:") {
            self.together = true;
            let level = level.parse::<u32>().unwrap_or(1);
            self.whole_list = level >= 2;
            self.tries_again = level >= 3;
            return;
        }
        if let Some((width, height)) = action.strip_prefix("display:").and_then(|s| s.split_once(':')) {
            self.app.set_screen(width.parse().unwrap_or(0), height.parse().unwrap_or(0));
            return;
        }
        let Some(url) = self.link_url(action) else {
            return self.action(action);
        };
        #[cfg(windows)]
        let _ = crate::platform::open_url(url);
        #[cfg(unix)]
        let url = url.to_owned();
        #[cfg(unix)]
        thread::spawn(move || crate::platform::open_url(&url));
    }

    fn link_url(&self, action: &str) -> Option<&str> {
        let source = self.app.source.get();
        match action {
            "website" => Some(WEBSITE_URL),
            "discord" => Some(DISCORD_URL),
            "github" => Some(source.map_or(WEBSITE_URL, |s| s.repository.as_str())),
            "releases" => Some(source.map_or(WEBSITE_URL, |s| s.releases.as_str())),
            // Only an address that stands in the news.
            _ => {
                let url = decode_text(action.strip_prefix("link:")?)?;
                self.view.notes.links.iter().find(|link| link.url == url).map(|link| link.url.as_str())
            }
        }
    }
}

fn decode_feedback(fields: &str) -> Option<(String, String)> {
    let (body, email) = fields.split_once(':').unwrap_or((fields, ""));
    Some((decode_text(body)?, decode_text(email)?))
}

fn decode_text(hex: &str) -> Option<String> {
    String::from_utf8(hex::decode(hex).ok()?).ok()
}

fn publish_state(dir: &Path, name: &str) -> io::Result<()> {
    let source = dir.join(format!("{name}.new"));
    let destination = dir.join(name);
    // SDL opens files without FILE_SHARE_DELETE. Allow a concurrent Windows
    // read to finish before publishing the next complete state.
    #[cfg(windows)]
    for _ in 0..10 {
        match fs::rename(&source, &destination) {
            Err(e) if matches!(e.raw_os_error(), Some(5 | 32)) => {
                thread::sleep(Duration::from_millis(5));
            }
            result => return result,
        }
    }
    fs::rename(source, destination)
}

fn write_state(dir: &Path, text: &str, language: &str, picker: &str, window: &str) -> io::Result<()> {
    let write = |name: &str, data: &str| {
        let mut options = fs::OpenOptions::new();
        #[cfg(unix)]
        options.mode(0o600);
        options.create(true).truncate(true).write(true).open(dir.join(name))?
            .write_all(data.as_bytes())
    };
    write("state.txt.privacy", &community_notice(language))?;
    write("state.txt.language.new", picker)?;
    publish_state(dir, "state.txt.language")?;
    write("state.txt.window.new", window)?;
    publish_state(dir, "state.txt.window")?;
    write("state.txt.new", text)?;
    publish_state(dir, "state.txt")
}

#[cfg(windows)]
fn stop(child: &mut Child) {
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg(unix)]
fn stop(child: &mut Child) {
    unsafe {
        libc::kill(child.id() as i32, libc::SIGINT);
    }
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(2) {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        thread::sleep(Duration::from_millis(20));
    }
    let _ = child.kill();
    let _ = child.wait();
}

// Some(status) means the renderer exited by itself. A failure returned by
// app.launch() must never trigger the renderer's own software fallback.
fn attempt(
    app: &Arc<App>,
    prefs: Preferences,
    driver: &str,
    force: bool,
    log: &ProcessLog,
) -> Result<Option<ExitStatus>> {
    let work = tempfile::Builder::new()
        .prefix("renaissance-ui-")
        .tempdir()?;
    let dir = work.path();
    let mut ui = Controls::new(app, prefs);
    let mut last = ui.renderer_state();
    let mut last_language = ui.renderer_language();
    let mut last_window = ui.window_state(&last);
    write_state(dir, &last, &ui.prefs.language, &last_language, &last_window)?;
    let renderer = app.root.join(RENDERER);
    // Windows locks running executables. Keep the installed renderer replaceable
    // while the update worker commits a new package.
    #[cfg(windows)]
    let renderer = {
        let local = dir.join("renaissance-launcher-ui.exe");
        fs::copy(renderer, &local)?;
        local
    };
    let mut command = Command::new(renderer);
    command
        .current_dir(&app.root)
        .arg(dir.join("state.txt"))
        .arg(app.root.join("ArcanumModern/launcher/background.png"))
        .arg(app.root.join("modern-ui/Book.ttf"))
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if force {
        command.env("SDL_RENDER_DRIVER", "software");
        #[cfg(target_os = "linux")]
        crate::platform::software(&mut command);
    } else if !driver.is_empty() {
        command.env("SDL_RENDER_DRIVER", driver);
    } else {
        command.env_remove("SDL_RENDER_DRIVER");
    }
    let mut child = command.spawn()?;
    let output = child.stdout.take().unwrap();
    let mut err = child.stderr.take().unwrap();
    let (tx, rx) = mpsc::sync_channel(16);
    thread::spawn(move || {
        for event in BufReader::new(output).lines().map_while(Result::ok) {
            if tx.send(event).is_err() {
                break;
            }
        }
    });
    let mut log = log.clone();
    let diagnostics = thread::spawn(move || {
        let mut buf = [0; 8192];
        while let Ok(n) = err.read(&mut buf) {
            if n == 0 {
                break;
            }
            let _ = io::stderr().write_all(&buf[..n]);
            let _ = log.write_all(&buf[..n]);
        }
    });
    let next = loop {
        match rx.recv_timeout(Duration::from_millis(TICK_MS.into())) {
            Ok(action) => ui.renderer_action(&action),
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                let status = child.wait()?;
                let _ = diagnostics.join();
                return Ok(Some(status));
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {}
        }
        let next = ui.tick();
        let state = ui.renderer_state();
        let language = ui.renderer_language();
        let window = ui.window_state(&state);
        if last != state || last_language != language || last_window != window {
            if let Err(e) = write_state(dir, &state, &ui.prefs.language, &language, &window) {
                break Err(e);
            }
            last = state;
            last_language = language;
            last_window = window;
        }
        if next != Next::Wait {
            break Ok(next);
        }
    };
    stop(&mut child);
    let _ = diagnostics.join();
    if next? == Next::Launch {
        app.launch()?;
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn website_link_is_independent_of_update_source() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], true);
        let ui = Controls::new(&app, Preferences::default());
        assert_eq!(
            ui.link_url("website"),
            Some("https://arcanum-renaissance.org/")
        );
        assert_eq!(ui.link_url("github"), Some(WEBSITE_URL));
        let source = crate::source::Source::parse(crate::source::GITHUB_FIXTURE)?;
        app.source.set(source).unwrap();
        assert_eq!(ui.link_url("website"), Some(WEBSITE_URL));
        assert_eq!(ui.link_url("discord"), Some(DISCORD_URL));
        assert_eq!(
            ui.link_url("github"),
            Some("https://github.com/adraenor/arcanum-modern")
        );
        assert_eq!(ui.link_url("play"), None);
        Ok(())
    }

    #[test]
    fn feedback_fields_are_separate_and_optional() {
        let body = "Feedback: première ligne\nSecond line";
        let email = "a+b@example.org";
        let hex = hex::encode(body);
        assert_eq!(decode_feedback(&hex), Some((body.into(), String::new())));
        assert_eq!(
            decode_feedback(&format!("{hex}:{}", hex::encode(email))),
            Some((body.into(), email.into()))
        );
        assert!(decode_feedback(&format!("{hex}:ff")).is_none());
        assert!(decode_feedback(&format!("{hex}:00:00")).is_none());
    }

    #[cfg(windows)]
    #[test]
    fn renderer_read_does_not_interrupt_state_updates() -> Result<()> {
        use std::os::windows::fs::OpenOptionsExt;
        let dir = tempfile::tempdir()?;
        let path = dir.path().join("state.txt");
        write_state(dir.path(), "old", "en", "", "")?;
        let reader = fs::OpenOptions::new().read(true).share_mode(1).open(&path)?;
        let release = thread::spawn(move || {
            thread::sleep(Duration::from_millis(10));
            drop(reader);
        });
        write_state(dir.path(), "ready", "en", "", "")?;
        release.join().unwrap();
        assert_eq!(fs::read_to_string(path)?, "ready");
        Ok(())
    }

    #[test]
    fn pack_progress_takes_precedence_after_restart() -> Result<()> {
        use crate::PackUpdate;
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], false);
        app.set(|v| {
            v.phase = Phase::Updated;
            v.percent = 100;
        });
        let mut ui = Controls::new(&app, Preferences {
            language: "fr".into(),
            auto_play: false,
        });
        let pack = "Français 1.1.0";
        for (update, status, play, enabled) in [
            (None, "Vérification du jeu", "Jouer", true),
            (Some(PackUpdate::Checking), "Vérification des langues…", "Jouer", true),
            (
                Some(PackUpdate::Downloading(pack.into())),
                "Français 1.1.0 · Téléchargement de la langue…",
                "Continuer sans installer",
                true,
            ),
            (
                Some(PackUpdate::Installing(pack.into())),
                "Langue du jeu · Français 1.1.0 · Installation de la mise à jour…",
                "Jouer",
                false,
            ),
        ] {
            app.set(|v| v.pack_update = update);
            assert!(ui.tick() == Next::Wait);
            let state = ui.renderer_state();
            let lines: Vec<_> = state.lines().collect();
            assert!(lines[0].starts_with(&format!("0 false {enabled} ")));
            assert_eq!(lines[1], status);
            assert_eq!(lines[4], play);
            assert!(!ui.view.auto_start());
        }
        ui.renderer_action("play");
        assert!(!app.cancelled());
        app.set(View::finish_preparation);
        assert!(ui.tick() == Next::Wait);
        let state = ui.renderer_state();
        let lines: Vec<_> = state.lines().collect();
        assert!(lines[0].starts_with("100 false true true "));
        assert_eq!(lines[1], "Mise à jour installée. Bon voyage !");
        assert_eq!(lines[4], "Jouer");
        assert!(ui.view.auto_start());
        Ok(())
    }

    #[test]
    fn legacy_renderer_protocol() -> Result<()> {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], true);
        app.source.set(crate::source::Source::parse(crate::source::GITHUB_FIXTURE)?).unwrap();
        // The SDL reader expects nine fields, then one line per control.
        // These values come from the original launcher preview.
        for (locale, language, status, title, feedback) in [
            (
                0,
                "en",
                "Downloading v2.2.1 · 64%",
                "RELEASE NOTES",
                "Feedbacks",
            ),
            (
                1,
                "fr",
                "Téléchargement de v2.2.1 · 64 %",
                "NOTES DE VERSION",
                "Feedbacks",
            ),
            (
                2,
                "es",
                "Descargando v2.2.1 · 64%",
                "NOTAS DE LA VERSIÓN",
                "Opiniones",
            ),
        ] {
            let mut ui = Controls::new(
                &app,
                Preferences {
                    language: language.into(),
                    auto_play: false,
                },
            );
            for (action, tab, heading) in [
                ("news", 0, format!("{title} · v2.2.1")),
                ("feedback", 1, feedback.to_owned()),
            ] {
                ui.renderer_action(action);
                assert!(ui.tick() == Next::Wait);
                let state = ui.renderer_state();
                let lines: Vec<_> = state.splitn(7, '\n').collect();
                assert_eq!(lines[0].contains("|md1:"), tab == 0);
                assert_eq!(lines[0].split('|').next().unwrap(), format!("64 false true true 0 {tab} 0 0 {locale}"));
                assert_eq!(lines[1], status);
                assert!(lines[2].ends_with(crate::BUILD_VERSION));
                assert_eq!(lines[3], heading);
                assert_eq!(lines[4], ui.view.play_label(language));
                assert_eq!(lines[5], ui.view.secondary_label(language));
                assert!(!lines[6].is_empty() && !state.contains('\r'));
            }
        }
        Ok(())
    }

    /// The names and the numbers of values that read_extra() in tools/launcher-ui/main.c knows.
    #[test]
    fn window_protocol() -> Result<()> {
        use crate::{Mode, PackUpdate};
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], false);
        let mut ui = Controls::new(&app, Preferences {
            language: "en".into(),
            auto_play: true,
        });
        app.set(|v| {
            v.ready = true;
            v.phase = Phase::Current;
            v.tag = "v2.9.0".into();
            v.pack.picker_name = "English".into();
        });
        let wait = "You can play as soon as it is done.";
        for (phase, play, status, page, patch) in [
            (Phase::Current, ["Play · 4", "0"], ["0", "Your game is up to date.", ""], "news", "quiet"),
            (
                Phase::Awaiting(Offer::English),
                ["Continue without installing", "0"],
                ["0", "Your game is up to date.", ""],
                "news",
                "ask",
            ),
            (Phase::Preparing(Mode::Install), ["Play", "0"], ["0", "Checking game files · 0 %", wait], "improvements", "busy"),
            (
                Phase::PreparationFailed,
                ["Play", "0"],
                ["1", "The patch could not be installed.", "You can play: no partial patch is active."],
                "improvements",
                "failed",
            ),
            (
                Phase::Offline,
                ["Play · 4", "0"],
                ["1", "Update check unavailable.", "You can still play."],
                "news",
                "quiet",
            ),
        ] {
            app.set(|v| {
                (v.phase, v.before_patch) = (phase, Phase::Current);
                v.ready = !matches!(patch, "ask" | "busy");
            });
            ui.ready_at = None;
            assert!(ui.tick() == Next::Wait);
            let state = ui.renderer_state();
            let window = ui.window_state(&state);
            let lines: Vec<Vec<_>> = window.lines().map(|line| line.split('\t').collect()).collect();
            let line = |name: &str| lines.iter().find(|l| l[0] == name).map(|l| &l[1..]).unwrap();
            assert_eq!(line("for"), [format!("{:08x}", window::checksum(&state))]);
            assert_eq!(line("play"), play, "{phase:?}");
            assert_eq!(line("status"), status, "{phase:?}");
            assert_eq!(line("page"), [page], "{phase:?}");
            assert_eq!(line("auto"), ["Launch the game automatically"]);
            let can_choose = if ui.view.ready { "1" } else { "0" };
            assert_eq!(line("language"), ["Game language", "English", "", can_choose], "{phase:?}");
            assert_eq!(line("release-notes"), ["Release notes", ""]);
            assert_eq!(line("news"), ["", "The latest release notes will appear here."]);
            for (name, count) in [("improvements", 1), ("languages", 1)] {
                assert_eq!(line(name).len(), count);
            }
            let cards: Vec<_> = lines.iter().filter(|l| l[0] == "card").collect();
            assert!(cards.len() == 2 && cards.iter().all(|card| card.len() == 8));
            assert_eq!((cards[0][1], cards[0][2], cards[1][1], cards[1][2]), ("hd", "quiet", "patch", patch));
            assert_eq!(cards[1][7], if patch == "ask" { "Install" } else { "" });
            let asks = patch == "ask";
            assert_eq!(line("questions"), [if asks { "1" } else { "" }]);
            assert_eq!(window.contains("\nanswer\tpatch\tuap\n"), asks);
            assert!(!window.contains("\nanswer\thd"));
        }
        // The list: its keys, what its rows offer, and the ZIP files. The page of an older window
        // has no row of its own.
        app.set(|v| {
            let mut german = LanguageChoice::default();
            (german.id, german.title, german.state) = ("de".into(), "Deutsch".into(), "Installed".into());
            (german.version, german.update) = (Some("1.0.1".into()), Some("1.0.2".into()));
            v.pack.picker_choices = vec![german, LanguageChoice::default()];
            v.pack.picker_open = true;
            v.pack.note = (true, "Failed: no\tnetwork".into());
            v.zips.files = crate::packs::test_zips();
        });
        ui.renderer_action("window:1");
        assert!(ui.tick() == Next::Wait);
        assert!(ui.renderer_state().contains("\nlanguage\t"));
        ui.renderer_action("window:2");
        assert!(ui.tick() == Next::Wait);
        assert!(!ui.renderer_state().contains("\nlanguage\t"));
        let window = ui.window_state("");
        for line in [
            "list\tRefresh\tFrom a ZIP…\tCancel\tFailed: no\\tnetwork\t1\t0",
            "pack\tpick:local:de\tde\t1.0.1\tUpdate to 1.0.2\tRemove: Deutsch",
            "zip\tpack:import:612e7a6970\ta.zip\tInstall\t1",
            "zip\tpack:import:622e7a6970\tb.zip\tNot a language pack\t0",
        ] {
            assert!(window.lines().any(|l| l == line), "{line}\n{window}");
        }
        assert!(ui.renderer_state().ends_with("\npick:local:de\tDeutsch\tInstalled"));
        // Update has the place of the reason, so the line above the keys tells it.
        app.set(|v| {
            v.pack.note = Default::default();
            let german = &mut v.pack.picker_choices[0];
            (german.state, german.unavailable) = ("Too old for this version".into(), Some("requires 2.0".into()));
        });
        assert!(ui.tick() == Next::Wait);
        assert!(ui.window_state("").contains("\tCancel\tDeutsch 1.0.1: Too old for this version\t1\t0\n"));
        // While a pack comes, its name stands in the field and the amount beside the words.
        app.set(|v| {
            (v.pack.picker_open, v.pack.picker_pending, v.pack.working) = (false, true, true);
            v.pack.picker_coming = "Deutsch".into();
            v.pack.picker_status = "Downloading language…".into();
            let loading = crate::packs::Loading::default();
            loading.begin(2_800_000);
            loading.add(1_400_000);
            v.loading = Some(loading);
        });
        assert!(ui.tick() == Next::Wait);
        let window = ui.window_state("");
        assert!(!window.contains("\nlist\t") && window.contains("\nlanguage\tGame language\tDeutsch\t"), "{window}");
        assert!(ui.renderer_language().contains("\nDownloading language… 1.4 MB of 2.8 MB\n"));
        assert_eq!(ui.view.progress(), 50);
        (ui.together, ui.whole_list) = (false, false);
        app.set(|v| {
            (v.pack, v.loading) = (Default::default(), None);
            v.zips.files.clear();
        });
        // Its own language waits, the game does not.
        app.set(|v| v.pack_update = Some(PackUpdate::Downloading("Français 1.1.0".into())));
        assert!(ui.tick() == Next::Wait);
        let window = ui.window_state("");
        assert!(window.contains("\nplay\tPlay\t0\n"));
        assert!(window.contains("\nstatus\t0\tUpdating Français 1.1.0.\tYou can play, it will wait.\n"));
        Ok(())
    }

    #[test]
    fn the_window_opens_only_the_links_of_the_news() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], false);
        let mut ui = Controls::new(&app, Preferences::default());
        assert!(!ui.window_state("").contains("\nlink\t"));
        app.set(|v| v.notes = crate::release_text("Élan [a](https://example.org/a) [b](http://example.org/b)").into());
        assert!(ui.tick() == Next::Wait);
        // Also when `state.txt` has the news.
        assert!(!ui.window_state("").contains("\nnews\t"));
        assert_eq!(ui.window_state("").matches("\nlink\t").count(), 1);
        assert!(ui.window_state("").contains("\nlink\t6\t31\thttps://example.org/a\n"), "{}", ui.window_state(""));
        let action = |url: &str| format!("link:{}", hex::encode(url));
        assert_eq!(ui.link_url(&action("https://example.org/a")), Some("https://example.org/a"));
        for other in ["https://example.org/", "http://example.org/b", "https://example.com/a", "calc.exe", ""] {
            assert_eq!(ui.link_url(&action(other)), None, "{other}");
        }
        assert_eq!(ui.link_url("link:zz"), None);
        assert_eq!(ui.link_url("link"), None);
        Ok(())
    }

    #[test]
    fn a_failure_can_be_tried_again() -> Result<()> {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], false);
        let mut ui = Controls::new(&app, Preferences { language: "en".into(), auto_play: true });
        app.set(|v| (v.ready, v.phase, v.game_open) = (true, Phase::Offline, true));
        let playable = |ui: &Controls| ui.renderer_state().split(' ').nth(2) == Some("true");
        assert!(ui.tick() == Next::Wait && !ui.auto_start());
        // An older window has only Play to try it again with.
        assert!(playable(&ui) && ui.renderer_state().contains("\nThe game is open. Close it to update it or to start it again.\n"));
        for (level, grey) in [("window:1", false), ("window:2", false), ("window:3", true), ("window:4", true)] {
            ui.renderer_action(level);
            assert_eq!(playable(&ui), !grey, "{level}");
        }
        let window = ui.window_state("");
        assert!(window.contains("\nstatus\t1\tThe game is open.\tClose it to update it or to start it again.\nagain\tTry again\tplay\n"), "{window}");
        // It is closed now, so the same key starts it.
        ui.renderer_action("play:");
        assert!(ui.tick() == Next::Launch);
        ui.play = false;
        assert!(ui.window_state("").contains("\nstatus\t1\tUpdate check unavailable.\tYou can still play.\nagain\tTry again\tagain:start\n"));
        ui.renderer_action("again:start");
        assert!(app.snapshot().start_again && ui.tick() == Next::Wait);
        assert!(!ui.window_state("").contains("\nagain\t"));
        Ok(())
    }

    #[test]
    fn a_feedback_is_kept_until_it_is_sent() -> Result<()> {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], false);
        let new = || Controls::new(&app, Preferences::default());
        let file = tmp.path().join("modern-ui/feedback-draft.txt");
        fs::create_dir(tmp.path().join("modern-ui"))?;
        let mut ui = new();
        assert!(ui.window_state("").contains("\ndraft\t\n") && !file.exists());
        let text = "The lamp\tis too bright.\nТемнее \\ ja";
        ui.renderer_action(&format!("draft:{}", hex::encode(text)));
        assert_eq!(fs::read_to_string(&file)?, text);
        // The next launcher begins with it.
        let mut ui = new();
        assert!(ui.window_state("").contains("\ndraft\tThe lamp\\tis too bright.\\nТемнее \\\\ ja\n"));
        // A broken answer changes nothing, and a message that was not sent stays.
        ui.renderer_action("draft:zz");
        let mut ends = |sent: Option<&str>| {
            let (tx, rx) = mpsc::channel();
            tx.send(("Told.".into(), sent.map(Into::into))).unwrap();
            ui.sending = Some(rx);
            assert!(ui.tick() == Next::Wait && ui.sending.is_none() && ui.feedback_status == "Told.");
            file.exists()
        };
        assert!(ends(None));
        // So does one that was written while another one was sent.
        assert!(ends(Some("The lamp")));
        assert!(!ends(Some(text)));
        // Nothing is kept of a message that was deleted.
        ui.renderer_action(&format!("draft:{}", hex::encode("Hello")));
        assert!(file.exists());
        ui.renderer_action("draft:");
        assert!(!file.exists());
        // What is not a text is not shown.
        fs::write(&file, b"\xff\xfe")?;
        assert_eq!(new().draft, "");
        Ok(())
    }

    #[test]
    fn that_the_game_is_open_hides_nothing_else() -> Result<()> {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], false);
        let mut ui = Controls::new(&app, Preferences { language: "en".into(), auto_play: true });
        ui.renderer_action("window:3");
        let open = |ui: &mut Controls, ago: u64| {
            app.set(|v| {
                *v = View { ready: true, phase: Phase::Current, game_open: true, ..Default::default() };
            });
            ui.view = app.snapshot();
            ui.game_asked = Instant::now().checked_sub(Duration::from_secs(ago));
            assert!(ui.tick() == Next::Wait);
        };
        let told = |ui: &Controls| ui.window_state("").contains("\tThe game is open.\t");
        open(&mut ui, 0);
        assert!(told(&ui));
        // A job has more to tell, and what has failed is tried again itself.
        app.set(|v| (v.ready, v.phase) = (false, Phase::Preparing(crate::Mode::Install)));
        assert!(ui.tick() == Next::Wait && !told(&ui) && !ui.window_state("").contains("\nagain\t"));
        app.set(|v| (v.ready, v.phase) = (true, Phase::PreparationFailed));
        assert!(ui.tick() == Next::Wait && !told(&ui) && ui.window_state("").contains("\tagain:patch\n"));
        open(&mut ui, 0);
        app.set(|v| v.hd_state = HdState::Failed(5));
        assert!(ui.tick() == Next::Wait && !told(&ui));
        // So does something else that the player does.
        open(&mut ui, 0);
        ui.renderer_action("pick:local:movies-800");
        assert!(!app.snapshot().game_open);
        // Once it is closed, Play works again. Nothing starts by itself.
        open(&mut ui, 60);
        assert!(!told(&ui) && !ui.auto_start() && ui.renderer_state().split(' ').nth(2) == Some("true"));
        Ok(())
    }

    #[test]
    fn a_window_that_says_so_shows_all_questions_at_once() -> Result<()> {
        use crate::{preparation::Reason, Patch};
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let app = App::new(tmp.path().to_owned(), vec![], false);
        let mut ui = Controls::new(&app, Preferences { language: "en".into(), auto_play: true });
        let show = |ui: &mut Controls, phase: Phase, patch: Patch, hd: HdState| {
            app.set(|v| {
                (v.phase, v.before_patch, v.patch, v.hd_state) = (phase, Phase::Current, patch, hd);
                v.ready = !phase.has_offer() && !matches!(phase, Phase::Preparing(_));
            });
            ui.tick();
            ui.window_state(&ui.renderer_state())
        };
        let uap = Phase::Awaiting(Offer::English);
        let refusal = "You can play without them: nothing will ask again, they stay in Improvements.";
        let later = "You can play without the improvements, they stay in Improvements.";
        let window = show(&mut ui, uap, Patch::Unknown, HdState::Asking);
        assert!(window.contains("\nplay\tContinue without installing\t0\n") && window.contains("\nquestions\t1\n"));
        // The Install of such a window has no name, so there is only one.
        for (phase, answers) in [(uap, 1), (Phase::Current, 0)] {
            let window = show(&mut ui, phase, Patch::Unknown, HdState::Refused);
            assert!(window.matches("\nanswer\tpatch\tuap\n").count() == answers && !window.contains("\nanswer\thd"));
        }
        let window = show(&mut ui, Phase::Current, Patch::Available(Offer::English), HdState::Asking);
        assert!(window.contains("\nanswer\thd\thd\n") && !window.contains("\nanswer\tpatch") && !window.contains("\tInstall\n"));
        ui.renderer_action("window:1");
        // The news are open, and the number on the other tab asks.
        let window = show(&mut ui, uap, Patch::Unknown, HdState::Asking);
        for line in ["page\tnews", "questions\t2", "play\tPlay · 4\t0", "status\t0\tYour game is up to date.\t"] {
            assert!(window.lines().any(|l| l == line), "{line}\n{window}");
        }
        ui.renderer_action("improvements");
        for (phase, patch, hd, lines) in [
            (uap, Patch::Unknown, HdState::Asking, vec![
                "play\tPlay\t0".to_owned(), format!("status\t0\t{refusal}\t"), "questions\t2".into(),
                "answer\thd\thd".into(), "answer\tpatch\tuap".into(), "page\timprovements".into(),
            ]),
            // HD files that are still looked for ask at the next start.
            (uap, Patch::Unknown, HdState::Checking, vec![format!("status\t0\t{later}\t"), "questions\t1".into()]),
            // What was refused can still be installed, and nothing asks for it.
            (Phase::Current, Patch::Available(Offer::EnglishHotfix), HdState::Refused, vec![
                "status\t0\tYour game is up to date.\t".into(), "questions\t".into(),
                "answer\thd\thd".into(), "answer\tpatch\thotfix".into(),
            ]),
            (Phase::Offline, Patch::Unknown, HdState::Asking, vec![
                format!("status\t1\tUpdate check unavailable. You can still play.\t{refusal}"), "questions\t1".into(),
            ]),
            (Phase::Current, Patch::Unknown, HdState::Failed(5), vec![
                "status\t1\tNo connection.\tThe downloaded part is kept.".into(), "questions\t".into(),
            ]),
        ] {
            let window = show(&mut ui, phase, patch, hd);
            for line in lines {
                assert!(window.lines().any(|l| l == line), "{phase:?} {hd:?}: {line}\n{window}");
            }
        }
        // What could not be looked for asks at the next start, too, but an unsafe drive does not.
        for (hd, cancelled, line) in [
            (HdState::Unavailable(5), false, later),
            (HdState::Unavailable(8), false, refusal),
            (HdState::Unknown, true, later),
            (HdState::Unknown, false, refusal),
        ] {
            app.cancel_update.store(cancelled, std::sync::atomic::Ordering::Release);
            let window = show(&mut ui, uap, Patch::Unknown, hd);
            assert!(window.contains(&format!("\nstatus\t0\t{line}\t\n")), "{hd:?} {cancelled}\n{window}");
        }
        // A language comes with the patch, until the patch is there or something else asks.
        let russian = crate::packs::PatchLanguage { id: "ru".into(), name: "Русский".into(), size: Some(3_142_639), picked: None };
        app.set(|v| v.patch_language = Some(russian));
        for (phase, patch, name, size) in [
            (uap, Patch::Unknown, "uap", "488 MB"),
            (Phase::Current, Patch::Available(Offer::EnglishHotfix), "hotfix", "4.2 MB"),
        ] {
            let window = show(&mut ui, phase, patch, HdState::Checking);
            assert!(window.contains(&format!("\nanswer\tpatch\t{name}\nwith\tpatch\t{name}+ru\tPatch only\n")), "{window}");
            assert!(window.contains(&format!("\t{size}\t")) && window.contains("\tInstall + Русский\n"), "{window}");
            // It can also be chosen in the list.
            assert!(window.contains("\nlanguage\tGame language\t…\t\t1\n"), "{window}");
        }
        for (phase, patch) in [(Phase::OfferFrenchPack, Patch::Unknown), (Phase::Current, Patch::Installed("en"))] {
            let window = show(&mut ui, phase, patch, HdState::Checking);
            assert!(!window.contains("\nwith\t") && !window.contains(" + Русский"), "{window}");
            let usable = window.contains("\nlanguage\tGame language\t…\t\t1\n");
            assert!(usable || phase != Phase::OfferFrenchPack, "{window}");
        }
        // It is told beside the other pages, too, and nothing is said of a refusal there.
        for page in ["feedback", "news", "improvements"] {
            ui.renderer_action(page);
            for hd in [HdState::Unknown, HdState::Asking] {
                let window = show(&mut ui, uap, Patch::Unknown, hd);
                let first = if page == "improvements" { refusal } else { "Your game is up to date." };
                let told = format!("\nstatus\t0\t{first}\tИгра есть на русском, вместе с патчем UAP: 488 МБ.\n");
                assert!(window.contains(&told), "{page} {hd:?}\n{window}");
            }
        }
        // So is that the patch belongs before a new campaign, for as long as its card asks.
        let advice = "\nadvice\tIt's best to install the patch before a new campaign.\n";
        for page in ["feedback", "improvements", "news"] {
            ui.renderer_action(page);
            for (phase, asks) in [
                (uap, true), (Phase::Awaiting(Offer::EnglishHotfix), true), (Phase::OfferFrenchPack, false),
                (Phase::Current, false), (Phase::Skipped, false), (Phase::Preparing(crate::Mode::Install), false),
            ] {
                let window = show(&mut ui, phase, Patch::Unknown, HdState::Asking);
                assert_eq!(window.contains(advice), asks && page != "improvements", "{page} {phase:?}\n{window}");
                assert_eq!(window.matches("\nadvice\t").count(), window.matches(advice).count());
            }
        }
        app.set(|v| v.patch_language = None);
        // The French pack does not stay on the page, whatever else is still looked for.
        let window = show(&mut ui, Phase::OfferFrenchPack, Patch::Unknown, HdState::Checking);
        assert!(window.contains("\nstatus\t0\tSi vous continuez sans installer, la question ne sera plus posée.\t\n"));
        // Nothing is said of the cards behind these pages. What goes on or has failed is told.
        for page in ["feedback", "news"] {
            ui.renderer_action(page);
            for (phase, status) in [
                (Phase::Current, "0\tYour game is up to date.\t"),
                (Phase::Offline, "1\tUpdate check unavailable.\tYou can still play."),
                (Phase::OfferFrenchPack, "0\tYour game is up to date.\t"),
            ] {
                let window = show(&mut ui, phase, Patch::Unknown, HdState::Asking);
                assert!(window.contains(&format!("\nstatus\t{status}\n")) && window.contains("\nquestions\t"), "{page}\n{window}");
            }
        }
        // The cards say what they wait for, what is done, and why nothing is offered.
        let card = |window: &str, name: &str| {
            let line = window.lines().find(|l| l.starts_with(&format!("card\t{name}\t"))).unwrap();
            line.split('\t').map(str::to_owned).collect::<Vec<_>>()
        };
        let window = show(&mut ui, Phase::Current, Patch::Installed("en"), HdState::Checking);
        let patch = card(&window, "patch");
        assert_eq!((&*patch[2], &*patch[3], &*patch[6], &*patch[7]), ("done", "UAP 2.0.2, Hotfixes 1.2.0", "Installed", ""));
        assert_eq!(card(&window, "hd")[5], "Checking the HD files…");
        // They are looked for once the update is through.
        let window = show(&mut ui, Phase::Checking, Patch::Unknown, HdState::Unknown);
        assert_eq!(card(&window, "hd")[5], "Checking the HD files…");
        for (reason, words) in [
            (Reason::OldSystem, "macOS 13"),
            (Reason::UnknownGame, "This edition of the game"),
            (Reason::UnknownPatch, "is not UAP 2.0.2"),
            (Reason::Other, "No patch is offered now."),
        ] {
            let window = show(&mut ui, Phase::Current, Patch::Unavailable(reason), HdState::Unavailable(5));
            let patch = card(&window, "patch");
            assert!(patch[2] == "quiet" && patch[5].contains(words), "{}", patch[5]);
            assert!(card(&window, "hd")[5].ends_with("Open this page again to retry."));
        }
        Ok(())
    }

    #[test]
    fn installed_catalogue_labels_follow_switches_without_changing_the_old_state() -> Result<()> {
        use sha2::{Digest, Sha256};
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        let packs = root.join("modern-ui/language-packs");
        let engine = crate::BUILD_VERSION;
        let ru = ["Новости", "Отклики", "Удалить", "Обновить список",
            "Прежние выпуски", "Отправить", "Личные данные", "Поставить звезду"];
        let uk = ["Новини", "Відгуки", "Видалити", "Оновити список",
            "Попередні випуски", "Надіслати", "Особисті дані", "Поставити зірку"];
        // Fixed protocol order, independent of the producer's table.
        let keys = ["News", "Feedbacks", "Remove", "Refresh",
            "Older releases on GitHub", "Send", "Privacy", "You like it? Star it on GitHub!"];
        for (locale, captions) in [("ru", ru), ("uk", uk)] {
            let path = packs.join(locale);
            fs::create_dir_all(&path)?;
            let table = keys.into_iter().zip(captions)
                .map(|(key, value)| format!("{key}\t{value}\n"))
                .collect::<String>();
            fs::write(path.join("interface.tsv"), &table)?;
            fs::write(path.join("pack.json"), serde_json::to_vec(&serde_json::json!({
                "format": 1, "locale": locale, "name": "Fixture", "author": "Test",
                "license": "MIT", "version": "1.0.0", "minimum": engine,
                "maximum": engine, "editions": ["en", "fr"], "encoding": "utf-8",
                "files": {"interface.tsv": hex::encode(Sha256::digest(table))}
            }))?)?;
        }
        let app = App::new(root.to_owned(), vec![], false);
        app.source.set(crate::source::Source::parse(crate::source::GITHUB_FIXTURE)?).unwrap();
        app.set(|v| v.ready = true);
        let mut ui = Controls::new(&app, Preferences {
            language: "en".into(),
            auto_play: false,
        });
        let mut prev = String::new();
        for (locale, selected, expected) in [
            ("ru", "ru", ru.join("\t")),
            ("uk", "uk", uk.join("\t")),
            ("en", "off", String::new()),
        ] {
            fs::write(packs.join("selected"), format!("{selected}\n"))?;
            app.prepare_packs(); // No upgrade phase or network, just validate/read installed TSV.
            assert!(ui.tick() == Next::Wait);
            assert_eq!(ui.prefs.language, locale);
            for (packs_open, feedback, picker, tab) in [
                (false, false, false, 0), (true, false, false, 2),
                (false, true, false, 1), (false, false, true, 3),
            ] {
                app.set(|v| {
                    v.pack.open = packs_open;
                    v.pack.picker_open = picker;
                });
                ui.feedback = feedback;
                assert!(ui.tick() == Next::Wait);
                let state = ui.renderer_state();
                let rows: Vec<_> = state.splitn(7, '\n').collect();
                let (legacy, labels) = rows[0].split_once("\tlabels-v1\t").unwrap_or((rows[0], ""));
                assert_eq!(legacy.split_ascii_whitespace().count(), 9);
                assert_eq!(legacy.split_ascii_whitespace().nth(5), Some(tab.to_string().as_str()));
                assert_eq!(labels, expected, "{locale}, page {tab}");
                assert!(legacy.split('|').next().unwrap().ends_with(" 0")); // RU/UK do not extend the numeric locale.
                assert_eq!(rows[4], ui.view.play_label(locale));
                if tab == 0 {
                    assert_ne!(prev, state); // Changes to the labels alone reach the normal writer.
                    prev = state;
                }
            }
            assert_eq!(fs::read_to_string(packs.join("selected"))?, format!("{selected}\n"));
        }
        Ok(())
    }

    #[test]
    fn renderer_label_fields_are_bounded_and_do_not_create_wire_lines() {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let max = "Я".repeat(LABEL_LIMIT / 2);
        crate::text::set_labels("ru", "en", std::collections::HashMap::from([
            ("News".to_owned(), max.clone()),
            ("Feedbacks".to_owned(), format!("{max}Я")),
            ("Remove".to_owned(), "Убрать\nвыбор".into()),
            ("Refresh".to_owned(), "Обновить\tвыбор".into()),
        ]));
        let labels = renderer_labels("ru");
        let fields: Vec<_> = labels.strip_prefix("\tlabels-v1\t").unwrap().split('\t').collect();
        assert_eq!(fields.len(), CHROME_LABELS.len());
        assert_eq!(fields[0], max);
        assert!(fields[1..4].iter().all(|field| field.is_empty()));
        assert!(!labels.contains(['\n', '\r', '\0']));
        assert!(renderer_labels("uk").is_empty());
        for locale in ["en", "fr", "es"] {
            crate::text::set_labels(locale, "en", std::collections::HashMap::from([
                ("News".to_owned(), "Fixture".to_owned()),
            ]));
            assert!(renderer_labels(locale).is_empty(), "{locale}");
        }
        crate::text::set_labels("en", "en", std::collections::HashMap::new());
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn launcher_renderer_crash_fallback() -> Result<()> {
        use std::os::unix::fs::PermissionsExt;
        for mode in ["crash", "error", "explicit", "both"] {
            let tmp = tempfile::tempdir()?;
            let root = tmp.path();
            let renderer = root.join(RENDERER);
            fs::create_dir_all(renderer.parent().unwrap())?;
            fs::write(
                &renderer,
                format!(
                    r#"#!/bin/sh
ulimit -c 0
printf '%s\n' "$SDL_RENDER_DRIVER" >> attempts
echo 'renderer diagnostic' >&2
if [ "$SDL_RENDER_DRIVER" = software ] && [ "{mode}" != both ]; then exit 0; fi
if [ "{mode}" = error ]; then exit 1; fi
kill -SEGV $$
"#
                ),
            )?;
            fs::set_permissions(renderer, fs::Permissions::from_mode(0o755))?;
            let a = App::new(root.to_owned(), vec![], true);
            let driver = if mode == "explicit" { "vulkan" } else { "" };
            let result = show(&a, crate::load_preferences(root), driver, false);
            assert_eq!(result.is_ok(), mode == "crash", "{mode}: {result:?}");
            let attempts = fs::read_to_string(root.join("attempts"))?;
            let want = if matches!(mode, "crash" | "both") {
                2
            } else {
                1
            };
            assert_eq!(attempts.lines().count(), want);
            let log = fs::read_to_string(root.join("ArcanumModern/launcher-ui.log"))?;
            for entry in [
                "process_start",
                "renderer diagnostic",
                "process_exit",
                "elapsed_ms=",
            ] {
                assert!(log.contains(entry), "missing {entry} in {log}");
            }
        }
        Ok(())
    }
}
