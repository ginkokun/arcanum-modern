//! Shared controls for the SDL launcher.
use crate::{
    community_notice, save_preferences, send_feedback,
    text::{localized, status_text},
    window::open_cards,
    App, HdState, Offer, Phase, Preferences, View, COMMUNITY_URL,
};
use anyhow::Result;
use std::{
    sync::{mpsc, Arc},
    thread,
    time::Instant,
};

#[path = "ui_sdl.rs"]
mod native;
pub use native::show_launcher;
#[cfg(unix)]
pub use native::tell;

const COUNTDOWN: u64 = 4;
const TICK_MS: u32 = 100;
/// Seconds between two looks at whether the game is still open.
const GAME_CHECK: u64 = 2;
const DISCORD_URL: &str = "https://discord.gg/QNAjr6fHVf";

#[derive(PartialEq, Eq)]
pub(crate) enum Next {
    Wait,
    Close,
    Launch,
}

pub(crate) struct Controls {
    pub(crate) app: Arc<App>,
    prefs: Preferences,
    /// The window shows all questions at once, and its answers name them.
    pub(crate) together: bool,
    /// Its list of languages can do what the page of an older window does.
    pub(crate) whole_list: bool,
    /// It has the key "Try again", and Play can be grey meanwhile.
    tries_again: bool,
    pub(crate) view: View,
    ready_at: Option<Instant>,
    pub(crate) play: bool,
    closing: bool,
    feedback: bool,
    /// The player looks at the improvements. The game does not start by itself meanwhile.
    improvements: bool,
    /// The patch that was offered last.
    patch: Option<Offer>,
    /// The list of movie sizes is open.
    pub(crate) movie_sizes: bool,
    /// When the HD offer appeared.
    pub(crate) offered_at: Option<Instant>,
    /// A card that came by itself is shown, see `working_cards`. Without a question beside it, it
    /// does not hold the countdown.
    card_shown: bool,
    feedback_status: String,
    /// Ends with what to say, and with the message if it was sent.
    sending: Option<mpsc::Receiver<(String, Option<String>)>>,
    /// The message that the window begins with.
    draft: String,
    /// When the game was found open last. It does not start by itself after that.
    game_asked: Option<Instant>,
}

/// The cards that open the page by themselves: an installation or a failure. A question has its
/// number on the tab.
fn working_cards(v: &View) -> [&'static str; 2] {
    let [patch, hd] = open_cards(v);
    [if v.question().is_some() { "" } else { patch }, if v.hd_state == HdState::Asking { "" } else { hd }]
}

impl Controls {
    fn new(app: &Arc<App>, prefs: Preferences) -> Self {
        let view = app.snapshot().one_by_one();
        Self {
            app: app.clone(),
            prefs,
            together: false,
            whole_list: false,
            tries_again: false,
            game_asked: None,
            card_shown: working_cards(&view) != [""; 2],
            view,
            ready_at: None,
            play: false,
            closing: false,
            feedback: false,
            improvements: false,
            patch: None,
            movie_sizes: false,
            offered_at: None,
            feedback_status: String::new(),
            sending: None,
            draft: crate::load_draft(&app.root),
        }
    }

    fn tr(&self, fr: &str, en: &str) -> String {
        localized(&self.prefs.language, fr, en)
    }

    /// The state as this window can show it.
    fn look(&self) -> View {
        let v = self.app.snapshot();
        if self.together {
            v
        } else {
            v.one_by_one()
        }
    }

    fn seconds_left(&self) -> u64 {
        COUNTDOWN.saturating_sub(self.ready_at.map_or(0, |t| t.elapsed().as_secs()))
    }

    pub(crate) fn shows_improvements(&self) -> bool {
        self.improvements || self.card_shown
    }

    fn auto_start(&self) -> bool {
        let v = &self.view;
        // An older window has nothing but the question, and this one may be showing it.
        let asked = if self.together { self.card_shown && v.asks() } else { v.phase.has_offer() };
        !self.feedback && !self.improvements && !asked && self.game_asked.is_none() && v.auto_start() && self.prefs.auto_play
    }

    fn game_is_open(&mut self) -> bool {
        let open = self.app.game_is_open();
        if open {
            self.game_asked = Some(Instant::now());
        }
        open
    }

    /// That the game is open is told until it is closed, or until something else has failed.
    fn watch_the_game(&mut self, v: View) -> View {
        let failed = |v: &View| (v.phase.preparation_failed(), matches!(v.hd_state, HdState::Failed(_)));
        let (now, before) = (failed(&v), failed(&self.view));
        if !v.game_open {
            return v;
        } else if (now.0 && !before.0) || (now.1 && !before.1) {
            self.app.set(|v| v.game_open = false);
        } else if self.game_asked.is_some_and(|t| t.elapsed().as_secs() >= GAME_CHECK) {
            self.game_is_open();
        } else {
            return v;
        }
        self.look()
    }

