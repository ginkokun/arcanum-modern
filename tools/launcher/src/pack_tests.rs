use super::*;
use crate::preparation::Reason;
use crate::{Patch, TEST_LABELS};
use std::cell::Cell;
use std::io::Cursor;
use tempfile::{tempdir, TempDir};
use zip::{write::SimpleFileOptions, ZipWriter};

fn put(root: &Path, name: &str, data: impl AsRef<[u8]>) {
    let path = root.join(name);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, data).unwrap();
}

fn fixture(lang: &str, legacy: bool) -> (TempDir, Store) {
    let root = tempdir().unwrap();
    let base = root.path().join(format!("modern-ui/uap-{lang}/active"));
    put(&base, "ready", format!("2.0.2-{lang}-1\n"));
    put(&base, "hotfix/ready", format!("1.2.0-{lang}-1\n"));
    for file in ["Arcanum8.dat", "Arcanum.PATCH8"] {
        put(&base.join("hotfix"), file, "test");
    }
    if legacy {
        for file in ["ready", "global.dat", "module.dat"] {
            put(&root.path().join(LEGACY), file, "v3-1.2.0-es-1\n");
        }
    }
    let store = Store::open(root.path(), "2.5.0").unwrap();
    (root, store)
}

fn archive(meta: &Meta, files: &[(&str, &str)]) -> Vec<u8> {
    let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
    let mut hashes = HashMap::new();
    for &(name, data) in files {
        hashes.insert(name.into(), digest(data.as_bytes()));
        zip.start_file(name, SimpleFileOptions::default()).unwrap();
        zip.write_all(data.as_bytes()).unwrap();
    }
    zip.start_file("pack.json", SimpleFileOptions::default())
        .unwrap();
    serde_json::to_writer(
        &mut zip,
        &Pack {
            meta: meta.clone(),
            files: hashes,
        },
    )
    .unwrap();
    zip.finish().unwrap().into_inner()
}

fn spanish(s: &mut Store, full: bool) -> Vec<u8> {
    let mut p = s.release("es").unwrap().clone();
    let mut files = vec![("interface.tsv", "Level\tNivel")];
    if full {
        files.extend([
            ("global/mes/stat.mes", "{0}{Nivel}"),
            ("module/dlg/test.dlg", "{0}{Hola}"),
        ]);
    }
    let data = archive(&p.meta, &files);
    p.sha256 = digest(&data);
    s.catalogue.packs = vec![p];
    data
}

fn custom(s: &Store) -> Meta {
    // These fixtures exercise a legacy custom pack on both base editions.
    let mut m = s.catalogue.packs.iter()
        .find(|p| p.meta.locale == "es" && p.meta.encoding == "windows-1252")
        .unwrap().meta.clone();
    m.locale = "zz".into();
    m.name = "Test".into();
    m.editions = vec![s.edition.clone()];
    m
}

#[test]
fn validation() -> Result<()> {
    let (_root, mut s) = fixture("fr", true);
    assert_eq!(s.active(), "");
    assert!(!s.legacy);
    assert!(s.compatible(&s.release("es").unwrap().meta).is_err());
    let m = custom(&s);
    for text in [
        "a\tb\na\tc",
        "a\tb\tc",
        "%d\t%s",
        "%s\t%n",
        "%n\t%n",
        "abc\t%04d",
        "@i3@\t@i4@",
        "a\tb\0",
        "#only",
        "\u{feff}A\tB",
    ] {
        assert!(interface(text.as_bytes()).is_err(), "{text:?}");
    }
    assert!(interface(b"a\t\xff").is_err());
    assert_eq!(
        interface("# Comment\r\nPlay %d%%\tJouer %d%%\r\n".as_bytes())?["Play %d%%"],
        "Jouer %d%%"
    );
    for name in [
        "../save/Slot0001.gsi",
        "global/mes/con.mes",
        "module/dlg/../hidden.dlg",
        "global/mes/evil.exe",
        "global/mes/A.mes",
        "global/mes/a.mes:bad",
        "a\\b.mes",
        "/global/file.mes",
        "module/maps/bad.sec",
    ] {
        assert!(
            s.install(&archive(&m, &[(name, "x")]), None).is_err(),
            "{name}"
        );
    }
    let bundled = std::str::from_utf8(BUNDLED)?;
    let legacy = bundled
        .replace("\"format\"", "\"Format\"")
        .replace("\"uap\"", "\"UAP\"")
        .replace("\"sha256\"", "\"SHA256\"");
    assert_eq!(catalogue(legacy.as_bytes())?, s.catalogue);
    for invalid in [
        bundled.replace("\"locale\"", "\"LOCALE\":\"es\", \"locale\""),
        bundled.replace("\"uap\"", "\"unknown\":\"x\", \"uap\""),
        format!("{bundled}[]"),
    ] {
        assert!(catalogue(invalid.as_bytes()).is_err(), "{invalid}");
    }
    for files in [
        vec![("interface.tsv", "A\tB")],
        vec![("global/mes/demo.mes", "{1}{Hola}")],
        vec![
            ("module/dlg/demo.dlg", "{1}{Hallo}"),
            ("interface.tsv", "A\tB"),
        ],
    ] {
        s.install(&archive(&m, &files), None)?;
        s.select("zz")?;
        assert_eq!(s.active(), "zz");
    }
    s.select("off")?;
    assert_eq!(s.active(), "");
    s.remove("zz")?;
    assert!(s.remove("..").is_err());
    s.language_override = Some("ru".into());
    assert_eq!(s.active(), "ru");
    Ok(())
}

#[test]
fn damage() -> Result<()> {
    let (_root, s) = fixture("en", true);
    let meta = custom(&s);
    let mut invalid = meta.clone();
    invalid.hotfix = "8.0.0".into();
    let files = [("interface.tsv", "A\tB")];
    assert!(s.install(&archive(&invalid, &files), None).is_err());
    let data = archive(&meta, &files);
    s.install(&data, None)?;
    s.select("zz")?;
    put(&s.dir, "zz/interface.tsv", "A\tchanged");
    assert_eq!(s.active(), "legacy");
    assert!(s.install(&data, None).is_err() && s.remove("zz").is_err());
    fs::remove_file(s.dir.join("zz/interface.tsv"))?;
    assert!(s.select("zz").is_err());
    assert_eq!(s.active(), "legacy");
    Ok(())
}

#[test]
fn legacy_manifest_and_engine_environment() -> Result<()> {
    let (root, s) = fixture("en", false);
    put(
        root.path(),
        "ArcanumModern/manifest.json",
        r#"{"version":"v2.5.0"}"#,
    );
    let meta = custom(&s);
    s.install(&archive(&meta, &[("interface.tsv", "Play\tStart")]), None)?;
    s.select("zz")?;
    let env = environment(root.path());
    assert_eq!(env[LANGUAGE], "zz");
    assert!(!env.contains_key(ENCODING));
    let files = [
        ("global/mes/demo.mes", "{1}{Hallo}"),
        ("notices/License.txt", "Example"),
    ];
    s.install(&archive(&meta, &files), None)?;
    let path = s.dir.join("zz/pack.json");
    let legacy = fs::read_to_string(&path)?
        .replace("\"locale\"", "\"Locale\"")
        .replace("\"uap\"", "\"UAP\"")
        .replace("\"files\"", "\"Files\"");
    fs::write(&path, &legacy)?;
    assert_eq!(environment(root.path())[ENCODING], "windows-1252");
    let duplicate = legacy.replace("\"Files\":{", "\"Files\":{\"notices/LICENSE.TXT\":\"\",");
    fs::write(&path, duplicate)?;
    assert!(s.local("zz").is_err());
    assert_eq!(environment(root.path())[LANGUAGE], "off");
    assert_eq!(s.choice(), "zz");
    Ok(())
}

#[cfg(unix)]
#[test]
fn private_pack_files() -> Result<()> {
    let (_root, s) = fixture("en", false);
    s.install(
        &archive(&custom(&s), &[("global/mes/demo.mes", "{1}{Hallo}")]),
        None,
    )?;
    s.select("zz")?;
    for path in [
        "",
        "zz",
        "zz/global/mes",
        "zz/global/mes/demo.mes",
        "zz/pack.json",
        "selected",
    ] {
        assert_eq!(
            s.dir.join(path).metadata()?.permissions().mode() & 0o077,
            0,
            "{path}"
        );
    }
    Ok(())
}

#[test]
fn catalogue_updates_and_recovery() -> Result<()> {
    let (root, mut s) = fixture("en", true);
    let save = "modules/Arcanum/Save/Slot0000.tfai";
    put(root.path(), save, "untouched");
    assert_eq!(s.active(), "legacy");
    s.fetch = Box::new(|_, _, _, _| Ok(Vec::new()));
    assert!(s.download("es", &|| false).is_err());
    assert_eq!(s.active(), "legacy");
    for v in ["1.0.1", "1.0.2"] {
        let mut p = s.release("es").unwrap().clone();
        p.meta.version = v.into();
        p.asset = format!("arcanum-es-{v}.zip");
        let archive = archive(
            &p.meta,
            &[
                ("interface.tsv", "Level\tNivel"),
                ("module/mes/check.mes", &format!("{{0}}{{{v}}}")),
            ],
        );
        p.sha256 = digest(&archive);
        let remote = Catalogue {
            format: 2,
            revision: s.catalogue.revision + 1,
            packs: vec![p],
        };
        let payload = archive.clone();
        s.fetch = Box::new(move |url, _, _, _| {
            if url == catalogue_url() {
                return Ok(serde_json::to_vec(&remote)?);
            }
            assert!(url.starts_with(
                "https://github.com/adraenor/arcanum-renaissance-spanish-pack/releases/download/"
            ));
            Ok(payload.clone())
        });
        s.refresh(10, &|| false)?;
        if v == "1.0.2" {
            s.select("off")?;
            let options = s.options();
            assert_eq!(options.len(), 2);
            assert_eq!(options[0].command, "select");
            assert_eq!(options[1].command, "download");
            s.select("es")?;
        }
        s.download("es", &|| false)?;
        assert_eq!(s.active(), "es");
        s.select("es")?;
        for bytes in [
            archive[..archive.len() / 2].to_vec(),
            [&archive[..], b"corrupt"].concat(),
        ] {
            s.fetch = Box::new(move |_, _, _, _| Ok(bytes.clone()));
            assert!(s.download("es", &|| false).is_err());
        }
        for bytes in [b"broken".to_vec(), BUNDLED.to_vec()] {
            s.fetch = Box::new(move |_, _, _, _| Ok(bytes.clone()));
            assert!(s.refresh(10, &|| false).is_err());
        }
        let restart = Store::open(root.path(), &s.engine)?;
        assert_eq!(restart.active(), "es");
        assert_eq!(restart.release("es").unwrap().meta.version, v);
        assert_eq!(restart.local("es")?.meta.version, v);
    }
    fs::rename(s.dir.join("es"), s.dir.join("es.previous"))?;
    assert_eq!(s.active(), "es");
    assert!(s.dir.join("es").is_dir());
    s.remove("es")?;
    assert_eq!(s.active(), "");
    assert_eq!(fs::read(root.path().join(save))?, b"untouched");
    assert!(root.path().join(LEGACY).join("ready").exists());
    Ok(())
}

fn migrated(s: &Store) -> Result<()> {
    let fresh = Store::open(&s.root, &s.engine)?;
    assert_eq!(fresh.choice(), "es");
    assert_eq!(fresh.active(), "es");
    assert!(!fresh.legacy);
    assert_eq!(fresh.hotfix, "1.2.0");
    assert!(!fresh.root.join(LEGACY).exists());
    Ok(())
}

