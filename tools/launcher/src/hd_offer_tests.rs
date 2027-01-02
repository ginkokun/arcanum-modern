use super::*;
#[cfg(unix)]
use crate::ui::tests::controls;

const GB: u64 = 1_000_000_000;

fn answer(source: &str, free: u64, parts: &[(&str, u64, u64)], wanted: &[&str], offline: &[&str]) -> String {
    let presets: Vec<_> = parts
        .iter()
        .map(|(name, needed, removable)| {
            serde_json::json!({"preset": name, "files": 1, "bytes": 9, "needed": needed, "removable": removable, "received": 0})
        })
        .collect();
    let components: std::collections::BTreeMap<_, _> = ["movies", "portraits", "slides"]
        .into_iter()
        .map(|c| (c, if offline.contains(&c) { "offline" } else { source }))
        .collect();
    serde_json::json!({"source": source, "free": free, "maps": 0, "wanted": wanted,
        "presets": presets, "components": components})
    .to_string()
}

const PARTS: [(&str, u64, u64); 5] = [
    ("800", GB, 0),
    ("1080", 2 * GB, 0),
    ("1440", 3 * GB, 0),
    ("portraits", 50_000_000, 0),
    ("slides", 30_000_000, 0),
];

fn offer(text: &str, screen: (u32, u32)) -> Option<HdOffer> {
    HdOffer::new(&serde_json::from_str(text).unwrap(), screen)
}

#[test]
fn suggests_what_suits_the_screen_and_fits() {
    let all = answer("ready", 9 * GB, &PARTS, &[], &[]);
    for (screen, size, asked) in [((1280, 800), 0, 0b1001), ((1920, 1080), 1, 0b1011), ((3840, 2160), 2, 0b1111)] {
        let o = offer(&all, screen).unwrap();
        assert_eq!((o.chosen, o.asked), (Some(size), asked), "{screen:?}");
        assert_eq!(o.total(), 80_000_000 + (size as u64 + 1) * GB);
    }
    // A list that nobody could reach.
    for source in ["offline", "busy"] {
        let text = answer("ready", 9 * GB, &PARTS, &[], &["slides"]).replace("offline", source);
        let o = offer(&text, (1280, 800)).unwrap();
        assert_eq!(o.asked & PICTURES_OFFERED, 0, "{source}");
        assert!(o.pictures.iter().all(|p| p.0 != "slides"), "{source}");
    }
    // Only the movies do not fit: the pictures come now.
    let o = offer(&answer("ready", GB, &PARTS, &[], &[]), (1280, 800)).unwrap();
    assert!(o.missing() > 0 && o.describe("en", true).contains("The pictures will be installed now."));
    // Without pictures only a size that fits can be chosen.
    let o = offer(&answer("ready", 2 * GB, &PARTS[..3], &[], &[]), (3840, 2160)).unwrap();
    assert_eq!((o.chosen, o.sizes.len(), o.missing()), (Some(0), 1, 0));
    assert!(offer(&answer("ready", GB, &PARTS[..3], &[], &[]), (3840, 2160)).is_none());
    assert!(offer(&answer("ready", 100_000_000, &PARTS, &[], &[]), (1280, 800)).is_none());
}

