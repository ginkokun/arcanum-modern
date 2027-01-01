use super::*;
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
    let card = |o: &HdOffer, asking| {
        let mut out = Lines::default();
        o.show("en", asking, &mut out);
        out.0
    };
    let mut o = offer(&answer("ready", 9 * GB, &PARTS, &[], &[]), (1920, 1080)).unwrap();
    let text = "In HD: movies, portraits, story slides. The places you walk through keep their original graphics.";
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
    o.choose("none");
    assert!(card(&o, true).contains("\tNone\t–\t1\n") && !card(&o, true).contains("In HD: movies"));
    // Without pictures there is nothing left to install without movies.
    let o = offer(&answer("ready", 9 * GB, &PARTS[..3], &[], &[]), (1280, 800)).unwrap();
    assert!(!card(&o, true).contains("movies-none"));
    let o = offer(&answer("ready", GB, &PARTS, &[], &[]), (1280, 800)).unwrap();
    let text = card(&o, true);
    assert!(text.contains("movies\t1\tThe movies need ") && text.contains(" more space.\\nThe pictures will be installed now.\t1\n"));
    // One of the sizes does not fit, the suggested one does.
    let o = offer(&answer("ready", 3 * GB, &PARTS, &[], &[]), (1920, 1080)).unwrap();
    assert!(card(&o, true).contains("movies\t0\tMovie size, 1080 suits this screen:\t1\n"));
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

#[cfg(unix)]
fn fixture(root: &Path, status: &str, install: &str) -> Result<()> {
    use std::os::unix::fs::PermissionsExt;
    let path = root.join(HELPER);
    fs::create_dir_all(path.parent().unwrap())?;
    fs::create_dir_all(root.join("modern-ui/hd-media"))?;
    fs::write(root.join("status.json"), status)?;
    fs::write(
        &path,
        format!("#!/bin/sh\necho \"$*\" >> hd-calls\ncase \"$1\" in status) cat status.json; exit 0;; esac\n{install}\n"),
    )?;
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

/// Runs the offer beside the controls, as the launcher does.
#[cfg(unix)]
fn run(
    root: &Path,
    drive: impl FnOnce(&mut crate::ui::Controls, &dyn Fn(&mut crate::ui::Controls, &str, fn(Phase) -> bool)),
) -> Result<Vec<String>> {
    let mut ui = controls(root);
    let app = ui.app.clone();
    app.set_screen(1920, 1080);
    app.set_phase(Phase::Offline);
    thread::scope(|scope| {
        let worker = scope.spawn(|| app.prepare_hd());
        drive(&mut ui, &|ui, what, reached| {
            wait(what, || reached(ui.app.phase()));
            ui.tick();
            assert_eq!(ui.view.phase == Phase::OfferHd, ui.offered_at.take().is_some());
        });
        worker.join().unwrap()
    })?;
    let calls = fs::read_to_string(root.join("hd-calls")).unwrap_or_default();
    let tail = format!(" --component media --watch-stdin --game {}", root.display());
    Ok(calls.lines().map(|l| l.replace(&tail, "")).collect())
}

#[cfg(unix)]
#[test]
fn install_choose_a_size_and_finish() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    let install = "echo 'download portraits 25000000 50000000' > modern-ui/hd-media/progress\nwhile [ ! -f go ]; do sleep 0.02; done";
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), install)?;
    fs::write(root.join("modern-ui/settings.ini"), "HdMoviesOffered=4\n")?;
    let calls = run(root, |ui, reach| {
        reach(ui, "offer", |p| p == Phase::OfferHd);
        assert!(!ui.view.ready && !ui.view.auto_start() && ui.view.phase.has_offer());
        assert!(ui.view.notes("en").contains("Movies 1080  ·  2.0 GB  ·  Download. 1080 suits this screen"));
        assert_eq!(ui.view.secondary_label("en"), "Install");
        ui.action("game-language");
        assert!(ui.movie_sizes);
        assert_eq!(ui.view.hd.as_ref().unwrap().rows("en").lines().count(), 4);
        ui.action("pick:local:movies-1440");
        assert!(!ui.movie_sizes && !ui.app.snapshot().pack.working);
        assert_eq!(ui.app.snapshot().hd.unwrap().chosen, Some(2));
        ui.action("auto");
        reach(ui, "download", |p| p == Phase::HdChoice(true));
        assert!(!ui.view.busy() && ui.view.notes("en").contains("You can play now"));
        wait("progress", || ui.app.snapshot().hd.is_some_and(|o| o.done == 25_000_000));
        ui.tick();
        assert_eq!(crate::text::status_text(&ui.view, "en"), "Downloading  ·  25 MB of 3.1 GB");
        fs::write(root.join("go"), b"").unwrap();
        reach(ui, "end", |p| p == Phase::Offline);
        assert!(ui.view.hd.is_none());
    })?;
    assert_eq!(
        calls,
        [
            "status --json",
            "status --json --refresh",
            "install --preset portraits --preset slides --preset 1440"
        ]
    );
    // The game does not ask again about what was answered here.
    assert_eq!((setting(root, "HdMoviesOffered"), setting(root, "SkipHdOffer")), (Some(0b1111), None));
    Ok(())
}