#[test]
fn spanish_migration() -> Result<()> {
    for mode in [
        "download",
        "installed",
        "previous",
        "personal",
        "bad-download",
        "damaged",
        "interface-only",
        "selection-failed",
        "off",
        "override",
        "cancelled",
        "de",
        "linked",
    ] {
        let (root, mut s) = fixture("en", true);
        if mode == "previous" {
            let mut older = s.release("es").unwrap().clone();
            older.meta.version = "0.9.9".into();
            s.catalogue.packs = vec![older];
        }
        let mut data = spanish(&mut s, mode != "interface-only");
        if !matches!(mode, "download" | "bad-download") {
            s.install(&data, None)?;
        }
        let mut old = root.path().join(LEGACY);
        match mode {
            "bad-download" => data.truncate(data.len() / 2),
            "damaged" => {
                s.cache();
                assert_eq!(s.active(), "es");
                put(&s.dir, "es/interface.tsv", "Level\tChanged");
            }
            "selection-failed" => fs::create_dir(s.dir.join("selected"))?,
            "off" | "de" => put(&s.dir, "selected", format!("{mode}\n")),
            "override" => s.language_override = Some("es".into()),
            "personal" => put(&old, "my-files/notes.txt", "keep"),
            "linked" => {
                let external = old.with_file_name("spanish-external");
                fs::rename(&old, &external)?;
                #[cfg(unix)]
                std::os::unix::fs::symlink(&external, &old)?;
                #[cfg(windows)]
                assert!(Command::new("powershell.exe").current_dir(old.parent().unwrap())
                    .args(["-NoProfile","-NonInteractive","-Command","New-Item -ItemType Junction -Path spanish -Target (Resolve-Path spanish-external).Path -ErrorAction Stop | Out-Null"]).status()?.success());
                old = external;
            }
            _ => (),
        }
        s.fetch = Box::new(move |_, _, _, _| {
            assert!(matches!(mode, "download" | "bad-download"));
            Ok(data.clone())
        });
        let choice = s.choice();
        let result = s.migrate_spanish(&|| mode == "cancelled");
        match mode {
            "download" | "installed" | "previous" => {
                result?;
                migrated(&s)?;
                continue;
            }
            "personal" => {
                result?;
                assert_eq!(fs::read(old.join("my-files/notes.txt"))?, b"keep");
                assert_eq!(names(&old), ["my-files"]);
                continue;
            }
            "bad-download" | "damaged" | "interface-only" | "selection-failed" | "linked" => {
                assert!(result.is_err(), "{mode}")
            }
            _ => {
                result?;
                assert_eq!(s.choice(), choice, "{mode}");
            }
        }
        for name in ["ready", "global.dat", "module.dat"] {
            assert!(old.join(name).exists(), "{mode} {name}");
        }
    }
    Ok(())
}

#[cfg(windows)]
#[test]
fn spanish_locked_archive() -> Result<()> {
    use std::os::windows::fs::OpenOptionsExt;
    let (root, mut s) = fixture("en", true);
    let data = spanish(&mut s, true);
    s.install(&data, None)?;
    let old = root.path().join(LEGACY);
    let lock = fs::OpenOptions::new()
        .read(true)
        .share_mode(1)
        .open(old.join("module.dat"))?;
    assert!(s.migrate_spanish(&|| false).is_err());
    drop(lock);
    assert_eq!(s.choice(), "es");
    assert!(old.join("ready").exists());
    assert!(!old.join("global.dat").exists());
    Store::open(root.path(), &s.engine)?.migrate_spanish(&|| false)?;
    migrated(&s)
}

#[test]
fn menu() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    for lang in ["fr", "en"] {
        let (root, s) = fixture(lang, false);
        let app = App::new(root.path().to_owned(), Vec::new(), false);
        app.set_phase(Phase::Awaiting(crate::Offer::French));
        app.pack_command("open");
        assert!(!app.snapshot().pack.open);
        app.set_phase(Phase::Checking);
        app.pack_command("open");
        assert!(app.snapshot().pack.open && !app.snapshot().pack.working);
        app.set(|v| {
            v.ready = true;
            v.installed = format!("v{}", s.engine);
        });
        app.prepare_packs();
        assert!(!s.dir.exists());
        assert_eq!(s.language(), lang);
        put(
            &s.dir,
            "local.zip",
            archive(&custom(&s), &[("interface.tsv", "Play\tStart")]),
        );
        let run = |cmd: &str| {
            app.pack_command(cmd);
            let start = Instant::now();
            while app.snapshot().pack.working {
                assert!(start.elapsed() < Duration::from_secs(10), "timeout: {cmd}");
                std::thread::sleep(Duration::from_millis(1));
            }
            app.snapshot().pack
        };
        assert!(run("open").open);
        assert!(!app.snapshot().auto_start());
        assert_eq!(run("previous").command, "import");
        fs::rename(s.dir.join("local.zip"), s.dir.join("renamed.ZIP"))?;
        assert_eq!(run("apply").id, "renamed.ZIP");
        assert!(!s.dir.join("zz").exists());
        run("apply");
        let mut page = run("previous");
        for _ in 0..s.catalogue.packs.len() + 2 {
            if page.id == "zz" {
                break;
            }
            page = run("previous");
        }
        assert_eq!(page.id, "zz");
        assert_eq!(page.command, "select");
        assert_eq!(run("apply").language, lang);
        assert_eq!(s.active(), "");
        let pick = |cmd: &str| {
            app.game_language_command(cmd);
            let start = Instant::now();
            while app.snapshot().pack.working {
                assert!(start.elapsed() < Duration::from_secs(10), "timeout: {cmd}");
                std::thread::sleep(Duration::from_millis(1));
            }
        };
        pick("game-language");
        pick("pick:local:zz");
        assert_eq!(s.active(), "zz");
        assert_eq!(app.snapshot().play_label("zz"), "Start");
        let mut page = run("open");
        for _ in 0..s.catalogue.packs.len() + 2 {
            if page.id == "zz" {
                break;
            }
            page = run("next");
        }
        assert_eq!(page.id, "zz");
        assert!(run("remove").confirm);
        assert_eq!(s.active(), "zz");
        assert_eq!(run("remove").language, lang);
        assert_eq!(s.choice(), "off");
        assert!(!s.dir.join("zz").exists());
        assert!(!run("close").open);
        assert!(app.snapshot().auto_start());
    }
    Ok(())
}

#[test]
fn startup_update() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    for mode in [
        "current",
        "updated",
        "cached",
        "expired",
        "same",
        "older",
        "incompatible",
        "disabled",
        "override",
        "unlisted",
        "missing",
        "offline",
        "skip",
        "cancel",
        "corrupt",
        "unavailable",
    ] {
        let (root, mut s) = fixture("en", false);
        let mut old = s.release("es").unwrap().clone();
        old.meta.version = "1.0.0".into();
        old.asset = "arcanum-es-1.0.0.zip".into();
        if mode == "expired" {
            old.meta.maximum = s.engine.clone();
        }
        let original = archive(&old.meta, &[("interface.tsv", "Play\tAnterior")]);
        old.sha256 = digest(&original);
        s.catalogue = Catalogue {
            format: 2,
            revision: 1,
            packs: vec![old.clone()],
        };
        s.install(&original, Some(&old))?;
        s.select("es")?;
        let app = App::new(root.path().to_owned(), vec![], false);
        let phase = match mode {
            "updated" => Phase::Updated,
            "offline" => Phase::Offline,
            _ => Phase::Current,
        };
        app.set_phase(phase);
        let mut next = old.clone();
        next.meta.version = "1.1.0".into();
        match mode {
            "expired" => {
                s.engine = "2.6.0".into();
                next.meta.maximum = "2.99.99".into();
            }
            "same" => next.meta.version = old.meta.version.clone(),
            "older" => next.meta.version = "0.9.9".into(),
            "incompatible" => {
                next.meta.minimum = "3.0.0".into();
                next.meta.maximum = "3.99.99".into();
            }
            "disabled" => s.select("off")?,
            "override" => s.language_override = Some("es".into()),
            "unlisted" => s.catalogue.packs.clear(),
            "missing" => fs::rename(s.dir.join("es"), s.dir.join("aside"))?,
            "skip" => app.cancel(),
            _ => (),
        }
        next.asset = format!("arcanum-es-{}.zip", next.meta.version);
        let data = archive(&next.meta, &[("interface.tsv", "Play\tNuevo")]);
        next.sha256 = digest(&data);
        let catalogue = Catalogue {
            format: 2,
            revision: 2,
            packs: vec![next.clone()],
        };
        if mode == "cached" {
            s.catalogue = catalogue.clone();
        }
        let counts = Rc::new(Cell::new((0, 0)));
        let calls = counts.clone();
        let worker = app.clone();
        let asset = format!(
            "https://github.com/{}/releases/download/v{}/{}",
            next.repo, next.meta.version, next.asset
        );
        s.fetch = Box::new(move |url, limit, timeout, _| {
            let (checks, downloads) = calls.get();
            if url == catalogue_url() {
                assert_eq!((timeout.as_secs(), limit), (5, 1 << 20));
                calls.set((checks + 1, downloads));
                ensure!(mode != "cached", "catalogue offline");
                return Ok(serde_json::to_vec(&catalogue)?);
            }
            assert_eq!(url, asset);
            let view = worker.snapshot();
            assert!(matches!(view.pack_update, Some(PackUpdate::Downloading(_))));
            assert!(!view.ready && !view.busy() && !view.auto_start());
            if mode != "expired" {
                assert_eq!(view.pack.language, "es");
                assert_eq!(localized("es", "Jouer", "Play"), "Anterior");
            }
            assert_eq!(view.play_label("en"), "Continue without installing");
            assert_eq!((timeout.as_secs(), limit), (600, PACK_LIMIT));
            calls.set((checks, downloads + 1));
            match mode {
                "cancel" => worker.cancel(),
                "corrupt" => return Ok(original.clone()),
                "unavailable" => anyhow::bail!("download offline"),
                _ => (),
            }
            Ok(data.clone())
        });
        let choice = s.choice();
        s.cache();
        app.update_selected_pack(&mut s, &|| app.cancelled());
        let expected = match mode {
            "disabled" | "override" | "unlisted" | "missing" | "offline" | "skip" => (0, 0),
            "same" | "older" | "incompatible" => (1, 0),
            _ => (1, 1),
        };
        assert_eq!(counts.get(), expected, "{mode}");
        if matches!(mode, "current" | "updated" | "cached" | "expired") {
            let view = app.snapshot();
            assert!(matches!(&view.pack_update, Some(PackUpdate::Installing(name)) if name == "Español 1.1.0"));
            assert!(view.busy() && !view.auto_start());
        }
        app.set(crate::View::finish_preparation);
        let ready = app.snapshot();
        assert_eq!(ready.phase, phase, "{mode}");
        let failed = matches!(mode, "corrupt" | "unavailable");
        assert_eq!(ready.pack_update.is_some(), failed, "{mode}");
        assert_eq!(ready.auto_start(), !failed, "{mode}");
        if failed {
            assert!(crate::text::status_text(&ready, "en").contains("Failed"));
        }
        assert_eq!(s.choice(), choice, "{mode}");
        if mode == "missing" {
            assert!(s.local("es").is_err());
            continue;
        }
        let mut version = old.meta.version;
        if expected.1 == 1 {
            let message = if matches!(mode, "cancel" | "corrupt" | "unavailable") {
                "language update failed"
            } else {
                version = next.meta.version;
                assert_eq!(s.load_labels(), "es");
                assert_eq!(localized("es", "Jouer", "Play"), "Nuevo");
                "language updated"
            };
            let log = fs::read_to_string(root.path().join("ArcanumModern/launcher.log"))?;
            assert!(log.contains("language update started locale=es from=1.0.0 to=1.1.0"));
            assert!(
                log.contains(&format!("{message} locale=es")) && log.contains("elapsed_ms="),
                "{mode} {log}"
            );
        }
        assert_eq!(s.local("es")?.meta.version, version, "{mode}");
    }
    set_labels("", "", HashMap::new());
    Ok(())
}

#[test]
fn pack_candidate() -> Result<()> {
    let Some(src) = std::env::var_os("RENAISSANCE_PACK_CANDIDATE") else {
        return Ok(());
    };
    let data = regular(Path::new(&src), PACK_LIMIT)?;
    let stage = tempdir()?;
    extract(&data, stage.path(), &|| false)?;
    let pack = validate(stage.path())?;
    println!(
        "{} ({}) {}, {} files, SHA-256 {}",
        pack.meta.name,
        pack.meta.locale,
        pack.meta.version,
        pack.files.len(),
        digest(&data)
    );
    Ok(())
}

fn environment(root: &Path) -> HashMap<String, String> {
    let mut command = Command::new("fixture-game");
    pack_environment(root, &mut command);
    command
        .get_envs()
        .filter_map(|(key, value)| Some((key.to_str()?.into(), value?.to_str()?.into())))
        .collect()
}

#[test]
fn utf8_packs_name_the_encoding_of_older_saves() -> Result<()> {
    let (root, mut s) = fixture("en", false);
    let sample = custom(&s);
    s.catalogue.packs.clear(); // Synthetic packs do not match published ones.
    let files = [("global/mes/demo.mes", "{1}{Demo}")];
    for (locale, encoding, expected) in [
        ("de", "utf-8", Some("windows-1252")),
        ("es", "utf-8", Some("windows-1252")),
        ("fr", "utf-8", Some("windows-1252")),
        ("it", "utf-8", Some("windows-1252")),
        ("ja", "utf-8", Some("windows-1252")),
        ("pl", "utf-8", Some("windows-1250")),
        ("cs", "utf-8", Some("windows-1250")),
        ("en", "utf-8", None),
        ("ru", "utf-8", Some("windows-1251")),
        ("uk", "utf-8", Some("windows-1251")),
        ("zz", "utf-8", None),
        ("es", "windows-1252", None),
        ("cs", "windows-1252", None),
        ("ru", "windows-1251", None),
    ] {
        let mut meta = sample.clone();
        meta.locale = locale.into();
        meta.encoding = encoding.into();
        s.install(&archive(&meta, &files), None)?;
        s.select(locale)?;
        let env = environment(root.path());
        assert_eq!(env[LANGUAGE], locale);
        assert_eq!(env[ENCODING], encoding);
        assert_eq!(env.get(LEGACY_ENCODING).map(String::as_str), expected, "{locale} {encoding}");
    }
    // A pack without game text does not decide any encoding.
    for locale in ["ru", "cs"] {
        let mut meta = sample.clone();
        meta.locale = locale.into();
        meta.encoding = "utf-8".into();
        s.install(&archive(&meta, &[("interface.tsv", "Play\tStart")]), None)?;
        s.select(locale)?;
        let env = environment(root.path());
        assert_eq!(env[LANGUAGE], locale);
        assert!(!env.contains_key(ENCODING));
        assert!(!env.contains_key(LEGACY_ENCODING));
    }
    Ok(())
}

