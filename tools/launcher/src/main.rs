#![cfg_attr(all(windows, not(test)), windows_subsystem = "windows")]

use desktop_fs::{mkdir, private_file, write_private};
use renaissance_desktop::{
    desktop_fs,
    uap_protocol::{Mode, Offer},
};

mod hd_offer;
use hd_offer::HdState;
mod install;
mod notes;
use notes::{history_text, release_text, Notes};
mod packs;
mod platform;
mod preparation;
use preparation::Patch;
mod process_log;
mod source;
mod text;
mod ui;
mod update;
mod window;

use anyhow::{ensure, Result};
use install::*;
use platform::game_running;
use serde::{Deserialize, Serialize};
use std::fmt::Display;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Condvar, Mutex,
};
use std::thread;
use std::time::{Duration, Instant};
use text::localized;
use update::*;

const BUILD_VERSION: &str = env!("RENAISSANCE_VERSION");
const LAUNCHER: &str = if cfg!(windows) {
    "renaissance-launcher.exe"
} else {
    "renaissance-launcher"
};
const GAME: &str = if cfg!(windows) {
    "arcanum-modern.exe"
} else if cfg!(target_os = "macos") {
    "Arcanum Modern.app/Contents/MacOS/Arcanum Community Edition"
} else {
    "arcanum-modern"
};
const PLAY: &str = if cfg!(windows) {
    "Play Arcanum Renaissance.bat"
} else if cfg!(target_os = "macos") {
    "Play Arcanum Renaissance.command"
} else {
    "Play Arcanum Renaissance.sh"
};
const TARGET: &str = if cfg!(windows) {
    "windows-x86_64"
} else if cfg!(target_os = "macos") {
    if cfg!(target_arch = "x86_64") {
        "macos-x86_64"
    } else {
        "macos-arm64"
    }
} else {
    "linux-x86_64"
};

fn main() {
    if let Err(e) = platform::run() {
        eprintln!("{e:#}");
    }
}

