#![cfg_attr(windows, windows_subsystem = "windows")]
use anyhow::{bail, ensure, Context, Result};
use screditor_renaissance::{compiler, native, project, ui};
use std::{
    env, fs,
    path::{Path, PathBuf},
};

fn main() {
    let cli = env::args_os().skip(1).any(|s| {
        matches!(
            s.to_str(),
            Some(
                "--compile"
                    | "--validate"
                    | "--compile-project"
                    | "--structured"
                    | "--apply-structured"
                    | "--help"
                    | "--version"
            )
        )
    });
    #[cfg(windows)]
    if cli {
        unsafe {
            use windows_sys::Win32::System::Console::{AttachConsole, ATTACH_PARENT_PROCESS};
            AttachConsole(ATTACH_PARENT_PROCESS);
        }
    }
    if let Err(e) = run() {
        if cli || env::var_os("SCREDITOR_SCREENSHOT").is_some() {
            eprintln!("{e:#}");
        } else {
            rfd::MessageDialog::new()
                .set_title("ScrEditor Renaissance")
                .set_level(rfd::MessageLevel::Error)
                .set_description(format!("{e:#}"))
                .show();
        }
        std::process::exit(1);
    }
}
fn validate(path: &Path) -> Result<()> {
    let data = fs::read(path)?;
    match path
        .extension()
        .unwrap_or_default()
        .to_string_lossy()
        .to_ascii_lowercase()
        .as_str()
    {
        "wscript" => {
            compiler::compile(
                std::str::from_utf8(&data)?.trim_start_matches('\u{feff}'),
                &[],
            )?;
        }
        "wdlg" => {
            native::read_dialogue_source(&data)?;
        }
        "dlg" => {
            for warning in native::NativeDialogue::parse(&data)?.warnings {
                eprintln!("{warning}");
            }
        }
        "scr" => {
            for warning in native::script_warnings(&data)? {
                eprintln!("{warning}");
            }
        }
        _ => bail!("Expected .wscript, .wdlg, .scr or .dlg"),
    }
    println!("OK {}", path.display());
    Ok(())
}
fn run() -> Result<()> {
    let mut args = env::args_os().skip(1);
    let mut game = None;
    let mut open = None;
    let mut module = String::from("Arcanum");
    let mut path = None;
    let mut out = None;
    let mut mode = String::new();
    let mut edited = None;
    let mut project_root = None;
    while let Some(arg) = args.next() {
        match arg.to_str() {
            Some("--help") => {
                println!("screditor-renaissance [--game DIR] [--module NAME] [--script ID|--dialogue ID] [FILE|PROJECT]\n  --compile FILE.wscript --output FILE.scr\n  --compile-project DIR --output DIR\n  --validate FILE\n  --structured FILE.scr --output DRAFT.txt\n  --apply-structured FILE.scr --draft DRAFT.txt [--project DIR] [--game DIR --module NAME] [--output FILE.scr]\n  Structured commands also accept --game DIR --script ID instead of FILE.scr");
                return Ok(());
            }
            Some("--version") => {
                println!("{}", env!("CARGO_PKG_VERSION"));
                return Ok(());
            }
            Some("--game") => game = Some(PathBuf::from(args.next().context("Missing game path")?)),
            Some(flag @ ("--script" | "--dialogue")) => {
                use worlded_renaissance_v2::scripts::Navigation;
                let id: i32 = args
                    .next()
                    .context("Missing resource number")?
                    .to_string_lossy()
                    .parse()?;
                ensure!(
                    id > 0 && open.is_none(),
                    "Choose one positive resource number"
                );
                open = Some(if flag == "--script" {
                    Navigation::Script(id)
                } else {
                    Navigation::Dialogue(id)
                });
            }
            Some("--module") => {
                module = args
                    .next()
                    .context("Missing module name")?
                    .into_string()
                    .map_err(|_| anyhow::anyhow!("Invalid module"))?;
                ensure!(
                    worlded_renaissance_v2::map::valid_name(&module),
                    "Invalid module"
                );
            }
            Some("--draft") => edited = Some(PathBuf::from(args.next().context("Missing draft")?)),
            Some("--project") => {
                project_root =
                    Some(PathBuf::from(args.next().context("Missing project")?).canonicalize()?)
            }
            Some("--output") => {
                out = Some(PathBuf::from(args.next().context("Missing output path")?))
            }
            Some(
                flag @ ("--compile" | "--validate" | "--compile-project" | "--structured"
                | "--apply-structured"),
            ) => {
                ensure!(mode.is_empty(), "Choose one command");
                mode = flag.to_owned();
            }
            _ => {
                ensure!(path.is_none(), "Only one input is supported");
                path = Some(PathBuf::from(arg));
            }
        }
    }
    ensure!(
        mode == "--apply-structured" || (edited.is_none() && project_root.is_none()),
        "--draft and --project require --apply-structured"
    );
    if mode.is_empty() {
        ensure!(out.is_none(), "An output path requires a compile command");
        return ui::run(path, game, &module, open);
    }
    if matches!(mode.as_str(), "--structured" | "--apply-structured") {
        use screditor_renaissance::{assets::Assets, structured};
        use worlded_renaissance_v2::scripts::Navigation;
        let mut game = game.map(|dir| Assets::open(&dir, &module)).transpose()?;
        let (src, original) = match (path, open) {
            (Some(p), None) => {
                let p = p.canonicalize()?;
                ensure!(
                    project_root.as_ref().is_none_or(|root| p.starts_with(root)),
                    "Input must be inside --project"
                );
                let bytes = fs::read(&p)?;
                (p, bytes)
            }
            (None, Some(Navigation::Script(id))) => {
                let a = game
                    .as_mut()
                    .context("Specify --game for a script number")?;
                let key = a.script_path(id).context("Script not found")?;
                let p = PathBuf::from(
                    Path::new(&key)
                        .file_name()
                        .context("Missing script filename")?,
                );
                (p, a.read(&key)?)
            }
            _ => bail!("Choose either FILE.scr or --game DIR --script ID"),
        };
        use sha2::{Digest, Sha256};
        let base = native::Script::parse(&original)?;
        let marker = format!("// SCR {:x}", Sha256::digest(&original));
        if mode == "--structured" {
            let path = out.context("Missing --output path")?;
            ensure!(!path.try_exists()?, "Choose a new draft path");
            let code = format!("{marker}\n{}", structured::draft(&base)?);
            return ui::write_file(&path, code.as_bytes());
        }
        let text = fs::read_to_string(edited.context("Missing --draft")?)?;
        let text = text.trim_start_matches('\u{feff}');
        ensure!(
            text.lines().next() == Some(&marker),
            "Draft does not match the current SCR. Generate a fresh draft."
        );
        let edit = structured::compile(&base, text)?;
        let scratch = tempfile::tempdir()?;
        let destination = out.clone().unwrap_or_else(|| {
            if src.is_absolute() {
                src.clone()
            } else {
                project_root.as_deref().unwrap_or(scratch.path()).join(&src)
            }
        });
        if !src.is_absolute() {
            if let Some(root) = &project_root {
                ensure!(
                    std::path::absolute(&destination)?
                        .parent()
                        .context("Missing output folder")?
                        .canonicalize()?
                        .starts_with(root),
                    "Archive output must be inside --project"
                );
            }
        }
        let plan = structured::workspace::plan(
            edit,
            &src,
            Some(&original),
            &destination,
            project_root.as_deref(),
            game.as_mut(),
        )?;
        if out.is_some() {
            plan.publish()?;
            println!("Saved");
        } else {
            println!("Preview only");
        }
        println!("{}", plan.report());
        return Ok(());
    }
    ensure!(open.is_none(), "Opening a tab requires interactive mode");
    let src = path.context("Missing input")?;
    if mode == "--validate" {
        return validate(&src);
    }
    let dest = out.context("Missing --output path")?;
    if mode == "--compile-project" {
        let n = project::export(&src, &dest)?;
        println!("Exported {n} resources");
        return Ok(());
    }
    ensure!(
        dest.extension()
            .is_some_and(|s| s.eq_ignore_ascii_case("scr")),
        "Output must be a .scr file"
    );
    let header = if dest.is_file() {
        let b = fs::read(&dest)?;
        native::inspect_script(&b)?;
        b
    } else {
        Vec::new()
    };
    let result = compiler::compile(
        fs::read_to_string(src)?.trim_start_matches('\u{feff}'),
        &header,
    )?;
    ui::write_file(&dest, &result.bytes)?;
    println!("Compiled {} instructions", result.source_lines.len());
    Ok(())
}
