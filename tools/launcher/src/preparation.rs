use crate::packs::{LanguageChoice, PatchLanguage};
use crate::*;
use renaissance_desktop::uap_protocol::{INSTALLED_ENGLISH, INSTALLED_FRENCH, UNKNOWN_GAME, UNKNOWN_PATCH};
use std::process::Command;

const HELPER: &str = if cfg!(windows) {
    "ArcanumModern/uap/uap-helper.exe"
} else {
    "ArcanumModern/uap/uap-helper"
};

/// What is known about the patch while no phase speaks about it.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Patch {
    /// The start only learns whether there is something to ask.
    #[default]
    Unknown,
    /// The page was opened, so the helper is asked, or will be.
    Checking,
    /// Refused before. It can still be installed, and nothing asks again.
    Available(Offer),
    /// Agreed to on the page. Another job ends first.
    Queued(Offer),
    /// Together with its Hotfixes, in this language.
    Installed(&'static str),
    Unavailable(Reason),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Reason {
    OldSystem,
    UnknownGame,
    UnknownPatch,
    Other,
}

/// What "Try again" repeats.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Again {
    Play,
    Start,
    Patch,
    Hd,
}

impl Again {
    /// The answer of the window. It knows itself which cards Play refuses.
    pub fn command(self) -> &'static str {
        match self {
            Self::Play => "play",
            Self::Start => "again:start",
            Self::Patch => "again:patch",
            Self::Hd => "again:hd",
        }
    }
}

impl Patch {
    pub fn offer(self) -> Option<Offer> {
        match self {
            Self::Available(offer) | Self::Queued(offer) => Some(offer),
            _ => None,
        }
    }
}

/// The name of a patch in the answers of the window.
pub fn offer_name(offer: Offer) -> &'static str {
    if offer.hotfix() {
        "hotfix"
    } else {
        "uap"
    }
}

