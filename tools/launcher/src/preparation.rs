use crate::*;
use std::process::Command;
use uap_catalogue::{Admission, Cache, Catalogue, Installed, WithdrawalReason};

const HELPER: &str = if cfg!(windows) {
    "ArcanumModern/uap/uap-helper.exe"
} else {
    "ArcanumModern/uap/uap-helper"
};

impl View {
    pub fn busy(&self) -> bool {
        self.pack.working
            || matches!(
                self.phase,
                Phase::Installing | Phase::Probing | Phase::Preparing(_) | Phase::FrenchPackChoice(_)
            )
    }
    pub fn auto_start(&self) -> bool {
        !self.pack.open && !self.pack.picker_open && !self.pack.working
            && self.ready
            && !self.phase.fatal()
            && !self.phase.preparation_failed()
    }
    pub fn play_label(&self, language: &str) -> String {
        if self.phase.has_offer() {
            localized(
                language,
                "Continuer sans installer",
                "Continue without installing",
            )
        } else if !self.ready {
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
        let mut notes = self.phase_notes(language);
        if let Some(reason) = self.uap_withdrawn {
            let message = localized(language,
                "Cette version de l’UAP a été retirée. Le jeu et les sauvegardes fonctionnent toujours.",
                "This UAP version has been withdrawn; the game and saves still work.");
            let reason = match reason {
                WithdrawalReason::Rights => localized(language, "Motif : droits de redistribution.", "Reason: redistribution rights."),
                WithdrawalReason::Defect => localized(language, "Motif : défaut de la version.", "Reason: a release defect."),
                WithdrawalReason::Superseded => localized(language, "Motif : version remplacée.", "Reason: the release was superseded."),
            };
            notes = format!("{message}\r\n{reason}\r\n\r\n{notes}");
            if self.phase.offer().is_some_and(|offer| !offer.hotfix()) {
                let warning = localized(language,
                    "Une autre version de l’UAP peut rendre certaines sauvegardes impossibles à charger.",
                    "Another UAP version may make some saves unloadable.");
                notes = format!("{warning}\r\n\r\n{notes}");
            }
        }
        notes
    }

    fn phase_notes(&self, language: &str) -> String {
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
        if self.notes.is_empty() {
            return localized(
                language,
                "Les notes de la dernière release s’afficheront ici.",
                "The latest release notes will appear here.",
            );
        }
        self.notes.to_string()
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
    pub fn respond(&self, install: bool) {
        let mut view = self.state.lock().unwrap();
        if view.phase == Phase::OfferFrenchPack {
            view.phase = Phase::FrenchPackChoice(install);
            self.changed.notify_one();
        } else if let Phase::Awaiting(offer) = view.phase {
            view.phase = Phase::Preparing(offer.response(install));
            view.stage = "check".into();
            self.changed.notify_one();
        }
    }

    fn wait_for_choice(&self, offer: Offer) -> Option<Mode> {
        let mut view = self.state.lock().unwrap();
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

    fn uap_catalogue(&self) -> Result<Catalogue> {
        let cache = Cache::new(&self.root);
        // A test that did not install a transport fixture uses the same offline
        // cache path and never contacts the network.
        #[cfg(test)]
        if self.responses.is_empty() {
            return Ok(cache.load()?);
        }
        match self.fetch(
            uap_catalogue::URL,
            uap_catalogue::MAX_BYTES as u64,
            Duration::from_secs(6),
        ) {
            Ok(raw) => match cache.accept_remote(&raw) {
                Ok(updated) => return Ok(updated),
                Err(error) => self.record(error),
            },
            Err(error) => self.record(error),
        }
        Ok(cache.load()?)
    }

    fn installed_withdrawal(&self, catalogue: &Catalogue) -> Option<WithdrawalReason> {
        if self.root.read_dir().is_ok_and(|mut entries| entries.any(|entry| {
            entry.is_ok_and(|entry| entry.file_name().eq_ignore_ascii_case("arcanum5.dat"))
        })) {
            return None; // Native/manual UAP takes precedence over managed receipts.
        }
        for language in ["fr", "en"] {
            let path = self.root.join(format!("modern-ui/uap-{language}/active/ready"));
            let marker = fs::symlink_metadata(&path).ok().filter(|m| m.is_file() && m.len() <= 32)
                .and_then(|_| {
                    let mut data = Vec::new();
                    use std::io::Read;
                    fs::File::open(&path).ok()?.take(33).read_to_end(&mut data).ok()?;
                    (data.len() <= 32).then_some(data)
                });
            match marker.as_deref().map(|m| catalogue.installed_marker(m, language)) {
                Some(Installed::Withdrawn(release)) if release.version == uap_catalogue::NATIVE_VERSION => {
                    return release.withdrawal_reason;
                }
                Some(Installed::Active(release)) if release.version == uap_catalogue::NATIVE_VERSION => {
                    return None;
                }
                _ => continue,
            }
        }
        None
    }

    fn update_uap_notice(&self, catalogue: Option<&Catalogue>) {
        let reason = catalogue.and_then(|c| self.installed_withdrawal(c));
        self.set(|view| view.uap_withdrawn = reason);
    }

    pub(crate) fn refresh_uap_notice(&self) {
        if let Ok(catalogue) = self.uap_catalogue() {
            self.update_uap_notice(Some(&catalogue));
        }
    }

    pub fn prepare_uap(&self) -> Result<bool> {
        if !supported() {
            return Ok(false);
        }
        ensure!(
            self.root.join(HELPER).exists(),
            "UAP helper missing: {HELPER}"
        );
        let previous = self.phase();
        self.set_phase(Phase::Probing);
        let local = Cache::new(&self.root).load().map_err(|error| self.record(error)).ok();
        self.update_uap_notice(local.as_ref());
        let local_admission = local.as_ref().and_then(|c| c.native_admission().ok());
        let probe = self.helper(Mode::Probe, "auto", None, local_admission.as_ref())?;
        if self.stopped() {
            return Ok(false);
        }
        if probe == 0 {
            self.set_phase(previous);
            return Ok(true); // Refresh metadata only, after Play becomes available.
        }
        let offer = Offer::try_from(probe)
            .map_err(|code| anyhow::anyhow!("UAP probe exited with {code}"))?;
        let refresh_after_play = offer.hotfix();
        let catalogue = if refresh_after_play {
            local
        } else {
            let current = self.uap_catalogue().map_err(|error| self.record(error)).ok();
            if self.stopped() {
                self.set_phase(previous);
                return Ok(false);
            }
            self.update_uap_notice(current.as_ref());
            current
        };
        let admission = catalogue.as_ref().and_then(|c| c.native_admission().ok());
        let admission = if offer.hotfix() {
            None
        } else {
            let Some(admission) = admission.as_ref() else {
                self.set_phase(previous);
                return Ok(false);
            };
            let release = catalogue
                .as_ref()
                .ok_or_else(|| anyhow::anyhow!("UAP catalogue approval is missing"))?
                .require_admission(admission)?;
            match self.uap_packs_compatible(release) {
                Ok(true) => Some(admission),
                _ => {
                    self.record("UAP not offered: incompatible or unknown language-pack requirements");
                    self.set_phase(previous);
                    return Ok(false);
                }
            }
        };
        let Some(mode) = self.wait_for_choice(offer) else {
            self.set_phase(previous);
            return Ok(refresh_after_play);
        };
        let lang = offer.language();
        let work = if offer.hotfix() {
            self.root.join("modern-ui/uap-hotfix").join(lang)
        } else {
            self.root.join(format!("modern-ui/uap-{lang}"))
        };
        if mode == Mode::Install {
            let admission = admission.ok_or_else(|| anyhow::anyhow!("UAP installation has no catalogue admission"))?;
            let catalogue = Cache::new(&self.root).load()?;
            let release = catalogue.require_admission(admission)?;
            ensure!(
                self.uap_packs_compatible(release)?,
                "Language pack requirements changed; select compatible packs before installing UAP"
            );
        }
        let exit = self.helper(mode, lang, Some(&work), admission)?;
        ensure!(exit == 0, "UAP {}: exit {exit}", mode.as_str());
        self.set_phase(previous);
        Ok(refresh_after_play)
    }

    fn uap_packs_compatible(&self, release: &uap_catalogue::Release) -> Result<bool> {
        let engine = self.snapshot().installed;
        let packs = packs::uap_requirements(&self.root, &engine)?;
        Ok(release.eligibility(packs.iter().map(|(u, h)| (u.as_str(), h.as_str())))
            == uap_catalogue::Eligibility::Eligible)
    }

    fn helper(
        &self,
        mode: Mode,
        lang: &str,
        work: Option<&Path>,
        admission: Option<&Admission>,
    ) -> Result<i32> {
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
        cmd.current_dir(&self.root)
            .arg("--game")
            .arg(&self.root)
            .args(["--mode", mode.as_str(), "--language", lang]);
        if let Some(admission) = admission {
            cmd.args(["--catalogue-admission", &admission.encode()]);
        }
        let mut child = cmd.stdout(file.try_clone()?).stderr(file).spawn()?;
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
        if mode == "probe" {
            std::process::exit(fs::read_to_string("probe-code").unwrap().parse().unwrap());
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
[ "$4" != probe ] || exit "$(cat probe-code)"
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

    fn catalogue_revision(revision: u64, withdrawn: bool) -> Result<Vec<u8>> {
        let mut data: serde_json::Value = serde_json::from_slice(include_bytes!("../uap-catalogue.json"))?;
        data["revision"] = serde_json::json!(revision);
        if withdrawn {
            data["releases"][0]["withdrawn"] = serde_json::json!(true);
            data["releases"][0]["withdrawal_reason"] = serde_json::json!("defect");
        }
        Ok(serde_json::to_vec(&data)?)
    }

    #[test]
    fn learned_withdrawal_warns_without_disabling_play_or_changing_installed_bytes() -> Result<()> {
        if !supported() {
            return Ok(());
        }
        let tmp = tempdir()?;
        let root = tmp.path();
        fixture_helper(root, 0, false)?;
        let active = root.join("modern-ui/uap-en/active");
        mkdir(&active)?;
        fs::write(active.join("ready"), b"2.0.2-en-1\n")?;
        fs::write(active.join("sentinel"), b"preserve overlay")?;
        fs::write(root.join("authored-save"), b"preserve save")?;

        let offline = App::new(root.into(), vec![], false);
        offline.set(|v| { v.phase = Phase::Current; v.ready = true; });
        offline.prepare_uap()?;
        assert_eq!(offline.snapshot().uap_withdrawn, None);

        let mut online = App::new(root.into(), vec![], false);
        Arc::get_mut(&mut online).unwrap().responses.insert(
            uap_catalogue::URL.to_owned(), catalogue_revision(2, true)?,
        );
        online.set(|v| { v.phase = Phase::Current; v.ready = true; });
        assert!(online.prepare_uap()?);
        online.refresh_uap_notice();
        let view = online.snapshot();
        assert_eq!(view.uap_withdrawn, Some(WithdrawalReason::Defect));
        assert_eq!(view.phase, Phase::Current);
        assert!(!view.busy() && !view.phase.fatal() && view.auto_start());
        assert_eq!(view.play_label("en"), "Play");
        assert!(view.notes("en").contains("the game and saves still work"));
        assert!(view.notes("fr").contains("défaut"));
        assert!(view.notes("es").contains("siguen funcionando"));
        assert_eq!(fs::read(active.join("ready"))?, b"2.0.2-en-1\n");
        assert_eq!(fs::read(active.join("sentinel"))?, b"preserve overlay");
        assert_eq!(fs::read(root.join("authored-save"))?, b"preserve save");
        assert_eq!(Cache::new(root).load()?.revision, 2);
        let offline_again = App::new(root.into(), vec![], false);
        offline_again.prepare_uap()?;
        assert_eq!(offline_again.snapshot().uap_withdrawn, Some(WithdrawalReason::Defect));

        // If a future native replacement is ever available, the existing
        // normal consent panel shows the explicit existing-save warning.
        let mut replacement = view.clone();
        replacement.phase = Phase::Awaiting(Offer::English);
        assert!(replacement.notes("en").contains("may make some saves unloadable"));
        assert_eq!(replacement.secondary_label("en"), "Install");
        Ok(())
    }

    #[test]
    fn blocked_catalogue_metadata_leaves_installed_and_manual_play_available() -> Result<()> {
        let _labels = TEST_LABELS.lock().unwrap();
        if !supported() {
            return Ok(());
        }
        for manual in [false, true] {
            let tmp = tempdir()?;
            let root = tmp.path();
            fixture_helper(root, 0, false)?;
            let active = root.join("modern-ui/uap-en/active");
            mkdir(&active)?;
            fs::write(active.join("ready"), b"2.0.2-en-1\n")?;
            if manual {
                fs::write(root.join("Arcanum5.dat"), b"manual fixture")?;
            }
            Cache::new(root).accept_remote(&catalogue_revision(2, true)?)?;
            let app = App::new(root.into(), vec![], false);
            app.cancel(); // Engine update offline, independent from the injected UAP fetch.
            let (started_tx, started_rx) = std::sync::mpsc::channel();
            let (release_tx, release_rx) = std::sync::mpsc::channel();
            let worker = app.clone();
            let done = thread::spawn(move || {
                worker.run_with_uap_notice(|_| {
                    started_tx.send(()).unwrap();
                    let _ = release_rx.recv();
                });
            });
            started_rx.recv_timeout(Duration::from_secs(8))?;
            let view = app.snapshot();
            assert!(view.ready && view.auto_start() && !view.busy());
            assert_eq!(view.uap_withdrawn, (!manual).then_some(WithdrawalReason::Defect));
            assert_eq!(view.play_label("en"), "Play");
            assert!(!done.is_finished());
            release_tx.send(())?;
            done.join().unwrap();
        }
        Ok(())
    }

    #[test]
    fn fresh_offer_checks_refreshed_catalogue_before_consent() -> Result<()> {
        if !supported() {
            return Ok(());
        }
        let tmp = tempdir()?;
        fixture_helper(tmp.path(), 21, false)?;
        let mut app = App::new(tmp.path().into(), vec![], false);
        Arc::get_mut(&mut app).unwrap().responses.insert(
            uap_catalogue::URL.to_owned(), catalogue_revision(2, true)?,
        );
        app.set_phase(Phase::Current);
        assert!(!app.prepare_uap()?);
        assert_eq!(app.phase(), Phase::Current);
        let accepted = Cache::new(tmp.path()).load()?;
        assert_eq!(accepted.revision, 2);
        assert!(accepted.native_admission().is_err());
        assert!(!tmp.path().join("modern-ui/uap-en/preparation.log").exists());
        Ok(())
    }

    #[test]
    fn changing_approved_revision_while_confirming_does_not_launch_install_helper() -> Result<()> {
        if !supported() {
            return Ok(());
        }
        let tmp = tempdir()?;
        let root = tmp.path();
        fixture_helper(root, i32::from(Offer::English.code()), false)?;
        let app = App::new(root.into(), vec![], false);
        let worker = app.clone();
        let done = thread::spawn(move || worker.prepare_uap());
        let start = Instant::now();
        while app.phase().offer().is_none() {
            assert!(start.elapsed() < Duration::from_secs(8) && !done.is_finished());
            thread::sleep(Duration::from_millis(10));
        }
        Cache::new(root).accept_remote(&catalogue_revision(2, true)?)?;
        app.respond(true);
        assert!(done.join().unwrap().is_err());
        assert_eq!(fs::read_to_string(root.join("uap-calls"))?, "probe auto\n");
        assert!(!root.join("modern-ui/uap-en/active").exists());
        Ok(())
    }

    #[test]
    fn edition_choice_progress_and_failure() -> Result<()> {
        if !supported() {
            return Ok(());
        }
        for probe in 20..=23 {
            for choice in [Some(false), Some(true), None] {
                let tmp = tempdir()?;
                let root = tmp.path();
                fixture_helper(root, probe, choice.is_none())?;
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
                assert!(!v.ready && !v.auto_start());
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

    #[test]
    fn skip_update_still_probes_close_is_not_decline() -> Result<()> {
        let _labels = TEST_LABELS.lock().unwrap();
        if !supported() {
            return Ok(());
        }
        for code in [0, 1, 21] {
            let tmp = tempdir()?;
            fixture_helper(tmp.path(), code, false)?;
            let app = App::new(tmp.path().into(), vec![], false);
            app.cancel();
            let worker = app.clone();
            let done = thread::spawn(move || worker.run());
            if code == 21 {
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
            if code == 0 {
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
