//! `state.txt.window`: what the window shows beyond `state.txt`. An older window does not read
//! it, and an older launcher does not write it. Each line is a name and its values between
//! tabs, and the window skips the names that it does not know.
use crate::preparation::Reason;
use crate::text::{localized, status_text};
use crate::*;

/// One of the two improvements.
#[derive(Debug, Default, PartialEq)]
pub struct Card {
    /// "ask", "busy", "wait", "done", "failed", or "quiet" when there is nothing to decide.
    pub kind: &'static str,
    pub title: String,
    pub size: String,
    pub text: String,
    /// Beside the button.
    pub note: String,
    pub button: String,
}

#[derive(Default)]
pub struct Lines(pub String);

impl Lines {
    pub fn add(&mut self, name: &str, values: &[&str]) {
        self.0.push_str(name);
        for value in values {
            self.0.push('\t');
            for c in value.chars() {
                match c {
                    '\\' => self.0.push_str("\\\\"),
                    '\n' => self.0.push_str("\\n"),
                    '\t' => self.0.push_str("\\t"),
                    '\r' => {}
                    c => self.0.push(c),
                }
            }
        }
        self.0.push('\n');
    }

    pub fn add_card(&mut self, name: &str, card: &Card) {
        self.add("card", &[name, card.kind, &card.title, &card.size, &card.text, &card.note, &card.button]);
    }
}

/// Names the `state.txt` that a `state.txt.window` belongs to (FNV-1a).
pub fn checksum(state: &str) -> u32 {
    state.bytes().fold(2_166_136_261_u32, |hash, b| (hash ^ u32::from(b)).wrapping_mul(16_777_619))
}

/// The cards that are open by themselves: a question, its installation or its failure.
pub fn open_cards(v: &View) -> [&'static str; 2] {
    let patch = match v.phase {
        Phase::Awaiting(_) | Phase::Preparing(Mode::Install | Mode::InstallHotfix) => "patch",
        Phase::PreparationFailed => "patch failed",
        Phase::OfferFrenchPack | Phase::FrenchPackChoice(true) => "french",
        Phase::FrenchPackFailed => "french failed",
        _ if matches!(v.patch, Patch::Queued(_)) => "patch",
        _ => "",
    };
    let hd = match v.hd_state {
        HdState::Asking | HdState::Waiting | HdState::Downloading => "hd",
        HdState::Failed(_) => "hd failed",
        _ => "",
    };
    [patch, hd]
}

/// The second sentence has a line of its own.
pub fn sentences(text: &str) -> (String, String) {
    for end in [". ", "。"] {
        if let Some(at) = text.find(end) {
            let (first, second) = text.split_at(at + end.trim_end().len());
            if !second.trim().is_empty() {
                return (first.into(), second.trim().into());
            }
        }
    }
    (text.into(), String::new())
}

/// Each sentence on a line of its own.
pub fn lines(text: &str) -> String {
    let (first, second) = sentences(text);
    format!("{first}\n{second}").trim_end().into()
}

/// What goes on, and what follows from it for the player. True for a warning. Play refuses only
/// what was seen, so beside a question that is still to come, or behind another page, nothing is
/// promised about the next start. `cancelled`: an early Play has stopped all downloads.
pub fn status_lines(v: &View, language: &str, in_view: bool, cancelled: bool) -> (bool, String, String) {
    let tr = |fr: &str, en: &str| localized(language, fr, en);
    let resting = v.resting();
    let (warning, first, second) = match v.hd_state {
        HdState::Downloading | HdState::Failed(_) if resting => {
            let (warning, text) = crate::hd_offer::status_line(v, language);
            let (first, second) = if warning { sentences(&text) } else { (text, String::new()) };
            (warning, first, second)
        }
        _ => phase_lines(v, language),
    };
    let together = || {
        let between = match first.chars().last() {
            _ if second.is_empty() => "",
            Some('。') => "",
            Some('.') => " ",
            _ => " · ",
        };
        format!("{first}{between}{second}")
    };
    if !v.asks() || v.busy() {
        if v.hd_state == HdState::Downloading && v.failed() {
            return (warning, together(), crate::hd_offer::status_line(v, language).1);
        }
        let second = match v.hd_state {
            HdState::Downloading if resting => tr(
                "Vous pouvez jouer : le téléchargement continue en arrière-plan.",
                "You can play now: the download continues in the background.",
            ),
            HdState::Checking if resting && second.is_empty() => crate::hd_offer::checking(language),
            _ => second,
        };
        return (warning, first, second);
    }
    let free = if in_view && v.phase == Phase::OfferFrenchPack {
        "Si vous continuez sans installer, la question ne sera plus posée.".into()
    } else if !in_view || crate::hd_offer::asks_later(v.hd_state, cancelled) {
        tr(
            "Vous pouvez jouer sans les améliorations, elles restent dans leur onglet.",
            "You can play without the improvements, they stay in Improvements.",
        )
    } else {
        tr(
            "Vous pouvez jouer sans les améliorations : la question ne reviendra pas, elles restent dans leur onglet.",
            "You can play without the improvements: nothing will ask again, they stay in Improvements.",
        )
    };
    // That all is well needs no words beside a question.
    if resting && !warning && v.hd_state != HdState::Downloading {
        return (false, free, crate::hd_offer::later_line(v, language));
    }
    (warning, together(), free)
}