#[test]
fn the_card_carries_every_choice() {
    let _labels = crate::TEST_LABELS.lock().unwrap();
    let show = |o: &HdOffer, state| {
        let mut out = Lines::default();
        o.show(state, "en", &mut out);
        out.0
    };
    let card = |o: &HdOffer, asking| show(o, if asking { HdState::Asking } else { HdState::Downloading });
    let mut o = offer(&answer("ready", 9 * GB, &PARTS, &[], &[]), (1920, 1080)).unwrap();
    let text = "In HD: movies, portraits, story slides. The places you walk through keep their original graphics. \
        Later: here or in Options > Graphics.";
    assert_eq!(card(&o, true), show(&o, HdState::Refused));
    assert_eq!(
        card(&o, true),
        format!(
            "card\thd\task\tHD movies and pictures\t2.1 GB\t{text}\t9.0 GB free\tInstall\n\
             movies\t0\tMovie size, 1080 suits this screen:\t0\n\
             movie\tpick:local:movies-800\t800\t1.0 GB\t0\n\
             movie\tpick:local:movies-1080\t1080\t2.0 GB\t1\n\
             movie\tpick:local:movies-1440\t1440\t3.0 GB\t0\n\
             movie\tpick:local:movies-none\tNone\t–\t0\n"
        )
    );
    assert_eq!(card(&o, false), format!("card\thd\tbusy\tHD movies and pictures\t2.1 GB\t{text}\t1080 · 2.0 GB\t\n"));
    for (state, agreed, line) in [
        (HdState::Waiting, false, "\tIts turn comes next.\\nIt starts by itself.\t\n"),
        (HdState::Waiting, true, "\tPaused for now.\\nIt goes on by itself.\t\n"),
        (HdState::Installed, true, "Install or change them in the game: Options > Graphics.\tInstalled\t\n"),
    ] {
        o.agreed = agreed;
        assert!(show(&o, state).ends_with(line), "{}", show(&o, state));
    }
    o.choose("none");
    assert!(card(&o, true).contains("\tNone\t–\t1\n") && !card(&o, true).contains("In HD: movies"));
    // Without pictures there is nothing left to install without movies.
    let o = offer(&answer("ready", 9 * GB, &PARTS[..3], &[], &[]), (1280, 800)).unwrap();
    assert!(!card(&o, true).contains("movies-none"));
    let o = offer(&answer("ready", GB, &PARTS, &[], &[]), (1280, 800)).unwrap();
    let text = card(&o, true);
    assert!(text.contains("movies\t1\tThe movies need ") && text.contains(" more space.\\nThe pictures will be installed now.\t1\n"));
    // One of the sizes does not fit, the suggested one does. The line of the warning stays free for each.
    let o = offer(&answer("ready", 3 * GB, &PARTS, &[], &[]), (1920, 1080)).unwrap();
    let text = card(&o, true);
    assert!(text.contains("movies\t0\tMovie size, 1080 suits this screen:\t1\n"));
    assert!(text.contains("keep their original graphics.\t") && card(&o, false).contains("Later: here or in Options > Graphics.\t"));
    let v = View { phase: Phase::Current, ready: true, hd_state: HdState::Asking, hd: Some(o), ..View::default() };
    assert_eq!(crate::window::status_lines(&v, "en", true, false).2, "Later: here or in Options > Graphics.");
}

#[test]
fn leaves_the_rest_to_the_game() {
    let screen = (1280, 800);
    for source in ["offline", "busy"] {
        assert!(offer(&answer(source, 9 * GB, &PARTS, &[], &[]), screen).is_none());
    }
    assert!(offer(&answer("ready", 9 * GB, &PARTS, &["800"], &[]), screen).is_none());
    let mut installed = PARTS;
    installed[3] = ("portraits", 0, 50_000_000);
    assert!(offer(&answer("ready", 9 * GB, &installed, &[], &[]), screen).is_none());
}

#[test]
fn what_is_there_completely_is_named() {
    let there = |parts: &[(&str, u64, u64)], wanted: &[&str]| {
        let status: Status = serde_json::from_str(&answer("cached", 9 * GB, parts, wanted, &[])).unwrap();
        status.installed().map(|o| (o.chosen, o.pictures.len(), o.total()))
    };
    let all = [("800", GB, 0), ("1080", 0, 2 * GB), ("1440", 3 * GB, 0), ("portraits", 0, 50_000_000), ("slides", 0, 30_000_000)];
    assert_eq!(there(&all, &[]), Some((Some(1), 2, 2_080_000_000)));
    assert_eq!(there(&all, &["800"]), None, "something is still on its way");
    assert_eq!(there(&PARTS, &[]), None);
}

#[test]
fn settings_of_the_game_are_kept() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fs::create_dir(root.join("modern-ui"))?;
    let path = root.join("modern-ui/settings.ini");
    assert_eq!(setting(root, "SkipHdOffer"), None);
    set_setting(root, "SkipHdOffer", 1)?;
    assert_eq!(fs::read(&path)?, b"SkipHdOffer=1\n");
    fs::write(&path, b"TextScale=125\nSkipHdOffer=0\r\nGameEncoding=\xff\xfe\nHdMoviesOffered=2")?;
    set_setting(root, "SkipHdOffer", 1)?;
    assert_eq!(
        fs::read(&path)?,
        b"TextScale=125\nGameEncoding=\xff\xfe\nHdMoviesOffered=2\nSkipHdOffer=1\n"
    );
    assert_eq!((setting(root, "SkipHdOffer"), setting(root, "HdMoviesOffered")), (Some(1), Some(2)));
    Ok(())
}