#[test]
fn explicit_encodings_are_independent() -> Result<()> {
    let (root, mut s) = fixture("en", false);
    let sample = custom(&s);
    s.catalogue.packs.clear(); // Synthetic packs do not match published ones.
    for (locale, hint) in [("es", Some("windows-1252")), ("cs", Some("windows-1250"))] {
        // Pack encoding, the player's two variables, then what the launcher adds.
        for (pack, game, legacy, added_game, added_legacy) in [
            ("utf-8", None, None, Some("utf-8"), hint),
            ("utf-8", Some("utf-8"), None, None, hint),
            ("utf-8", Some("UTF8"), None, None, hint),
            ("utf-8", Some("utf-8"), Some("windows-1250"), None, None),
            ("utf-8", Some("utf-8"), Some("windows-1251"), None, None),
            ("utf-8", None, Some("windows-1250"), Some("utf-8"), None),
            ("utf-8", None, Some(""), Some("utf-8"), None),
            ("utf-8", Some("windows-1252"), None, None, None),
            ("windows-1252", Some("utf-8"), None, None, None),
            ("windows-1252", None, None, Some("windows-1252"), None),
        ] {
            let mut meta = sample.clone();
            meta.locale = locale.into();
            meta.encoding = pack.into();
            s.install(&archive(&meta, &[("global/mes/demo.mes", "{1}{Demo}")]), None)?;
            s.select(locale)?;
            let mut command = Command::new("fixture-game");
            pack_environment_with(root.path(), &mut command, |name| match name {
                ENCODING => game.map(Into::into),
                LEGACY_ENCODING => legacy.map(Into::into),
                _ => None,
            });
            let added = |name: &str| {
                command
                    .get_envs()
                    .find(|(key, _)| *key == name)
                    .and_then(|(_, value)| value?.to_str())
            };
            let case = format!("{locale} {pack} {game:?} {legacy:?}");
            assert_eq!(added(LANGUAGE), Some(locale), "{case}");
            assert_eq!(added(ENCODING), added_game, "{case}");
            assert_eq!(added(LEGACY_ENCODING), added_legacy, "{case}");
        }
    }
    Ok(())
}

#[test]
fn french_offer_respects_system_edition_and_choice() -> Result<()> {
    let (_root, mut s) = fixture("en", false);
    s.engine = "2.6.1".into();
    assert!(s.offer_french("fr"));
    for language in ["en", "es", "de"] {
        assert!(!s.offer_french(language));
    }
    s.hotfix.clear();
    assert!(!s.offer_french("fr"));
    s.hotfix = "1.2.0".into();
    s.language_override = Some("off".into());
    assert!(!s.offer_french("fr"));
    s.language_override = None;
    for choice in ["es", "off", "fr"] {
        s.write_selected(choice)?;
        assert!(!s.offer_french("fr"));
    }
    s.select("auto")?;
    assert!(s.offer_french("fr"));
    let (_legacy, mut spanish) = fixture("en", true);
    spanish.engine = "2.6.1".into();
    assert!(!spanish.offer_french("fr"));
    Ok(())
}

#[test]
fn french_prompt_outcomes() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    for action in ["accept", "decline", "close", "failed", "list", "cancel"] {
        let (root, mut s) = fixture("en", false);
        s.engine = "2.6.1".into();
        let mut p = s.release("fr").unwrap().clone();
        let data = archive(&p.meta, &[("interface.tsv", "Play\tJouer")]);
        p.sha256 = digest(&data);
        s.catalogue.packs = vec![p];
        s.fetch = Box::new(move |_, _, _, _| match action {
            "accept" => Ok(data.clone()),
            "failed" => Ok(vec![]),
            _ => panic!("unexpected download"),
        });
        let app = App::new(root.path().to_owned(), Vec::new(), false);
        app.set_phase(Phase::Current);
        let ui = app.clone();
        let responder = std::thread::spawn(move || {
            let start = Instant::now();
            while ui.phase() != Phase::OfferFrenchPack {
                assert!(start.elapsed() < Duration::from_secs(5));
                std::thread::sleep(Duration::from_millis(1));
            }
            let view = ui.snapshot();
            assert!(view.phase.has_offer());
            assert_eq!(view.pack.language, "fr");
            assert!(view.notes("fr").contains("256 Mo"));
            assert!(!view.pack.picker_name.is_empty());
            if action == "close" {
                ui.stop();
            } else if action == "list" {
                // To keep the language is a choice as well.
                for command in ["game-language", "pick:local:off"] {
                    assert_eq!(ui.phase(), Phase::OfferFrenchPack);
                    ui.game_language_command(command);
                    while ui.snapshot().pack.working {
                        assert!(start.elapsed() < Duration::from_secs(10), "{command}");
                        std::thread::sleep(Duration::from_millis(1));
                    }
                }
                assert!(!ui.snapshot().pack.picker_open);
            } else if action == "cancel" {
                // The list keeps the language of the window, and one language comes at a time.
                ui.game_language_command("game-language");
                while ui.snapshot().pack.working {
                    assert!(start.elapsed() < Duration::from_secs(10));
                    std::thread::sleep(Duration::from_millis(1));
                }
                assert_eq!(ui.snapshot().pack.language, "fr");
                for comes in [true, false] {
                    ui.set(|v| v.pack.picker_pending = comes);
                    assert_eq!(crate::window::patch_card(&ui.snapshot(), None, "fr").button.is_empty(), comes);
                    if comes {
                        assert!(!ui.install_card("french"));
                        assert_eq!(ui.phase(), Phase::OfferFrenchPack);
                    }
                }
                ui.stop();
            } else {
                ui.respond(action != "decline");
            }
        });
        app.prompt_french_pack(&mut s);
        responder.join().unwrap();
        assert_eq!(app.phase().preparation_failed(), action == "failed");
        assert!(action != "list" || (app.phase() == Phase::Current && s.choice() == "off"));
        assert_eq!(s.offer_french("fr"), matches!(action, "close" | "failed" | "cancel"));
        assert_eq!(s.language(), if action == "accept" { "fr" } else { "en" });
        assert_eq!(s.dir.join("fr").exists(), action == "accept");
        assert_eq!(s.dir.join("declined-fr").exists(), action == "decline");
    }
    Ok(())
}

#[test]
fn native_french_skips_pack() -> Result<()> {
    let (root, mut s) = fixture("fr", false);
    s.engine = "2.6.1".into();
    s.fetch = Box::new(|_, _, _, _| panic!("unnecessary French download"));
    assert!(!s.offer_french("fr"));
    assert_eq!(s.language(), "fr");
    assert_eq!(environment(root.path())[LANGUAGE], "off");
    assert!(s.download("fr", &|| false).is_err());
    let options = s.options().len();
    s.catalogue.packs.retain(|p| p.meta.locale != "fr");
    assert_eq!(options, s.options().len());
    assert!(!root.path().join("modern-ui/uap-en").exists());
    assert!(!s.dir.exists());
    Ok(())
}

#[test]
fn french_and_spanish_encoding_matches_engine_version() {
    let (_root, mut s) = fixture("en", false);
    for locale in ["fr", "es"] {
        s.engine = "2.6.5".into();
        assert_eq!(s.release(locale).unwrap().meta.encoding, "windows-1252");
        s.engine = "2.7.2".into();
        assert_eq!(s.release(locale).unwrap().meta.encoding, "utf-8");
    }
}

#[test]
fn published_french_pack() -> Result<()> {
    let Some(src) = std::env::var_os("RENAISSANCE_FRENCH_PACK_TEST") else {
        return Ok(());
    };
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut s) = fixture("en", false);
    s.engine = "2.6.0".into();
    assert!(s.compatible(&s.release("fr").unwrap().meta).is_err());
    s.engine = BUILD_VERSION.into();
    if src == "github" {
        s.download("fr", &|| false)?;
    } else {
        s.install(&regular(Path::new(&src), PACK_LIMIT)?, None)?;
    }
    assert_eq!(s.language(), "en");
    s.select("fr")?;
    let env = environment(root.path());
    assert_eq!(env[LANGUAGE], "fr");
    assert_eq!(env[ENCODING], "utf-8");
    assert_eq!(env[LEGACY_ENCODING], "windows-1252");
    let pack = s.local("fr")?;
    for path in [
        "global/mes/stat.mes",
        "global/house/pack.mes",
        "global/tutorial/pack/journal.mes",
        "module/dlg/01324virgil.dlg",
        "module/sound/speech/01324/v1_m.mp3",
        "module/sound/speech/slide/10second.mp3",
        "interface.tsv",
        "notices/credits.txt",
    ] {
        assert!(pack.files.contains_key(path), "{path}");
    }
    assert_eq!(s.load_labels(), "fr");
    assert_eq!(localized("fr", "Repli", "Fallback test"), "Repli");
    s.remove("fr")?;
    assert_eq!(s.load_labels(), "en");
    assert_eq!(environment(root.path())[LANGUAGE], "off");
    assert!(root.path().join("modern-ui/uap-en/active/ready").is_file());
    println!("verified French {} ({} files)", pack.meta.version, pack.files.len());
    Ok(())
}

#[test]
fn published_japanese_pack() -> Result<()> {
    let Some(src) = std::env::var_os("RENAISSANCE_JAPANESE_PACK_TEST") else {
        return Ok(());
    };
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut store) = fixture("en", false);
    store.engine = "2.8.0".into();
    assert!(store.compatible(&store.release("ja").unwrap().meta).is_err());
    store.engine = "2.8.1".into();
    if src == "github" {
        store.choose_game_language("ja", true, &|| false, || true)?;
    } else {
        store.install(&regular(Path::new(&src), PACK_LIMIT)?, store.release("ja"))?;
        store.select("ja")?;
    }
    let old = Store::open(root.path(), "2.8.0")?;
    assert_eq!(old.choice(), "ja");
    assert_eq!(old.language(), "en");
    let fresh = Store::open(root.path(), "2.8.1")?;
    assert_eq!(fresh.load_labels(), "ja");
    assert_eq!(localized("ja", "Jouer", "Play"), "プレイ");
    let pack = fresh.local("ja")?;
    for path in ["global/mes/stat.mes", "module/dlg/01324virgil.dlg",
        "module/movies/01138.srt", "module/sound/speech/slide/v1_m.srt",
        "global/tutorial/pack/journal.mes", "notices/credits.txt"] {
        assert!(pack.files.contains_key(path), "{path}");
    }
    fresh.remove("ja")?;
    assert_eq!(fresh.load_labels(), "en");
    Ok(())
}

#[test]
fn published_german_pack() -> Result<()> {
    let Some(src) = std::env::var_os("RENAISSANCE_GERMAN_PACK_TEST") else {
        return Ok(());
    };
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut s) = fixture("en", false);
    s.engine = "2.7.3".into();
    assert!(s.compatible(&s.release("de").unwrap().meta).is_err());
    assert!(s.options().iter().any(|o| o.id == "de" && o.command.is_empty()));

    // Exercise the first SRT-capable engine even before the next release.
    s.engine = "2.7.4".into();
    if src == "github" {
        s.download("de", &|| false)?;
    } else {
        s.install(&regular(Path::new(&src), PACK_LIMIT)?, s.release("de"))?;
    }
    assert_eq!(s.language(), "en");
    s.select("de")?;
    let pack = s.local("de")?;
    assert_eq!(pack.meta.encoding, "utf-8");
    for path in [
        "global/mes/stat.mes",
        "global/tutorial/pack/journal.mes",
        "module/dlg/01324virgil.dlg",
        "module/dlg/48301_estate_agent.dlg",
        "module/sound/speech/01324/v1_m.mp3",
        "module/sound/speech/slide/v1_m.mp3",
        "module/sound/speech/slide/v1_m.srt",
        "module/movies/02112.1.srt",
    ] {
        assert!(pack.files.contains_key(path), "{path}");
    }
    let old = Store::open(root.path(), "2.7.3")?;
    assert_eq!(old.choice(), "de");
    assert_eq!(old.language(), "en");
    let current = Store::open(root.path(), "2.7.4")?;
    assert_eq!(current.load_labels(), "de");
    assert_eq!(localized("de", "Jouer", "Play"), "Spielen");
    current.remove("de")?;
    assert_eq!(current.load_labels(), "en");
    Ok(())
}

