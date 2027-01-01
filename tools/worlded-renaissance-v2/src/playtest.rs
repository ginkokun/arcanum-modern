//! A preview owns a private installation. Only the worker touches its files.
//! Closing the session requests shutdown even during the copy or a game menu.
use crate::{
    document::Document,
    map::{self, Map},
};
mod purchase;
mod trace;
use anyhow::{bail, ensure, Context, Result};
pub use purchase::{Language, Purchase};
use std::{
    fs,
    path::Path,
    process::{Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};
pub use trace::{Event, Trace};

#[derive(Clone, Debug, Default, serde::Serialize)]
pub struct Status {
    pub phase: String,
    pub position: Option<[i32; 3]>,
    pub error: Option<String>,
    pub files: usize,
    pub purchase: Option<String>,
}
#[derive(Default)]
struct Shared {
    status: Mutex<Status>,
    bridge: Mutex<trace::Bridge>,
    stop: AtomicBool,
    preview_house: bool,
}
impl Shared {
    fn check(&self) -> Result<()> {
        ensure!(!self.stop.load(Ordering::Relaxed), "Test cancelled");
        Ok(())
    }
    fn phase(&self, s: &str) {
        self.status.lock().unwrap().phase = s.into();
    }
}

#[derive(Default)]
pub struct Player {
    worker: Option<thread::JoinHandle<()>>,
    state: Arc<Shared>,
}
impl Drop for Player {
    fn drop(&mut self) {
        self.stop();
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}
impl Player {
    pub fn status(&self) -> Status {
        self.state.status.lock().unwrap().clone()
    }
    pub fn running(&self) -> bool {
        self.worker.as_ref().is_some_and(|h| !h.is_finished())
    }
    pub fn stop(&self) {
        self.state.stop.store(true, Ordering::Relaxed);
    }
    pub fn start(
        &mut self,
        d: &Document,
        point: (i32, i32),
        character: u8,
        hour: u8,
    ) -> Result<()> {
        self.launch(d, point, character, hour, None)
    }
    pub fn purchase(
        &mut self,
        d: &Document,
        request: Purchase,
        character: u8,
        hour: u8,
    ) -> Result<()> {
        let point = request.spawn_point((d.view.x, d.view.y))?;
        self.launch(d, point, character, hour, Some(request))
    }
    fn launch(
        &mut self,
        d: &Document,
        point: (i32, i32),
        character: u8,
        hour: u8,
        request: Option<Purchase>,
    ) -> Result<()> {
        ensure!(!self.running(), "A test is already running");
        ensure!(!d.history.in_transaction(), "Finish the edit first");
        let m = d.map.as_ref().context("Open a map")?;
        ensure!(
            !d.untitled && (1..=200).contains(&m.info.id),
            "Register the map in the module before testing"
        );
        ensure!(m.inside(point.0, point.1), "Test position outside map");
        ensure!(
            (1..=8).contains(&character) && hour < 24,
            "Choose character 1–8 and hour 0–23"
        );
        ensure!(
            map::valid_name(&d.module) && !d.module.starts_with('.') && d.module.len() < 100,
            "Invalid module name"
        );
        let config = format!(
            "2\n{}\n{} {} {} {} {}\n",
            d.module, m.info.id, point.0, point.1, character, hour
        );
        let mut map = m.checkpoint();
        let module = d.module.clone();
        let root = d.root.canonicalize()?;
        self.state = Arc::new(Shared {
            preview_house: request.is_some(),
            ..Default::default()
        });
        self.state.phase("Preparing");
        let state = self.state.clone();
        self.worker = Some(thread::spawn(move || {
            let result = run(
                &root,
                &module,
                &mut map,
                &config,
                &state,
                request.map(|r| (r, point)),
            );
            let mut s = state.status.lock().unwrap();
            s.phase = "Finished".into();
            if let Err(e) = result {
                if !state.stop.load(Ordering::Relaxed) {
                    s.phase = "Failed".into();
                    s.error = Some(format!("{e:#}"));
                }
            }
        }));
        Ok(())
    }
}

fn included(parent: &str, name: &str, directory: bool) -> bool {
    if name.starts_with('.')
        || matches!(
            name,
            "save" | "saves" | "save-directory.txt" | "tigcache" | "screenshots" | "local-maps"
        )
        || name.ends_with(".log")
    {
        return false;
    }
    if parent.is_empty() {
        return if directory {
            matches!(
                name,
                "data"
                    | "modules"
                    | "modern-ui"
                    | "arcanummodern"
                    | "art"
                    | "proto"
                    | "mes"
                    | "rules"
                    | "scr"
                    | "dlg"
                    | "maps"
                    | "townmap"
                    | "worldmap"
                    | "sound"
                    | "music"
                    | "movies"
            )
        } else {
            [".dat", ".dll", ".cfg", ".ini", ".dylib"]
                .iter()
                .any(|e| name.ends_with(e))
        };
    }
    if parent == "modern-ui" && directory && name.starts_with("hd-") {
        return false;
    }
    if parent == "arcanummodern" {
        return directory
            && matches!(
                name,
                "lib" | "house" | "tutorial" | "world-updates" | "hd" | "movies" | "uap"
            );
    }
    true
}

fn copy_tree(from: &Path, to: &Path, parent: &str, state: &Shared) -> Result<()> {
    for entry in fs::read_dir(from)? {
        state.check()?;
        let e = entry?;
        let name = e.file_name();
        let lower = name.to_string_lossy().to_lowercase();
        let kind = e.file_type()?;
        if state.preview_house
            && parent == "arcanummodern"
            && matches!(lower.as_str(), "house" | "world-updates")
        {
            continue;
        }
        if !included(parent, &lower, kind.is_dir()) {
            continue;
        }
        let target = to.join(if parent.is_empty() && lower == "modules" {
            std::ffi::OsStr::new("modules")
        } else {
            &name
        });
        ensure!(
            !kind.is_symlink() && !redirected(&e.metadata()?),
            "Redirected test resource {}",
            e.path().display()
        );
        if kind.is_dir() {
            fs::create_dir_all(&target)?;
            copy_tree(&e.path(), &target, &lower, state)?;
        } else if kind.is_file() {
            fs::copy(e.path(), &target)
                .with_context(|| format!("Copying {}", e.path().display()))?;
            state.status.lock().unwrap().files += 1;
        }
    }
    Ok(())
}
#[cfg(windows)]
fn redirected(meta: &fs::Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    meta.file_attributes() & 0x400 != 0
}
#[cfg(not(windows))]
fn redirected(_meta: &fs::Metadata) -> bool {
    false
}

fn position(dir: &Path) -> Option<[i32; 3]> {
    let line = fs::read_to_string(dir.join(".worlded-position")).ok()?;
    let fields = line
        .strip_suffix('\n')?
        .split_ascii_whitespace()
        .map(str::parse::<i32>)
        .collect::<Result<Vec<_>, _>>()
        .ok()?;
    let [id, x, y] = fields.try_into().ok()?;
    (id > 0 && x >= 0 && y >= 0).then_some([id, x, y])
}
fn run(
    root: &Path,
    module: &str,
    map: &mut Map,
    config: &str,
    state: &Shared,
    purchase: Option<(Purchase, (i32, i32))>,
) -> Result<()> {
    let name = if cfg!(windows) {
        "arcanum-modern.exe"
    } else {
        "arcanum-modern"
    };
    let engine = root.join(name);
    let temp = tempfile::Builder::new()
        .prefix("worlded-preview-")
        .tempdir()?;
    let dir = temp.path();
    ensure!(
        !dir.canonicalize()?.starts_with(root),
        "Test directory must be outside the installation"
    );
    let exe = dir.join(name);
    fs::copy(&engine, &exe)
        .with_context(|| format!("Missing Renaissance engine {}", engine.display()))?;
    let bytes = fs::read(&exe)?;
    ensure!(
        !bytes.starts_with(b"#!")
            && bytes
                .windows(b"--worlded-preview".len())
                .any(|s| s == b"--worlded-preview"),
        "Install a Renaissance engine with WorldEd preview support"
    );
    let language = purchase.as_ref().and_then(|(r, _)| r.language);
    if let Some((request, point)) = purchase {
        ensure!(
            bytes
                .windows(b".worlded-purchase".len())
                .any(|s| s == b".worlded-purchase"),
            "Install a Renaissance engine with house purchase testing"
        );
        state.phase("Building listing");
        request.build(dir, point)?;
        state.status.lock().unwrap().purchase = Some("pending".into());
    }
    drop(bytes);
    state.phase("Copying");
    copy_tree(root, dir, "", state)?;
    state.check()?;
    let module_dir = dir.join("modules").join(module);
    fs::create_dir_all(module_dir.join("Save"))?;
    ensure!(
        !dir.join("modern-ui/save-directory.txt").try_exists()?,
        "External save path in test copy"
    );
    let prefs = dir.join("modern-ui");
    fs::create_dir_all(&prefs)?;
    fs::write(
        prefs.join("graphics.ini"),
        b"Mode=0\nWidth=1280\nHeight=800\nLogos=0\nIntro=0\n",
    )?;
    // Purchase tests must load the scene through the real update package only.
    if !state.preview_house && map.dirty() {
        map.save(&module_dir)?;
    }
    let maps = module_dir.join("maps").join(&map.info.name);
    let mut refresh = false;
    if maps.is_dir() {
        for entry in fs::read_dir(maps)? {
            let name = entry?.file_name().to_string_lossy().to_lowercase();
            ensure!(
                !name.ends_with(".sec.del"),
                "Testing reset sectors requires repacking the module"
            );
            if name.ends_with(".mob") || name.ends_with(".del") {
                refresh = true;
            }
        }
    }
    if refresh {
        fs::write(dir.join(".worlded-mobiles"), [])?;
    }
    fs::write(dir.join(".worlded-playtest"), config)?;
    state.check()?;
    state.phase("Starting");
    let mut launch = Command::new(exe);
    if let Some(lang) = language {
        launch.env("ARCANUM_HOUSE_LANGUAGE", lang.code());
    }
    #[cfg(target_os = "linux")]
    if std::env::var_os("DISPLAY").is_some() {
        launch.env("SDL_VIDEO_DRIVER", "x11");
    }
    launch
        .current_dir(dir)
        .arg("--worlded-preview")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    let mut child = launch.spawn().context("Starting Renaissance")?;
    let mut stopping = None;
    let mut entered = false;
    let start = Instant::now();
    loop {
        state.bridge.lock().unwrap().exchange(dir);
        if state.preview_house {
            if let Ok(receipt) = fs::read_to_string(dir.join(".worlded-receipt")) {
                if let Some(result) = receipt.strip_suffix('\n') {
                    state.status.lock().unwrap().purchase = Some(result.into());
                }
            }
        }
        if let Some(p) = position(dir) {
            let mut s = state.status.lock().unwrap();
            s.position = Some(p);
            if !entered {
                s.phase = "Playing".into();
                entered = true;
            }
        }
        if let Some(result) = child.try_wait()? {
            ensure!(
                entered && result.success(),
                "Renaissance exited before finishing the test ({result})"
            );
            return Ok(());
        }
        if stopping.is_none()
            && (state.stop.load(Ordering::Relaxed)
                || !entered && start.elapsed() > Duration::from_secs(120))
        {
            state.phase("Stopping");
            let _ = fs::write(dir.join(".worlded-stop"), []);
            stopping = Some(Instant::now());
        }
        if stopping.is_some_and(|t| t.elapsed() > Duration::from_secs(3)) {
            let _ = child.kill();
            child.wait()?;
            bail!("Timed out waiting for Renaissance");
        }
        thread::sleep(Duration::from_millis(100));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn purchase_copy_keeps_only_test_listing_and_its_own_registry() -> Result<()> {
        let src = tempfile::tempdir()?;
        let dst = tempfile::tempdir()?;
        let state = Shared {
            preview_house: true,
            ..Default::default()
        };
        for file in [
            "ArcanumModern/house/base/house/catalog.mes",
            "ArcanumModern/world-updates/bundled.mes",
            "ArcanumModern/lib/game.dll",
        ] {
            let at = src.path().join(file);
            fs::create_dir_all(at.parent().unwrap())?;
            fs::write(&at, b"original")?;
            if !file.contains("/lib/") {
                let draft = dst.path().join(file);
                fs::create_dir_all(draft.parent().unwrap())?;
                fs::write(draft, b"draft")?;
            }
        }
        copy_tree(src.path(), dst.path(), "", &state)?;
        for (path, expected) in [
            ("house/base/house/catalog.mes", "draft"),
            ("world-updates/bundled.mes", "draft"),
            ("lib/game.dll", "original"),
        ] {
            assert_eq!(
                fs::read_to_string(dst.path().join("ArcanumModern").join(path))?,
                expected
            );
        }
        Ok(())
    }
    #[test]
    fn copies_are_independent_and_never_redirect_saves() -> Result<()> {
        let src = tempfile::tempdir()?;
        let dst = tempfile::tempdir()?;
        for file in [
            "modules/Arcanum/SaVe/Current/slot",
            "modern-ui/SAVE-directory.TXT",
            "modules/Arcanum/maps/editor.map",
            "ArcanumModern/debug.log",
            "data/scr/file.scr",
            "Arcanum.dat",
        ] {
            let p = src.path().join(file);
            fs::create_dir_all(p.parent().unwrap())?;
            fs::write(p, b"original")?;
        }
        let state = Shared::default();
        copy_tree(src.path(), dst.path(), "", &state)?;
        assert_eq!(state.status.lock().unwrap().files, 3);
        assert!(!dst.path().join("modules/Arcanum/SaVe").exists());
        assert!(!dst.path().join("modern-ui/SAVE-directory.TXT").exists());
        fs::write(dst.path().join("Arcanum.dat"), b"edited")?;
        assert_eq!(fs::read(src.path().join("Arcanum.dat"))?, b"original");
        for (sample, expected) in [
            ("1 3 4", None),
            ("1 3 4\n", Some([1, 3, 4])),
            ("1 -2 0\n", None),
        ] {
            fs::write(dst.path().join(".worlded-position"), sample)?;
            assert_eq!(position(dst.path()), expected);
        }
        state.stop.store(true, Ordering::Relaxed);
        assert!(copy_tree(src.path(), dst.path(), "", &state).is_err());
        Ok(())
    }
}