fn has_game_archive(root: &Path) -> bool {
    root.read_dir()
        .into_iter()
        .flatten()
        .flatten()
        .any(|entry| {
            entry.file_name().eq_ignore_ascii_case("arcanum1.dat") && entry.path().is_file()
        })
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
struct Preferences {
    language: String,
    auto_play: bool,
}
impl Default for Preferences {
    fn default() -> Self {
        Self {
            language: platform::system_language(),
            auto_play: false,
        }
    }
}
fn load_preferences(root: &Path) -> Preferences {
    let mut p: Preferences = fs::read(root.join("modern-ui/launcher.json"))
        .ok()
        .and_then(|b| serde_json::from_slice(&b).ok())
        .unwrap_or_default();
    if !matches!(p.language.as_str(), "fr" | "es") {
        p.language = "en".into();
    }
    p
}
fn save_preferences(root: &Path, p: &Preferences) {
    if let Ok(bytes) = serde_json::to_vec(p) {
        let _ = write_private(&root.join("modern-ui/launcher.json"), bytes);
    }
}

const DRAFT: &str = "modern-ui/feedback-draft.txt";
/// What was written for the developer and not sent yet. Never an email address.
fn load_draft(root: &Path) -> String {
    let text = fs::read(root.join(DRAFT)).ok().and_then(|bytes| String::from_utf8(bytes).ok());
    text.filter(|text| text.len() <= 8000 && !text.contains('\0')).unwrap_or_default()
}
fn save_draft(root: &Path, text: &str) {
    let path = root.join(DRAFT);
    if text.trim().is_empty() {
        let _ = fs::remove_file(path);
    } else {
        let _ = write_private(&path, text);
    }
}

/// The UI and worker share a single transition for each UAP offer.
/// RestartPending belongs to the old process, Updated to its successor.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
enum Phase {
    #[default]
    Checking,
    Downloading,
    Verifying,
    Installing,
    RestartPending,
    Updated,
    Current,
    Skipped,
    Offline,
    UpdateFailed,
    GameRunning,
    RecoveryFailed,
    Probing,
    Awaiting(Offer),
    Preparing(Mode),
    PreparationFailed,
    OfferFrenchPack,
    FrenchPackChoice(bool),
    FrenchPackFailed,
    // Only in what an older window is shown, see `View::one_by_one`.
    OfferHd,
    HdDownload,
    HdFailed(i32),
}

#[derive(Clone, Debug, PartialEq)]
enum PackUpdate {
    Checking,
    Downloading(String),
    Installing(String),
    Failed(String),
    /// It was to come with the patch, which is there.
    NotInstalled(String),
}

impl Phase {
    fn has_offer(self) -> bool {
        self.offer().is_some() || matches!(self, Self::OfferFrenchPack | Self::OfferHd)
    }

    fn preparation_failed(self) -> bool {
        matches!(self, Self::PreparationFailed | Self::FrenchPackFailed | Self::HdFailed(_))
    }

    fn offer(self) -> Option<Offer> {
        if let Self::Awaiting(offer) = self {
            Some(offer)
        } else {
            None
        }
    }

    fn fatal(self) -> bool {
        matches!(self, Self::GameRunning | Self::RecoveryFailed)
    }

    /// The launcher is busy with its own version, and everything else comes after it.
    fn updating(self) -> bool {
        matches!(
            self,
            Self::Checking | Self::Downloading | Self::Verifying | Self::Installing | Self::RestartPending
        )
    }
}

#[derive(Clone, Default, Debug, PartialEq)]
struct View {
    pack: packs::PackPage,
    pack_update: Option<PackUpdate>,
    phase: Phase,
    percent: i32,
    tag: String,
    notes: Arc<Notes>,
    installed: String,
    ready: bool,
    stage: String,
    /// What is known about the patch beside its phases.
    patch: Patch,
    /// The language that comes with it.
    patch_language: Option<packs::PatchLanguage>,
    /// The game was started, by Play or by the countdown: no question comes before it.
    leaving: bool,
    /// Play was pressed while the game is open. It has answered and stopped nothing.
    game_open: bool,
    /// The start is repeated, once the HD files have paused.
    start_again: bool,
    /// The patch whose installation began last, and what the launcher told before it.
    tried_patch: Option<Offer>,
    tried_language: Option<packs::PatchLanguage>,
    before_patch: Phase,
    hd: Option<hd_offer::HdOffer>,
    hd_state: HdState,
    /// The pack that is downloaded at this moment.
    loading: Option<packs::Loading>,
    zips: packs::Zips,
    /// The helper downloads HD files at this moment.
    hd_running: bool,
    /// The player has opened the page of the improvements.
    hd_opened: bool,
}

struct App {
    source: std::sync::OnceLock<source::Source>,
    root: PathBuf,
    args: Vec<String>,
    resume: Option<String>,
    preview: bool,
    language: String,
    /// The display in pixels, once the window has told it.
    screen: std::sync::OnceLock<(u32, u32)>,
    /// The language of the system.
    system: std::sync::OnceLock<String>,
    state: Mutex<View>,
    cancel_update: AtomicBool,
    language_selection: std::sync::atomic::AtomicU8,
    shutdown: AtomicBool,
    changed: Condvar,
    #[cfg(test)]
    responses: std::collections::HashMap<String, Vec<u8>>,
}

// Tests that publish a translation catalogue share this process-wide state.
#[cfg(test)]
static TEST_LABELS: Mutex<()> = Mutex::new(());

impl App {
    fn new(root: PathBuf, mut args: Vec<String>, preview: bool) -> Arc<Self> {
        let resume = if args.len() >= 3 && args[0] == "--launcher-updated" && args[2] == "--" {
            let tag = args[1].clone();
            args.drain(..3);
            Some(tag)
        } else {
            None
        };
        let language = load_preferences(&root).language;
        let mut v = View {
            installed: BUILD_VERSION.into(),
            ..Default::default()
        };
        if preview {
            v.phase = Phase::Downloading;
            v.percent = 64;
            v.tag = "v2.2.1".into();
            v.notes = history_text(&[
                Release::preview(&v.tag, "Feedbacks et historique des cinq dernières versions.".into()),
                Release::preview("v2.2.0", "## Arcanum Renaissance\n\n### Character creation\n- Import a custom portrait, crop it and convert it in game.\n- Create backgrounds with native effects and advanced editing.\n\n### Improvements\n- Various bug fixes not covered by UAP.\n\nRelease notes are displayed in their published language.\n\n### Compatibility\nYour saves, settings and custom content are preserved.\n\n### Installation\nBoth the setup and the ZIP include the Renaissance launcher.\n\n### Credits\nBased on Arcanum Community Edition.".into())
            ]).into();
        } else {
            if let Some(version) = installed_version(&root) {
                v.installed = version;
            }
            let history = load_history(&root);
            if let Some(first) = history.first() {
                v.tag = first.tag_name.clone();
                v.notes = history_text(&history).into();
            } else if let Some(r) = cached_release(&root) {
                v.tag = r.tag_name;
                v.notes = release_text(&r.body).into();
            }
        }
        Arc::new(Self {
            source: Default::default(),
            root,
            args,
            resume,
            preview,
            language,
            screen: Default::default(),
            system: Default::default(),
            state: Mutex::new(v),
            cancel_update: AtomicBool::new(false),
            language_selection: 0.into(),
            shutdown: AtomicBool::new(false),
            changed: Condvar::new(),
            #[cfg(test)]
            responses: Default::default(),
        })
    }
    fn snapshot(&self) -> View {
        self.state.lock().unwrap().clone()
    }
    fn set(&self, f: impl FnOnce(&mut View)) {
        f(&mut self.state.lock().unwrap());
        self.changed.notify_all();
    }
    fn set_phase(&self, phase: Phase) {
        self.set(|v| v.phase = phase);
    }
    fn phase(&self) -> Phase {
        self.state.lock().unwrap().phase
    }
    fn log(&self, msg: impl Display) {
        let now = time::OffsetDateTime::now_utc()
            .format(&time::format_description::well_known::Rfc3339)
            .unwrap_or_default();
        let _ = writeln!(
            process_log::ProcessLog::new(&self.root, "launcher.log"),
            "{now} {msg}"
        );
    }
    fn record(&self, e: impl Display) {
        self.log(format_args!("{e:#}"));
    }
    fn cancel(&self) {
        self.set(|_| self.cancel_update.store(true, Ordering::Release));
    }
    fn cancelled(&self) -> bool {
        self.cancel_update.load(Ordering::Acquire)
    }
    fn stopped(&self) -> bool {
        self.shutdown.load(Ordering::Acquire)
    }
    fn stop(&self) {
        self.cancel();
        let _guard = self.state.lock().unwrap();
        self.shutdown.store(true, Ordering::Release);
        self.changed.notify_all();
    }

    fn run(self: &Arc<Self>) {
        self.update();
        // Also before a restart: another pass would find nothing new, and the restart would be lost.
        self.set(|v| v.start_again = false);
        if self.phase() == Phase::RestartPending {
            return;
        }
        if !self.phase().fatal() && !self.stopped() {
            self.look_for_hd(false);
            let patch = self.prepare_uap();
            self.prepare_rest(patch);
        }
        self.finish_preparation();
    }

    /// The languages depend on the patch, so they come after it. `patch`: it was installed now.
    fn prepare_rest(&self, patch: Result<bool>) {
        let installed = patch.unwrap_or_else(|e| {
            self.record(e);
            self.set_phase(Phase::PreparationFailed);
            false
        });
        if !self.stopped() && !(installed && self.install_patch_language()) {
            self.prepare_packs();
        }
    }

    fn finish_preparation(self: &Arc<Self>) {
        self.set(View::finish_preparation);
        if self.snapshot().pack.open {
            self.pack_command("open");
        }
        self.prepare_list();
    }

    fn run_launcher(self: &Arc<Self>, p: Preferences) -> Result<()> {
        if self.preview {
            return ui::show_launcher(self, p);
        }
        let shown = thread::scope(|scope| {
            let worker = scope.spawn(|| {
                self.run();
                self.serve_patch();
            });
            let hd = scope.spawn(|| self.serve_hd());
            let zips = scope.spawn(|| self.serve_zips());
            let shown = ui::show_launcher(self, p);
            self.stop();
            let (worker, hd, zips) = (worker.join(), hd.join(), zips.join());
            worker
                .and(hd)
                .and(zips)
                .map(|()| shown)
                .map_err(|_| anyhow::anyhow!("launcher worker failed"))
        })?;
        let v = self.snapshot();
        if v.phase != Phase::RestartPending {
            return shown;
        }
        if let Err(e) = shown {
            self.record(e);
        }
        let mut args = vec![
            "--launcher-updated".into(),
            v.installed.clone(),
            "--".into(),
        ];
        args.extend_from_slice(&self.args);
        platform::restart_launcher(&self.root, &args)
            .inspect_err(|e| self.log(format!("restart failed version={}: {e}", v.installed)))
    }

    fn launch(&self) -> Result<()> {
        if self.preview {
            return Ok(());
        }
        // Nobody waits for the check of a ZIP file any more.
        self.set(|v| v.zips = Default::default());
        ensure!(
            !game_running(&self.root),
            "Arcanum Renaissance is already running"
        );
        let mut args = vec!["--renaissance-launcher".into()];
        if self.args.is_empty() {
            args.push("-geometry=1280x720".into());
        } else {
            args.extend_from_slice(&self.args);
        }
        platform::run_game(&self.root, &args)
    }
}