    fn can_send(&self) -> bool {
        self.sending.is_none() && !COMMUNITY_URL.is_empty() && !self.app.preview
    }

    fn feedback_label(&self) -> String {
        if self.sending.is_some() {
            self.tr("Envoi…", "Sending…")
        } else if COMMUNITY_URL.is_empty() {
            if cfg!(windows) {
                self.tr(
                    "Service non configuré : aucun envoi.",
                    "Service not configured: sending unavailable.",
                )
            } else {
                self.tr(
                    "Service non configuré : aucun envoi ni collecte.",
                    "Service not configured: no sending or collection.",
                )
            }
        } else if self.feedback_status.is_empty() {
            self.tr(
                "10–2000 caractères. Message et version envoyés au développeur.",
                "10–2000 characters. Message and version sent to the developer.",
            )
        } else {
            self.feedback_status.clone()
        }
    }

    fn email_label(&self) -> String {
        self.tr("E-mail pour la réponse (facultatif)", "Email for replies (optional)")
    }

    fn send(&mut self, body: String, email: String) {
        if !self.can_send() {
            return;
        }
        if !crate::valid_feedback_email(&email) {
            self.feedback_status = self.tr(
                "Saisissez une adresse e-mail valide ou laissez le champ vide.",
                "Enter a valid email address or leave it blank.",
            );
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.sending = Some(rx);
        let lang = self.prefs.language.clone();
        thread::spawn(move || {
            let _ = tx.send(if send_feedback(&body, &email).is_ok() {
                let status = localized(
                    &lang,
                    "Merci, votre retour a été envoyé.",
                    "Thank you, your feedback was sent.",
                );
                (status, Some(body))
            } else {
                let status = localized(
                    &lang,
                    "Envoi impossible. Vérifiez la connexion et le texte (10–2000 caractères).",
                    "Could not send. Check connection and text (10–2000 characters).",
                );
                (status, None)
            });
        });
    }

    /// Something else was pressed: Play and the countdown begin anew.
    fn start_over(&mut self) {
        self.play = false;
        self.ready_at = Some(Instant::now());
        self.app.set(|v| v.leaving = false);
    }

    fn turn_page(&mut self, page: &str) {
        self.improvements = page == "improvements";
        self.card_shown &= page != "news";
    }

    /// The answers name their cards, so that none of them reaches a question that has just come.
    fn answer(&mut self, v: &View, action: &str) -> bool {
        // Without the names of cards, as when the window cannot read them, Play only starts the game.
        if let Some(seen) = action.strip_prefix("play:").or((action == "play").then_some("")) {
            // Before anything is refused or stopped.
            if self.game_is_open() {
                self.play = false;
            } else if self.app.play_without(&seen.split(',').collect::<Vec<_>>()) {
                self.play = true;
                self.app.cancel();
            }
        } else if let Some(card) = action.strip_prefix("install:") {
            let asked = v.question() == card.split('+').next() || (card == "hd" && v.hd_state == HdState::Asking);
            if self.app.install_card(card) {
                self.play = false;
                // As below. A card that was opened to install it stays.
                if asked {
                    self.card_shown = self.shows_improvements();
                    self.improvements = false;
                }
            }
        } else if let Some(name) = action.strip_prefix("pick:local:movies-") {
            self.app.choose_movies(name);
        } else if action.starts_with("again:") {
            self.app.try_again(action);
            self.play = false;
        } else {
            // Without a name it is not clear what would be answered.
            return action == "install";
        }
        true
    }

    pub(crate) fn action(&mut self, action: &str) {
        // Something else is done now. Play finds out again.
        if ["install", "pick:", "pack:", "again:"].iter().any(|name| action.starts_with(name)) {
            self.app.set(|v| v.game_open = false);
        }
        let v = self.look();
        if self.together {
            if self.answer(&v, action) {
                return;
            }
        } else if matches!(v.phase, Phase::OfferFrenchPack | Phase::OfferHd) && self.view.phase != v.phase && action != "quit" {
            return;
        }
        if v.phase == Phase::OfferHd {
            // The button that refuses has just taken the place of Play.
            if action == "play" && self.offered_at.is_some_and(|t| t.elapsed().as_secs() < 1) {
                return;
            }
            let size = action.strip_prefix("pick:local:movies-");
            if let Some(name) = size {
                self.app.choose_movies(name);
            }
            if size.is_some() || matches!(action, "game-language" | "cancel-picker" | "close-picker") {
                self.movie_sizes = action == "game-language" && !self.movie_sizes;
                return;
            }
        }
        match action {
            "game-language" | "cancel-picker" | "close-picker" if self.together || !v.phase.has_offer() => {
                self.app.game_language_command(action);
                self.feedback = false;
                self.start_over();
                return;
            }
            command if ["pack:", "zip-folder", "pick:install:"].iter().any(|name| command.starts_with(name)) => {
                self.app.list_command(command);
                self.start_over();
                return;
            }
            command if command.starts_with("pick:") => {
                self.app.game_language_command(command);
                self.start_over();
                // The card of the patch says the rest, once its helper has told whether there is one.
                if self.together && command.starts_with("pick:patch:") {
                    self.feedback = false;
                    self.turn_page("improvements");
                    self.app.look_at_improvements();
                }
                return;
            }
            "news" | "improvements" | "feedback" | "language" if !v.pack.working => {
                self.app.pack_command(if action == "language" {
                    "open"
                } else {
                    "close"
                });
                self.feedback = action == "feedback";
                self.turn_page(action);
                self.start_over();
            }
            // Both can be read while a language is installed.
            "news" | "improvements" if !v.pack.open => self.turn_page(action),
            "play" | "auto" | "install" if v.phase.has_offer() => {
                // The news come back with the card. Improvements opened after the answer stay.
                self.card_shown = self.shows_improvements();
                self.improvements = false;
                self.play = false;
                self.app.respond(action != "play");
            }
            "play" if !v.busy() && !v.phase.fatal() => {
                self.play = true;
                self.app.cancel();
            }
            "quit" if !v.busy() => {
                self.closing = true;
                self.app.stop();
            }
            "auto" | "auto-start" => {
                self.prefs.auto_play = !self.prefs.auto_play;
                self.game_asked = None;
                self.ready_at = Some(Instant::now());
            }
            "previous" | "next" | "apply" | "remove" | "refresh" if v.pack.open => {
                self.app.pack_command(action);
                self.play = false;
            }
            _ => {}
        }
        if self.together && action == "improvements" {
            self.app.look_at_improvements();
        }
        if !self.app.preview && (cfg!(unix) || matches!(action, "auto" | "auto-start")) {
            save_preferences(&self.app.root, &self.prefs);
        }
    }

    // Snapshot once per tick, never hold the application lock while calling
    // the window system (which may dispatch more messages synchronously).
    pub(crate) fn tick(&mut self) -> Next {
        let v = self.look();
        let v = self.watch_the_game(v);
        if !v.pack.language.is_empty() && self.prefs.language != v.pack.language {
            self.prefs.language.clone_from(&v.pack.language);
            if cfg!(windows) {
                self.feedback_status.clear();
            }
        }
        // With all the questions on one page, a feedback that is being written stays open.
        if v.pack.open
            || v.pack.picker_open
            || (!self.together && matches!(v.phase, Phase::OfferFrenchPack | Phase::OfferHd))
        {
            self.feedback = false;
        }
        self.patch = v.phase.offer().or(self.patch);
        let (cards, before) = (open_cards(&v), open_cards(&self.view));
        if cards == [""; 2] {
            self.card_shown &= before == cards;
        } else if working_cards(&v).iter().zip(working_cards(&self.view)).any(|(card, before)| !card.is_empty() && *card != before) {
            self.card_shown = true;
        }
        self.movie_sizes &= v.phase == Phase::OfferHd;
        if v.phase == Phase::OfferHd && self.view.phase != v.phase {
            self.offered_at = Some(Instant::now());
        }
        if let Some(rx) = &self.sending {
            if let Ok((status, sent)) = rx.try_recv() {
                // What was changed meanwhile stays.
                if sent.is_some_and(|sent| sent == crate::load_draft(&self.app.root)) {
                    crate::save_draft(&self.app.root, "");
                }
                self.feedback_status = status;
                self.sending = None;
            }
        }
        if v.phase.has_offer()
            || (v.phase.preparation_failed() && self.view.phase != v.phase)
        {
            self.play = false;
        }
        if v.ready || (self.together && v.question().is_some()) {
            // What a job of the list has come to can be read first.
            if (self.view.pack.picker_pending && !v.pack.picker_pending)
                || (self.view.pack.working && !v.pack.working)
                || (self.view.holds_the_start() && !v.holds_the_start())
            {
                self.ready_at = Some(Instant::now());
            }
            self.ready_at.get_or_insert_with(Instant::now);
        } else if !v.leaving {
            // Otherwise the countdown is over, and the game waits only for what is going on.
            self.ready_at = None;
        }
        self.view = v;
        if (self.view.phase == Phase::RestartPending && self.sending.is_none())
            || (self.closing && (self.view.ready || self.app.preview))
        {
            return Next::Close;
        }
        let asked = self.view.question().is_some();
        if (asked || self.view.hd_state == HdState::Checking)
            && self.sending.is_none()
            && self.auto_start()
            && self.seconds_left() == 0
        {
            // No answer: the question comes again at the next start. What is behind it, as the
            // update of a language, is done first.
            if !self.game_is_open() {
                if asked {
                    self.app.play_without(&[]);
                } else {
                    self.app.cancel();
                }
            }
            self.view = self.look();
            return Next::Wait;
        }
        if self.view.ready
            && !self.view.phase.fatal()
            && self.sending.is_none()
            && !self.view.hd_ends()
            && (self.play || (self.auto_start() && self.seconds_left() == 0))
        {
            // Opened meanwhile, or the window is an older one. It stays and says so.
            if self.game_is_open() {
                self.play = false;
                self.view = self.look();
                return Next::Wait;
            }
            return Next::Launch;
        }
        Next::Wait
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::{Mode, Offer, PackUpdate};
    use std::time::Duration;

    pub(crate) fn controls(root: &std::path::Path) -> Controls {
        let app = App::new(root.to_owned(), vec![], false);
        Controls::new(
            &app,
            Preferences {
                language: "en".into(),
                auto_play: true,
            },
        )
    }

    #[test]
    fn a_job_of_the_closed_list_starts_the_countdown_again() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut ui = controls(tmp.path());
        ui.app.set(|v| (v.ready, v.pack.working) = (true, true));
        assert!(ui.tick() == Next::Wait);
        ui.ready_at = Some(Instant::now() - Duration::from_secs(60));
        ui.app.set(|v| v.pack.working = false);
        assert!(ui.tick() == Next::Wait && ui.auto_start() && ui.seconds_left() > 0);
        Ok(())
    }

    #[test]
    fn auto_play_is_opt_in_and_survives_restart() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        assert!(!crate::load_preferences(root).auto_play);
        std::fs::create_dir(root.join("modern-ui"))?;
        std::fs::write(
            root.join("modern-ui/launcher.json"),
            br#"{"language":"fr"}"#,
        )?;
        for enabled in [false, true, false] {
            let app = App::new(root.to_owned(), vec![], false);
            let mut ui = Controls::new(&app, crate::load_preferences(root));
            assert_eq!(ui.prefs.language, "fr");
            assert_eq!(ui.prefs.auto_play, enabled);
            app.set(|v| v.ready = true);
            ui.tick();
            ui.ready_at = Some(Instant::now() - Duration::from_secs(8));
            assert_eq!(ui.tick() == Next::Launch, enabled);
            ui.action("auto");
        }
        Ok(())
    }

