//! "Improve graphics?" before the game starts. The helper downloads, as in the game, and
//! its agreement and the game's settings are shared, so that nobody is asked twice.
//! What the launcher does not finish, the game continues.
use crate::window::{sentences, Card, Lines};
use crate::*;
use std::process::{Child, Command, Stdio};

const HELPER: &str = if cfg!(windows) {
    "ArcanumModern/hd/hd-media-helper.exe"
} else {
    "ArcanumModern/hd/hd-media-helper"
};
const PROGRESS: &str = "modern-ui/hd-media/progress";
/// The helper and the game keep the same reserve.
const SPACE_MARGIN: u64 = 64 << 20;
/// A source that answers too slowly must not hold back the start of the game.
const STATUS_LIMIT: Duration = Duration::from_secs(if cfg!(test) { 2 } else { 10 });
/// As in the game: a size suits a screen that its 2:1 picture fills without enlargement.
const SIZES: [(&str, u32, u32); 3] = [
    ("800", 1600, 800),
    ("1080", 2160, 1080),
    ("1440", 2880, 1440),
];
/// In the order of the download.
const PICTURES: [&str; 2] = ["portraits", "slides"];
const NO_SPACE: i32 = 4;
const UNAVAILABLE: i32 = 5;
const DAMAGED: i32 = 6;
const UNSAFE_DRIVE: i32 = 8;
const OVERLOADED: i32 = 9;
/// Bits of `HdMoviesOffered`: one for each size, then the pictures.
const PICTURES_OFFERED: u32 = 1 << SIZES.len();