impl View {
    /// The question that waits for an answer, by its name in the answers of the window.
    pub fn question(&self) -> Option<&'static str> {
        match self.phase {
            Phase::OfferFrenchPack => Some("french"),
            phase => phase.offer().map(offer_name),
        }
    }

    pub fn asks(&self) -> bool {
        self.question().is_some() || self.hd_state == HdState::Asking
    }

    /// Play has found the game open. A job that goes on has more to tell.
    pub fn tells_of_the_game(&self) -> bool {
        self.game_open && !self.busy()
    }

    /// What the lines below Play tell of, if it can be tried again. No second job begins beside
    /// another one.
    pub fn again(&self) -> Option<Again> {
        if self.tells_of_the_game() {
            return Some(Again::Play);
        }
        if !self.ready || self.busy() || self.pack_update.is_some() {
            return None;
        }
        match (self.hd_state, self.phase) {
            // That would end the same way.
            (HdState::Failed(crate::hd_offer::UNSAFE_DRIVE), _) if self.resting() => None,
            (HdState::Failed(_), _) if self.resting() => Some(Again::Hd),
            (HdState::Downloading, _) if self.resting() => None,
            (_, Phase::Offline | Phase::UpdateFailed | Phase::GameRunning) => Some(Again::Start),
            (_, Phase::PreparationFailed) => Some(Again::Patch),
            _ => None,
        }
    }

    fn answer(&mut self, install: bool) {
        match self.phase {
            Phase::OfferFrenchPack => self.phase = Phase::FrenchPackChoice(install),
            Phase::Awaiting(offer) => {
                self.phase = Phase::Preparing(offer.response(install));
                self.stage = "check".into();
            }
            _ => {}
        }
    }

    /// No patch is offered that could bring the chosen language: what is left is the reason why
    /// it does not fit.
    fn language_without_patch(&mut self) {
        if let Some(reason) = self.patch_language.take().and_then(|l| l.picked) {
            self.pack.picker_status = reason;
        }
    }

    /// The language that comes after its patch, at this moment.
    pub fn coming_language(&self) -> Option<&PatchLanguage> {
        let now = self.pack.picker_pending && matches!(self.patch, Patch::Installed(_));
        self.patch_language.as_ref().filter(|_| now)
    }

    /// The patch and the languages go before the HD files: one job at a time.
    pub fn others_turn(&self) -> bool {
        self.pack.job
            || self.start_again
            || matches!(self.patch, Patch::Queued(_))
            || matches!(self.phase, Phase::Preparing(_) | Phase::FrenchPackChoice(true))
            || matches!(self.pack_update, Some(PackUpdate::Downloading(_) | PackUpdate::Installing(_)))
    }

    /// Nothing but the HD files goes on, so the lines below Play are theirs.
    pub fn resting(&self) -> bool {
        self.pack_update.is_none()
            && match self.phase {
                Phase::Updated | Phase::Current | Phase::Skipped | Phase::Offline | Phase::UpdateFailed => self.ready,
                Phase::HdDownload | Phase::HdFailed(_) => true,
                _ => self.question().is_some(),
            }
    }

    /// A failure is told. The HD files can go on below it.
    pub fn failed(&self) -> bool {
        self.ready
            && (self.phase.preparation_failed()
                || matches!(self.pack_update, Some(PackUpdate::Failed(_) | PackUpdate::NotInstalled(_))))
    }

    /// An improvement waits for its turn or its end. The countdown comes after it.
    pub fn holds_the_start(&self) -> bool {
        matches!(self.patch, Patch::Queued(_)) || self.hd_state.holds_the_start()
    }

    /// What an older window can show: one question at a time, and the HD files after everything
    /// else, in phases of their own.
    pub fn one_by_one(mut self) -> Self {
        // Its Install answers the open question, so what was refused must not have one too.
        if matches!(self.patch, Patch::Available(_)) {
            self.patch = Patch::Unknown;
        }
        if self.hd_state == HdState::Refused {
            self.hd_state = HdState::Unknown;
        }
        self.pack.picker_choices.iter_mut().for_each(LanguageChoice::forget_patch);
        if self.pack.picker_fixed {
            // It cannot install without choosing.
            self.pack.picker_choices.retain(LanguageChoice::manages);
        }
        // It has no card for the language.
        self.patch_language = None;
        if !self.ready || self.phase.fatal() || self.phase.preparation_failed() {
            self.hd_state = HdState::Unknown;
            return self;
        }
        self.phase = match self.hd_state {
            HdState::Checking => self.phase,
            HdState::Asking => Phase::OfferHd,
            HdState::Waiting | HdState::Downloading => Phase::HdDownload,
            HdState::Failed(code) => Phase::HdFailed(code),
            _ => return self,
        };
        self.ready = matches!(self.hd_state, HdState::Failed(_));
        // Its message would stand in the place of theirs. After a failure both have room.
        if !matches!(self.hd_state, HdState::Checking | HdState::Failed(_)) {
            self.pack_update = None;
        }
        if self.phase == Phase::OfferHd {
            self.pack.open = false;
        }
        self
    }

    pub fn finish_preparation(&mut self) {
        // Publish completion only once the new labels and picker are ready.
        if !matches!(self.pack_update, Some(PackUpdate::Failed(_) | PackUpdate::NotInstalled(_))) {
            self.pack_update = None;
        }
        self.ready = true;
    }

    pub fn busy(&self) -> bool {
        self.pack.working
            || matches!(self.patch, Patch::Queued(_))
            || matches!(self.pack_update, Some(PackUpdate::Installing(_)))
            || matches!(
                self.phase,
                Phase::Installing
                    | Phase::RestartPending
                    | Phase::Probing
                    | Phase::Preparing(_)
                    | Phase::FrenchPackChoice(_)
            )
    }
    pub fn progress(&self) -> i32 {
        if self.hd_state == HdState::Downloading && (self.resting() || self.failed()) {
            return self.hd.as_ref().map_or(0, hd_offer::HdOffer::percent);
        }
        if let Some(loading) = &self.loading {
            return loading.percent();
        }
        if self.pack_update.is_some()
            || self.phase.preparation_failed()
            || matches!(self.phase, Phase::Probing | Phase::FrenchPackChoice(_) | Phase::OfferHd)
            || (!self.ready && matches!(self.phase, Phase::Updated | Phase::Current))
        {
            0
        } else {
            self.percent
        }
    }
    /// A question holds nothing. Only an older window waits for its answer.
    pub fn auto_start(&self) -> bool {
        !self.pack.open && !self.pack.picker_open && !self.pack.working && !self.pack.note.0
            && self.pack_update.is_none()
            && (self.ready || self.question().is_some())
            && !self.game_open
            && !self.phase.fatal()
            && !self.phase.preparation_failed()
            && !self.holds_the_start()
    }
    pub fn play_label(&self, language: &str) -> String {
        if self.phase.has_offer() || matches!(self.pack_update, Some(PackUpdate::Downloading(_))) {
            localized(
                language,
                "Continuer sans installer",
                "Continue without installing",
            )
        } else if !self.ready
            && matches!(self.phase, Phase::Checking | Phase::Downloading | Phase::Verifying)
        {
            localized(language, "Jouer sans mise à jour", "Play without updating")
        } else {
            localized(language, "Jouer", "Play")
        }
    }
    pub fn secondary_label(&self, language: &str) -> String {
        if self.phase.has_offer() {
            localized(language, "Installer", "Install")
        } else {
            localized(
                language,
                "Lancer le jeu automatiquement",
                "Launch the game automatically",
            )
        }
    }
    pub fn heading(&self, language: &str) -> String {
        if matches!(self.phase, Phase::OfferFrenchPack | Phase::FrenchPackChoice(_) | Phase::FrenchPackFailed) {
            return "Arcanum en français".into();
        }
        if matches!(self.phase, Phase::OfferHd | Phase::HdDownload | Phase::HdFailed(_)) {
            return localized(language, "Améliorer les graphismes ?", "Improve graphics?");
        }
        if matches!(
            self.phase,
            Phase::Probing | Phase::Preparing(_) | Phase::Awaiting(_) | Phase::PreparationFailed
        ) {
            return "UAP 2.0.2 / Hotfixes 1.2.0".into();
        }
        let mut s = localized(language, "NOTES DE VERSION", "RELEASE NOTES");
        if !self.tag.is_empty() {
            s.push_str(" · ");
            s.push_str(&self.tag);
        }
        s
    }
    pub fn notes(&self, language: &str) -> String {
        if let Some(text) = crate::hd_offer::notes(self, language) {
            return text;
        }
        match self.phase {
            Phase::OfferFrenchPack => return "Votre jeu est en anglais. Voulez-vous installer les textes et les voix de la campagne en français ?\r\n\r\nLe téléchargement fait environ 256 Mo. Vous pourrez revenir à l’anglais dans le menu Langue du jeu.\r\n\r\nSi vous continuez sans installer, le lanceur retiendra votre choix.".into(),
            Phase::FrenchPackChoice(true) => return "Téléchargement et vérification du pack français…".into(),
            Phase::FrenchPackFailed => return "Le pack français n’a pas pu être activé. Vous pouvez jouer en anglais ou réessayer depuis le menu Game language.".into(),
            _ => {}
        }
        if let Phase::Awaiting(offer) = self.phase {
            let edition = if offer.language() == "fr" {
                localized(language, "français", "French")
            } else {
                localized(language, "anglais", "English")
            };
            let text=match (language,offer.hotfix()){
                ("es",true)=>"¿Instalar las correcciones 1.2.0 del UAP en %s? Se conservará tu UAP. Se descargarán 1,1 MB y se hará una copia verificada de tus partidas. Será necesario regenerar los mapas HD. Algunas correcciones solo afectan a partidas nuevas.\r\n\r\nSi continúas sin instalar, se recordará tu decisión.".into(),
                ("es",false)=>"¿Instalar el UAP 2.0.2 (Base y Race Mod) y los Hotfixes 1.2.0 en %s? El UAP modifica misiones, objetos y razas y puede causar incompatibilidades en partidas en curso.\r\n\r\nSe descargarán unos 485 MB. Reserva 2 GB más la copia verificada de tus partidas. Se conservarán los originales. Será necesario regenerar los mapas HD.\r\n\r\nSi continúas sin instalar, se recordará tu decisión.".into(),
                (_,true)=>localized(language,"Installer les UAP Hotfixes 1.2.0 en %s ?\r\n\r\nIls corrigent des dialogues, des objets et des zones. Votre installation UAP sera conservée.\r\n\r\nTéléchargement : environ 1,1 Mo. Vos sauvegardes seront copiées et vérifiées avant activation. Les cartes HD devront être préparées à nouveau. Certaines corrections peuvent ne pas être rétroactives dans une partie existante.\r\n\r\nContinuer sans installer : mémoriser le refus et conserver la version actuelle.","Install UAP Hotfixes 1.2.0 in %s?\r\n\r\nThey fix dialogues, items and areas. Your existing UAP installation will be preserved.\r\n\r\nDownload: about 1.1 MB. Saved games will be backed up and verified before activation. HD maps will need to be prepared again. Some fixes may not apply retroactively to existing saves.\r\n\r\nContinue without installing: remember this choice and keep the current installation."),
                (_,false)=>localized(language,"Installer l'UAP 2.0.2 (Base + Race Mod) et les Hotfixes 1.2.0 en %s ?\r\n\r\nL'UAP modifie les quêtes, scripts, caractéristiques, objets et races. Une partie existante peut présenter des blocages ou des incompatibilités.\r\n\r\nVos sauvegardes seront copiées et vérifiées avant activation. Les archives d'origine seront conservées.\r\n\r\nTéléchargement : environ 485 Mo. Prévoyez 2 Go libres, plus la sauvegarde de vos parties. Les cartes HD devront être préparées à nouveau.\r\n\r\nContinuer sans installer : mémoriser le refus et lancer le jeu sans UAP.","Install UAP 2.0.2 (Base + Race Mod) and Hotfixes 1.2.0 in %s?\r\n\r\nUAP changes quests, scripts, statistics, items and races. Existing campaigns may encounter blocked quests or incompatibilities.\r\n\r\nSaved games will be backed up and verified before activation. Original game archives are preserved.\r\n\r\nDownload: about 485 MB. Allow 2 GB of free space plus your save backup. HD maps will need to be prepared again.\r\n\r\nContinue without installing: remember this choice and play without UAP."),
            };
            return text.replace("%s", &edition);
        }
        if self.phase == Phase::PreparationFailed {
            if language == "es" {
                return "No se pudo completar la instalación. Puedes seguir jugando con los archivos anteriores. No se ha activado ningún parche parcial.\r\n\r\nConsulta ArcanumModern/launcher.log, modern-ui/uap-probe.log y preparation.log en la carpeta correspondiente de modern-ui (uap-en, uap-fr o uap-hotfix).".into();
            }
            return localized(language,"La préparation de l'UAP ou des Hotfixes n'a pas abouti. Aucun patch partiel n'est activé. Vous pouvez lancer le jeu avec les données déjà installées.\r\n\r\nConsultez ArcanumModern/launcher.log et le journal preparation.log dans modern-ui/uap-en, modern-ui/uap-fr ou modern-ui/uap-hotfix. Le contrôle initial est dans modern-ui/uap-probe.log.","UAP or Hotfix preparation did not finish. No partial patch is activated. You can play using the data already installed.\r\n\r\nSee ArcanumModern/launcher.log and preparation.log under modern-ui/uap-en, modern-ui/uap-fr or modern-ui/uap-hotfix. The initial check is logged in modern-ui/uap-probe.log.");
        }
        if self.notes.text.is_empty() {
            return localized(
                language,
                "Les notes de la dernière release s’afficheront ici.",
                "The latest release notes will appear here.",
            );
        }
        self.notes.text.clone()
    }
}