#[test]
fn progress_counts_all_parts() {
    let mut o = offer(&answer("ready", 9 * GB, &PARTS, &[], &[]), (1280, 800)).unwrap();
    assert_eq!(o.progress("check - 0 0"), None);
    assert_eq!(o.progress("download slides 10000000 30000000"), Some(60_000_000));
    assert_eq!(o.progress("download 800 1000000000 1000000000"), Some(o.total()));
    o.done = 540_000_000;
    assert_eq!(o.percent(), 50);
}

#[test]
fn a_failure_does_not_hide_the_download() {
    let _labels = TEST_LABELS.lock().unwrap();
    let mut hd = offer(&answer("ready", 9 * GB, &PARTS, &[], &[]), (1920, 1080)).unwrap();
    hd.done = hd.total() / 2;
    let patch = "The patch could not be installed. You can play: no partial patch is active.";
    for (phase, pack_update, words) in [
        (Phase::PreparationFailed, None, patch),
        (Phase::FrenchPackFailed, None, "Le jeu reste en anglais."),
        (Phase::Current, Some(PackUpdate::Failed("Deutsch".into())), "Deutsch"),
    ] {
        let mut view = View { phase, pack_update, percent: 61, ready: true, ..View::default() };
        assert_eq!(view.progress(), 0, "what has ended goes nowhere");
        view.hd = Some(hd.clone());
        view.hd_state = HdState::Downloading;
        let (warning, first, second) = crate::window::status_lines(&view, "en", true, false);
        assert!(warning && first.contains(words), "{first}");
        assert!(second.starts_with("Downloading HD files · 1.0 GB of"), "{second}");
        assert_eq!(view.progress(), 50);
    }
}

#[cfg(unix)]
const TELLS: &str = "case \"$1\" in status) cat status.json; exit 0;; esac";

/// Like the real helper: it writes down what was agreed to, ends when its input closes, and goes
/// on with the agreement when it is started again.
#[cfg(unix)]
const DOWNLOADS: &str = r#"
for word in "$@"; do
    [ "$last" != --preset ] || echo "$word" >> modern-ui/hd-media/wanted
    last=$word
done
echo 'download portraits 25000000 50000000' > modern-ui/hd-media/progress
exec 3<&0
cat <&3 > /dev/null &
while kill -0 $! 2> /dev/null; do
    [ ! -f go ] || { kill $!; exit 0; }
    sleep 0.02
done
echo closed >> hd-calls
exit 7"#;

#[cfg(unix)]
fn fixture(root: &Path, status: &str, install: &str) -> Result<()> {
    use std::os::unix::fs::PermissionsExt;
    let path = root.join(HELPER);
    fs::create_dir_all(path.parent().unwrap())?;
    fs::create_dir_all(root.join("modern-ui/hd-media"))?;
    fs::write(root.join("status.json"), status)?;
    fs::write(&path, format!("#!/bin/sh\necho \"$*\" >> hd-calls\n{TELLS}\n{install}\n"))?;
    fs::set_permissions(path, fs::Permissions::from_mode(0o755))?;
    Ok(())
}

#[cfg(unix)]
fn wait(what: &str, done: impl Fn() -> bool) {
    let start = Instant::now();
    while !done() {
        assert!(start.elapsed() < Duration::from_secs(8), "{what}");
        thread::sleep(Duration::from_millis(5));
    }
}

#[cfg(unix)]
type Reach<'a> = &'a dyn Fn(&mut crate::ui::Controls, &str, HdState);