#[test]
fn cyrillic_pack_requirements() -> Result<()> {
    let (_en, mut en) = fixture("en", false);
    let (_fr, mut fr) = fixture("fr", false);
    fr.engine = "2.6.1".into();
    for locale in ["ru", "uk"] {
        // Later releases need a newer engine: check the one offered to 2.6.1.
        en.engine = "2.6.1".into();
        let meta = en.release(locale).unwrap().meta.clone();
        assert_eq!(meta.encoding, "utf-8");
        en.compatible(&meta)?;
        assert!(fr.compatible(&meta).is_err());
        en.engine = "2.5.2".into();
        assert!(en.compatible(&meta).is_err());
    }
    Ok(())
}

#[test]
fn published_italian_pack() -> Result<()> {
    let Some(src) = std::env::var_os("RENAISSANCE_ITALIAN_PACK_TEST") else {
        return Ok(());
    };
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut s) = fixture("en", false);
    s.engine = BUILD_VERSION.into();
    let latest = s.release("it").unwrap().clone();
    assert_eq!(latest.repo, "adraenor/arcanum-renaissance-italian-pack");
    if src != "github" {
        let zip = regular(Path::new(&src), PACK_LIMIT)?;
        let url = format!("https://github.com/{}/releases/download/v{}/{}", latest.repo, latest.meta.version, latest.asset);
        s.fetch = Box::new(move |requested, _, _, _| {
            if requested == catalogue_url() {
                return Ok(BUNDLED.to_vec());
            }
            assert_eq!(requested, url);
            Ok(zip.clone())
        });
    }
    // A local copy of the previous release also exercises the startup upgrade
    // without requiring the original repository to keep serving its ZIP.
    if let Some(old) = std::env::var_os("RENAISSANCE_ITALIAN_PREVIOUS") {
        s.install(&regular(Path::new(&old), PACK_LIMIT)?, None)?;
        s.select("it")?;
        assert_eq!(s.local("it")?.meta.version, "1.0.3");
        let app = App::new(root.path().to_owned(), vec![], false);
        app.set_phase(Phase::Current);
        app.update_selected_pack(&mut s, &|| false);
    } else {
        s.choose_game_language("it", true, &|| false, || true)?;
    }
    let fresh = Store::open(root.path(), BUILD_VERSION)?;
    assert_eq!(fresh.choice(), "it");
    assert_eq!(fresh.local("it")?.meta, latest.meta);
    assert_eq!(fresh.load_labels(), "it");
    assert_eq!(localized("it", "Envoyer à", "Send to"), "Invia a");
    assert_eq!(environment(root.path())[ENCODING], "utf-8");
    set_labels("", "", HashMap::new());
    Ok(())
}

#[test]
fn published_polish_pack() -> Result<()> {
    let Some(src) = std::env::var_os("RENAISSANCE_POLISH_PACK_TEST") else {
        return Ok(());
    };
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut store) = fixture("en", false);
    store.engine = "2.7.2".into();
    assert!(store.compatible(&store.release("pl").unwrap().meta).is_err());
    store.engine = BUILD_VERSION.into();
    if src == "github" {
        store.choose_game_language("pl", true, &|| false, || true)?;
    } else {
        store.install(&regular(Path::new(&src), PACK_LIMIT)?, store.release("pl"))?;
        store.select("pl")?;
    }
    let fresh = Store::open(root.path(), BUILD_VERSION)?;
    assert_eq!(fresh.load_labels(), "pl");
    assert_eq!(localized("pl", "Jouer", "Play"), "Graj");
    let env = environment(root.path());
    assert_eq!(env[LANGUAGE], "pl");
    assert_eq!(env[ENCODING], "utf-8");
    assert_eq!(env[LEGACY_ENCODING], "windows-1250");
    let pack = fresh.local("pl")?;
    for path in ["global/mes/stat.mes", "module/dlg/01324virgil.dlg", "notices/credits.txt"] {
        assert!(pack.files.contains_key(path), "{path}");
    }
    fresh.remove("pl")?;
    assert_eq!(fresh.load_labels(), "en");
    Ok(())
}