fn supported() -> bool {
    if !cfg!(target_os = "macos") {
        return true;
    }
    Command::new("/usr/bin/uname")
        .arg("-r")
        .output()
        .ok()
        .filter(|o| o.status.success())
        .and_then(|o| {
            String::from_utf8_lossy(&o.stdout)
                .split('.')
                .next()?
                .parse::<u32>()
                .ok()
        })
        .is_some_and(|major| major >= 22)
}

impl App {
    /// The answer of an older window, which shows one question at a time.
    pub fn respond(&self, install: bool) {
        let mut hd = false;
        self.set(|v| {
            hd = v.question().is_none() && v.hd_state == HdState::Asking;
            if hd {
                v.hd_state = if install { HdState::Waiting } else { HdState::Refused };
            } else {
                // It did not show a language.
                v.patch_language = None;
                v.answer(install);
            }
        });
        if hd && !install {
            self.remember_hd_refusal();
        }
    }

    /// Play. It refuses the cards that the player has seen, and leaves every other question for
    /// the next start, also one that would only come now. False, if the game cannot start now.
    pub fn play_without(&self, cards: &[&str]) -> bool {
        let (mut free, mut hd) = (false, false);
        self.set(|v| {
            free = !v.busy() && !v.phase.fatal();
            if !free {
                return;
            }
            v.leaving = true;
            if let Some(name) = v.question() {
                if cards.contains(&name) {
                    v.answer(false);
                } else {
                    v.phase = Phase::Skipped;
                }
            }
            hd = v.hd_state == HdState::Asking && cards.contains(&"hd");
            if hd {
                v.hd_state = HdState::Refused;
            }
        });
        if hd {
            self.remember_hd_refusal();
        }
        free
    }

    /// The card with this name, whether it asks or was refused before. False, if it is gone.
    /// `uap+ru`: together with the language on its key. Without one, only the patch.
    pub fn install_card(&self, answer: &str) -> bool {
        let (card, language) = answer.split_once('+').map_or((answer, None), |(card, id)| (card, Some(id)));
        let (mut taken, mut refused) = (true, None);
        self.set(|v| {
            if language.is_some() && language != v.patch_language.as_ref().map(|l| l.id.as_str()) {
                taken = false;
                return;
            }
            match (card, v.hd_state, v.patch) {
                ("hd", HdState::Asking | HdState::Refused, _) => v.hd_state = HdState::Waiting,
                _ if v.question() == Some(card) && (card != "french" || !v.language_comes()) => v.answer(true),
                (_, _, Patch::Available(offer)) if offer_name(offer) == card => v.patch = Patch::Queued(offer),
                _ => {
                    taken = false;
                    return;
                }
            }
            if language.is_none() && !matches!(card, "hd" | "french") {
                refused = v.patch_language.take().filter(|l| l.picked.is_none());
            }
            v.leaving = false;
            // An earlier Play has stopped all downloads.
            self.cancel_update.store(false, Ordering::Release);
        });
        if let Some(language) = refused {
            self.remember_refused_language(&language.id);
        }
        if taken {
            self.look_for_hd(false);
        }
        taken
    }