/// Runs the HD files beside the controls, as the launcher does, and ends them also when the test
/// fails.
#[cfg(unix)]
fn run(root: &Path, together: bool, drive: impl FnOnce(&mut crate::ui::Controls, Reach)) -> Result<Vec<String>> {
    struct Stop<'a>(&'a App);
    impl Drop for Stop<'_> {
        fn drop(&mut self) {
            self.0.stop();
        }
    }
    let mut ui = controls(root);
    ui.together = together;
    let app = ui.app.clone();
    app.set_screen(1920, 1080);
    app.set(|v| {
        v.phase = Phase::Offline;
        v.ready = true;
    });
    app.look_for_hd(false);
    thread::scope(|scope| {
        scope.spawn(|| app.serve_hd());
        let _stop = Stop(&app);
        drive(&mut ui, &|ui, what, state| {
            wait(what, || ui.app.snapshot().hd_state == state);
            ui.tick();
            let offered = ui.offered_at.take().is_some();
            assert_eq!(offered, !together && state == HdState::Asking, "{what}");
        });
        wait("rest", || !ui.app.snapshot().hd_ends());
    });
    assert!(!app.snapshot().hd_running);
    let calls = fs::read_to_string(root.join("hd-calls")).unwrap_or_default();
    let tail = format!(" --component media --watch-stdin --game {}", root.display());
    Ok(calls.lines().map(|l| l.replace(&tail, "")).collect())
}

#[cfg(unix)]
fn started(root: &Path) {
    wait("start", || fs::read_to_string(root.join("modern-ui/hd-media/wanted")).is_ok_and(|text| text.contains("1080")));
}

#[cfg(unix)]
#[test]
fn install_choose_a_size_and_finish() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    for together in [false, true] {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), DOWNLOADS)?;
        fs::write(root.join("modern-ui/settings.ini"), "HdMoviesOffered=4\n")?;
        let calls = run(root, together, |ui, reach| {
            reach(ui, "offer", HdState::Asking);
            assert!(ui.view.auto_start() == together && ui.view.ready == together && ui.view.phase.has_offer() != together);
            if !together {
                assert!(ui.view.notes("en").contains("Movies 1080  ·  2.0 GB  ·  Download. 1080 suits this screen"));
                assert_eq!(ui.view.secondary_label("en"), "Install");
                ui.action("game-language");
                assert!(ui.movie_sizes);
                assert_eq!(ui.view.hd.as_ref().unwrap().rows("en").lines().count(), 4);
            }
            ui.action("pick:local:movies-1440");
            assert!(!ui.movie_sizes && !ui.app.snapshot().pack.working);
            assert_eq!(ui.app.snapshot().hd.unwrap().chosen, Some(2));
            ui.action(if together { "install:hd" } else { "auto" });
            reach(ui, "download", HdState::Downloading);
            assert!(!ui.view.busy());
            wait("progress", || ui.app.snapshot().hd.is_some_and(|o| o.done == 25_000_000));
            ui.tick();
            let (warning, first, second) = crate::window::status_lines(&ui.view, "en", true, false);
            assert_eq!((warning, &*first), (false, "Downloading HD files · 25 MB of 3.1 GB"));
            assert!(second.starts_with("You can play now"));
            if !together {
                assert!(ui.view.notes("en").contains("You can play now"));
                assert_eq!(crate::text::status_text(&ui.view, "en"), "Downloading  ·  25 MB of 3.1 GB");
            }
            fs::write(root.join("go"), b"").unwrap();
            reach(ui, "end", HdState::Installed);
            assert!(ui.view.ready && ui.view.phase == Phase::Offline);
        })?;
        assert_eq!(
            calls,
            [
                "status --json",
                "status --json --refresh",
                "status --json",
                "install --preset portraits --preset slides --preset 1440"
            ]
        );
        // The game does not ask again about what was answered here.
        assert_eq!((setting(root, "HdMoviesOffered"), setting(root, "SkipHdOffer")), (Some(0b1111), None));
    }
    Ok(())
}