#[test]
fn published_cyrillic_packs() -> Result<()> {
    if std::env::var("RENAISSANCE_CYRILLIC_PACK_TEST").as_deref() != Ok("github") {
        return Ok(());
    }
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, _) = fixture("en", false);
    let version = "2.6.1";
    put(root.path(), "ArcanumModern/manifest.json", format!(r#"{{"version":"{version}"}}"#));
    for (locale, play) in [("ru", "Играть"), ("uk", "Грати")] {
        let mut store = Store::open(root.path(), version)?;
        store.choose_game_language(locale, true, &|| false, || true)?;
        let mut reopened = Store::open(root.path(), version)?;
        reopened.cache();
        assert_eq!(reopened.load_labels(), locale);
        assert_eq!(localized(locale, "Jouer", "Play"), play);
        let env = environment(root.path());
        assert_eq!(env[LANGUAGE], locale);
        assert_eq!(env[ENCODING], "utf-8");
        let pack = reopened.local(locale)?;
        for path in ["global/mes/stat.mes", "module/dlg/01324virgil.dlg", "notices/credits.txt"] {
            assert!(pack.files.contains_key(path), "{locale}: {path}");
        }
        reopened.remove(locale)?;
        assert_eq!(reopened.load_labels(), "en");
        assert_eq!(environment(root.path())[LANGUAGE], "off");
        println!("verified {locale} {} ({} files)", pack.meta.version, pack.files.len());
    }
    Ok(())
}

#[test]
fn published_pack() -> Result<()> {
    let Some(src) = std::env::var_os("RENAISSANCE_PACK_TEST") else {
        return Ok(());
    };
    let (root, mut s) = fixture("en", false);
    s.engine = BUILD_VERSION.into();
    if src == "github" {
        s.download("es", &|| false)?;
    } else {
        s.install(&regular(Path::new(&src), PACK_LIMIT)?, None)?;
    }
    assert_eq!(s.active(), "");
    s.select("es")?;
    put(
        root.path(),
        "ArcanumModern/manifest.json",
        format!(r#"{{"version":"v{}"}}"#, s.engine),
    );
    let env = environment(root.path());
    assert_eq!(env[LANGUAGE], "es");
    assert_eq!(env[ENCODING], "utf-8");
    assert_eq!(env[LEGACY_ENCODING], "windows-1252");
    assert_eq!(s.language(), "es");
    let pack = s.local("es")?;
    assert!(pack.files.len() >= 800);
    for name in [
        "global/mes/stat.mes",
        "global/mes/spell.mes",
        "global/house/pack.mes",
        "module/dlg/48301_estate_agent.dlg",
        "global/tutorial/pack/journal.mes",
        "interface.tsv",
    ] {
        assert!(pack.files.contains_key(name), "{name}");
    }
    let (_old, mut legacy) = fixture("en", true);
    legacy.engine = BUILD_VERSION.into();
    if src != "github" {
        legacy.install(&regular(Path::new(&src), PACK_LIMIT)?, None)?;
    }
    legacy.migrate_spanish(&|| false)?;
    migrated(&legacy)?;
    println!(
        "verified {} {} {} files",
        pack.meta.name,
        pack.meta.version,
        pack.files.len()
    );
    s.remove("es")?;
    assert_eq!(environment(root.path())[LANGUAGE], "off");
    assert!(root.path().join("modern-ui/uap-en/active/ready").is_file());
    Ok(())
}

#[test]
fn aid_literal_percentage() -> Result<()> {
    let labels = interface(
        b"Casts any random spell:30% chance you will be the target\tChance to target you: 30%\n",
    )?;
    assert!(labels.is_empty());
    let aid_6100 = "@i43@:1-12 @i44@:3-9 (5% Chance of Fear) @i46@:20 @i28@:10 MC:20";
    let prose = "@i43@:1-12 @i44@:3-9 (5% chance of fear) @i46@:20 @i28@:10 MC:20";
    let valid = format!("{aid_6100}\t{prose}\nPlay\tStart\n");
    let labels = interface(valid.as_bytes())?;
    assert_eq!(labels.len(), 1);
    assert_eq!(labels["Play"], "Start");
    let (_root, store) = fixture("en", true);
    let meta = custom(&store);
    store.install(&archive(&meta, &[("interface.tsv", &valid)]), None)?;

    assert!(interface(valid.replace("5% chance", "5 chance").as_bytes()).is_err());
    assert!(interface(valid.replace("5% chance of fear) @i46@", "5% chance of fear) @i47@")
        .as_bytes()).is_err());
    assert!(interface(b"30% Chance\t30% chance\n").is_err());
    let aid_15159 = "Casts any random spell:30% chance you will be the target";
    for prose in ["30% no chance", "30% ne risque rien", "30% немає шансу"] {
        let row = format!("{aid_15159}\t{prose}\n");
        assert!(interface(row.as_bytes())?.is_empty());
        store.install(&archive(&meta, &[("interface.tsv", &row)]), None)?;
    }
    Ok(())
}

#[test]
fn game_language_choice_uses_offline_local_or_verified_catalogue() -> Result<()> {
    for case in ["success", "offline", "wrong-digest", "cancel", "late-cancel", "stale-local"] {
        let (root, mut s) = fixture("en", false);
        let local = custom(&s);
        s.install(&archive(&local, &[("interface.tsv", "Level\tLayer")]), None)?;
        s.select("zz")?;
        let expected = spanish(&mut s, true);
        let retry = expected.clone();
        let cancelled = Rc::new(Cell::new(false));
        let requested_cancel = Rc::clone(&cancelled);
        s.fetch = Box::new(move |_, _, _, _| match case {
            "offline" => anyhow::bail!("offline"),
            "wrong-digest" => Ok(Vec::new()),
            "cancel" => {
                requested_cancel.set(true);
                Ok(expected.clone())
            }
            "stale-local" => panic!("a row advertised as installed does not authorize a download"),
            _ => Ok(expected.clone()),
        });
        let result = s.choose_game_language("es", case != "stale-local", &|| cancelled.get(),
            || case != "late-cancel");
        let fresh = Store::open(root.path(), &s.engine)?;
        if case == "success" {
            result?;
            assert_eq!(fresh.choice(), "es");
            assert_eq!(fresh.active(), "es");
        } else {
            assert!(result.is_err(), "{case}");
            assert_eq!(fresh.choice(), "zz", "{case}");
            assert_eq!(fresh.active(), "zz", "{case}");
        }

        if case == "offline" {
            let mut page = PackPage { language: "en".into(), ..Default::default() };
            page.update_picker(&s, true);
            assert_eq!(page.picker_selected, "zz");
            let retry_row = page.picker_choices.iter().find(|row| row.id == "es").unwrap();
            assert_eq!(retry_row.command(), "pick:download:es");
            s.fetch = Box::new(move |_, _, _, _| Ok(retry.clone()));
            s.choose_game_language("es", retry_row.download, &|| false, || true)?;
            page.update_picker(&s, true);
            assert_eq!(page.picker_selected, "es");
        }

        // Even a locale in the catalogue takes its valid installed copy when
        // offline; a choice is not a request to update to the latest version.
        let old = s.release("es").unwrap().meta.clone();
        if s.local("es").is_err() {
            s.install(&archive(&old, &[("interface.tsv", "Level\tNivel")]), None)
                .or_else(|_| {
                    let bytes = spanish(&mut s, true);
                    s.install(&bytes, None)
                })?;
        }
        let published = s.catalogue.packs.iter_mut().find(|r| r.meta.locale == "es").unwrap();
        published.meta.version = "1.99.0".into();
        s.fetch = Box::new(|_, _, _, _| panic!("valid installed choice should never fetch"));
        s.choose_game_language("es", false, &|| false, || true)?;
        assert_eq!(s.active(), "es");
        assert_eq!(s.local("es")?.meta.version, old.version);
        s.choose_game_language("off", false, &|| false, || true)?;
        assert_eq!(s.choice(), "off");
        assert!(s.local("es").is_ok());
        assert!(s.choose_game_language("auto", false, &|| false, || true).is_err());
        assert_eq!(s.choice(), "off");
        s.select("auto")?;
        assert_eq!(s.choice(), "auto");
        s.language_override = Some("es".into());
        assert!(s.choose_game_language("off", false, &|| false, || true).is_err());
        assert_eq!(s.choice(), "auto");
    }
    Ok(())
}

#[test]
fn game_language_cancellation_keeps_stale_and_automatic_fallback_effective() -> Result<()> {
    for (saved, legacy, fallback) in [("es", false, ""), ("auto", true, "legacy")] {
        let (root, mut store) = fixture("en", legacy);
        store.write_selected(saved)?;
        let previous = fs::read(store.dir.join("selected"))?;
        let data = spanish(&mut store, true);
        let fetched = Rc::new(Cell::new(false));
        let flag = Rc::clone(&fetched);
        store.fetch = Box::new(move |_, _, _, _| {
            flag.set(true);
            Ok(data.clone())
        });
        let at_commit = Cell::new(false);
        let dir = store.dir.clone();
        let engine = store.engine.clone();
        let app = App::new(root.path().to_owned(), Vec::new(), false);
        app.set(|v| {
            v.pack.working = true;
            v.pack.picker_pending = true;
        });
        // Use the ordinary cancellation command and the worker's atomic
        // selection gate; only the transport is a synthetic ZIP.
        let result = store.choose_game_language("es", true, &|| app.game_language_cancelled(), || {
            // Cancelling can still win here; validated ZIP must not be visible.
            assert!(fetched.get());
            let fresh = Store::open(root.path(), &engine).unwrap();
            assert_eq!(fresh.choice(), saved);
            assert_eq!(fresh.active(), fallback);
            assert!(!fresh.dir.join("es").exists());
            assert!(names(&dir).iter().any(|name| name.starts_with(".stage-")));
            at_commit.set(true);
            app.game_language_command("cancel-picker");
            app.begin_game_language_selection()
        });
        assert!(at_commit.get());
        assert!(app.game_language_cancelled());
        assert_eq!(result.unwrap_err().to_string(), "cancelled");
        let fresh = Store::open(root.path(), &store.engine)?;
        assert_eq!(fresh.active(), fallback);
        assert_eq!(fs::read(fresh.dir.join("selected"))?, previous);
        assert!(!fresh.dir.join("es").exists());
        assert!(!names(&fresh.dir).iter().any(|name| name.starts_with(".stage-")));
        assert_eq!(fresh.legacy, legacy);
    }
    Ok(())
}

#[test]
fn game_language_failed_selection_rolls_back_published_pack() -> Result<()> {
    let (root, mut store) = fixture("en", true);
    // A directory at the settings path deterministically prevents replacing
    // it on supported hosts without relying on process UID or mode bits.
    let marker = store.dir.join("selected");
    put(&marker, "keep", b"fixture");
    let data = spanish(&mut store, true);
    store.fetch = Box::new(move |_, _, _, _| Ok(data.clone()));
    assert_eq!(store.active(), "legacy");
    let reached_commit = Cell::new(false);
    assert!(store.choose_game_language("es", true, &|| false, || {
        reached_commit.set(true);
        true
    }).is_err());
    assert!(reached_commit.get());
    let fresh = Store::open(root.path(), &store.engine)?;
    assert_eq!(fresh.active(), "legacy");
    assert_eq!(fresh.choice(), "auto");
    assert_eq!(fs::read(marker.join("keep"))?, b"fixture");
    assert!(!fresh.dir.join("es").exists());
    assert_eq!(names(&fresh.dir), ["selected"]);
    Ok(())
}

#[test]
fn game_language_menu_names_and_leave_advanced_management() -> Result<()> {
    let (root, mut s) = fixture("en", false);
    let mut m = custom(&s);
    m.name = "Українська".into();
    s.install(&archive(&m, &[("interface.tsv", "Level\tРівень")]), None)?;
    put(&s.dir, "private.zip", b"fixture");
    let mut page = PackPage {
        language: "en".into(),
        ..Default::default()
    };
    page.update_picker(&s, true);
    let rows = page.picker_choices;
    assert_eq!(page.picker_title, "Game language: English");
    assert_eq!(page.picker_selected, "off");
    assert_eq!(rows[0].command(), "pick:local:off");
    assert_eq!(rows[0].title, "English");
    assert_eq!(rows[0].state, "Selected");
    assert!(rows.iter().any(|r| r.command() == "pick:download:es" && r.title == "Español" && r.state == "2.5 MB · Download"));
    assert!(rows.iter().any(|r| r.title == m.name && r.state == "Installed" && r.command() == "pick:local:zz"));
    assert_eq!(rows.last().unwrap().command(), "language");
    assert!(!rows.iter().any(|r| r.id == "auto" || r.title == "Disabled"));
    assert!(s.options().iter().any(|entry| entry.command == "import"));
    s.legacy = false;
    s.language_override = Some("es".into());
    let mut page = PackPage { language: "en".into(), ..Default::default() };
    page.update_picker(&s, true);
    // The environment has chosen. The packs can still be installed, updated and removed.
    let commands: Vec<_> = page.picker_choices.iter().map(LanguageChoice::command).collect();
    for command in ["pick:info:off", "pick:install:es", "pick:info:zz", "language"] {
        assert!(commands.iter().any(|c| c == command), "{command}: {commands:?}");
    }
    assert!(!commands.iter().any(|c| c.starts_with("pick:local:") || c.starts_with("pick:download:")));
    assert_eq!(page.picker_status, "ARCANUM_UI_LANGUAGE controls the language.");
    // An older window cannot install without choosing.
    let app = App::new(root.path().to_owned(), Vec::new(), false);
    app.set(|v| v.pack = page);
    assert_eq!(app.snapshot().one_by_one().pack.picker_choices.len(), 1);
    Ok(())
}

#[test]
fn game_language_label_reports_effective_fallback_not_saved_unavailable_pack() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    for (edition, legacy, requested, failure, effective) in [
        ("en", false, "zz", "missing", "English"),
        ("fr", false, "zz", "invalid", "Français"),
        ("en", false, "zz", "incompatible", "English"),
        ("en", true, "es", "missing", "Español"),
    ] {
        let (_root, mut store) = fixture(edition, legacy);
        let mut meta = custom(&store);
        meta.name = "Unavailable Test Language".into();
        if matches!(failure, "invalid" | "incompatible") {
            store.install(&archive(&meta, &[("interface.tsv", "Level\tLayer")]), None)?;
            if failure == "invalid" {
                put(&store.dir, "zz/interface.tsv", b"changed");
            } else {
                store.engine = "99.1.0".into();
            }
        }
        store.language_override = None;
        store.write_selected(requested)?;
        let mut page = PackPage {
            language: "en".into(),
            ..Default::default()
        };
        page.update_picker(&store, true);
        assert!(page.picker_title.contains(effective), "{failure}: {}", page.picker_title);
        assert!(!page.picker_title.contains(&meta.name));
        assert_eq!(page.picker_selected, if legacy { "auto" } else { "off" });
        assert_eq!(page.picker_status, format!("{requested}: Saved language unavailable"));
        assert_eq!(store.choice(), requested);
    }
    Ok(())
}

#[test]
fn closing_picker_during_checks_does_not_restore_stale_modal() -> Result<()> {
    let (root, store) = fixture("en", false);
    let app = App::new(root.path().to_owned(), Vec::new(), false);
    app.set(|view| {
        view.ready = true;
        view.pack.picker_open = true;
        view.pack.working = true;
        view.pack.picker_status = "Checking languages…".into();
    });
    let mut stale = app.snapshot().pack;
    app.game_language_command("close-picker");
    let closed = app.snapshot().pack;
    assert!(!closed.picker_open);
    assert!(closed.working); // no concurrent second worker
    stale.language = "en".into();
    stale.update_picker(&store, true);
    assert!(!stale.picker_choices.is_empty());
    app.finish_game_language_picker(stale, true);
    let page = app.snapshot().pack;
    assert!(!page.working && !page.picker_open);
    assert!(page.picker_status.is_empty());
    assert!(!page.picker_title.is_empty());
    // What was found is there at once the next time, without a second look.
    assert!(!page.picker_choices.is_empty());
    app.game_language_command_with_store("game-language", |_, _| panic!("the list is ready"));
    let page = app.snapshot().pack;
    assert!(page.picker_open && !page.working && page.picker_status.is_empty());
    Ok(())
}

#[test]
fn catalogue_formats_keep_legacy_validation() -> Result<()> {
    let v1 = include_bytes!("../language-packs.json");
    let old = legacy_catalogue(v1)?;
    let v2 = catalogue(BUNDLED)?;
    assert!(old.packs.iter().all(|p| v2.packs.contains(p)));
    assert!(catalogue(v1).is_err());
    assert!(legacy_catalogue(BUNDLED).is_err());
    let mut duplicates = old;
    let mut new = duplicates.packs[0].clone();
    new.meta.version = "1.1.0".into();
    new.asset = format!("arcanum-{}-1.1.0.zip", new.meta.locale);
    duplicates.packs.push(new.clone());
    assert!(legacy_catalogue(&serde_json::to_vec(&duplicates)?).is_err());
    duplicates.format = 2;
    assert!(catalogue(&serde_json::to_vec(&duplicates)?).is_ok());
    duplicates.packs.push(new);
    assert!(catalogue(&serde_json::to_vec(&duplicates)?).is_err());
    Ok(())
}

#[test]
fn compatible_catalogue_version_and_startup_upgrade() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    // X is test-only; the production catalogue has no new ES release.
    let x = "2.8.0";
    let (root, mut s) = fixture("en", false);
    let mut old = s.release("es").unwrap().clone();
    old.meta.version = "1.0.4".into();
    old.meta.minimum = "2.5.0".into();
    old.meta.maximum = "2.9.9".into();
    old.meta.editions = vec!["en".into()];
    old.meta.uap = "2.0.2".into();
    old.meta.hotfix = "1.2.0".into();
    old.asset = "arcanum-es-1.0.4.zip".into();
    let old_zip = archive(&old.meta, &[("interface.tsv", "Play\tOlder text")]);
    old.sha256 = digest(&old_zip);
    let mut latest = old.clone();
    latest.meta.version = "1.1.0".into();
    latest.meta.minimum = x.into();
    latest.meta.encoding = "utf-8".into();
    latest.asset = "arcanum-es-1.1.0.zip".into();
    let zip = archive(&latest.meta, &[("interface.tsv", "Play\tNewer text")]);
    latest.sha256 = digest(&zip);

    let revision = s.catalogue.revision + 1;
    let cat = Catalogue { format: 2, revision, packs: vec![latest.clone(), old.clone()] };
    s.catalogue = catalogue(&serde_json::to_vec(&cat)?)?;
    assert_eq!(s.release("es").unwrap().meta.version, "1.0.4");
    s.fetch = Box::new(|_, _, _, _| panic!("a display-only entry must not fetch"));
    s.engine = "2.4.0".into();
    assert_eq!(s.release("es").unwrap().meta.version, "1.1.0");
    let shown = s.options().into_iter().filter(|o| o.id == "es").collect::<Vec<_>>();
    assert_eq!(shown.len(), 1);
    assert!(shown[0].command.is_empty());
    assert!(shown[0].detail.contains("requires Renaissance 2.5.0–2.9.9"));
    assert!(s.download("es", &|| false).is_err());

    s.engine = x.into();
    assert_eq!(s.release("es").unwrap().meta.version, "1.1.0");
    s.install(&old_zip, None)?; // the lower compatible release has its own pin.
    s.select("es")?;
    let choice = fs::read(s.dir.join("selected"))?;
    let save = "modules/Arcanum/Save/Slot0000.tfai";
    put(root.path(), save, "synthetic save");
    let opts = s.options();
    assert_eq!(opts.iter().filter(|o| o.id == "es" && o.command == "download").count(), 1);
    assert_eq!(opts.iter().filter(|o| o.id == "es" && o.command == "select").count(), 1);

    // Check edition, UAP and hotfix in the same resolver, independently.
    for field in ["edition", "uap", "hotfix"] {
        let saved = s.catalogue.clone();
        let high = s.catalogue.packs.iter_mut().find(|p| p.meta.version == "1.1.0").unwrap();
        match field {
            "edition" => high.meta.editions = vec!["fr".into()],
            "uap" => high.meta.uap = "2.1.0".into(),
            "hotfix" => high.meta.hotfix = "1.3.0".into(),
            _ => unreachable!(),
        }
        assert_eq!(s.release("es").unwrap().meta.version, "1.0.4", "{field}");
        s.catalogue = saved;
    }
    s.edition = "fr".into();
    let shown = s.options().into_iter().find(|o| o.id == "es").unwrap();
    assert!(shown.command.is_empty() && shown.detail.contains("requires en · UAP"));
    s.edition = "en".into();

    let app = App::new(root.path().to_owned(), vec![], false);
    app.set_phase(Phase::Current);
    let checks = Rc::new(Cell::new((0, 0)));
    let seen = checks.clone();
    let url = format!("https://github.com/{}/releases/download/v1.1.0/{}", latest.repo, latest.asset);
    s.write(CATALOGUE_CACHE, &serde_json::to_vec(&cat)?)?;
    s.fetch = Box::new(move |requested, _, _, _| {
        let (refresh, download) = seen.get();
        if requested == catalogue_url() {
            seen.set((refresh + 1, download));
            return Ok(b"invalid catalogue".to_vec());
        }
        assert_eq!(requested, url);
        seen.set((refresh, download + 1));
        Ok(zip.clone())
    });
    app.update_selected_pack(&mut s, &|| false);
    assert_eq!(checks.get(), (1, 1));
    let fresh = Store::open(root.path(), x)?;
    assert_eq!(fresh.choice(), "es");
    assert_eq!(fresh.load_labels(), "es");
    assert_eq!(localized("es", "Jouer", "Play"), "Newer text");
    assert_eq!(fresh.local("es")?.meta.version, "1.1.0");
    assert_eq!(fs::read(fresh.dir.join("selected"))?, choice);
    assert_eq!(fs::read(root.path().join(save))?, b"synthetic save");
    let log = fs::read_to_string(root.path().join("ArcanumModern/launcher.log"))?;
    assert_eq!(log.matches("language catalogue check locale=es").count(), 1);
    assert_eq!(log.matches("language updated locale=es").count(), 1);

    let downgraded = Store::open(root.path(), "2.5.0")?;
    assert_eq!(downgraded.release("es").unwrap().meta.version, "1.0.4");
    assert_eq!(downgraded.choice(), "es");
    assert!(downgraded.active().is_empty());
    assert_eq!(downgraded.local("es")?.meta.version, "1.1.0");
    assert!(downgraded.install(&old_zip, None).is_err());
    assert_eq!(downgraded.local("es")?.meta.version, "1.1.0");
    set_labels("", "", HashMap::new());
    Ok(())
}