#[cfg(unix)]
#[test]
fn refusal_is_remembered_but_closing_is_none() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), "exit 1")?;
    let calls = run(root, |ui, reach| {
        reach(ui, "offer", |p| p == Phase::OfferHd);
        ui.action("quit");
        assert!(ui.app.stopped());
    })?;
    assert_eq!(calls.len(), 2);
    assert_eq!(setting(root, "SkipHdOffer"), None);
    run(root, |ui, reach| {
        reach(ui, "offer again", |p| p == Phase::OfferHd);
        // A press that was meant for Play is no refusal.
        ui.offered_at = Some(Instant::now());
        ui.action("play");
        assert_eq!(ui.app.phase(), Phase::OfferHd);
        ui.offered_at = Instant::now().checked_sub(Duration::from_secs(1));
        ui.action("play");
        ui.offered_at = None;
        reach(ui, "end", |p| p == Phase::Offline);
        assert!(!ui.play);
    })?;
    assert_eq!(setting(root, "SkipHdOffer"), Some(1));
    assert_eq!(run(root, |_, _| {})?.len(), 4, "nothing is asked after a refusal");
    Ok(())
}

#[cfg(unix)]
#[test]
fn play_stops_the_download_and_a_failure_is_shown() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    // Like the real helper: it ends when its input closes.
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), "cat > /dev/null\necho closed >> hd-calls\nexit 7")?;
    let calls = run(root, |ui, reach| {
        reach(ui, "offer", |p| p == Phase::OfferHd);
        ui.action("install");
        reach(ui, "download", |p| p == Phase::HdChoice(true));
        wait("start", || fs::read_to_string(root.join("hd-calls")).unwrap().contains("install"));
        ui.action("play");
        reach(ui, "end", |p| p == Phase::Offline);
        assert!(ui.play && !ui.app.stopped());
    })?;
    assert_eq!(calls.last().unwrap(), "closed");

    fs::remove_file(root.join("modern-ui/settings.ini"))?;
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), "exit 5")?;
    run(root, |ui, reach| {
        reach(ui, "offer", |p| p == Phase::OfferHd);
        ui.action("install");
        reach(ui, "failure", |p| p == Phase::HdFailed(UNAVAILABLE));
        ui.app.set(|v| v.ready = true);
        ui.tick();
        assert!(!ui.view.auto_start() && ui.view.notes("en").contains("No connection."));
    })?;

    fs::remove_file(root.join("modern-ui/settings.ini"))?;
    fixture(root, &answer("ready", 9 * GB, &PARTS, &[], &[]), "exit 9")?;
    run(root, |ui, reach| {
        reach(ui, "offer", |p| p == Phase::OfferHd);
        ui.action("install");
        reach(ui, "failure", |p| p == Phase::HdFailed(OVERLOADED));
        for (language, text) in [("en", "High demand"), ("fr", "Forte demande"), ("es", "Mucha demanda")] {
            assert!(ui.view.notes(language).contains(text), "{language}");
        }
    })?;
    Ok(())
}

#[cfg(unix)]
#[test]
fn nothing_is_asked_without_a_source_or_with_originals_only() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    fixture(root, &answer("none", 9 * GB, &[], &[], &[]), "exit 1")?;
    assert_eq!(run(root, |_, _| {})?, ["status --json"]);
    fs::write(root.join("status.json"), answer("ready", 9 * GB, &PARTS, &[], &[]))?;
    fs::write(root.join("modern-ui/media.ini"), "ReplacementMedia=off\n")?;
    assert_eq!(run(root, |_, _| {})?.len(), 1);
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
    run(root, |ui, reach| {
        reach(ui, "offer", |p| p == Phase::OfferHd);
        ui.action("install");
        reach(ui, "failure", |p| p == Phase::HdFailed(UNSAFE_DRIVE));
        assert!(!ui.view.notes("en").contains("Options"));
    })?;
    assert_eq!(setting(root, "SkipHdOffer"), Some(1));
    // Movies that do not fit are left out, as the window says.
    let tmp = tempfile::tempdir()?;
    let root = tmp.path();
    let install = "echo 'download slides 30000000 30000000' > modern-ui/hd-media/progress\nwhile [ ! -f go ]; do sleep 0.02; done";
    fixture(root, &answer("ready", GB, &PARTS, &[], &[]), install)?;
    let calls = run(root, |ui, reach| {
        reach(ui, "offer", |p| p == Phase::OfferHd);
        ui.action("install");
        wait("progress", || ui.app.snapshot().hd.is_some_and(|o| o.percent() == 100));
        // A download may take longer than the check of the source.
        thread::sleep(STATUS_LIMIT + Duration::from_millis(300));
        assert_eq!(ui.app.phase(), Phase::HdChoice(true));
        ui.tick();
        let notes = ui.view.notes("en");
        assert!(notes.contains("The movies need") && !notes.contains("Movies 1080") && notes.contains("Total 80 MB"), "{notes}");
        fs::write(root.join("go"), b"").unwrap();
        reach(ui, "end", |p| p == Phase::Offline);
    })?;
    assert_eq!(calls.last().unwrap(), "install --preset portraits --preset slides");
    assert_eq!(setting(root, "HdMoviesOffered"), Some(0b1011));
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
    assert_eq!(run(root, |_, _| {})?, ["closed"]);
    assert!(start.elapsed() >= STATUS_LIMIT && start.elapsed() < STATUS_LIMIT * 3);
    Ok(())
}
