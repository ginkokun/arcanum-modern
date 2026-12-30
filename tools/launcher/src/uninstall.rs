//! Removal of Renaissance from a game folder. The manifest is the record of
//! what is ours and goes last, so a removal that was cut goes on when it is
//! asked for again. Downloaded HD files belong to the HD helper: it alone knows
//! which of them are its own, and it removes them while it is still there.
use super::*;
use std::process::{Command, Stdio};

const HELPER: &str = if cfg!(windows) {
    "ArcanumModern/hd/hd-media-helper.exe"
} else {
    "ArcanumModern/hd/hd-media-helper"
};
/// The parts that the helper keeps apart: name, folder of its notes, presets.
const HD: [(&str, &str, &[&str]); 5] = [
    ("movies", "modern-ui/hd-media", &["800", "1080", "1440"]),
    (
        "portraits",
        "modern-ui/hd-media/portraits",
        &["portraits"],
    ),
    ("slides", "modern-ui/hd-media/slides", &["slides"]),
    ("worldmap", "modern-ui/hd-media/worldmap", &["worldmap"]),
    ("textures", "modern-ui/hd-media/textures", &["textures"]),
];

enum Found {
    Absent,
    Ours(File, u64),
    /// The player's by now.
    Kept(&'static str),
}

/// What is still there of the installed package: the game first, at the end the
/// launcher, the HD helper and the manifest.
struct Program {
    version: String,
    names: Vec<String>,
    manifest: Manifest,
}

impl Program {
    fn read(root: &Path) -> Result<Option<Program>> {
        if metadata(&safe_path(root, MANIFEST)?)?.is_none() {
            return Ok(None);
        }
        let raw = read_limited(&safe_path(root, MANIFEST)?, 4 << 20)?;
        let manifest: Manifest =
            serde_json::from_slice(&raw).context("the list of installed files is damaged")?;
        // Without the game no half-removed program can be started.
        let mut names = names(&manifest)?;
        names.retain(|name| ![GAME, HELPER, MANIFEST].contains(&name.as_str()));
        names.insert(0, GAME.into());
        // As long as the launcher is there to be asked again, it has its helper.
        if manifest.sha256.contains_key(HELPER) {
            names.push(HELPER.into());
        }
        names.push(MANIFEST.into());
        Ok(Some(Program {
            version: manifest.version.clone(),
            names,
            manifest,
        }))
    }

    /// An error means that nobody can tell, and nothing more is removed.
    fn find(&self, root: &Path, name: &str, delete: bool) -> Result<Found> {
        let looked = safe_path(root, name).and_then(|path| Ok((metadata(&path)?, path)));
        let (meta, path) = match looked {
            Ok((Some(meta), path)) => (meta, path),
            Ok((None, _)) => return Ok(Found::Absent),
            // A name of the package is safe, so this is a link or a device.
            Err(e) if e.downcast_ref::<io::Error>().is_none() => {
                return Ok(Found::Kept("it is a link or a special file"))
            }
            Err(e) => return Err(e).with_context(|| format!("cannot check {name}")),
        };
        if !meta.is_file() {
            return Ok(Found::Kept("it is a folder"));
        }
        let mut open = open_target(&path, delete).with_context(|| format!("cannot open {name}"))?;
        if let Some(digest) = self.manifest.sha256.get(name) {
            let hash = open_hash(&mut open).with_context(|| format!("cannot read {name}"))?;
            if !hash.eq_ignore_ascii_case(digest) {
                return Ok(Found::Kept("it was changed"));
            }
        }
        Ok(Found::Ours(open, meta.len()))
    }

    /// The bytes that a removal gives back, and what it would leave.
    fn look(&self, root: &Path) -> Result<(u64, Vec<String>)> {
        let (mut bytes, mut kept) = (0, Vec::new());
        for name in &self.names {
            match self.find(root, name, false)? {
                Found::Absent => (),
                Found::Ours(_, size) => bytes += size,
                Found::Kept(why) => kept.push(format!("{name}: {why}")),
            }
        }
        Ok((bytes, kept))
    }

