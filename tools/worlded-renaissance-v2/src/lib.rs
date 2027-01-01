pub mod assets;
pub mod compiler;
pub mod native;
pub mod scripts;
pub mod operations {
    include!(concat!(env!("OUT_DIR"), "/operations.rs"));
}
pub mod commands_api;
pub mod document;
pub mod history;
pub mod landmarks;
pub mod map;
pub mod palette;
pub mod playtest;
pub mod project_search;
pub mod render;

mod inv_catalog;
mod portable;
mod preview;
mod schema;
const REFERENCE_SHA: &str = "44e222d97d4c435b6c5dba9ad4381617aecf070bebf1da4b14cb2bb8b9809316";
use anyhow::{ensure, Context, Result};
use std::{env, path::PathBuf};
struct Options {
    root: PathBuf,
    reference: Option<PathBuf>,
    module: String,
    map: Option<String>,
    house: bool,
}
fn installed_file(dir: &std::path::Path, name: &str) -> Option<PathBuf> {
    let exact = dir.join(name);
    if exact.is_file() {
        return Some(exact);
    }
    std::fs::read_dir(dir)
        .ok()?
        .flatten()
        .find(|f| f.file_name().to_string_lossy().eq_ignore_ascii_case(name) && f.path().is_file())
        .map(|e| e.path())
}
fn options() -> Result<Options> {
    let mut root = None;
    let mut house = false;
    let mut donor = None;
    let mut module = String::new();
    let mut map = None;
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--campaign" | "--house" => {
                house = arg == "--house";
                map = Some(map::updates::housing::MAIN_MAP.to_string());
                module = "Arcanum".into();
            }
            "-unassigned" => {} // Compatibility with existing launchers.
            "--game" => root = Some(PathBuf::from(args.next().context("--game")?)),
            "--reference" => donor = Some(PathBuf::from(args.next().context("--reference")?)),
            "--module" => module = args.next().context("--module")?,
            "--map" => map = Some(args.next().context("--map")?),
            _ if arg.starts_with("-mod:") => module = arg[5..].to_string(),
            _ => anyhow::bail!("Unknown argument {arg}"),
        }
    }
    ensure!(
        module.is_empty() || map::valid_name(&module),
        "Invalid module"
    );
    ensure!(
        !house || module.eq_ignore_ascii_case("Arcanum"),
        "--house requires Arcanum"
    );
    if module.eq_ignore_ascii_case("Arcanum") && map.is_none() {
        map = Some(map::updates::housing::MAIN_MAP.to_owned());
    }
    let exe = env::current_exe()?;
    let cwd = env::current_dir()?;
    let paths = exe.ancestors().skip(1).chain(cwd.ancestors());
    let root = root
        .or_else(|| {
            paths
                .clone()
                .flat_map(|p| [p.to_owned(), p.join("game")])
                .find(|p| installed_file(p, "arcanum1.dat").is_some())
        })
        .or_else(|| {
            rfd::FileDialog::new()
                .set_title("Select Arcanum directory")
                .pick_folder()
        })
        .context("Missing game directory")?
        .canonicalize()?;
    let donor = donor
        .or_else(|| {
            root.ancestors()
                .chain(paths)
                .find_map(|p| installed_file(p, "WorldEd.exe"))
        })
        .map(|path| path.canonicalize())
        .transpose()?;
    Ok(Options {
        root,
        reference: donor,
        module,
        map,
        house,
    })
}

fn start() -> Result<()> {
    let opts = options()?;
    ensure!(
        std::fs::read_dir(&opts.root)?.flatten().any(|e| e
            .file_name()
            .to_string_lossy()
            .eq_ignore_ascii_case("arcanum1.dat")),
        "Missing arcanum1.dat"
    );
    portable::run(opts)
}
pub fn run() {
    if let Err(err) = start() {
        eprintln!("{err:#}");
        if env::var_os("WORLDED_SCREENSHOT").is_some() {
            std::process::exit(1);
        }
        rfd::MessageDialog::new()
            .set_title(document::TITLE)
            .set_level(rfd::MessageLevel::Error)
            .set_description(format!("{err:#}"))
            .show();
        std::process::exit(1);
    }
}
// GUID bytes use the Windows in-memory byte order.

fn guid() -> anyhow::Result<[u8; 16]> {
    let mut guid = [0; 16];
    getrandom::getrandom(&mut guid).map_err(|e| anyhow::anyhow!("{e}"))?;
    guid[7] = (guid[7] & 15) | 0x40;
    guid[8] = (guid[8] & 63) | 0x80;
    Ok(guid)
}