#[cfg(unix)]
#[test]
fn refusal_is_remembered_but_closing_is_none() -> Result<()> {
    for together in [false, true] {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), "exit 1")?;
        let calls = run(root, together, |ui, reach| {
            reach(ui, "offer", HdState::Asking);
            ui.action("quit");
            assert!(ui.app.stopped());
        })?;
        assert_eq!(calls.len(), 2);
        assert_eq!(setting(root, "SkipHdOffer"), None);
        run(root, together, |ui, reach| {
            reach(ui, "offer again", HdState::Asking);
            if together {
                ui.action("play:hd");
                assert!(ui.play);
            } else {
                // A press that was meant for Play is no refusal.
                ui.offered_at = Some(Instant::now());
                ui.action("play");
                assert_eq!(ui.app.snapshot().hd_state, HdState::Asking);
                ui.offered_at = Instant::now().checked_sub(Duration::from_secs(1));
                ui.action("play");
                ui.offered_at = None;
                assert!(!ui.play);
            }
            reach(ui, "end", HdState::Refused);
        })?;
        assert_eq!(setting(root, "SkipHdOffer"), Some(1));
        assert_eq!(run(root, together, |_, _| {})?.len(), 4, "nothing is asked after a refusal");
    }
    Ok(())
}

#[cfg(unix)]
#[test]
fn what_was_refused_waits_on_its_page() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), DOWNLOADS)?;
    set_setting(root, "SkipHdOffer", 1)?;
    let calls = run(root, true, |ui, reach| {
        ui.action("improvements");
        reach(ui, "offer", HdState::Refused);
        assert!(!ui.view.asks() && ui.view.auto_start());
        ui.action("pick:local:movies-none");
        ui.action("install:hd");
        reach(ui, "download", HdState::Downloading);
        fs::write(root.join("go"), b"").unwrap();
        reach(ui, "end", HdState::Installed);
        assert!(ui.shows_improvements(), "the player has opened this page");
    })?;
    assert_eq!(calls.last().unwrap(), "install --preset portraits --preset slides");
    Ok(())
}

/// One job at a time: the patch and the languages begin once the helper has really ended.
#[cfg(unix)]
#[test]
fn others_pause_the_download() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), DOWNLOADS)?;
    let calls = run(root, true, |ui, reach| {
        let app = ui.app.clone();
        reach(ui, "offer", HdState::Asking);
        // It was agreed to while the patch is installed, so it has to wait.
        app.set_phase(Phase::Preparing(Mode::Install));
        ui.action("install:hd");
        thread::sleep(Duration::from_millis(150));
        reach(ui, "turn", HdState::Waiting);
        assert!(!app.snapshot().hd_running && ui.view.busy());
        app.set_phase(Phase::Current);
        reach(ui, "download", HdState::Downloading);
        started(root);
        let others: [(&str, fn(&mut View, bool)); 3] = [
            ("language", |v, on| v.pack.job = on),
            ("language update", |v, on| v.pack_update = on.then(|| PackUpdate::Downloading("Deutsch".into()))),
            ("patch", |v, on| v.phase = if on { Phase::Preparing(Mode::Install) } else { Phase::Current }),
        ];
        for (job, turn) in others {
            app.set(|v| turn(v, true));
            app.wait_for_turn();
            assert!(!app.snapshot().hd_running, "{job}");
            let calls = fs::read_to_string(root.join("hd-calls")).unwrap();
            assert!(calls.ends_with("closed\n"), "{job}: {calls}");
            reach(ui, job, HdState::Waiting);
            app.set(|v| turn(v, false));
            reach(ui, job, HdState::Downloading);
            wait(job, || !fs::read_to_string(root.join("hd-calls")).unwrap().ends_with("closed\n"));
        }
        fs::write(root.join("go"), b"").unwrap();
        reach(ui, "end", HdState::Installed);
    })?;
    // Once agreed to, the helper knows by itself what is left.
    let first = "install --preset portraits --preset slides --preset 1080";
    assert_eq!(calls[3..], [first, "closed", "install", "closed", "install", "closed", "install"]);
    assert_eq!(setting(root, "SkipHdOffer"), None);
    Ok(())
}

#[cfg(unix)]
#[test]
fn play_and_closing_keep_what_was_agreed_to() -> Result<()> {
    for leave in ["play:", "quit"] {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), &format!("sleep 0.3\n{DOWNLOADS}"))?;
        let calls = run(root, true, |ui, reach| {
            reach(ui, "offer", HdState::Asking);
            ui.action("install:hd");
            ui.action(leave);
            if leave == "play:" {
                assert!(ui.play && ui.tick() == crate::ui::Next::Wait);
                wait("helper", || !ui.app.snapshot().hd_ends());
                assert!(ui.tick() == crate::ui::Next::Launch);
            }
        })?;
        assert_eq!(calls.last().unwrap(), "closed", "{leave}");
        started(root);
        assert_eq!(setting(root, "SkipHdOffer"), None);
    }
    Ok(())
}