    fn remove(&self, root: &Path, step: &dyn Fn(&str)) -> Result<()> {
        let mut folders: Vec<_> = self.names.iter().flat_map(|name| parents(name)).collect();
        folders.sort_by_key(|name| (std::cmp::Reverse(name.matches('/').count()), *name));
        folders.dedup();
        for name in &self.names {
            if name == MANIFEST {
                for folder in &folders {
                    remove_empty(root, folder)?;
                }
                // The other deletions must be on the disk before their record goes.
                for folder in &folders {
                    let path = root.join(folder);
                    if matches!(directory(&path), Ok(true)) {
                        sync_dir(&path)?;
                    }
                }
                sync_dir(root)?;
                step("before-manifest");
            }
            if let Found::Ours(open, _) = self.find(root, name, true)? {
                let path = root.join(name);
                remove_open(open, &path).with_context(|| format!("cannot delete {name}"))?;
                step("removed");
            }
        }
        // Nothing is left to go on with. An empty folder may be open somewhere.
        for folder in &folders {
            let _ = remove_empty(root, folder);
        }
        let _ = sync_dir(root);
        Ok(())
    }
}

/// The helper of the running launcher's own package.
struct Helper<'a> {
    root: &'a Path,
    package: &'a Path,
}

impl Helper<'_> {
    /// The parts with notes. Without them the helper has put nothing there, and
    /// asking it could already create a folder.
    fn parts(&self) -> Result<Vec<&'static (&'static str, &'static str, &'static [&'static str])>> {
        let mut parts = Vec::new();
        if !directory(&self.root.join("modern-ui"))? {
            return Ok(parts);
        }
        for part in &HD {
            if !directory(&self.root.join(part.1))? {
                // The notes of the first one hold all others.
                if parts.is_empty() {
                    break;
                }
                continue;
            }
            parts.push(part);
        }
        Ok(parts)
    }

    fn call(&self, args: &[&str]) -> Result<Vec<u8>> {
        const NO_HELPER: &str = "The HD helper is missing or was changed. Run the launcher of an unpacked Renaissance package outside the game folder";
        let manifest = read_manifest(self.package).context(NO_HELPER)?;
        let digest = manifest.sha256.get(HELPER).context(NO_HELPER)?;
        let program = safe_path(self.package, HELPER)?;
        ensure!(digest_matches(&program, digest)?, NO_HELPER);
        let output = Command::new(program)
            .arg(args[0])
            .arg("--game")
            .arg(self.root)
            .args(&args[1..])
            .env_remove("ARCANUM_HD_MEDIA_SOURCE")
            .stdin(Stdio::null())
            .stderr(Stdio::inherit())
            .output()
            .context("cannot start the HD helper")?;
        match output.status.code() {
            Some(0) => Ok(output.stdout),
            Some(3) => bail!("HD textures are being downloaded. Close Arcanum Renaissance first."),
            _ => bail!("the HD helper failed ({})", output.status),
        }
    }

    /// The bytes of HD files that the helper would delete.
    fn bytes(&self) -> Result<u64> {
        let mut bytes = 0;
        for (part, ..) in self.parts()? {
            let raw = self.call(&["status", "--component", part, "--json"])?;
            let status: serde_json::Value = serde_json::from_slice(&raw)?;
            ensure!(
                status.get("removable") != Some(&serde_json::Value::Null),
                "the record of the HD {part} is damaged"
            );
            let presets = status["presets"].as_array().into_iter().flatten();
            for place in presets.chain([&status]) {
                bytes += place["removable"].as_u64().unwrap_or(0);
            }
        }
        Ok(bytes)
    }

    fn remove(&self) -> Result<()> {
        // The textures first: their pointer is what the game would follow.
        for (part, _, presets) in self.parts()?.into_iter().rev() {
            let mut args = vec!["remove", "--component", part];
            args.extend(presets.iter().flat_map(|preset| ["--preset", preset]));
            self.call(&args).with_context(|| format!("HD {part}"))?;
        }
        ensure!(self.bytes()? == 0, "some HD textures could not be deleted");
        Ok(())
    }
}