    /// Play while the game is open only tells so.
    pub fn game_is_open(&self) -> bool {
        let open = !self.preview && game_running(&self.root);
        self.set(|v| v.game_open = open);
        open
    }

    /// "Try again", unless what it was about has changed meanwhile.
    pub fn try_again(&self, command: &str) {
        self.set(|v| {
            let Some(again) = v.again().filter(|again| again.command() == command) else { return };
            v.leaving = false;
            // An earlier Play has stopped all downloads.
            self.cancel_update.store(false, Ordering::Release);
            match (again, v.tried_patch) {
                // That is an answer of its own.
                (Again::Play, _) => {}
                (Again::Hd, _) => v.hd_state = HdState::Waiting,
                // Without another question, and with the language that was to come with it.
                (Again::Patch, Some(offer)) => {
                    v.phase = v.before_patch;
                    v.patch = Patch::Queued(offer);
                    v.patch_language.clone_from(&v.tried_language);
                }
                // The patch was not even found out.
                (Again::Start | Again::Patch, _) => {
                    v.start_again = true;
                    v.ready = false;
                    v.phase = Phase::Checking;
                    v.percent = 0;
                }
            }
        });
    }

    /// The player reads about the improvements: find out what the start did not need to know.
    pub fn look_at_improvements(&self) {
        self.set(|v| {
            v.leaving = false;
            self.cancel_update.store(false, Ordering::Release);
            if v.patch == Patch::Unknown && !self.preview {
                v.patch = Patch::Checking;
            }
        });
        self.look_for_hd(true);
    }

    fn wait_for_choice(&self, offer: Offer) -> Option<Mode> {
        self.look_for_patch_language(offer);
        let mut view = self.state.lock().unwrap();
        if view.leaving {
            return None;
        }
        view.pack.open = false;
        view.phase = Phase::Awaiting(offer);
        view.percent = 0;
        let view = self
            .changed
            .wait_while(view, |v| {
                v.phase == Phase::Awaiting(offer) && !self.stopped()
            })
            .unwrap();
        // Closing an unanswered offer must never record a refusal. Once accepted,
        // let the helper finish even if the UI exits unexpectedly.
        match view.phase {
            Phase::Preparing(mode) => Some(mode),
            _ => None,
        }
    }

    /// True, if a patch was installed.
    pub fn prepare_uap(&self) -> Result<bool> {
        if !supported() {
            return Ok(false);
        }
        ensure!(
            self.root.join(HELPER).exists(),
            "UAP helper missing: {HELPER}"
        );
        let previous = self.phase();
        self.set(|v| {
            (v.before_patch, v.tried_patch) = (previous, None);
            v.phase = Phase::Probing;
        });
        let probe = self.helper(Mode::Probe, "auto", None)?;
        if self.stopped() {
            return Ok(false);
        }
        if probe == 0 {
            self.set_phase(previous);
            return Ok(false);
        }
        let offer = Offer::try_from(probe)
            .map_err(|code| anyhow::anyhow!("UAP probe exited with {code}"))?;
        let Some(mode) = self.wait_for_choice(offer) else {
            self.set_phase(previous);
            return Ok(false);
        };
        let installed = self.carry_out(offer, mode)?;
        self.set_phase(previous);
        Ok(installed)
    }

    fn carry_out(&self, offer: Offer, mode: Mode) -> Result<bool> {
        let lang = offer.language();
        let work = if offer.hotfix() {
            self.root.join("modern-ui/uap-hotfix").join(lang)
        } else {
            self.root.join(format!("modern-ui/uap-{lang}"))
        };
        if matches!(mode, Mode::Decline | Mode::DeclineHotfix) {
            // Without the record the question comes back. That is no reason to hold the game.
            match self.helper(mode, lang, Some(&work)) {
                Ok(0) => {}
                Ok(exit) => self.log(format!("UAP {}: exit {exit}", mode.as_str())),
                Err(e) => self.record(e),
            }
            self.set(|v| v.patch = Patch::Available(offer));
            return Ok(false);
        }
        self.set(|v| {
            v.tried_patch = Some(offer);
            v.tried_language.clone_from(&v.patch_language);
        });
        self.wait_for_turn();
        // The list of languages can be open beside the question.
        drop(self.changed.wait_while(self.state.lock().unwrap(), |v| v.pack.working).unwrap());
        self.set(|v| {
            // Its own status goes with it. Any other reason below Play stays.
            if v.pack.picker_open {
                v.pack.picker_status.clear();
            }
            v.pack.picker_open = false;
            v.pack.picker_choices.clear();
        });
        let exit = self.helper(mode, lang, Some(&work))?;
        ensure!(exit == 0, "UAP {}: exit {exit}", mode.as_str());
        self.set(|v| v.patch = Patch::Installed(lang));
        Ok(true)
    }

    /// After the start: what the player asks for on the page of the improvements.
    pub fn serve_patch(self: &Arc<Self>) {
        loop {
            let due = |v: &View| {
                let patch = v.ready && !v.phase.fatal() && matches!(v.patch, Patch::Checking | Patch::Queued(_));
                !v.pack.working && (v.start_again || patch)
            };
            let view = self.state.lock().unwrap();
            let mut view = self.changed.wait_while(view, |v| !self.stopped() && !due(v)).unwrap();
            if self.stopped() {
                // Nobody else gives the turn to HD files that were agreed to.
                if matches!(view.patch, Patch::Queued(_)) {
                    view.patch = Patch::Unknown;
                    self.changed.notify_all();
                }
                return;
            }
            if view.start_again {
                // An update replaces the helper, which may still be looking for HD files.
                let ends = |v: &View| !v.hd_running && (v.hd_state != HdState::Checking || self.stopped());
                drop(self.changed.wait_while(view, |v| !ends(v)).unwrap());
                self.run();
                continue;
            }
            let Patch::Queued(offer) = view.patch else {
                drop(view);
                let patch = self.available_patch();
                if let Patch::Available(offer) = patch {
                    self.look_for_patch_language(offer);
                }
                self.set(|v| {
                    // "Try again" was pressed meanwhile.
                    if v.patch != Patch::Checking {
                        return;
                    }
                    v.patch = patch;
                    if patch.offer().is_none() {
                        v.language_without_patch();
                    }
                });
                continue;
            };
            // From here on as at the start: the languages follow the patch.
            let (previous, mode) = (view.phase, offer.response(true));
            view.patch = Patch::Unknown;
            view.before_patch = previous;
            view.ready = false;
            view.percent = 0;
            view.stage = "check".into();
            view.phase = Phase::Preparing(mode);
            drop(view);
            let patch = self.carry_out(offer, mode);
            self.set_phase(previous);
            self.prepare_rest(patch);
            self.finish_preparation();
        }
    }