#[test]
fn unavailable_catalogue_reason_respects_the_installation() {
    let (_root, mut s) = fixture("en", false);
    let mut lowest = s.release("es").unwrap().clone();
    lowest.meta.version = "1.0.4".into();
    lowest.meta.minimum = "2.5.0".into();
    lowest.meta.maximum = "2.9.9".into();
    lowest.meta.editions = vec!["fr".into()]; // This minimum cannot help an English install.
    let mut middle = lowest.clone();
    middle.meta.version = "1.0.5".into();
    middle.meta.minimum = "2.6.1".into();
    middle.meta.editions = vec!["en".into()];
    middle.meta.uap = "2.0.2".into();
    middle.meta.hotfix = "1.2.0".into();
    let mut high = middle.clone();
    high.meta.version = "1.1.0".into();
    high.meta.minimum = "2.8.0".into();
    high.meta.uap = "2.1.0".into();
    s.catalogue.packs = vec![middle, high, lowest];
    s.fetch = Box::new(|_, _, _, _| panic!("unavailable releases must not fetch"));

    s.engine = "2.4.0".into();
    let (release, reason) = s.release_choice("es").unwrap();
    assert_eq!(release.meta.version, "1.1.0");
    assert_eq!(reason.unwrap_err().to_string(), "requires Renaissance 2.6.1–2.9.9");
    assert!(s.download("es", &|| false).is_err());

    // Too new is not a request for the lowest minimum.
    s.engine = "3.0.0".into();
    let (release, reason) = s.release_choice("es").unwrap();
    assert_eq!(release.meta.version, "1.1.0");
    assert_eq!(reason.unwrap_err().to_string(), "requires Renaissance 2.8.0–2.9.9");

    // With no matching patches, use the normal reason for the highest release.
    s.engine = "2.8.0".into();
    s.uap = "3.0.0".into();
    let (release, reason) = s.release_choice("es").unwrap();
    assert_eq!(release.meta.version, "1.1.0");
    assert_eq!(reason.unwrap_err().to_string(), "requires en · UAP 2.1.0 · Hotfixes 1.2.0");
    assert!(s.download("es", &|| false).is_err());
}

#[test]
fn catalogue_v2_cache_isolated_and_falls_back() -> Result<()> {
    let (root, s) = fixture("en", false);
    let mut legacy = legacy_catalogue(include_bytes!("../language-packs.json"))?;
    legacy.revision = 100_000;
    let old_cache = serde_json::to_vec(&legacy)?;
    put(&s.dir, "catalogue.json", &old_cache);
    put(&s.dir, CATALOGUE_CACHE, &old_cache);
    let mut s = Store::open(root.path(), &s.engine)?;
    let bundled = catalogue(BUNDLED)?;
    assert_eq!(s.catalogue, bundled);
    s.fetch = Box::new(|_, _, _, _| anyhow::bail!("fixture offline"));
    assert!(s.refresh(5, &|| false).is_err());
    assert_eq!(s.catalogue, bundled);

    let mut remote = bundled;
    remote.revision += 1;
    let data = serde_json::to_vec(&remote)?;
    let response = data.clone();
    s.fetch = Box::new(move |url, _, _, _| {
        assert!(url.ends_with("/tools/launcher/language-packs-2.json"));
        Ok(response.clone())
    });
    s.refresh(5, &|| false)?;
    assert_eq!(s.catalogue, remote);
    assert_eq!(fs::read(s.dir.join(CATALOGUE_CACHE))?, data);
    for failure in [Some(old_cache.clone()), None] {
        s.fetch = Box::new(move |_, _, _, _| failure.clone().context("fixture offline"));
        assert!(s.refresh(5, &|| false).is_err());
        assert_eq!(s.catalogue, remote);
        assert_eq!(fs::read(s.dir.join(CATALOGUE_CACHE))?, data);
        assert_eq!(fs::read(s.dir.join("catalogue.json"))?, old_cache);
        assert_eq!(Store::open(root.path(), &s.engine)?.catalogue, remote);
    }
    Ok(())
}

#[test]
fn incompatible_hotfix_reports_verified_marker_without_admitting_the_pack() -> Result<()> {
    let (root, _) = fixture("en", false);
    let managed = root.path().join("modern-ui/uap-en/active");
    let ready = managed.join("hotfix/ready");
    for (marker, reported) in [
        ("1.1.0-en-1\n", "1.1.0"),
        ("not-a-version-en-1\n", "unknown"),
        ("1.1.0-fr-1\n", "unknown"),
    ] {
        fs::write(&ready, marker)?;
        let mut store = Store::open(root.path(), BUILD_VERSION)?;
        assert!(store.hotfix.is_empty());
        for pack in &store.catalogue.packs {
            // A newer pack can require a newer engine. Isolate the hotfix check.
            store.engine.clone_from(&pack.meta.minimum);
            let error = store.compatible(&pack.meta).unwrap_err().to_string();
            assert!(error.contains(&format!("Hotfixes 1.2.0 (installed: {reported})")), "{error}");
        }
    }
    fs::write(&ready, "1.2.0-en-1\n")?;
    let mut store = Store::open(root.path(), BUILD_VERSION)?;
    for pack in &store.catalogue.packs {
        store.engine.clone_from(&pack.meta.minimum);
        store.compatible(&pack.meta)?;
    }
    Ok(())
}

#[test]
fn game_language_lists_all_catalogue_packs_and_explains_blocked_rows() -> Result<()> {
    let (root, _) = fixture("en", false);
    put(root.path(), "modern-ui/uap-en/active/hotfix/ready", "1.1.0-en-1\n");
    let store = Store::open(root.path(), BUILD_VERSION)?;
    let mut page = PackPage {
        language: "en".into(),
        picker_open: true,
        ..Default::default()
    };
    page.update_picker(&store, true);
    for id in ["es", "fr", "ru", "uk"] {
        let row = page.picker_choices.iter().find(|r| r.id == id).unwrap();
        assert_eq!(row.command(), format!("pick:patch:{id}"));
        assert_eq!(row.state, "Needs Hotfixes 1.2.0");
    }
    let app = App::new(root.path().to_owned(), Vec::new(), false);
    // The card of the patch tells it, if there can be one.
    for (phase, patch, told, card) in [
        (Phase::Current, Patch::Unknown, false, true),
        (Phase::Current, Patch::Available(Offer::EnglishHotfix), false, true),
        (Phase::Awaiting(Offer::EnglishHotfix), Patch::Unknown, false, true),
        (Phase::PreparationFailed, Patch::Unknown, true, true),
        (Phase::Current, Patch::Unavailable(Reason::UnknownPatch), true, false),
    ] {
        app.set(|v| {
            v.ready = !phase.has_offer();
            (v.phase, v.patch, v.pack, v.patch_language) = (phase, patch, page.clone(), None);
        });
        app.game_language_command("pick:download:ru"); // reject a forged download from such a row
        assert!(app.snapshot().pack.picker_open);
        app.game_language_command("pick:patch:ru");
        let v = app.snapshot();
        assert!(!v.pack.picker_open && !v.pack.picker_pending && !v.pack.working);
        let reason = "Hotfixes 1.2.0 (installed: 1.1.0)";
        assert_eq!(v.pack.picker_status.contains(reason), told, "{phase:?} {patch:?}");
        assert_eq!(v.patch_language.as_ref().is_some_and(|l| l.id == "ru"), card, "{phase:?} {patch:?}");
        // An older window has no card for it, and its list closes as before.
        app.set(|v| (v.pack, v.patch_language) = (page.clone(), None));
        let older = app.snapshot().one_by_one().pack.picker_choices.into_iter().find(|r| r.id == "ru").unwrap();
        assert_eq!(older.command(), "pick:info:ru");
        app.game_language_command("pick:info:ru");
        let v = app.snapshot();
        assert!(v.patch_language.is_none() && v.one_by_one().pack.picker_status.contains(reason));
        app.game_language_command("close-picker");
        assert!(app.snapshot().one_by_one().pack.picker_status.is_empty());
    }
    assert_eq!(store.choice(), "auto");
    assert!(!store.dir.join("ru").exists());

    put(root.path(), "modern-ui/uap-en/active/hotfix/ready", "1.2.0-en-1\n");
    let store = Store::open(root.path(), "2.6.3")?;
    let mut page = PackPage { language: "en".into(), ..Default::default() };
    page.update_picker(&store, true);
    for id in ["es", "fr", "ru", "uk"] {
        let row = page.picker_choices.iter().find(|r| r.id == id).unwrap();
        assert_eq!(row.command(), format!("pick:download:{id}"));
        assert!(row.state.ends_with(" MB · Download"), "{}", row.state);
    }
    Ok(())
}

#[test]
fn game_language_names_native_french_once_and_keeps_legacy_tokens() -> Result<()> {
    let (root, _) = fixture("fr", false);
    for stored in [None, Some("off")] {
        let store = Store::open(root.path(), "2.6.3")?;
        if let Some(value) = stored {
            store.write_selected(value)?;
        }
        let mut page = PackPage { language: "en".into(), ..Default::default() };
        page.update_picker(&store, true);
        assert!(page.picker_title.ends_with(": Français"));
        assert_eq!(page.picker_choices.iter().filter(|row| row.title.starts_with("Français")).count(), 1);
        assert_eq!(page.picker_choices[0].command(), "pick:local:off");
        assert_eq!(store.choice(), stored.unwrap_or("auto"));
    }
    Ok(())
}

#[test]
fn active_legacy_spanish_does_not_mark_a_managed_download_as_selected() -> Result<()> {
    let (root, store) = fixture("en", true);
    assert_eq!(store.choice(), "auto");
    assert_eq!(store.active(), "legacy");
    assert!(!store.dir.join("es").exists());

    let mut page = PackPage {
        language: "en".into(),
        picker_open: true,
        ..Default::default()
    };
    page.update_picker(&store, true);
    assert_eq!(page.picker_title, "Game language: Español");
    assert_eq!(page.picker_selected, "auto");
    let local = page.picker_choices.iter().find(|row| row.id == "auto").unwrap();
    assert_eq!(local.title, "Spanish (existing installation)");
    assert_eq!(local.state, "Selected");
    assert_eq!(local.command(), "pick:local:auto");
    let mut rows = page.picker_choices.iter().filter(|row| row.id == "es");
    let row = rows.next().unwrap();
    assert!(rows.next().is_none());
    assert_eq!(row.title, "Español");
    assert_eq!(row.state, "2.5 MB · Download");
    assert_eq!(row.command(), "pick:download:es");

    let app = App::new(root.path().to_owned(), Vec::new(), false);
    app.set(|v| {
        v.ready = true;
        v.pack = page;
    });
    app.game_language_command("pick:local:es");
    let page = app.snapshot().pack;
    assert!(page.picker_open && !page.picker_pending && !page.working);
    assert_eq!(store.choice(), "auto");
    assert_eq!(store.active(), "legacy");
    assert!(!store.dir.join("es").exists());

    // A real managed install supersedes the older overlay, even if a stale
    // local action was previously visible. It must not be used by that action.
    let mut store = Store::open(root.path(), &store.engine)?;
    store.write_selected("off")?;
    let managed = spanish(&mut store, true);
    store.install(&managed, None)?;
    let mut page = PackPage::default();
    page.update_picker(&store, true);
    assert!(!page.picker_choices.iter().any(|row| row.id == "auto"));
    assert!(page.picker_choices.iter().any(|row| row.command() == "pick:local:es"));
    let mut store = Store::open(root.path(), &store.engine)?;
    assert!(store.choose_game_language("auto", false, &|| false, || true).is_err());
    assert_eq!(store.choice(), "off");
    Ok(())
}