fn size(bytes: u64) -> String {
    match bytes {
        0..=999_999 => format!("{} KB", bytes.div_ceil(1000)),
        1_000_000..=999_999_999 => format!("{:.1} MB", bytes as f64 / 1e6),
        _ => format!("{:.1} GB", bytes as f64 / 1e9),
    }
}

/// Without a choice about the HD files nothing changes.
pub fn run(root: &Path, package: &Path, remove_hd: Option<bool>) -> Result<()> {
    let _guard = platform::instance(root)?;
    uninstall(root, package, remove_hd, &|_| ())
}

fn uninstall(
    root: &Path,
    package: &Path,
    remove_hd: Option<bool>,
    step: &dyn Fn(&str),
) -> Result<()> {
    ensure!(directory(root)?, "not a folder: {}", root.display());
    #[cfg(windows)]
    ensure!(
        !root.join("Uninstall Arcanum Modern.exe").exists(),
        "Remove Arcanum Renaissance in the list of installed apps of Windows."
    );
    // Windows does not delete a program that is running.
    ensure!(
        !cfg!(windows) || root != package,
        "Run the launcher of an unpacked Renaissance package outside the game folder."
    );
    require_closed(root)?;
    no_open_update(root)?;
    ensure!(!directory(&root.join(DIR))?, UNFINISHED);
    let program = Program::read(root)?;
    let helper = Helper { root, package };
    // The helper's own small notes stay after a removal.
    ensure!(
        program.is_some() || helper.bytes()? > 0,
        "Renaissance is not installed in {}",
        root.display()
    );
    let (bytes, kept) = match &program {
        Some(program) => program.look(root)?,
        None => (0, vec![]),
    };
    match &program {
        Some(program) => println!("Renaissance {} in {}", program.version, root.display()),
        None => println!("Only HD textures of Renaissance are in {}", root.display()),
    }
    let Some(remove_hd) = remove_hd else {
        println!("Program files: {}", size(bytes));
        let hd = helper.bytes();
        match &hd {
            Ok(hd) => println!("Downloaded HD textures and movies: {}", size(*hd)),
            Err(e) => println!("Downloaded HD textures and movies: size unknown ({e:#})"),
        }
        report(&kept);
        println!("The original game, saves, settings and generated maps stay.");
        println!("Nothing was removed. To remove Renaissance, repeat the command with one of these:");
        println!("  --keep-hd    frees {}", size(bytes));
        match hd {
            Ok(hd) => println!("  --remove-hd  frees {}", size(bytes + hd)),
            Err(_) => println!("  --remove-hd  frees more than {}", size(bytes)),
        }
        return Ok(());
    };
    let mut freed = bytes;
    if remove_hd {
        let removed = helper.bytes().and_then(|hd| helper.remove().map(|()| hd));
        freed += removed.context("Not all HD textures were removed, and the program is still here")?;
        step("hd");
    }
    // Left by a download that was cut.
    if directory(&root.join(".renaissance-download"))? {
        if let Err(e) = workspace(root) {
            eprintln!("kept .renaissance-download: {e:#}");
        }
    }
    if let Some(program) = &program {
        // The helper may have taken a while.
        require_closed(root)?;
        program
            .remove(root, step)
            .context("Removal did not finish. Run the same command again")?;
    }
    report(&kept);
    println!("Removed. Freed {}.", size(freed));
    if !remove_hd {
        println!("Downloaded HD textures and movies, if there are any, stay in modern-ui.");
    }
    println!("The original game, saves, settings and generated maps are still there.");
    println!("If you made Steam start Renaissance, clear the launch options of Arcanum in Steam.");
    Ok(())
}

#[cfg(test)]
#[path = "uninstall_tests.rs"]
mod tests;