    fn available_patch(&self) -> Patch {
        if !supported() {
            return Patch::Unavailable(Reason::OldSystem);
        }
        let code = self.helper(Mode::Available, "auto", None).unwrap_or_else(|e| {
            self.record(e);
            -1
        });
        match u8::try_from(code).unwrap_or_default() {
            INSTALLED_FRENCH => Patch::Installed("fr"),
            INSTALLED_ENGLISH => Patch::Installed("en"),
            UNKNOWN_GAME => Patch::Unavailable(Reason::UnknownGame),
            UNKNOWN_PATCH => Patch::Unavailable(Reason::UnknownPatch),
            _ => Offer::try_from(code).map_or(Patch::Unavailable(Reason::Other), Patch::Available),
        }
    }

    fn helper(&self, mode: Mode, lang: &str, work: Option<&Path>) -> Result<i32> {
        let log = work
            .map(|p| p.join("preparation.log"))
            .unwrap_or_else(|| self.root.join("modern-ui/uap-probe.log"));
        mkdir(log.parent().unwrap())?;
        let mut options = fs::OpenOptions::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let file = options.create(true).append(true).open(log)?;
        let mut cmd = Command::new(self.root.join(HELPER));
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        let mut child = cmd
            .current_dir(&self.root)
            .arg("--game")
            .arg(&self.root)
            .args(["--mode", mode.as_str(), "--language", lang])
            .stdout(file.try_clone()?)
            .stderr(file)
            .spawn()?;
        loop {
            if let Some(status) = child.try_wait()? {
                return Ok(status.code().unwrap_or(-1));
            }
            // Never interrupt an accepted backup or activation.
            if let Some(dir) = work {
                if let Ok(progress) = fs::read_to_string(dir.join("progress")) {
                    let mut fields = progress.split_whitespace();
                    if let (Some(stage), Some(p), None) = (
                        fields.next(),
                        fields.next().and_then(|s| s.parse::<i32>().ok()),
                        fields.next(),
                    ) {
                        if (0..=100).contains(&p) {
                            self.set(|v| {
                                v.stage = stage.into();
                                v.percent = p;
                            });
                        }
                    }
                }
            } else if self.stopped() {
                let _ = child.kill();
                child.wait()?;
                return Ok(-1);
            }
            thread::sleep(Duration::from_millis(100));
        }
    }
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use tempfile::tempdir;

    #[cfg(windows)]
    #[used]
    #[link_section = ".CRT$XCU"]
    static CHILD: extern "C" fn() = fixture_child;

    #[cfg(windows)]
    extern "C" fn fixture_child() {
        if !std::env::current_exe().unwrap().ends_with("uap-helper.exe")
            || !Path::new("probe-code").exists()
        {
            return;
        }
        let args: Vec<_> = std::env::args().skip(1).collect();
        assert_eq!(&args[0], "--game");
        assert_eq!(Path::new(&args[1]), std::env::current_dir().unwrap());
        assert_eq!(&args[2], "--mode");
        assert_eq!(&args[4], "--language");
        let (mode, language) = (&args[3], &args[5]);
        writeln!(
            fs::OpenOptions::new()
                .create(true)
                .append(true)
                .open("uap-calls")
                .unwrap(),
            "{mode} {language}"
        )
        .unwrap();
        while Path::new(&format!("{mode}-wait")).exists() {
            thread::sleep(Duration::from_millis(10));
        }
        if mode == "probe" || mode == "available" {
            std::process::exit(fs::read_to_string(format!("{mode}-code")).unwrap().parse().unwrap());
        }
        let work = if mode.ends_with("-hotfix") {
            format!("modern-ui/uap-hotfix/{language}")
        } else {
            format!("modern-ui/uap-{language}")
        };
        fs::write(format!("{work}/progress"), "backup 63").unwrap();
        thread::sleep(Duration::from_millis(250));
        println!("fixture helper log");
        std::process::exit(i32::from(Path::new("helper-fail").exists()));
    }