#[cfg(unix)]
#[test]
fn play_does_not_wait_for_the_check() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, "", "")?;
    fs::write(root.join(HELPER), "#!/bin/sh\necho start >> hd-calls\ncat > /dev/null\n")?;
    run(root, true, |ui, _| {
        wait("check", || root.join("hd-calls").exists());
        ui.action("play:hd");
        wait("end", || ui.app.snapshot().hd_state == HdState::Unknown);
        assert!(ui.tick() == crate::ui::Next::Launch);
    })?;
    assert_eq!(setting(root, "SkipHdOffer"), None);
    Ok(())
}

#[cfg(unix)]
#[test]
fn play_stops_the_download_and_a_failure_is_shown() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), DOWNLOADS)?;
    let calls = run(root, false, |ui, reach| {
        reach(ui, "offer", HdState::Asking);
        ui.action("install");
        reach(ui, "download", HdState::Downloading);
        started(root);
        ui.action("play");
        reach(ui, "end", HdState::InGame);
        assert!(ui.play && ui.view.ready && !ui.app.stopped());
    })?;
    assert_eq!(calls.last().unwrap(), "closed");

    for (code, words) in [
        (UNAVAILABLE, [("en", "No connection."), ("fr", "Pas de connexion."), ("es", "")]),
        (OVERLOADED, [("en", "High demand"), ("fr", "Forte demande"), ("es", "Mucha demanda")]),
    ] {
        for together in [false, true] {
            fs::remove_file(root.join("modern-ui/settings.ini"))?;
            fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), &format!("exit {code}"))?;
            run(root, together, |ui, reach| {
                reach(ui, "offer", HdState::Asking);
                ui.action(if together { "install:hd" } else { "install" });
                reach(ui, "failure", HdState::Failed(code));
                assert!(ui.view.ready && !ui.view.auto_start() && ui.shows_improvements());
                for (language, text) in words {
                    let mut card = Lines::default();
                    show(&ui.view, language, &mut card);
                    assert!(card.0.contains(text), "{language}");
                    assert!(together || ui.view.notes(language).contains(text), "{language}");
                }
            })?;
        }
    }
    Ok(())
}

#[cfg(unix)]
#[test]
fn nothing_is_asked_without_a_source_or_with_originals_only() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("none", 9 * GB, &[], &[], &[]), "exit 1")?;
    assert_eq!(run(root, false, |_, _| {})?, ["status --json"]);
    fs::write(root.join("status.json"), answer("ready", 9 * GB, &PARTS, &[], &[]))?;
    fs::write(root.join("modern-ui/media.ini"), "ReplacementMedia=off\n")?;
    assert_eq!(run(root, true, |_, _| {})?.len(), 1);
    Ok(())
}

/// Both can be agreed to one after the other, also when the list of HD files comes late.
#[cfg(unix)]
#[test]
fn the_question_does_not_wait_for_the_patch() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("offline", 9 * GB, &PARTS, &[], &[]), DOWNLOADS)?;
    run(root, true, |ui, reach| {
        reach(ui, "no list", HdState::Unavailable(UNAVAILABLE));
        fs::write(root.join("status.json"), answer("ready", 9 * GB, &PARTS, &[], &[])).unwrap();
        ui.app.set(|v| (v.phase, v.ready) = (Phase::Preparing(Mode::Install), false));
        assert!(ui.app.snapshot().pack.language.is_empty());
        ui.app.look_for_hd(false);
        reach(ui, "offer", HdState::Asking);
    })?;
    Ok(())
}

#[cfg(unix)]
#[test]
fn nothing_is_installed_when_nothing_fits_any_more() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("ready", 9 * GB, &PARTS[..3], &[], &[]), DOWNLOADS)?;
    let calls = run(root, true, |ui, reach| {
        reach(ui, "offer", HdState::Asking);
        fs::write(root.join("status.json"), answer("ready", GB / 2, &PARTS[..3], &[], &[])).unwrap();
        ui.action("install:hd");
        reach(ui, "end", HdState::Failed(NO_SPACE));
    })?;
    assert_eq!(calls.last().unwrap(), "status --json");
    assert_eq!((setting(root, "HdMoviesOffered"), setting(root, "SkipHdOffer")), (None, None));
    Ok(())
}