    #[test]
    fn main_game_language_picker_and_advanced_management() -> Result<()> {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        std::fs::create_dir(root.join("modern-ui"))?;
        let preferences = root.join("modern-ui/launcher.json");
        let unchanged = br#"{ "language": "en", "auto_play": true }"#;
        std::fs::write(&preferences, unchanged)?;
        let mut ui = controls(root);
        ui.app.set(|v| v.ready = true);
        let wait = |ui: &mut Controls| {
            let start = Instant::now();
            while ui.app.snapshot().pack.working {
                assert!(start.elapsed() < Duration::from_secs(3));
                thread::sleep(Duration::from_millis(10));
            }
            assert!(ui.tick() == Next::Wait);
        };

        ui.action("game-language");
        wait(&mut ui);
        assert!(ui.view.pack.picker_open && !ui.view.pack.open);
        assert!(ui.view.pack.picker_choices.iter().any(|entry| entry.command() == "language"));
        ui.ready_at = Some(Instant::now() - Duration::from_secs(8));
        assert!(ui.tick() == Next::Wait);

        ui.action("pick:download:off"); // not the advertised action
        assert!(ui.view.pack.picker_open);
        ui.action("pick:local:off");
        wait(&mut ui);
        assert!(!ui.view.pack.picker_open);
        assert_eq!(std::fs::read(root.join("modern-ui/language-packs/selected"))?, b"off\n");
        assert_eq!(std::fs::read(&preferences)?, unchanged);
        assert!(ui.seconds_left() > 0);

        ui.action("language");
        wait(&mut ui);
        assert!(ui.view.pack.open && !ui.view.pack.picker_open);
        ui.action("news");
        assert!(ui.tick() == Next::Wait && !ui.view.pack.open);
        Ok(())
    }