    pub fn fixture_helper(root: &Path, probe: i32, fail: bool) -> Result<()> {
        let path = root.join(HELPER);
        fs::create_dir_all(path.parent().unwrap())?;
        fs::write(root.join("probe-code"), probe.to_string())?;
        if fail {
            fs::write(root.join("helper-fail"), b"")?;
        }
        #[cfg(windows)]
        fs::copy(std::env::current_exe()?, path)?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::write(
                &path,
                r#"#!/bin/sh
[ "$1" = --game ] && [ "$2" -ef . ] && [ "$3" = --mode ] && [ "$5" = --language ] || exit 9
echo "$4 $6" >> uap-calls
while [ -f "$4-wait" ]; do sleep 0.05; done
case "$4" in probe|available) exit "$(cat "$4-code")" ;; esac
case "$4" in
*-hotfix) dir="modern-ui/uap-hotfix/$6" ;;
*) dir="modern-ui/uap-$6" ;;
esac
echo 'backup 63' > "$dir/progress"
sleep 0.25
echo 'fixture helper log'
[ ! -f helper-fail ]
"#,
            )?;
            fs::set_permissions(path, fs::Permissions::from_mode(0o755))?;
        }
        Ok(())
    }

    #[test]
    fn edition_choice_progress_and_failure() -> Result<()> {
        if !supported() {
            return Ok(());
        }
        for probe in 20..=23 {
            // None: the installation fails. A refusal that cannot be written down holds nobody.
            for (choice, fail) in [(Some(false), false), (Some(false), true), (Some(true), false), (None, true)] {
                let tmp = tempdir()?;
                let root = tmp.path();
                fixture_helper(root, probe, fail)?;
                let app = App::new(root.into(), vec![], false);
                app.set_phase(Phase::Offline);
                let worker = app.clone();
                let done = thread::spawn(move || worker.prepare_uap());
                let start = Instant::now();
                while app.phase().offer().is_none() {
                    assert!(start.elapsed() < Duration::from_secs(8) && !done.is_finished());
                    thread::sleep(Duration::from_millis(10));
                }
                let v = app.snapshot();
                let lang = if probe % 2 == 0 { "fr" } else { "en" };
                assert_eq!(v.phase.offer().unwrap().language(), lang);
                assert!(!v.ready);
                assert!(v
                    .notes("en")
                    .contains(if lang == "fr" { "French" } else { "English" }));
                assert!(v
                    .notes("fr")
                    .contains(if lang == "fr" { "français" } else { "anglais" }));
                assert!(v.notes("es").contains("¿Instalar"));
                let install = choice.unwrap_or(true);
                app.respond(install);
                app.respond(!install);
                assert_eq!(done.join().unwrap().is_ok(), choice.is_some());
                let v = app.snapshot();
                assert_eq!(
                    (v.phase.offer(), v.percent, v.stage.as_str()),
                    (None, 63, "backup")
                );
                if choice.is_some() {
                    assert_eq!(v.phase, Phase::Offline);
                }
                let offer = Offer::try_from(probe).unwrap();
                assert_eq!(v.patch, match choice {
                    Some(true) => Patch::Installed(lang),
                    Some(false) => Patch::Available(offer),
                    None => Patch::Unknown,
                });
                let mode = if install { "install" } else { "decline" };
                let suffix = if probe >= 22 { "-hotfix" } else { "" };
                assert_eq!(
                    fs::read_to_string(root.join("uap-calls"))?,
                    format!("probe auto\n{mode}{suffix} {lang}\n")
                );
                let work = if probe >= 22 {
                    format!("uap-hotfix/{lang}")
                } else {
                    format!("uap-{lang}")
                };
                assert!(fs::read_to_string(
                    root.join(format!("modern-ui/{work}/preparation.log"))
                )?
                .contains("fixture helper log"));
            }
        }
        Ok(())
    }

    /// Runs what follows the start beside the test, and ends it also when the test fails.
    pub fn after_the_start(app: &Arc<App>, test: impl FnOnce()) {
        struct Stop<'a>(&'a App);
        impl Drop for Stop<'_> {
            fn drop(&mut self) {
                self.0.stop();
            }
        }
        thread::scope(|scope| {
            scope.spawn(|| app.serve_patch());
            let _stop = Stop(app);
            test();
        });
    }

    pub fn wait(app: &App, what: &str, done: impl Fn(&View) -> bool) {
        let start = Instant::now();
        while !done(&app.snapshot()) {
            assert!(start.elapsed() < Duration::from_secs(8), "{what}: {:?}", app.snapshot());
            thread::sleep(Duration::from_millis(5));
        }
    }

    #[test]
    fn the_page_finds_out_what_the_start_did_not_ask() -> Result<()> {
        if !supported() {
            return Ok(());
        }
        for (code, patch) in [
            (0, Patch::Unavailable(Reason::Other)),
            // An older helper does not know the question.
            (1, Patch::Unavailable(Reason::Other)),
            (21, Patch::Available(Offer::English)),
            (22, Patch::Available(Offer::FrenchHotfix)),
            (30, Patch::Installed("fr")),
            (31, Patch::Installed("en")),
            (32, Patch::Unavailable(Reason::UnknownGame)),
            (33, Patch::Unavailable(Reason::UnknownPatch)),
        ] {
            let tmp = tempdir()?;
            fixture_helper(tmp.path(), 0, false)?;
            fs::write(tmp.path().join("available-code"), code.to_string())?;
            let app = App::new(tmp.path().into(), vec![], false);
            app.set_phase(Phase::Checking);
            app.set(|v| v.patch_language = Some(PatchLanguage {
                id: "ru".into(), name: "Русский".into(), size: None, picked: Some("requires UAP 2.0.2".into()),
            }));
            after_the_start(&app, || {
                // Opened during the update: it waits until the start is through.
                app.look_at_improvements();
                thread::sleep(Duration::from_millis(50));
                assert!(!tmp.path().join("uap-calls").exists());
                app.set(|v| {
                    v.phase = Phase::Current;
                    v.ready = true;
                });
                wait(&app, "answer", |v| v.patch != Patch::Checking);
                assert_eq!(app.snapshot().patch, patch, "{code}");
                // Nothing brings the language, so the list says why it does not fit.
                let told = app.snapshot().pack.picker_status == "requires UAP 2.0.2";
                assert_eq!(told, patch.offer().is_none(), "{code}");
                assert_eq!(app.snapshot().patch_language.is_some(), !told, "{code}");
                // It is asked once, and Play was free meanwhile.
                app.look_at_improvements();
                assert!(!app.snapshot().busy());
            });
            assert_eq!(fs::read_to_string(tmp.path().join("uap-calls"))?, "available auto\n");
        }
        Ok(())
    }

    #[test]
    fn a_patch_that_waited_leaves_its_turn_to_the_hd_files() -> Result<()> {
        let tmp = tempdir()?;
        let app = App::new(tmp.path().into(), vec![], false);
        app.set(|v| {
            v.patch = Patch::Queued(Offer::English);
            v.pack.working = true;
        });
        assert!(app.snapshot().others_turn());
        app.stop();
        app.serve_patch();
        assert!(!app.snapshot().others_turn());
        Ok(())
    }

    #[test]
    fn the_list_of_languages_closes_before_the_installation() -> Result<()> {
        for open in [true, false] {
            let tmp = tempdir()?;
            let app = App::new(tmp.path().into(), vec![], false);
            app.set(|v| {
                v.pack.picker_open = open;
                v.pack.picker_choices = vec![LanguageChoice::default()];
                v.pack.picker_status = "reason".into();
            });
            // There is no helper, so nothing after the list is reached.
            assert!(app.carry_out(Offer::English, Mode::Install).is_err());
            let page = app.snapshot().pack;
            assert!(!page.picker_open && page.picker_choices.is_empty());
            assert_eq!(page.picker_status.is_empty(), open);
        }
        Ok(())
    }

    #[test]
    fn what_can_be_tried_again() {
        let failed = HdState::Failed(5);
        let drive = HdState::Failed(crate::hd_offer::UNSAFE_DRIVE);
        for (phase, hd, again) in [
            (Phase::Current, HdState::Unknown, None),
            (Phase::Skipped, HdState::Downloading, None),
            (Phase::Offline, HdState::Unknown, Some(Again::Start)),
            (Phase::UpdateFailed, HdState::Asking, Some(Again::Start)),
            (Phase::GameRunning, HdState::Unknown, Some(Again::Start)),
            (Phase::RecoveryFailed, HdState::Unknown, None),
            (Phase::PreparationFailed, HdState::Unknown, Some(Again::Patch)),
            // The lines tell of the patch first.
            (Phase::PreparationFailed, HdState::Downloading, Some(Again::Patch)),
            (Phase::PreparationFailed, failed, Some(Again::Patch)),
            (Phase::Current, failed, Some(Again::Hd)),
            (Phase::Offline, failed, Some(Again::Hd)),
            (Phase::Current, drive, None),
        ] {
            let mut v = View { phase, hd_state: hd, ready: true, ..Default::default() };
            assert_eq!(v.again(), again, "{phase:?} {hd:?}");
            // Never beside another job.
            v.pack.working = true;
            assert_eq!(v.again(), None);
            v.pack.working = false;
            v.ready = false;
            assert_eq!(v.again(), None);
            v.game_open = true;
            assert_eq!(v.again(), Some(Again::Play));
            v.pack.working = true;
            assert_eq!(v.again(), None);
        }
    }

    #[test]
    fn a_failed_patch_is_tried_again_without_a_question() -> Result<()> {
        let _labels = TEST_LABELS.lock().unwrap();
        if !supported() {
            return Ok(());
        }
        for start in [true, false] {
            let tmp = tempdir()?;
            fixture_helper(tmp.path(), 21, true)?;
            let app = App::new(tmp.path().into(), vec![], false);
            // Offline is what it says again, once the patch is there.
            app.set(|v| {
                v.phase = Phase::Offline;
                v.ready = !start;
                v.patch = if start { Patch::Unknown } else { Patch::Queued(Offer::English) };
                v.hd_running = true;
            });
            after_the_start(&app, || {
                if start {
                    thread::scope(|scope| {
                        scope.spawn(|| {
                            let patch = app.prepare_uap();
                            app.prepare_rest(patch);
                            app.finish_preparation();
                        });
                        wait(&app, "question", |v| v.phase.offer().is_some());
                        app.respond(true);
                        app.set(|v| v.hd_running = false);
                    });
                }
                app.set(|v| v.hd_running = false);
                wait(&app, "failure", |v| v.ready && v.phase == Phase::PreparationFailed);
                fs::remove_file(tmp.path().join("helper-fail")).unwrap();
                // Another answer, or one that came too late, does nothing.
                app.try_again("again:hd");
                assert_eq!(app.snapshot().again(), Some(Again::Patch));
                // The HD files go on meanwhile. Their helper ends first.
                app.cancel();
                app.set(|v| v.hd_running = true);
                app.try_again("again:patch");
                app.try_again("again:patch");
                assert!(app.snapshot().others_turn() && app.snapshot().again().is_none() && !app.cancelled());
                thread::sleep(Duration::from_millis(50));
                assert_eq!(fs::read_to_string(tmp.path().join("uap-calls")).unwrap().matches("install en").count(), 1);
                app.set(|v| v.hd_running = false);
                wait(&app, "patch", |v| v.ready && v.patch == Patch::Installed("en"));
                assert_eq!(app.phase(), Phase::Offline);
            });
            assert_eq!(fs::read_to_string(tmp.path().join("uap-calls"))?.matches("install en").count(), 2);
        }
        Ok(())
    }

    #[test]
    fn a_patch_is_tried_again_while_the_page_looks_for_it() -> Result<()> {
        let _labels = TEST_LABELS.lock().unwrap();
        if !supported() {
            return Ok(());
        }
        let tmp = tempdir()?;
        fixture_helper(tmp.path(), 0, false)?;
        fs::write(tmp.path().join("available-code"), "21")?;
        fs::write(tmp.path().join("available-wait"), "")?;
        let app = App::new(tmp.path().into(), vec![], false);
        let found = PatchLanguage { id: "zz".into(), name: "Test".into(), size: None, picked: None };
        app.set(|v| {
            (v.phase, v.ready) = (Phase::PreparationFailed, true);
            // The patch alone was asked for, and the page has found a language since then.
            (v.tried_patch, v.patch_language) = (Some(Offer::English), Some(found));
        });
        after_the_start(&app, || {
            app.look_at_improvements();
            wait(&app, "helper", |_| tmp.path().join("uap-calls").exists());
            app.try_again("again:patch");
            assert!(app.snapshot().patch == Patch::Queued(Offer::English) && app.snapshot().patch_language.is_none());
            fs::remove_file(tmp.path().join("available-wait")).unwrap();
            wait(&app, "patch", |v| v.ready && v.patch == Patch::Installed("en"));
        });
        assert_eq!(fs::read_to_string(tmp.path().join("uap-calls"))?.matches("install en").count(), 1);
        Ok(())
    }

    #[test]
    fn the_start_is_repeated_once_the_hd_files_have_paused() -> Result<()> {
        let _labels = TEST_LABELS.lock().unwrap();
        if !supported() {
            return Ok(());
        }
        let tmp = tempdir()?;
        fixture_helper(tmp.path(), 0, false)?;
        let mut app = App::new(tmp.path().into(), vec![], false);
        // No other address answers in this test.
        Arc::get_mut(&mut app).unwrap().responses.insert("none".into(), vec![]);
        app.cancel(); // An earlier Play.
        app.set(|v| {
            (v.phase, v.ready, v.leaving, v.hd_running) = (Phase::Offline, true, true, true);
        });
        after_the_start(&app, || {
            app.try_again("again:start");
            let v = app.snapshot();
            assert!(v.phase == Phase::Checking && !v.ready && v.others_turn() && !v.leaving);
            thread::sleep(Duration::from_millis(50));
            assert_eq!(app.phase(), Phase::Checking);
            app.set(|v| v.hd_running = false);
            wait(&app, "start", |v| v.ready);
            let v = app.snapshot();
            assert_eq!((v.phase, v.again()), (Phase::Offline, Some(Again::Start)));
            assert!(!v.others_turn());
        });
        assert_eq!(fs::read_to_string(tmp.path().join("uap-calls"))?, "probe auto\n");
        Ok(())
    }

    #[test]
    fn what_was_refused_is_installed_from_the_page() -> Result<()> {
        let _labels = TEST_LABELS.lock().unwrap();
        if !supported() {
            return Ok(());
        }
        // "zz" is no language that can be downloaded.
        let language = PatchLanguage { id: "zz".into(), name: "Test".into(), size: None, picked: None };
        for (offer, call, fail, with) in [
            (Offer::English, "install en\n", false, None),
            (Offer::FrenchHotfix, "install-hotfix fr\n", false, None),
            (Offer::English, "install en\n", true, None),
            (Offer::English, "install en\n", false, Some(&language)),
            (Offer::English, "install en\n", true, Some(&language)),
        ] {
            let tmp = tempdir()?;
            fixture_helper(tmp.path(), 0, fail)?;
            let app = App::new(tmp.path().into(), vec![], false);
            app.set(|v| {
                v.phase = Phase::Offline;
                v.ready = true;
                v.patch = Patch::Available(offer);
                v.patch_language = with.cloned();
                // A list of languages is read at this moment.
                v.pack.working = true;
            });
            after_the_start(&app, || {
                let answer = with.map_or(offer_name(offer).into(), |l| format!("{}+{}", offer_name(offer), l.id));
                assert!(!app.install_card("hd") && app.install_card(&answer));
                let v = app.snapshot();
                assert!(v.patch == Patch::Queued(offer) && v.busy() && v.others_turn() && !v.auto_start());
                app.set(|v| v.pack.working = false);
                wait(&app, "start", |v| matches!(v.phase, Phase::Preparing(_)) && !v.ready);
                wait(&app, "end", |v| v.ready);
            });
            let v = app.snapshot();
            if fail {
                // The language still belongs to the patch, and nothing was tried without it.
                assert_eq!((v.phase, v.patch), (Phase::PreparationFailed, Patch::Unknown));
                assert_eq!((v.patch_language.as_ref(), &v.pack_update), (with, &None));
            } else {
                assert_eq!((v.phase, v.patch), (Phase::Offline, Patch::Installed(offer.language())));
                assert_eq!(v.pack_update, with.map(|l| PackUpdate::NotInstalled(l.name.clone())));
                assert!(v.patch_language.is_none());
            }
            assert_eq!(fs::read_to_string(tmp.path().join("uap-calls"))?, call);
        }
        Ok(())
    }

    #[test]
    fn the_key_says_which_language_comes_with_the_patch() -> Result<()> {
        let language = |picked: Option<&str>| PatchLanguage {
            id: "ru".into(), name: "Русский".into(), size: Some(3_142_639), picked: picked.map(str::to_owned),
        };
        for (answer, picked, taken, stays, refused) in [
            ("uap+ru", None, true, true, false),
            ("uap+ru", Some("requires UAP 2.0.2"), true, true, false),
            // The language was changed in the moment of the press.
            ("uap+uk", None, false, true, false),
            ("hotfix+ru", None, false, true, false),
            ("uap", None, true, false, true),
            // Who chose the language in the list has not refused it, only its patch for now.
            ("uap", Some("requires UAP 2.0.2"), true, false, false),
            ("hotfix", None, false, true, false),
        ] {
            for phase in [Phase::Awaiting(Offer::English), Phase::Current] {
                let tmp = tempdir()?;
                let app = App::new(tmp.path().into(), vec![], false);
                app.set(|v| {
                    v.phase = phase;
                    v.ready = !phase.has_offer();
                    v.patch = if v.ready { Patch::Available(Offer::English) } else { Patch::Unknown };
                    v.patch_language = Some(language(picked));
                });
                assert_eq!(app.install_card(answer), taken, "{answer} {phase:?}");
                let v = app.snapshot();
                assert_eq!(v.phase == Phase::Preparing(Mode::Install) || v.patch == Patch::Queued(Offer::English), taken);
                assert_eq!(v.patch_language.is_some(), stays, "{answer} {phase:?}");
                let file = tmp.path().join("modern-ui/language-packs/declined-ru");
                assert_eq!(file.exists(), refused, "{answer} {phase:?}");
            }
        }
        // Play refuses the patch, and says nothing about the language. Neither does an older window.
        for older in [false, true] {
            let tmp = tempdir()?;
            let app = App::new(tmp.path().into(), vec![], false);
            app.set(|v| {
                v.phase = Phase::Awaiting(Offer::English);
                v.patch_language = Some(language(None));
            });
            if older { app.respond(true) } else { assert!(app.play_without(&["uap"])) }
            let mode = if older { Mode::Install } else { Mode::Decline };
            assert_eq!(app.phase(), Phase::Preparing(mode));
            assert_eq!(app.snapshot().patch_language.is_none(), older);
            assert!(!tmp.path().join("modern-ui/language-packs/declined-ru").exists());
        }
        Ok(())
    }

    #[test]
    fn skip_update_still_probes_close_is_not_decline() -> Result<()> {
        let _labels = TEST_LABELS.lock().unwrap();
        if !supported() {
            return Ok(());
        }
        // `play`: pressed during the update check. No question comes after it.
        for (code, play) in [(0, false), (1, false), (21, false), (21, true)] {
            let tmp = tempdir()?;
            fixture_helper(tmp.path(), code, false)?;
            let app = App::new(tmp.path().into(), vec![], false);
            if play {
                assert!(app.play_without(&[]));
            }
            app.cancel();
            let worker = app.clone();
            let done = thread::spawn(move || worker.run());
            if code == 21 && !play {
                let start = Instant::now();
                while app.phase().offer().is_none() {
                    assert!(start.elapsed() < Duration::from_secs(8) && !done.is_finished());
                    thread::sleep(Duration::from_millis(5));
                }
                assert!(!app.snapshot().ready);
                app.stop();
            }
            done.join().unwrap();
            let v = app.snapshot();
            assert!(v.ready && !v.phase.fatal());
            if code == 0 || play {
                assert_eq!(v.phase, Phase::Skipped);
            }
            if code == 1 {
                assert_eq!(v.phase, Phase::PreparationFailed);
                assert!(!v.auto_start());
            }
            assert_eq!(
                fs::read_to_string(tmp.path().join("uap-calls"))?,
                "probe auto\n"
            );
        }
        Ok(())
    }
}