fn phase_lines(v: &View, language: &str) -> (bool, String, String) {
    let tr = |fr: &str, en: &str| localized(language, fr, en);
    let status = status_text(v, language).replace("  ·  ", " · ");
    let wait = || tr("Vous pourrez jouer dès la fin.", "You can play as soon as it is done.");
    let calm = |(first, second)| (false, first, second);
    let warn = |(first, second)| (true, first, second);
    match (&v.pack_update, v.phase) {
        (Some(PackUpdate::Downloading(pack)), _) => calm(sentences(
            &tr("Mise à jour : %s. Vous pouvez jouer, elle attendra.", "Updating %s. You can play, it will wait.").replacen("%s", pack, 1),
        )),
        (Some(PackUpdate::Installing(_)), _) => calm((status, wait())),
        (Some(PackUpdate::Failed(_)), _) => warn((status, String::new())),
        (Some(PackUpdate::Checking), _) => calm((status, String::new())),
        (_, Phase::Checking) => calm((
            status,
            tr(
                "Si vous jouez maintenant, la mise à jour attendra le prochain lancement.",
                "If you play now, a new version waits for the next start.",
            ),
        )),
        (_, Phase::Installing | Phase::RestartPending | Phase::FrenchPackChoice(true))
        | (_, Phase::Preparing(Mode::Install | Mode::InstallHotfix)) => calm((status, wait())),
        (_, Phase::PreparationFailed) => warn((
            tr("Le patch n’a pas pu être installé.", "The patch could not be installed."),
            tr(
                "Vous pouvez jouer : aucun patch partiel n’est actif.",
                "You can play: no partial patch is active.",
            ),
        )),
        (_, Phase::FrenchPackFailed)
        | (_, Phase::Offline | Phase::UpdateFailed | Phase::GameRunning | Phase::RecoveryFailed) => warn(sentences(&status)),
        _ => calm((status, String::new())),
    }
}