    #[test]
    fn countdown_pauses_on_tabs_and_restarts_on_return() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut ui = controls(tmp.path());
        ui.app.set(|v| v.ready = true);
        assert!(ui.tick() == Next::Wait);
        assert_eq!(ui.seconds_left(), 4);
        ui.action("feedback");
        ui.ready_at = Some(Instant::now() - Duration::from_secs(5));
        assert!(ui.tick() == Next::Wait);
        ui.action("news");
        assert!(ui.tick() == Next::Wait);
        assert_eq!(ui.seconds_left(), 4);
        ui.ready_at = Some(Instant::now() - Duration::from_secs(5));
        ui.app.set(|v| v.pack.open = true);
        assert!(ui.tick() == Next::Wait);
        ui.app.set(|v| v.pack.open = false);
        assert!(ui.tick() == Next::Launch);
        Ok(())
    }

    #[test]
    fn improvements_hold_the_countdown_until_they_are_left_or_answered() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut ui = controls(tmp.path());
        ui.app.set(|v| v.ready = true);
        for (action, held) in [("improvements", true), ("news", false), ("improvements", true), ("feedback", true)] {
            ui.action(action);
            assert_eq!(ui.improvements, action == "improvements");
            ui.ready_at = Some(Instant::now() - Duration::from_secs(5));
            assert_eq!(ui.tick() == Next::Wait, held, "{action}");
        }
        // An answer brings the news back, and with them the countdown.
        ui.app.set_phase(Phase::Awaiting(Offer::EnglishHotfix));
        ui.action("improvements");
        assert!(ui.tick() == Next::Wait && ui.improvements);
        ui.action("play");
        ui.app.set_phase(Phase::Current);
        assert!(ui.tick() == Next::Wait && !ui.improvements);
        Ok(())
    }

    #[test]
    fn the_page_on_screen_is_the_one_that_holds_the_countdown() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut ui = controls(tmp.path());
        ui.app.set(|v| v.ready = true);
        assert!(ui.tick() == Next::Wait);
        let later = |ui: &mut Controls| {
            ui.ready_at = Some(Instant::now() - Duration::from_secs(5));
            ui.tick() == Next::Launch
        };
        // Turned while a language is installed.
        for (page, starts) in [("improvements", false), ("news", true)] {
            ui.app.set(|v| v.pack.working = true);
            assert!(ui.tick() == Next::Wait);
            ui.action(page);
            ui.app.set(|v| v.pack.working = false);
            assert!(ui.tick() == Next::Wait);
            assert_eq!((later(&mut ui), ui.shows_improvements()), (starts, !starts), "{page}");
        }
        // Left for the feedback, which the list of languages closes.
        ui.action("improvements");
        ui.action("feedback");
        ui.app.set(|v| v.pack.picker_open = true);
        assert!(!later(&mut ui) && !ui.feedback);
        ui.app.set(|v| v.pack.picker_open = false);
        assert!(later(&mut ui) && !ui.shows_improvements());
        // A card that came by itself holds nothing, and the news stay open once they are chosen.
        ui.app.set_phase(Phase::FrenchPackChoice(true));
        assert!(later(&mut ui) && ui.shows_improvements());
        ui.action("news");
        assert!(later(&mut ui) && !ui.shows_improvements());
        ui.app.set_phase(Phase::FrenchPackFailed);
        assert!(!later(&mut ui) && ui.shows_improvements());
        // After an answer the card stays until the work is done. Its end does not close what is
        // being read, if the player has opened the page since.
        for read in [false, true] {
            ui.app.set_phase(Phase::Awaiting(Offer::EnglishHotfix));
            for action in ["news", "improvements", "install"] {
                ui.tick();
                ui.action(action);
            }
            ui.tick();
            assert!(ui.shows_improvements() && !ui.improvements);
            if read {
                ui.action("improvements");
            }
            ui.app.set_phase(Phase::Current);
            assert_eq!((later(&mut ui), ui.shows_improvements()), (!read, read));
        }
        Ok(())
    }

    #[test]
    fn the_automatic_start_is_not_an_answer() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        std::fs::create_dir(tmp.path().join("modern-ui"))?;
        let mut ui = controls(tmp.path());
        for (phase, auto_play) in [(Phase::Awaiting(Offer::English), false), (Phase::OfferFrenchPack, true)] {
            ui.app.set_phase(phase);
            assert!(ui.tick() == Next::Wait);
            ui.action("auto-start");
            assert_eq!((ui.app.phase(), ui.prefs.auto_play), (phase, auto_play));
            assert_eq!(crate::load_preferences(tmp.path()).auto_play, auto_play);
        }
        Ok(())
    }

    #[test]
    fn explicit_choices_and_irreversible_steps() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        for (action, choice) in [("play", false), ("auto", true), ("install", true)] {
            let mut ui = controls(tmp.path());
            ui.app.set_phase(Phase::Awaiting(Offer::French));
            ui.action(action);
            assert_eq!(
                ui.app.phase(),
                Phase::Preparing(Offer::French.response(choice))
            );
            assert!(ui.tick() == Next::Wait);
            assert!(!ui.play);
            assert!(ui.prefs.auto_play);
            ui.action("quit");
            assert!(!ui.closing);
            assert!(!ui.app.stopped());
        }
        let mut ui = controls(tmp.path());
        ui.app.set_phase(Phase::Awaiting(Offer::EnglishHotfix));
        ui.action("quit");
        assert_eq!(ui.app.phase(), Phase::Awaiting(Offer::EnglishHotfix));
        assert!(ui.app.stopped());
        Ok(())
    }

    #[test]
    fn skip_is_cleared_by_an_offer_and_does_not_change_auto_play() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        std::fs::create_dir(tmp.path().join("modern-ui"))?;
        let mut ui = controls(tmp.path());
        ui.action("auto");
        assert!(!crate::load_preferences(tmp.path()).auto_play);
        ui.action("play");
        assert!(ui.play && ui.app.cancelled() && !ui.app.stopped());
        ui.app.set_phase(Phase::Awaiting(Offer::English));
        assert!(ui.tick() == Next::Wait && !ui.play);
        assert_eq!(ui.app.phase(), Phase::Awaiting(Offer::English));
        ui.action("play");
        assert_eq!(ui.app.phase(), Phase::Preparing(Mode::Decline));
        ui.app.set(|v| {
            v.phase = Phase::Skipped;
            v.ready = true;
        });
        ui.ready_at = Some(Instant::now() - Duration::from_secs(5));
        assert!(ui.tick() == Next::Wait);
        assert!(!crate::load_preferences(tmp.path()).auto_play);
        ui.action("play");
        assert!(ui.tick() == Next::Launch);
        Ok(())
    }

    #[test]
    fn failed_preparation_needs_a_fresh_play_click() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut ui = controls(tmp.path());
        ui.action("play");
        assert!(ui.app.cancelled() && !ui.app.stopped());
        ui.app.set(|v| {
            v.ready = true;
            v.phase = Phase::PreparationFailed
        });
        assert!(ui.tick() == Next::Wait);
        ui.ready_at = Some(Instant::now() - Duration::from_secs(5));
        assert!(ui.tick() == Next::Wait);
        ui.action("play");
        assert!(ui.tick() == Next::Launch);
        ui.app.set(|v| v.phase = Phase::RecoveryFailed);
        assert!(ui.tick() == Next::Wait);
        Ok(())
    }

    /// As with a window that shows both improvements at once.
    fn together(root: &std::path::Path) -> Controls {
        let _ = std::fs::create_dir(root.join("modern-ui"));
        let mut ui = controls(root);
        ui.together = true;
        ui
    }

    fn skips_hd(root: &std::path::Path) -> bool {
        std::fs::read_to_string(root.join("modern-ui/settings.ini")).is_ok_and(|text| text.contains("SkipHdOffer=1"))
    }

    #[test]
    fn play_refuses_only_the_cards_that_were_seen() -> Result<()> {
        let uap = Phase::Awaiting(Offer::English);
        let refused = Phase::Preparing(Mode::Decline);
        for (question, seen, phase, hd) in [
            (uap, "uap,hd", refused, HdState::Refused),
            (uap, "uap", refused, HdState::Asking),
            (uap, "hd", Phase::Skipped, HdState::Refused),
            (uap, "", Phase::Skipped, HdState::Asking),
            // Another question has taken the place of the one that was seen.
            (uap, "french", Phase::Skipped, HdState::Asking),
            (Phase::Awaiting(Offer::EnglishHotfix), "uap", Phase::Skipped, HdState::Asking),
            (Phase::Awaiting(Offer::EnglishHotfix), "hotfix", Phase::Preparing(Mode::DeclineHotfix), HdState::Asking),
            (Phase::OfferFrenchPack, "uap", Phase::Skipped, HdState::Asking),
            (Phase::OfferFrenchPack, "french,hd", Phase::FrenchPackChoice(false), HdState::Refused),
            (Phase::Current, "hd", Phase::Current, HdState::Refused),
            (Phase::Current, "uap", Phase::Current, HdState::Asking),
        ] {
            let tmp = tempfile::tempdir()?;
            let mut ui = together(tmp.path());
            ui.app.set(|v| {
                v.phase = question;
                v.hd_state = HdState::Asking;
            });
            assert!(ui.tick() == Next::Wait && !ui.shows_improvements());
            ui.action(&format!("play:{seen}"));
            let v = ui.app.snapshot();
            assert_eq!((v.phase, v.hd_state), (phase, hd), "{question:?} {seen}");
            assert_eq!(skips_hd(tmp.path()), hd == HdState::Refused, "{question:?} {seen}");
            assert!(ui.play && v.leaving && ui.app.cancelled() && !ui.app.stopped());
            // A second press while the rest is checked does not bring other questions back.
            ui.app.set_phase(Phase::Current);
            ui.action("play:");
            assert!(ui.app.snapshot().leaving);
            // One press is enough, and no other question holds the start.
            ui.app.set(|v| {
                v.phase = Phase::Current;
                v.ready = true;
            });
            assert!(ui.tick() == Next::Launch);
        }
        Ok(())
    }

    #[test]
    fn nothing_but_an_answer_answers() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        // Play during the update is no refusal, and what would ask after it waits for the next start.
        let mut ui = together(tmp.path());
        ui.action("play:");
        assert!(ui.play && ui.app.cancelled() && ui.app.snapshot().leaving);
        ui.app.set(|v| (v.phase, v.hd_state, v.ready) = (Phase::Skipped, HdState::Asking, true));
        assert!(ui.tick() == Next::Launch && !skips_hd(tmp.path()));
        let mut ui = together(tmp.path());
        ui.app.set_phase(Phase::Awaiting(Offer::English));
        ui.app.cancel();
        assert!(ui.tick() == Next::Wait);
        // Installing takes back that earlier press.
        ui.action("install:hotfix");
        assert!(ui.app.phase().has_offer() && ui.app.cancelled());
        ui.action("install:uap");
        assert_eq!(ui.app.phase(), Phase::Preparing(Mode::Install));
        assert!(!ui.app.cancelled() && ui.tick() == Next::Wait);
        // Nothing can be started or closed during the installation, but HD can be agreed to.
        ui.action("play:uap,hd");
        ui.action("quit");
        assert!(!ui.play && !ui.app.cancelled() && !ui.app.stopped());
        ui.app.set(|v| v.hd_state = HdState::Asking);
        ui.action("install:hd");
        assert_eq!(ui.app.snapshot().hd_state, HdState::Waiting);

        // A language without its patch leads to the card of the patch, from every page.
        let mut ui = together(tmp.path());
        ui.app.set(|v| {
            v.phase = Phase::Current;
            v.ready = true;
        });
        ui.action("feedback");
        ui.action("pick:patch:ru");
        assert!(ui.tick() == Next::Wait && ui.shows_improvements() && !ui.feedback);
        assert_eq!(ui.app.snapshot().patch, crate::Patch::Checking);

        // Closing, the other pages and the automatic start are no answers either.
        let mut ui = together(tmp.path());
        let open = (Phase::Awaiting(Offer::English), HdState::Asking);
        ui.app.set(|v| (v.phase, v.hd_state) = open);
        for action in ["news", "feedback", "improvements", "auto-start", "install", "quit"] {
            ui.action(action);
            ui.tick();
            let v = ui.app.snapshot();
            assert_eq!((v.phase, v.hd_state), open, "{action}");
        }
        assert!(ui.app.stopped() && !skips_hd(tmp.path()));

        // A window that could not read the names still starts the game, and refuses nothing.
        let mut ui = together(tmp.path());
        ui.app.set(|v| (v.phase, v.hd_state) = open);
        ui.action("play");
        let v = ui.app.snapshot();
        assert!(ui.play && v.leaving && (v.phase, v.hd_state) == (Phase::Skipped, HdState::Asking));
        Ok(())
    }

    #[test]
    fn questions_do_not_interrupt_a_feedback() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        for both in [true, false] {
            let mut ui = together(tmp.path());
            ui.together = both;
            ui.action("feedback");
            ui.app.set_phase(Phase::OfferFrenchPack);
            assert!(ui.tick() == Next::Wait);
            assert_eq!(ui.feedback, both);
            ui.action("improvements");
            assert!(ui.tick() == Next::Wait && !ui.feedback && ui.shows_improvements());
        }
        Ok(())
    }

    #[test]
    fn the_game_starts_after_the_helper_and_the_countdown_after_the_improvements() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut ui = together(tmp.path());
        ui.app.set(|v| {
            v.phase = Phase::Current;
            v.ready = true;
        });
        for state in [HdState::Waiting, HdState::Downloading, HdState::Failed(5)] {
            ui.app.set(|v| v.hd_state = state);
            ui.tick();
            ui.ready_at = Some(Instant::now() - Duration::from_secs(8));
            assert!(ui.tick() == Next::Wait, "{state:?}");
            ui.app.set(|v| v.hd_state = HdState::Installed);
            assert!(ui.tick() == Next::Wait && ui.seconds_left() == 4, "{state:?}");
        }
        ui.ready_at = Some(Instant::now() - Duration::from_secs(8));
        assert!(ui.tick() == Next::Launch);

        ui.app.set(|v| {
            v.hd_state = HdState::Downloading;
            v.hd_running = true;
        });
        ui.action("play:hd");
        assert!(ui.play && ui.app.cancelled() && ui.tick() == Next::Wait);
        ui.app.set(|v| {
            v.hd_state = HdState::InGame;
            v.hd_running = false;
        });
        assert!(ui.tick() == Next::Launch);
        Ok(())
    }

    #[test]
    fn no_question_opens_its_page_or_holds_the_start() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let over = |ui: &mut Controls| {
            ui.ready_at = Some(Instant::now() - Duration::from_secs(5));
            ui.tick() == Next::Launch
        };
        for question in [Phase::Awaiting(Offer::English), Phase::OfferFrenchPack] {
            let mut ui = together(tmp.path());
            ui.app.set(|v| (v.phase, v.hd_state) = (question, HdState::Asking));
            assert!(ui.tick() == Next::Wait && !ui.shows_improvements());
            assert!(ui.auto_start() && ui.seconds_left() == 4);
            // Its page holds the countdown while it is open, and so does a feedback.
            for page in ["improvements", "feedback"] {
                ui.action(page);
                assert!(!over(&mut ui) && ui.app.phase() == question, "{page}");
            }
            ui.action("news");
            assert!(ui.tick() == Next::Wait && ui.seconds_left() == 4);
            // The end of the countdown refuses nothing and stops nothing.
            assert!(!over(&mut ui));
            let v = ui.app.snapshot();
            assert!(v.leaving && (v.phase, v.hd_state) == (Phase::Skipped, HdState::Asking));
            assert!(!ui.app.cancelled() && !skips_hd(tmp.path()));
            // What was behind the question goes on, and the game starts after it at once.
            ui.app.set(|v| v.pack_update = Some(PackUpdate::Downloading("Deutsch".into())));
            assert!(ui.tick() == Next::Wait);
            ui.app.set(|v| (v.phase, v.pack_update, v.ready) = (Phase::Current, None, true));
            assert!(ui.tick() == Next::Launch);
        }
        // Another page takes Play back, and then the countdown is seen in full.
        let mut ui = together(tmp.path());
        ui.action("play:");
        ui.action("feedback");
        ui.action("news");
        assert!(!ui.play && !ui.app.snapshot().leaving);
        assert!(!over(&mut ui));
        ui.app.set(|v| (v.phase, v.ready) = (Phase::Current, true));
        assert!(ui.tick() == Next::Wait && ui.seconds_left() == 4);
        // The HD files are not waited for either.
        let mut ui = together(tmp.path());
        ui.app.set(|v| (v.phase, v.hd_state, v.ready) = (Phase::Current, HdState::Checking, true));
        assert!(ui.tick() == Next::Wait && ui.auto_start() && !ui.app.cancelled());
        assert!(!over(&mut ui) && ui.app.cancelled());
        ui.app.set(|v| v.hd_state = HdState::Unknown);
        assert!(ui.tick() == Next::Launch);
        // An installation opens the page. While the other question is on it, the game waits.
        let mut ui = together(tmp.path());
        ui.app.set(|v| (v.phase, v.hd_state) = (Phase::Preparing(Mode::Install), HdState::Asking));
        assert!(ui.tick() == Next::Wait && ui.shows_improvements());
        ui.app.set(|v| (v.phase, v.ready) = (Phase::Current, true));
        assert!(ui.tick() == Next::Wait && !over(&mut ui) && ui.shows_improvements());
        ui.action("news");
        assert!(ui.tick() == Next::Wait && over(&mut ui));
        // An older window shows nothing else, and waits for the answer.
        let mut ui = controls(tmp.path());
        ui.app.set_phase(Phase::Awaiting(Offer::English));
        assert!(ui.tick() == Next::Wait && !ui.auto_start());
        assert!(!over(&mut ui) && ui.app.phase().has_offer());
        Ok(())
    }

    #[test]
    fn an_older_window_gets_one_question_at_a_time() {
        let view = |phase, hd_state, ready| {
            let v = View { phase, hd_state, ready, ..View::default() }.one_by_one();
            (v.phase, v.ready)
        };
        let patch = Phase::Awaiting(Offer::English);
        // HD comes after everything else, whenever it was found.
        for state in [HdState::Checking, HdState::Asking, HdState::Waiting, HdState::Downloading, HdState::Failed(5)] {
            assert_eq!(view(patch, state, false), (patch, false));
            assert_eq!(view(Phase::PreparationFailed, state, true), (Phase::PreparationFailed, true));
        }
        for (state, phase, ready) in [
            (HdState::Checking, Phase::Current, false),
            (HdState::Asking, Phase::OfferHd, false),
            (HdState::Waiting, Phase::HdDownload, false),
            (HdState::Downloading, Phase::HdDownload, false),
            (HdState::Failed(5), Phase::HdFailed(5), true),
            (HdState::Refused, Phase::Current, true),
            (HdState::Installed, Phase::Current, true),
            (HdState::Unavailable(5), Phase::Current, true),
        ] {
            assert_eq!(view(Phase::Current, state, true), (phase, ready), "{state:?}");
            // A language that could not be updated leaves the lines to the HD files, until they fail too.
            let pack_update = Some(PackUpdate::Failed("Deutsch".into()));
            let v = View { phase: Phase::Current, hd_state: state, ready: true, pack_update, ..View::default() }.one_by_one();
            assert_eq!(v.pack_update.is_none(), matches!(phase, Phase::OfferHd | Phase::HdDownload), "{state:?}");
        }
    }

    #[test]
    fn restart_waits_for_pending_feedback() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut ui = controls(tmp.path());
        let (tx, rx) = mpsc::channel();
        ui.sending = Some(rx);
        ui.app.set(|v| v.phase = Phase::RestartPending);
        assert!(ui.tick() == Next::Wait);
        tx.send(("sent".into(), None))?;
        assert!(ui.tick() == Next::Close);
        assert_eq!(ui.feedback_status, "sent");
        Ok(())
    }
}