#[derive(Deserialize)]
struct Status {
    source: String,
    free: u64,
    wanted: Vec<String>,
    presets: Vec<Part>,
    #[serde(default)]
    components: std::collections::BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct Part {
    preset: String,
    files: u64,
    needed: u64,
    removable: u64,
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct HdOffer {
    free: u64,
    /// What each kind of picture takes, in the order of the download.
    pictures: Vec<(&'static str, u64)>,
    /// The movie sizes that can be chosen, with an index into `SIZES`.
    sizes: Vec<(usize, u64)>,
    /// An index into `SIZES`, or none for no movies.
    chosen: Option<usize>,
    suggested: Option<usize>,
    /// Bits for `HdMoviesOffered` once this offer is answered.
    asked: u32,
    /// The space that was missing for the movies when they were left out.
    left_out: u64,
    done: u64,
}

fn screen_size(width: u32, height: u32) -> usize {
    SIZES
        .iter()
        .position(|s| s.1 >= width || s.2 >= height)
        .unwrap_or(SIZES.len() - 1)
}

impl HdOffer {
    /// None, if there is nothing that fits, or something is there already: then the game,
    /// which can also continue, replace and remove, asks what is left to ask.
    fn new(status: &Status, screen: (u32, u32)) -> Option<Self> {
        if status.source != "ready" || !status.untouched() {
            return None;
        }
        let ready = |component: &str| status.components.get(component).is_some_and(|s| s == "ready");
        let needed = |name: &str| {
            status.presets.iter().find(|p| p.preset == name).map_or(0, |p| p.needed)
        };
        let pictures: Vec<_> = PICTURES
            .into_iter()
            .filter(|name| ready(name))
            .map(|name| (name, needed(name)))
            .filter(|p| p.1 > 0)
            .collect();
        let mut offer = Self { free: status.free, pictures, ..Self::default() };
        if !offer.pictures.is_empty() && offer.missing() > 0 {
            return None;
        }
        let screen = screen_size(screen.0, screen.1);
        if ready("movies") {
            // Without pictures, movies that do not fit would leave nothing to install.
            offer.sizes = (0..SIZES.len())
                .map(|i| (i, needed(SIZES[i].0)))
                .filter(|s| s.1 > 0 && (!offer.pictures.is_empty() || s.1 + SPACE_MARGIN <= offer.free))
                .collect();
            let larger = offer.sizes.iter().find(|s| s.0 >= screen);
            offer.suggested = larger.or(offer.sizes.last()).map(|s| s.0);
            offer.chosen = offer.suggested;
            offer.asked = (2 << screen) - 1;
        }
        if PICTURES.into_iter().all(|name| status.components.get(name).is_none_or(|s| s != "offline" && s != "busy")) {
            offer.asked |= PICTURES_OFFERED;
        }
        (offer.total() > 0).then_some(offer)
    }

    fn movies(&self) -> u64 {
        self.sizes.iter().find(|s| Some(s.0) == self.chosen).map_or(0, |s| s.1)
    }

    fn total(&self) -> u64 {
        self.pictures.iter().map(|p| p.1).sum::<u64>() + self.movies()
    }

    fn missing(&self) -> u64 {
        (self.total() + SPACE_MARGIN).saturating_sub(self.free)
    }

    pub fn has_sizes(&self) -> bool {
        !self.sizes.is_empty()
    }

    /// Rows for the launcher's list: command, title and state.
    pub fn rows(&self, language: &str) -> String {
        let row = |name: &str, chosen: bool, title: String, state: String| {
            format!("pick:local:movies-{name}\t{}{title}\t{state}", if chosen { "* " } else { "" })
        };
        let mut rows: Vec<_> = self
            .sizes
            .iter()
            .map(|&(i, bytes)| {
                row(SIZES[i].0, self.chosen == Some(i), movies_title(language, i), size(language, bytes))
            })
            .collect();
        let none = localized(language, "Sans vidéos", "Without movies");
        rows.push(row("none", self.chosen.is_none(), none, "-".into()));
        rows.join("\n")
    }

    fn choose(&mut self, name: &str) {
        let known = self.sizes.iter().map(|s| s.0).find(|&i| SIZES[i].0 == name);
        if known.is_some() || (name == "none" && !self.pictures.is_empty()) {
            self.chosen = known;
        }
    }

    /// What is installed, and what keeps its original graphics.
    fn contents(&self, language: &str) -> [String; 2] {
        let tr = |fr: &str, en: &str| localized(language, fr, en);
        let mut names = Vec::new();
        if self.movies() > 0 {
            names.push(tr("vidéos", "movies"));
        }
        for (name, _) in &self.pictures {
            names.push(match *name {
                "portraits" => tr("portraits", "portraits"),
                _ => tr("illustrations de l’histoire", "story slides"),
            });
        }
        [
            tr("En HD : %s.", "In HD: %s.").replacen("%s", &names.join(", "), 1),
            tr(
                "Les lieux que vous parcourez gardent leurs graphismes d’origine.",
                "The places you walk through keep their original graphics.",
            ),
        ]
    }

    /// The movies that do not fit are left out.
    fn shortage(&self, language: &str) -> Option<String> {
        let missing = self.missing().max(self.left_out);
        (missing > 0).then(|| {
            localized(
                language,
                "Il manque %s pour les vidéos. Les images seront installées dès maintenant.",
                "The movies need %s more space. The pictures will be installed now.",
            )
            .replacen("%s", &size(language, missing), 1)
        })
    }

    /// The card of this offer, and below its text the movie sizes.
    pub fn show(&self, language: &str, asking: bool, out: &mut Lines) {
        let tr = |fr: &str, en: &str| localized(language, fr, en);
        let mut card = Card {
            kind: if asking { "ask" } else { "busy" },
            title: title(language),
            size: size(language, self.total()),
            text: self.contents(language).join(" "),
            ..Default::default()
        };
        if !asking {
            if let Some(i) = self.chosen {
                card.note = format!("{} · {}", SIZES[i].0, size(language, self.movies()));
            }
            card.text.extend(self.shortage(language).map(|text| format!("\n{text}")));
            out.add_card("hd", &card);
            return;
        }
        card.note = tr("%s libres", "%s free").replacen("%s", &size(language, self.free), 1);
        card.button = tr("Installer", "Install");
        out.add_card("hd", &card);
        let Some(suggested) = self.suggested else {
            return;
        };
        let shortage = self.shortage(language);
        let suits = tr("Taille des vidéos, %s convient ici :", "Movie size, %s suits this screen:");
        let label = match &shortage {
            Some(text) => {
                let (first, second) = sentences(text);
                format!("{first}\n{second}").trim_end().into()
            }
            None => suits.replacen("%s", SIZES[suggested].0, 1),
        };
        let flag = |on: bool| if on { "1" } else { "0" };
        let fits = |bytes: u64| self.total() - self.movies() + bytes + SPACE_MARGIN <= self.free;
        out.add("movies", &[flag(shortage.is_some()), &label, flag(!self.sizes.iter().all(|s| fits(s.1)))]);
        let mut add = |name: &str, title: &str, bytes: &str, chosen: bool| {
            out.add("movie", &[&format!("pick:local:movies-{name}"), title, bytes, flag(chosen)]);
        };
        for &(i, bytes) in &self.sizes {
            add(SIZES[i].0, SIZES[i].0, &size(language, bytes), self.chosen == Some(i));
        }
        if !self.pictures.is_empty() {
            add("none", &tr("Sans", "None"), "–", self.chosen.is_none());
        }
    }

    fn describe(&self, language: &str, asking: bool) -> String {
        let tr = |fr: &str, en: &str| localized(language, fr, en);
        let mut lines = self.contents(language).to_vec();
        if let Some(i) = self.chosen {
            let mut line = format!("{}  ·  {}", movies_title(language, i), size(language, self.movies()));
            if self.chosen == self.suggested {
                let suits = tr("Téléchargement. %s convient à cet écran", "Download. %s suits this screen");
                line = format!("{line}  ·  {}", suits.replacen("%s", SIZES[i].0, 1));
            }
            lines.push(line);
        }
        lines.push(
            tr("Total : %s  ·  Libre : %s", "Total %s  ·  Free %s")
                .replacen("%s", &size(language, self.total()), 1)
                .replacen("%s", &size(language, self.free), 1),
        );
        lines.extend(self.shortage(language));
        lines.push(if asking {
            tr(
                "Si vous continuez sans installer, la question ne sera plus posée. Vous pourrez télécharger plus tard dans Options > Graphismes.",
                "If you continue without installing, you will not be asked again. You can download later in Options > Graphics.",
            )
        } else {
            tr(
                "Vous pouvez jouer : le téléchargement continue en arrière-plan.",
                "You can play now: the download continues in the background.",
            )
        });
        lines.join("\n")
    }

    /// Bytes so far. Each part is counted from its own beginning.
    fn progress(&self, line: &str) -> Option<u64> {
        let fields: Vec<_> = line.split_whitespace().collect();
        let ["download", preset, done, _] = fields[..] else {
            return None;
        };
        let done: u64 = done.parse().ok()?;
        let before = self.pictures.iter().take_while(|p| p.0 != preset).map(|p| p.1).sum::<u64>();
        Some((before + done).min(self.total()))
    }

    pub fn percent(&self) -> i32 {
        (self.done.saturating_mul(100) / self.total().max(1)) as i32
    }
}

impl Status {
    /// Nothing agreed to and nothing installed yet.
    fn untouched(&self) -> bool {
        self.wanted.is_empty() && self.presets.iter().all(|p| p.removable == 0 && (p.files == 0 || p.needed > 0))
    }
}

fn movies_title(language: &str, i: usize) -> String {
    localized(language, "Vidéos %s", "Movies %s").replacen("%s", SIZES[i].0, 1)
}

/// The same rounding as in the game.
fn size(language: &str, bytes: u64) -> String {
    let tenths = (bytes + 50_000_000) / 100_000_000;
    if tenths < 10 {
        localized(language, "%u Mo", "%u MB").replacen("%u", &bytes.div_ceil(1_000_000).to_string(), 1)
    } else {
        localized(language, "%u,%u Go", "%u.%u GB")
            .replacen("%u", &(tenths / 10).to_string(), 1)
            .replacen("%u", &(tenths % 10).to_string(), 1)
    }
}

fn failure(language: &str, code: i32) -> String {
    let (fr, en) = match code {
        NO_SPACE => ("Espace disque insuffisant.", "Not enough disk space."),
        UNAVAILABLE => (
            "Pas de connexion. La partie téléchargée est conservée.",
            "No connection. The downloaded part is kept.",
        ),
        OVERLOADED => ("Forte demande, réessayez plus tard", "High demand, try again later"),
        DAMAGED => ("Le fichier téléchargé est endommagé.", "The downloaded file is damaged."),
        UNSAFE_DRIVE => (
            "Ce type de disque ne permet pas d’installer les fichiers HD sans risque.",
            "HD files cannot be installed safely on this type of drive.",
        ),
        _ => ("La préparation n’a pas pu se terminer.", "Preparation could not be completed."),
    };
    localized(language, fr, en)
}

fn title(language: &str) -> String {
    localized(language, "Vidéos et images HD", "HD movies and pictures")
}

/// The card of the window about HD files.
pub fn show(view: &View, language: &str, out: &mut Lines) {
    let card = match (view.phase, &view.hd) {
        (Phase::OfferHd, Some(offer)) => return offer.show(language, true, out),
        (Phase::HdChoice(true), Some(offer)) => return offer.show(language, false, out),
        (Phase::HdFailed(_), _) => Card { kind: "failed", text: notes(view, language).unwrap_or_default(), ..Default::default() },
        _ => Card {
            kind: "quiet",
            text: localized(
                language,
                "À installer ou à modifier dans le jeu : Options > Graphismes.",
                "Install or change them in the game: Options > Graphics.",
            ),
            ..Default::default()
        },
    };
    out.add_card("hd", &Card { title: title(language), ..card });
}

/// Heading and text for a phase about HD files.
pub fn notes(view: &View, language: &str) -> Option<String> {
    let offer = view.hd.as_ref();
    match view.phase {
        Phase::OfferHd => offer.map(|o| o.describe(language, true)),
        Phase::HdChoice(true) => offer.map(|o| o.describe(language, false)),
        // Trying again would end the same way.
        Phase::HdFailed(UNSAFE_DRIVE) => Some(failure(language, UNSAFE_DRIVE)),
        Phase::HdFailed(code) => Some(format!(
            "{}\n\n{}",
            failure(language, code),
            localized(
                language,
                "Vous pouvez jouer. Pour reprendre le téléchargement, ouvrez Options > Graphismes.",
                "You can play. To continue the download, open Options > Graphics.",
            )
        )),
        _ => None,
    }
}

pub fn status(view: &View, language: &str) -> String {
    match (view.phase, &view.hd) {
        (Phase::HdFailed(code), _) => failure(language, code),
        (_, Some(offer)) => {
            let label = localized(language, "Téléchargement", "Downloading");
            let amount = localized(language, "%s sur %s", "%s of %s")
                .replacen("%s", &size(language, offer.done), 1)
                .replacen("%s", &size(language, offer.total()), 1);
            format!("{label}  ·  {amount}")
        }
        _ => String::new(),
    }
}

/// "Originals only" in the options of the game.
fn originals_only(root: &Path) -> bool {
    fs::read_to_string(root.join("modern-ui/media.ini"))
        .is_ok_and(|text| text.lines().any(|line| line == "ReplacementMedia=off"))
}

fn setting(root: &Path, key: &str) -> Option<u32> {
    // The game's names of encodings and languages need not be UTF-8.
    let text = fs::read(root.join("modern-ui/settings.ini")).ok()?;
    String::from_utf8_lossy(&text)
        .lines()
        .filter_map(|line| line.strip_prefix(key)?.strip_prefix('=')?.trim().parse().ok())
        .next_back()
}

/// Changes one of the game's settings and leaves every other byte as it is.
fn set_setting(root: &Path, key: &str, value: u32) -> Result<()> {
    let path = root.join("modern-ui/settings.ini");
    let old = match fs::read(&path) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Vec::new(),
        other => other?,
    };
    let prefix = format!("{key}=");
    let mut new: Vec<u8> = old
        .split_inclusive(|b| *b == b'\n')
        .filter(|line| !line.starts_with(prefix.as_bytes()))
        .flatten()
        .copied()
        .collect();
    if new.last().is_some_and(|b| *b != b'\n') {
        new.push(b'\n');
    }
    new.extend_from_slice(format!("{prefix}{value}\n").as_bytes());
    let stage = root.join("modern-ui/settings.ini.tmp");
    write_private(&stage, new)?;
    fs::rename(&stage, &path)?;
    Ok(())
}

impl App {
    pub fn set_screen(&self, width: u32, height: u32) {
        if width > 0 && height > 0 {
            let _ = self.screen.set((width, height));
        }
    }

    pub fn choose_movies(&self, name: &str) {
        self.set(|v| {
            if v.phase == Phase::OfferHd {
                if let Some(offer) = &mut v.hd {
                    offer.choose(name);
                }
            }
        });
    }

    /// After everything else, because the languages also translate this offer.
    pub fn prepare_hd(&self) -> Result<()> {
        let hurry = || self.stopped() || self.cancelled();
        if hurry() || self.phase().fatal() || self.phase().preparation_failed() || !self.root.join(HELPER).is_file() {
            return Ok(());
        }
        if setting(&self.root, "SkipHdOffer") == Some(1)
            || originals_only(&self.root)
            || game_running(&self.root)
        {
            return Ok(());
        }
        // Without the network first: usually there is nothing to ask.
        match self.hd_status(false)? {
            Some(status) if status.source != "none" && status.untouched() => {}
            _ => return Ok(()),
        }
        let Some(status) = self.hd_status(true)? else {
            return Ok(());
        };
        let Some(&screen) = self.screen.get() else {
            self.log("HD offer: the screen is not known, so the game will ask");
            return Ok(());
        };
        let Some(offer) = HdOffer::new(&status, screen) else {
            return Ok(());
        };
        if hurry() {
            return Ok(());
        }
        let (previous, packs) = self.wait_for_hd(offer);
        let result = self.answer_hd();
        self.set(|v| {
            v.phase = match result {
                Ok(0) => previous,
                Ok(code) => Phase::HdFailed(code),
                Err(_) => Phase::HdFailed(1),
            };
            v.pack_update = packs;
            v.hd = None;
        });
        result.map(|_| ())
    }

    fn wait_for_hd(&self, offer: HdOffer) -> (Phase, Option<PackUpdate>) {
        let mut view = self.state.lock().unwrap();
        let previous = (view.phase, view.pack_update.take());
        view.pack.open = false;
        view.phase = Phase::OfferHd;
        view.hd = Some(offer);
        drop(
            self.changed
                .wait_while(view, |v| v.phase == Phase::OfferHd && !self.stopped())
                .unwrap(),
        );
        previous
    }

    /// An exit code of the helper, or 0 if nothing went wrong.
    fn answer_hd(&self) -> Result<i32> {
        let view = self.snapshot();
        let (Phase::HdChoice(install), Some(mut offer)) = (view.phase, view.hd) else {
            return Ok(0); // Closing the launcher is no answer.
        };
        self.log(format!("HD offer: install={install} movies={:?}", offer.chosen.map(|i| SIZES[i].0)));
        if !install {
            if let Err(e) = set_setting(&self.root, "SkipHdOffer", 1) {
                self.record(e);
            }
            return Ok(0);
        }
        // Otherwise the game would ask about the movies that were left out here.
        let asked = setting(&self.root, "HdMoviesOffered").unwrap_or(0) | offer.asked;
        if let Err(e) = set_setting(&self.root, "HdMoviesOffered", asked) {
            self.record(e);
        }
        let mut args = vec!["install"];
        // The window has said that movies without enough space are left out.
        if offer.missing() > 0 {
            offer.left_out = offer.missing();
            offer.chosen = None;
            self.set(|v| v.hd = Some(offer.clone()));
        }
        let presets = offer.pictures.iter().map(|p| p.0).chain(offer.chosen.map(|i| SIZES[i].0));
        presets.for_each(|name| args.extend(["--preset", name]));
        // An earlier run may have left its last line.
        let _ = fs::remove_file(self.root.join(PROGRESS));
        let Some((code, _)) = self.hd_helper(&args, None, || {
            let line = fs::read_to_string(self.root.join(PROGRESS)).unwrap_or_default();
            if let Some(done) = offer.progress(&line) {
                self.set(|v| {
                    if let Some(offer) = &mut v.hd {
                        offer.done = offer.done.max(done);
                    }
                });
            }
        })?
        else {
            return Ok(0); // Play or quit: the game goes on with it.
        };
        self.log(format!("HD download: exit {code}"));
        if code == UNSAFE_DRIVE {
            // Nothing was agreed to, and asking again would end the same way.
            if let Err(e) = set_setting(&self.root, "SkipHdOffer", 1) {
                self.record(e);
            }
        }
        Ok(code)
    }

    fn hd_status(&self, refresh: bool) -> Result<Option<Status>> {
        let mut args = vec!["status", "--json"];
        if refresh {
            args.push("--refresh");
        }
        let Some((code, text)) = self.hd_helper(&args, Some(STATUS_LIMIT), || {})? else {
            return Ok(None);
        };
        ensure!(code == 0, "HD status: exit {code}");
        Ok(Some(serde_json::from_slice(&text)?))
    }

    /// The exit code and the output. None, if the player did not wait for it or it took
    /// longer than the limit.
    fn hd_helper(
        &self,
        args: &[&str],
        limit: Option<Duration>,
        mut tick: impl FnMut(),
    ) -> Result<Option<(i32, Vec<u8>)>> {
        let start = Instant::now();
        let mut command = Command::new(self.root.join(HELPER));
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command
            .current_dir(&self.root)
            .args(args)
            .args(["--component", "media", "--watch-stdin", "--game"])
            .arg(&self.root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;
        let mut output = child.stdout.take().unwrap();
        let reader = thread::spawn(move || {
            let mut text = Vec::new();
            let _ = std::io::Read::read_to_end(&mut output, &mut text);
            text
        });
        loop {
            if let Some(status) = child.try_wait()? {
                return Ok(Some((status.code().unwrap_or(-1), reader.join().unwrap_or_default())));
            }
            if self.stopped() || self.cancelled() {
                stop(&mut child)?;
                return Ok(None);
            }
            if limit.is_some_and(|limit| start.elapsed() >= limit) {
                self.log("HD status: no answer in time, so the game will ask");
                stop(&mut child)?;
                return Ok(None);
            }
            tick();
            thread::sleep(Duration::from_millis(100));
        }
    }
}

/// The helper stops by itself once its input closes, and keeps what it has received.
fn stop(child: &mut Child) -> Result<()> {
    drop(child.stdin.take());
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(3) {
        if child.try_wait()?.is_some() {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(20));
    }
    let _ = child.kill();
    child.wait()?;
    Ok(())
}

#[cfg(test)]
#[path = "hd_offer_tests.rs"]
mod tests;