/// UAP, its Hotfixes, or the French texts of the campaign: one of them at a time.
pub fn patch_card(v: &View, offer: Option<Offer>, language: &str) -> Card {
    let tr = |fr: &str, en: &str| localized(language, fr, en);
    let install = || tr("Installer", "Install");
    if matches!(v.phase, Phase::OfferFrenchPack | Phase::FrenchPackChoice(_) | Phase::FrenchPackFailed) {
        let (kind, text, button) = match v.phase {
            Phase::OfferFrenchPack => (
                "ask",
                "Votre jeu est en anglais. Les textes et les voix de la campagne peuvent être installés en français. Vous pourrez revenir à l’anglais avec le choix de la langue, en haut à droite.".into(),
                install(),
            ),
            Phase::FrenchPackFailed => ("failed", v.notes(language), String::new()),
            _ => ("busy", v.notes(language), String::new()),
        };
        let size = if kind == "failed" { String::new() } else { "256 Mo".into() };
        return Card { kind, title: v.heading(language), size, text, button, ..Default::default() };
    }
    let offer = match v.patch {
        // Together with its Hotfixes.
        Patch::Installed("fr") => Some(Offer::French),
        Patch::Installed(_) => Some(Offer::English),
        patch => v.phase.offer().or(patch.offer()).or(offer),
    };
    let hotfix = offer.is_some_and(Offer::hotfix);
    let title = String::from(if hotfix { "UAP Hotfixes 1.2.0" } else { "UAP 2.0.2, Hotfixes 1.2.0" });
    if v.phase == Phase::PreparationFailed {
        let text = format!(
            "{}\n{}",
            tr("Vous pouvez jouer avec les données déjà installées.", "You can play with the data already installed."),
            tr(
                "Voir ArcanumModern/launcher.log, modern-ui/uap-probe.log et preparation.log dans modern-ui/uap-en, uap-fr ou uap-hotfix.",
                "What happened is written in ArcanumModern/launcher.log, modern-ui/uap-probe.log and preparation.log in modern-ui/uap-en, uap-fr or uap-hotfix.",
            )
        );
        return Card { kind: "failed", title, text, ..Default::default() };
    }
    let kind = match (v.phase, v.patch) {
        (Phase::Awaiting(_), _) => "ask",
        (Phase::Preparing(Mode::Install | Mode::InstallHotfix), _) => "busy",
        (_, Patch::Available(_)) => "ask",
        (_, Patch::Queued(_)) => "wait",
        (_, Patch::Installed(_)) => "done",
        _ => "quiet",
    };
    let (Some(offer), true) = (offer, kind != "quiet") else {
        let checking = v.phase.updating() || v.phase == Phase::Probing || (v.patch == Patch::Checking && !v.phase.fatal());
        let text = match v.patch {
            _ if checking => tr("Vérification de l'UAP et des Hotfixes…", "Checking UAP and Hotfixes…"),
            Patch::Unavailable(Reason::UnknownGame) => tr(
                "Le patch ne connaît pas cette édition du jeu, il n’est donc pas proposé.",
                "This edition of the game is not one that the patch knows, so it is not offered.",
            ),
            Patch::Unavailable(Reason::UnknownPatch) => tr(
                "Le patch du dossier du jeu n’est pas l’UAP 2.0.2, ou ses fichiers ont été modifiés. Rien n’est proposé pour lui.",
                "The patch in the game folder is not UAP 2.0.2, or its files were changed. Nothing is offered for it.",
            ),
            Patch::Unavailable(Reason::OldSystem) => {
                tr("Le patch nécessite macOS 13 ou une version plus récente.", "The patch needs macOS 13 or newer.")
            }
            _ => tr("Aucun patch n’est proposé pour le moment.", "No patch is offered now."),
        };
        return Card { kind: "quiet", title: "UAP, Hotfixes".into(), text, ..Default::default() };
    };
    let edition = if offer.language() == "fr" { tr("français", "French") } else { tr("anglais", "English") };
    let (size, text, note) = if hotfix {
        (
            tr("1,1 Mo", "1.1 MB"),
            tr(
                "Corrigent dialogues, objets et zones, en %s. Votre UAP est conservé. Sauvegardes copiées et vérifiées. Cartes HD à préparer de nouveau. Certaines corrections n’agissent pas sur une partie en cours.",
                "Fix dialogues, items and areas, in %s. Your UAP stays. Saves are copied and checked first. HD maps must be prepared again. Some fixes may not reach a game in progress.",
            ),
            String::new(),
        )
    } else {
        (
            tr("485 Mo", "485 MB"),
            tr(
                "Patch non officiel avec Race Mod, en %s. Modifie quêtes, scripts, caractéristiques, objets et races ; une partie en cours peut se bloquer ou être incompatible. Sauvegardes copiées, originaux conservés. Cartes HD à préparer de nouveau.",
                "Unofficial patch with the Race Mod, in %s. Changes quests, scripts, statistics, items and races; a campaign in progress may hit blocked quests or incompatibilities. Saves are copied and checked first, original files stay. HD maps must be prepared again.",
            ),
            // Two lines beside the button.
            format!("{}\n{}", tr("2 Go requis", "Needs 2 GB"), tr("plus les copies", "and room for saves")),
        )
    };
    Card {
        kind,
        title,
        size,
        text: text.replacen("%s", &edition, 1),
        note: match kind {
            "wait" => lines(&tr(
                "C’est le prochain. Il démarrera seul.",
                "Its turn comes next. It starts by itself.",
            )),
            "done" => tr("Installé", "Installed"),
            _ => note,
        },
        button: if kind == "ask" { install() } else { String::new() },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn values_stay_on_their_line() {
        let mut out = Lines::default();
        out.add("status", &["a\tb", "c:\\d\r\ne", ""]);
        assert_eq!(out.0, "status\ta\\tb\tc:\\\\d\\ne\t\n");
        // The same numbers as in tools/launcher-ui/main.c.
        assert_eq!((checksum(""), checksum("a")), (0x811c_9dc5, 0xe40c_292c));
        assert_eq!(sentences("2.0 GB. Then"), ("2.0 GB.".into(), "Then".into()));
        assert_eq!(sentences("Only one."), ("Only one.".into(), String::new()));
    }

    #[test]
    fn a_patch_keeps_its_warnings() {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        for (language, words) in [
            ("en", ["2 GB", "Saves are copied", "HD maps", "campaign in progress"]),
            ("fr", ["2 Go", "Sauvegardes copiées", "Cartes HD", "partie en cours"]),
            ("es", ["2 GB", "partidas se copian", "mapas HD", "partida en curso"]),
        ] {
            let v = View { phase: Phase::Awaiting(Offer::English), ..View::default() };
            let card = patch_card(&v, v.phase.offer(), language);
            let shown = format!("{} {}", card.text, card.note);
            assert!(words.iter().all(|word| shown.contains(word)), "{shown}");
            let v = View { phase: Phase::Awaiting(Offer::FrenchHotfix), ..View::default() };
            let card = patch_card(&v, v.phase.offer(), language);
            assert!(words[1..3].iter().all(|word| card.text.contains(word)), "{}", card.text);
            assert!(!card.text.contains("%s") && card.title.contains("Hotfixes 1.2.0"));
        }
    }
}