#[cfg(unix)]
#[test]
fn the_game_does_not_repeat_the_question() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    // A drive that is refused.
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), "exit 8")?;
    let calls = run(root, false, |ui, reach| {
        reach(ui, "offer", HdState::Asking);
        ui.action("install");
        reach(ui, "failure", HdState::Failed(UNSAFE_DRIVE));
        assert!(!ui.view.notes("en").contains("Options"));
    })?;
    assert_eq!(setting(root, "SkipHdOffer"), Some(1));
    // The game writes its settings anew. The reason is still known, until the folder is moved.
    let look = |state| {
        run(root, true, |ui, reach| {
            ui.action("improvements");
            reach(ui, "reason", state);
        })
    };
    assert_eq!(look(HdState::Unavailable(UNSAFE_DRIVE))?.len(), calls.len());
    fs::write(root.join(UNSAFE), "/another/folder")?;
    assert!(look(HdState::Refused)?.len() > calls.len());
    // Movies that do not fit are left out, as the window says.
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    let install = "echo 'download slides 30000000 30000000' > modern-ui/hd-media/progress\nwhile [ ! -f go ]; do sleep 0.02; done";
    fixture(root, &answer("ready", GB, &PARTS, &[], &[]), install)?;
    let calls = run(root, false, |ui, reach| {
        reach(ui, "offer", HdState::Asking);
        ui.action("install");
        wait("progress", || ui.app.snapshot().hd.is_some_and(|o| o.percent() == 100));
        // A download may take longer than the check of the source.
        thread::sleep(STATUS_LIMIT + Duration::from_millis(300));
        reach(ui, "download", HdState::Downloading);
        let notes = ui.view.notes("en");
        assert!(notes.contains("The movies need") && !notes.contains("Movies 1080") && notes.contains("Total 80 MB"), "{notes}");
        fs::write(root.join("go"), b"").unwrap();
        reach(ui, "end", HdState::Installed);
    })?;
    assert_eq!(calls.last().unwrap(), "install --preset portraits --preset slides");
    assert_eq!(setting(root, "HdMoviesOffered"), Some(0b1011));
    Ok(())
}

#[cfg(unix)]
#[test]
fn the_page_tells_why_hd_is_not_offered() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    let mut installed = PARTS;
    installed[3] = ("portraits", 0, 50_000_000);
    for (status, state) in [
        (answer("offline", 9 * GB, &PARTS, &[], &[]), HdState::Unavailable(UNAVAILABLE)),
        (answer("busy", 9 * GB, &PARTS, &[], &[]), HdState::Unavailable(OVERLOADED)),
        (answer("ready", 100_000_000, &PARTS, &[], &[]), HdState::Unavailable(NO_SPACE)),
        (answer("ready", 9 * GB, &PARTS, &["800"], &[]), HdState::InGame),
        (answer("ready", 9 * GB, &installed, &[], &[]), HdState::Installed),
    ] {
        fixture(root, &status, "exit 1")?;
        run(root, true, |ui, reach| {
            reach(ui, "answer", state);
            assert!(ui.view.auto_start(), "{state:?}");
            // Opening the page asks a source again that could not be reached.
            fs::write(root.join("status.json"), answer("ready", 9 * GB, &PARTS, &[], &[])).unwrap();
            ui.action("improvements");
            let again = matches!(state, HdState::Unavailable(_));
            reach(ui, "again", if again { HdState::Asking } else { state });
        })?;
    }
    Ok(())
}

#[cfg(unix)]
#[test]
fn a_slow_source_does_not_hold_back_the_game() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, "", "")?;
    fs::write(root.join(HELPER), "#!/bin/sh\ncat > /dev/null\necho closed >> hd-calls\n")?;
    let start = Instant::now();
    assert_eq!(run(root, false, |_, _| {})?, ["closed"]);
    assert!(start.elapsed() >= STATUS_LIMIT && start.elapsed() < STATUS_LIMIT * 3);
    Ok(())
}