#[test]
fn game_language_returns_to_legacy_spanish_offline() -> Result<()> {
    use std::sync::atomic::{AtomicUsize, Ordering};

    let _labels = TEST_LABELS.lock().unwrap();
    let (root, store) = fixture("en", true);
    assert_eq!(store.active(), "legacy");
    assert!(!store.dir.join("es").exists());

    let downloads = Arc::new(AtomicUsize::new(0));
    let app = App::new(root.path().to_owned(), Vec::new(), false);
    app.set(|v| {
        v.ready = true;
        v.installed = store.engine.clone();
        v.pack.language = "en".into();
    });
    let click = |command: &str| {
        let requests = downloads.clone();
        app.game_language_command_with_store(command, move |root, engine| {
            let mut store = Store::open(root, engine)?;
            // This transport never contacts the network, even if a regression
            // attempts to download the managed pack from a local menu item.
            store.fetch = Box::new(move |_, _, _, _| {
                requests.fetch_add(1, Ordering::Relaxed);
                anyhow::bail!("offline");
            });
            Ok(store)
        });
        let start = Instant::now();
        while app.snapshot().pack.working {
            assert!(start.elapsed() < Duration::from_secs(10), "timeout: {command}");
            std::thread::sleep(Duration::from_millis(1));
        }
        app.snapshot().pack
    };
    assert!(click("game-language").picker_open);
    assert!(!click("pick:local:off").picker_open);
    let english = Store::open(root.path(), &store.engine)?;
    assert_eq!(english.choice(), "off");
    assert_eq!(english.active(), "");

    let page = click("game-language");
    let commands = page.picker_choices.iter().map(|row| row.command()).collect::<Vec<_>>();
    assert!(commands.iter().any(|cmd| cmd == "pick:local:auto"));
    assert!(commands.iter().any(|cmd| cmd == "pick:download:es"));
    let selected = click("pick:local:auto");
    assert!(!selected.picker_open);
    let fresh = Store::open(root.path(), &store.engine)?;
    assert_eq!(fresh.choice(), "auto");
    assert_eq!(fresh.active(), "legacy");
    assert!(!fresh.dir.join("es").exists());
    let page = click("game-language");
    assert_eq!(page.picker_selected, "auto");
    assert_eq!(page.picker_choices.last().unwrap().command(), "language");
    click("close-picker");
    // Beside the question about a patch their page cannot open, so the list does not lead there.
    app.set(|v| {
        v.ready = false;
        v.phase = Phase::Awaiting(Offer::English);
    });
    let page = click("game-language");
    assert!(page.picker_open && page.picker_choices.len() > 1);
    assert!(page.picker_choices.iter().all(|row| row.command() != "language"));
    assert_eq!(downloads.load(Ordering::Relaxed), 0);
    Ok(())
}

#[test]
fn game_language_picker_keeps_action_separate_from_a_long_name() -> Result<()> {
    let (_root, mut store) = fixture("en", false);
    store.engine = "2.6.3".into();
    let name = "W".repeat(98);
    store.catalogue.packs.iter_mut().find(|pack| pack.meta.locale == "es").unwrap().meta.name = name.clone();
    let mut page = PackPage { language: "en".into(), ..Default::default() };
    page.update_picker(&store, true);
    let row = page.picker_choices.iter().find(|row| row.id == "es").unwrap();
    assert_eq!(row.title, name);
    assert_eq!(row.state, "2.5 MB · Download");
    store.language_override = Some("es".into());
    page.language = "es".into();
    page.update_picker(&store, true);
    assert!(page.picker_title.contains("Configurado por el entorno"));
    Ok(())
}

#[test]
fn the_size_of_a_pack_belongs_to_one_file() {
    for line in SIZES.lines() {
        let fields: Vec<_> = line.split(' ').collect();
        assert!(fields.len() == 3 && fields[0].len() == 64 && fields[1].parse::<u64>().is_ok(), "{line}");
    }
    let (_root, mut s) = fixture("en", false);
    s.engine = "2.8.1".into();
    s.catalogue.packs.retain(|p| p.meta.locale != "fr" || p.meta.version == "1.1.1");
    let state = |s: &Store| {
        let mut page = PackPage { language: "en".into(), ..Default::default() };
        page.update_picker(s, true);
        page.picker_choices.into_iter().find(|r| r.id == "fr").unwrap().state
    };
    assert_eq!(state(&s), "256 MB · Download");
    // A newer file of which nothing is known.
    for pack in &mut s.catalogue.packs {
        pack.sha256 = digest(b"new");
    }
    assert_eq!(state(&s), "Download");
}

/// Spanish 1.0.0 is installed, and 1.1.0 is published.
fn two_versions(s: &mut Store) -> Result<Vec<u8>> {
    let mut old = s.release("es").unwrap().clone();
    old.meta.version = "1.0.0".into();
    let first = archive(&old.meta, &[("interface.tsv", "Level\tAnterior")]);
    old.sha256 = digest(&first);
    let mut new = old.clone();
    new.meta.version = "1.1.0".into();
    let second = archive(&new.meta, &[("interface.tsv", "Level\tNivel")]);
    new.sha256 = digest(&second);
    s.catalogue.packs = vec![old, new];
    s.install(&first, None)?;
    Ok(second)
}

/// The list as it is shown, over `s`.
fn open_list(root: &TempDir, s: &Store) -> Arc<App> {
    let app = App::new(root.path().to_owned(), Vec::new(), false);
    let mut page = PackPage { language: "en".into(), picker_open: true, ..Default::default() };
    page.update_picker(s, true);
    app.set(|v| (v.ready, v.installed, v.pack) = (true, s.engine.clone(), page));
    app
}

/// Carries out a command of the list. `data` is what the server has.
fn press(app: &Arc<App>, s: &Store, command: &str, data: Option<Vec<u8>>) -> PackPage {
    let (catalogue, fixed) = (s.catalogue.clone(), s.language_override.clone());
    app.list_command_with_store(command, move |root, engine| {
        let mut store = Store::open(root, engine)?;
        (store.catalogue, store.language_override) = (catalogue, fixed);
        store.fetch = Box::new(move |_, _, _, _| data.clone().context("offline"));
        Ok(store)
    });
    let start = Instant::now();
    while app.snapshot().pack.working {
        assert!(start.elapsed() < Duration::from_secs(10), "timeout: {command}");
        std::thread::sleep(Duration::from_millis(1));
    }
    app.snapshot().pack
}

#[test]
fn the_list_updates_and_removes_packs() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut s) = fixture("en", false);
    s.language_override = None;
    let data = two_versions(&mut s)?;
    let app = open_list(&root, &s);
    let spanish = |page: &PackPage| page.picker_choices.iter().find(|row| row.id == "es").unwrap().clone();
    let row = spanish(&app.snapshot().pack);
    assert_eq!((row.command().as_str(), row.state.as_str()), ("pick:local:es", "Installed"));
    assert_eq!((row.version.as_deref(), row.update.as_deref()), (Some("1.0.0"), Some("1.1.0")));

    // Without the server the old version stays, and the reason is told below Play.
    let page = press(&app, &s, "pack:update:es", None);
    assert!(!page.picker_open && !page.picker_pending && !page.job && page.picker_coming.is_empty());
    assert!(page.picker_status.starts_with("Failed: "), "{}", page.picker_status);
    assert_eq!(s.local("es")?.meta.version, "1.0.0");

    app.game_language_command("game-language");
    let page = press(&app, &s, "pack:update:es", Some(data));
    assert_eq!(page.picker_status, "Español 1.1.0 · Installed");
    assert_eq!(s.local("es")?.meta.version, "1.1.0");
    // To update is not to choose.
    assert_eq!((s.choice().as_str(), page.picker_selected.as_str()), ("auto", "off"));
    assert!(spanish(&page).update.is_none());

    app.game_language_command("game-language");
    let changed = (true, "List changed. Please select again.".to_owned());
    for command in ["pack:update:es", "pack:remove:fr", "pack:import:6e6f2e7a6970", "pick:install:es", "pack:x"] {
        let page = press(&app, &s, command, None);
        assert!(page.picker_open && page.note == changed, "{command}: {:?}", page.note);
    }
    s.select("es")?;
    let page = press(&app, &s, "pack:remove:es", None);
    assert!(page.picker_open && !page.job);
    assert_eq!(page.note, (false, "Done".into()));
    assert_eq!((s.choice().as_str(), page.picker_name.as_str()), ("off", "English"));
    assert!(!s.dir.join("es").exists());
    let row = spanish(&page);
    assert!(row.version.is_none() && row.command() == "pick:download:es");

    // The list can be closed meanwhile. Only what went wrong is then told.
    for (data, told) in [(None, true), (Some(BUNDLED.to_vec()), false)] {
        app.set(|v| (v.pack.picker_open, v.pack.picker_status) = (true, String::new()));
        let gate = Arc::new(std::sync::Mutex::new(()));
        let held = gate.lock().unwrap();
        let wait = gate.clone();
        app.list_command_with_store("pack:refresh", move |root, engine| {
            drop(wait.lock().unwrap());
            let mut store = Store::open(root, engine)?;
            store.catalogue_url = Some("x".into());
            store.fetch = Box::new(move |_, _, _, _| data.clone().context("offline"));
            Ok(store)
        });
        assert_eq!(app.snapshot().pack.note, (false, "Checking languages…".into()));
        app.game_language_command("close-picker");
        drop(held);
        drop(app.changed.wait_while(app.state.lock().unwrap(), |v| v.pack.working).unwrap());
        let page = app.snapshot().pack;
        assert!(!page.picker_open && page.note == (told, String::new()));
        // It is not lost by a start that nobody has pressed.
        app.set(|v| v.ready = true);
        assert_eq!(app.snapshot().auto_start(), !told);
        assert_eq!(page.picker_status.starts_with("Failed: "), told, "{}", page.picker_status);
    }
    Ok(())
}

#[test]
fn the_list_installs_without_choosing_what_the_environment_has_chosen() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut s) = fixture("en", false);
    let data = spanish(&mut s, true);
    s.language_override = Some("zz".into());
    let app = open_list(&root, &s);
    let page = press(&app, &s, "pick:install:es", Some(data));
    assert_eq!(page.picker_status, format!("Español {} · Installed", s.local("es")?.meta.version));
    assert_eq!(s.choice(), "auto");
    Ok(())
}

#[test]
fn a_cancelled_update_keeps_the_installed_version() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut s) = fixture("en", false);
    s.language_override = None;
    let data = two_versions(&mut s)?;
    let app = open_list(&root, &s);
    let (pressing, catalogue) = (app.clone(), s.catalogue.clone());
    app.list_command_with_store("pack:update:es", move |root, engine| {
        let mut store = Store::open(root, engine)?;
        store.catalogue = catalogue;
        store.fetch = Box::new(move |_, _, _, _| {
            let v = pressing.snapshot();
            assert!(v.pack.picker_pending && v.pack.job && v.loading.is_some());
            assert_eq!(v.pack.picker_coming, "Español");
            pressing.game_language_command("cancel-picker");
            Ok(data.clone())
        });
        Ok(store)
    });
    drop(app.changed.wait_while(app.state.lock().unwrap(), |v| v.pack.working).unwrap());
    let v = app.snapshot();
    assert_eq!(v.pack.picker_status, "Language change cancelled");
    assert!(v.loading.is_none());
    assert_eq!(s.local("es")?.meta.version, "1.0.0");
    assert!(!names(&s.dir).iter().any(|name| name.starts_with(".stage-")));
    Ok(())
}

#[test]
fn a_zip_file_says_whether_it_can_be_installed() -> Result<()> {
    let (_root, mut s) = fixture("en", false);
    let data = spanish(&mut s, true);
    let published = s.release("es").unwrap().meta.clone();
    let mut meta = custom(&s);
    (meta.minimum, meta.maximum, meta.version) = ("2.0.0".into(), "9.0.0".into(), "1.2.0".into());
    s.install(&archive(&meta, &[("interface.tsv", "Level\tOne")]), None)?;
    let check = |meta: &Meta, text: &str| {
        put(&s.dir, "a.zip", archive(meta, &[("interface.tsv", text)]));
        s.check_zip("a.zip", "en", &|| false).0
    };
    let no = |reason: &str| ZipCheck::No(reason.into());
    let changes: [(fn(&mut Meta), _); 6] = [
        (|_| (), no("Already installed")),
        (|m| m.version = "1.1.0".into(), no("Older than installed")),
        (|m| m.version = "1.3.0".into(), ZipCheck::Fits),
        (|m| m.minimum = "2.9.0".into(), no("Needs Renaissance 2.9.0")),
        (|m| m.maximum = "2.4.0".into(), no("Too old for this version")),
        (|m| m.editions = vec!["fr".into()], no("Not for this edition")),
    ];
    for (change, expected) in changes {
        let mut meta = meta.clone();
        change(&mut meta);
        assert_eq!(check(&meta, "Level\tOne"), expected, "{meta:?}");
    }
    assert_eq!(check(&published, "Level\tOne"), no("Not the published pack"));
    // A translator tries the next text under the same number.
    assert_eq!(check(&meta, "Level\tTwo"), ZipCheck::Fits);
    put(&s.dir, "a.zip", &data);
    assert_eq!(s.check_zip("a.zip", "en", &|| false).0, ZipCheck::Fits);
    let left = s.check_zip("a.zip", "en", &|| true).1.unwrap();
    assert_eq!(left.to_string(), "cancelled");
    put(&s.dir, "a.zip", &data[..data.len() / 2]);
    assert_eq!(s.check_zip("a.zip", "en", &|| false).0, no("Not a language pack"));
    assert!(!names(&s.dir).iter().any(|name| name.starts_with(".stage-")));
    Ok(())
}

#[test]
fn a_zip_file_is_imported_from_the_list() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, mut s) = fixture("en", false);
    s.language_override = None;
    let app = open_list(&root, &s);
    let data = archive(&custom(&s), &[("interface.tsv", "Level\tLayer")]);
    put(&s.dir, "My pack.ZIP", &data[..9]);
    app.look_at_zips();
    assert!(app.snapshot().zips.files.is_empty()); // Nobody has asked for it.
    app.list_command("zip-folder");
    let hint = "Put the file in the opened folder: it appears here.";
    assert_eq!(app.snapshot().pack.note.1, hint);
    // In a test no folder opens, and the line tells where it is.
    let start = Instant::now();
    while app.snapshot().pack.note.1 == hint {
        assert!(start.elapsed() < Duration::from_secs(10));
        std::thread::sleep(Duration::from_millis(1));
    }
    assert_eq!(app.snapshot().pack.note.1, "ZIP import: place the file in modern-ui/language-packs/");

    let check = || {
        app.look_at_zips();
        app.snapshot().zips.files.iter().map(|file| file.check.clone()).collect::<Vec<_>>()
    };
    assert_eq!(check(), [ZipCheck::New]);
    put(&s.dir, "My pack.ZIP", &data); // It was still being copied.
    assert_eq!(check(), [ZipCheck::New]);
    let import = format!("pack:import:{}", hex::encode("My pack.ZIP"));
    assert!(press(&app, &s, &import, None).note.0);
    assert_eq!(check(), [ZipCheck::Fits]);
    let page = press(&app, &s, &import, None);
    assert!(page.picker_open);
    assert_eq!(page.note, (false, "Imported. Select the language to activate it.".into()));
    assert!(page.picker_choices.iter().any(|row| row.command() == "pick:local:zz"));
    assert_eq!(s.choice(), "auto");
    assert_eq!(check(), [ZipCheck::No("Already installed".into())]);
    app.game_language_command("close-picker");
    assert!(app.snapshot().zips == Zips::default());
    Ok(())
}

#[test]
fn the_list_is_prepared_before_it_is_opened() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    let (root, _) = fixture("en", false);
    let app = App::new(root.path().to_owned(), Vec::new(), false);
    app.set(|v| v.ready = true);
    app.prepare_packs();
    app.prepare_list();
    let page = app.snapshot().pack;
    assert!(!page.picker_open && !page.working && page.picker_choices.len() > 2);
    app.game_language_command_with_store("game-language", |_, _| panic!("the list is ready"));
    assert!(app.snapshot().pack.picker_open);
    // The patch and the languages change what fits.
    app.game_language_command("close-picker");
    app.prepare_packs();
    assert!(app.snapshot().pack.picker_choices.is_empty());
    Ok(())
}

#[test]
fn a_download_tells_how_much_is_there() {
    let loading = Loading::default();
    assert_eq!((loading.amount("en"), loading.percent()), (None, 0));
    loading.add(1_000_000);
    assert_eq!((loading.amount("en").as_deref(), loading.percent()), (Some("1 MB"), 0));
    loading.begin(2_800_000);
    assert_eq!(loading.amount("en"), None);
    loading.add(700_000);
    assert_eq!((loading.amount("en").as_deref(), loading.percent()), (Some("0.7 MB of 2.8 MB"), 25));
    loading.add(9_000_000);
    assert_eq!((loading.amount("fr").as_deref(), loading.percent()), (Some("2,8 Mo sur 2,8 Mo"), 100));
}

#[test]
fn a_language_comes_with_the_patch_only_if_it_will_fit() -> Result<()> {
    // English game files without the patch.
    let root = tempdir()?;
    let mut s = Store::open(root.path(), "2.8.1")?;
    s.language_override = None;
    let offered = |s: &Store, offer, system: &str| s.language_for(offer, system).map(|l| l.name);
    for (system, name) in [
        ("ru", Some("Русский")), ("uk", Some("Українська")), ("es", Some("Español")), ("fr", Some("Français")),
        ("it", Some("Italiano")), ("de", Some("Deutsch")), ("pl", Some("Polski")), ("ja", Some("日本語")),
        ("en", None), ("xx", None),
    ] {
        for offer in [Offer::English, Offer::EnglishHotfix] {
            assert_eq!(offered(&s, offer, system).as_deref(), name, "{system}");
        }
        // No pack is made for the French edition.
        assert_eq!(offered(&s, Offer::French, system), None, "{system}");
    }
    // An answer about the language is remembered, and so is one from before.
    s.write("declined-ru", b"1\n")?;
    assert!(offered(&s, Offer::English, "ru").is_none() && offered(&s, Offer::English, "uk").is_some());
    for choice in ["off", "es"] {
        s.write_selected(choice)?;
        assert_eq!(offered(&s, Offer::English, "uk"), None, "{choice}");
    }
    s.select("auto")?;
    for engine in ["2.4.0", "3.0.0"] {
        s.engine = engine.into();
        assert_eq!(offered(&s, Offer::English, "uk"), None, "{engine}");
    }
    s.engine = "2.8.1".into();
    s.language_override = Some("de".into());
    assert_eq!(offered(&s, Offer::English, "uk"), None);
    s.language_override = None;
    // It hides the patch that the launcher installs.
    put(root.path(), "Arcanum5.dat", "by hand");
    let mut s = Store::open(root.path(), "2.8.1")?;
    s.language_override = None;
    assert_eq!(offered(&s, Offer::EnglishHotfix, "uk"), None);
    assert!(s.with_patch("uk", "en").is_none());
    Ok(())
}

#[test]
fn the_first_look_for_a_language_leaves_a_choice_alone() -> Result<()> {
    let root = tempdir()?;
    for choosing in [false, true] {
        let app = App::new(root.path().to_owned(), Vec::new(), false);
        app.system.set("ru".into()).unwrap();
        app.set(|v| {
            v.installed = "2.8.1".into();
            v.pack.picker_pending = choosing;
        });
        app.look_for_patch_language(Offer::English);
        let language = app.snapshot().patch_language.map(|l| l.id);
        assert_eq!(language.as_deref(), if choosing { None } else { Some("ru") });
    }
    Ok(())
}

#[test]
fn the_list_tells_what_a_language_waits_for() -> Result<()> {
    let root = tempdir()?;
    let mut s = Store::open(root.path(), "2.8.1")?;
    s.language_override = None;
    let row = |s: &Store, id: &str| {
        let mut page = PackPage { language: "en".into(), ..Default::default() };
        page.update_picker(s, true);
        let row = page.picker_choices.into_iter().find(|r| r.id == id).unwrap();
        (row.command(), row.state)
    };
    for (edition, command, state) in [
        ("en", "pick:patch:ru", "Needs UAP 2.0.2"),
        ("fr", "pick:info:ru", "Not for this edition"),
        ("", "pick:info:ru", "Unavailable"),
    ] {
        s.edition = edition.into();
        assert_eq!(row(&s, "ru"), (command.into(), state.into()), "{edition}");
    }
    s.edition = "en".into();
    // Nobody can say for which edition a damaged pack was.
    put(root.path(), "modern-ui/language-packs/zz/pack.json", "damaged");
    assert_eq!(row(&s, "zz"), ("pick:info:zz".into(), "Invalid pack".into()));
    s.engine = "2.4.0".into();
    let (command, state) = row(&s, "ru");
    assert_eq!(command, "pick:info:ru");
    assert!(state.starts_with("Needs Renaissance 2."), "{state}");
    s.engine = "99.0.0".into();
    assert_eq!(row(&s, "ru"), ("pick:info:ru".into(), "Too old for this version".into()));
    Ok(())
}

#[test]
fn the_language_follows_its_patch() -> Result<()> {
    let _labels = TEST_LABELS.lock().unwrap();
    for there in [true, false] {
        let (root, s) = fixture("en", false);
        if there {
            s.install(&archive(&custom(&s), &[("interface.tsv", "Play\tStart")]), None)?;
        }
        let app = App::new(root.path().to_owned(), Vec::new(), false);
        assert!(!app.install_patch_language());
        app.set(|v| {
            v.installed = "2.5.0".into();
            v.phase = Phase::Current;
            v.patch = Patch::Installed("en");
            v.patch_language = Some(PatchLanguage { id: "zz".into(), name: "Test".into(), size: None, picked: None });
        });
        assert!(app.install_patch_language());
        app.set(crate::View::finish_preparation);
        let v = app.snapshot();
        assert!(v.patch_language.is_none() && !v.pack.working && !v.pack.picker_pending && !v.pack.job);
        assert_eq!(s.active(), if there { "zz" } else { "" });
        assert_eq!(v.failed(), !there);
        let lines = crate::window::status_lines(&v, "en", true, false);
        if there {
            assert_eq!(v.pack.picker_status, "Language selected");
            assert_eq!(v.pack.picker_name, "Test");
        } else {
            let retry = "The patch is installed. Choose the language again to retry.";
            assert_eq!(lines, (true, "Test could not be installed.".into(), retry.into()));
            assert!(v.pack.picker_status.is_empty() && !v.auto_start());
            assert_eq!(s.choice(), "auto");
        }
    }
    Ok(())
}

#[test]
fn matching_local_and_catalogue_rejections_show_the_hotfix_reason_once() -> Result<()> {
    let (root, mut store) = fixture("en", false);
    let bytes = spanish(&mut store, true);
    store.install(&bytes, None)?;
    put(root.path(), "modern-ui/uap-en/active/hotfix/ready", "1.1.0-en-1\n");
    let store = Store::open(root.path(), "2.6.3")?;
    let mut page = PackPage {
        language: "en".into(),
        picker_open: true,
        ..Default::default()
    };
    page.update_picker(&store, true);
    let app = App::new(root.path().to_owned(), Vec::new(), false);
    app.set(|v| {
        v.ready = true;
        v.patch = Patch::Unavailable(Reason::UnknownPatch);
        v.pack = page;
    });
    app.game_language_command("pick:patch:es");
    let reason = app.snapshot().pack.picker_status;
    assert_eq!(reason.matches("Hotfixes 1.2.0 (installed: 1.1.0)").count(), 1, "{reason}");
    Ok(())
}

#[test]
fn native_french_only_catalogue_versions_keep_a_language_page() {
    let (_root, mut s) = fixture("fr", false);
    let mut old = s.release("fr").unwrap().clone();
    old.meta.version = "1.0.0".into();
    let mut new = old.clone();
    new.meta.version = "1.1.0".into();
    // Several versions of one locale are still a single-locale catalogue.
    s.catalogue.packs = vec![old, new];
    assert_eq!(s.options().iter().filter(|o| o.id == "fr").count(), 1);
}

#[test]
fn game_language_picker_offers_one_compatible_row_per_locale() -> Result<()> {
    let (_root, mut s) = fixture("en", false);
    let mut old = s.release("es").unwrap().clone();
    old.meta.version = "1.0.4".into();
    old.meta.minimum = "2.5.0".into();
    old.asset = "arcanum-es-1.0.4.zip".into();
    let data = archive(&old.meta, &[("interface.tsv", "Play\tJugar")]);
    old.sha256 = digest(&data);
    let mut high = old.clone();
    high.meta.version = "1.1.0".into();
    high.meta.minimum = "2.8.0".into();
    high.asset = "arcanum-es-1.1.0.zip".into();
    s.catalogue.packs = vec![high, old.clone()];
    let row = |s: &Store| {
        let mut page = PackPage { language: "en".into(), ..Default::default() };
        page.update_picker(s, true);
        let rows = page.picker_choices.into_iter().filter(|r| r.id == "es").collect::<Vec<_>>();
        assert_eq!(rows.len(), 1);
        rows[0].command()
    };
    s.engine = "2.4.0".into();
    assert_eq!(row(&s), "pick:info:es");
    s.engine = "2.6.3".into();
    assert_eq!(row(&s), "pick:download:es");
    let url = format!("https://github.com/{}/releases/download/v1.0.4/{}", old.repo, old.asset);
    s.fetch = Box::new(move |requested, _, _, _| {
        assert_eq!(requested, url);
        Ok(data.clone())
    });
    s.choose_game_language("es", true, &|| false, || true)?;
    assert_eq!(s.local("es")?.meta.version, "1.0.4");
    // An update for a newer engine keeps the installed version selectable.
    s.engine = "2.8.0".into();
    assert_eq!(row(&s), "pick:local:es");
    Ok(())
}
