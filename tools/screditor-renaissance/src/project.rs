//! Mixed native and structured projects. Build in memory before publishing.
use crate::{compiler, native};
use anyhow::{ensure, Context, Result};
use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
};

#[derive(Default)]
pub struct Build {
    pub files: BTreeMap<PathBuf, Vec<u8>>,
    pub warnings: Vec<String>,
}

fn scan(root: &Path, out: &Path) -> Result<Vec<PathBuf>> {
    let mut pending = vec![root.to_owned()];
    let mut all = Vec::new();
    while let Some(dir) = pending.pop() {
        for entry in fs::read_dir(dir)? {
            let entry = entry?;
            let ty = entry.file_type()?;
            let path = entry.path();
            if ty.is_symlink() || path == out || entry.file_name() == ".git" {
                continue;
            }
            if ty.is_dir() {
                pending.push(path);
            } else if ty.is_file() {
                all.push(path);
            }
        }
    }
    all.sort();
    Ok(all)
}
fn stem(p: &Path) -> Result<&str> {
    p.file_stem()
        .and_then(|s| s.to_str())
        .context("Non-UTF8 file name")
}
pub fn build(root: &Path) -> Result<Build> {
    let root = root.canonicalize()?;
    let paths = scan(&root, Path::new(""))?;
    let mut scripts = BTreeMap::new();
    let mut sources = BTreeMap::new();
    let mut natives = BTreeMap::<_, Vec<_>>::new();
    let mut result = Build::default();
    for path in &paths {
        let ext = path
            .extension()
            .and_then(|s| s.to_str())
            .unwrap_or_default()
            .to_ascii_lowercase();
        let kind = match ext.as_str() {
            "wscript" | "scr" => "scr",
            "wdlg" | "dlg" => "dlg",
            _ => continue,
        };
        let key = (kind, stem(path)?.to_lowercase());
        if ext.starts_with('w') {
            ensure!(
                sources.insert(key, path).is_none(),
                "Duplicate source {}",
                path.display()
            );
        } else {
            natives.entry(key).or_default().push(path);
        }
    }
    for ((kind, name), path) in &sources {
        if *kind != "scr" {
            continue;
        }
        let original = natives
            .get(&("scr", name.clone()))
            .and_then(|files| {
                files
                    .iter()
                    .find(|f| f.parent() == path.parent())
                    .or_else(|| {
                        files
                            .iter()
                            .find(|f| f.parent() == Some(root.join("exports/scr").as_path()))
                    })
            })
            .map(fs::read)
            .transpose()?
            .unwrap_or_default();
        let src = fs::read_to_string(path)?;
        let compiled = compiler::compile(src.trim_start_matches('\u{feff}'), &original)
            .with_context(|| path.display().to_string())?;
        result.files.insert(
            Path::new("scr")
                .join(path.file_name().unwrap())
                .with_extension("scr"),
            compiled.bytes,
        );
        scripts.insert(name.clone(), compiled.labels);
    }
    let empty = BTreeMap::new();
    for ((kind, name), path) in &sources {
        if *kind != "dlg" {
            continue;
        }
        let bytes = native::compile_dialogue(&fs::read(path)?, scripts.get(name).unwrap_or(&empty))
            .with_context(|| path.display().to_string())?;
        result
            .warnings
            .extend(native::validate_dialogue(&native::parse_dialogue(&bytes)?)?);
        result.files.insert(
            Path::new("dlg")
                .join(path.file_name().unwrap())
                .with_extension("dlg"),
            bytes,
        );
    }
    for (key, files) in natives {
        if sources.contains_key(&key) {
            continue;
        }
        ensure!(
            files.len() == 1,
            "Duplicate native resource {}",
            files[0].display()
        );
        let path = files[0];
        let bytes = fs::read(path)?;
        if key.0 == "scr" {
            result.warnings.extend(native::script_warnings(&bytes)?);
        } else {
            let d = native::NativeDialogue::parse(&bytes)?;
            result.warnings.extend(d.warnings);
        }
        result
            .files
            .insert(Path::new(key.0).join(path.file_name().unwrap()), bytes);
    }
    ensure!(!result.files.is_empty(), "No script or dialogue in project");
    Ok(result)
}
pub fn export(root: &Path, out: &Path) -> Result<usize> {
    let b = build(root)?;
    ensure!(!out.is_symlink(), "Linked export folder");
    if out.exists() {
        ensure!(
            fs::read_dir(out)?.next().is_none(),
            "Choose a new or empty output directory"
        );
    }
    fs::create_dir_all(out)?;
    for (path, bytes) in &b.files {
        use std::io::Write;
        let dest = out.join(path);
        let parent = dest.parent().unwrap();
        ensure!(!parent.is_symlink(), "Linked export subfolder");
        fs::create_dir_all(parent)?;
        let mut f = tempfile::NamedTempFile::new_in(parent)?;
        f.write_all(bytes)?;
        f.as_file().sync_all()?;
        f.persist_noclobber(&dest)?;
    }
    Ok(b.files.len())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn mixed_project_resolves_label_and_preserves_headers() -> Result<()> {
        let src = tempfile::tempdir()?;
        let root = src.path();
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../examples/scripts");
        let keeper = "49001_reward_keeper";
        for ext in ["wscript", "wdlg"] {
            let name = format!("{keeper}.{ext}");
            fs::copy(dir.join(&name), root.join(name))?;
        }
        let mut header = native::empty_script();
        header[0] = 42;
        fs::write(root.join(format!("{keeper}.scr")), &header)?;
        fs::write(root.join("10000.scr"), &header)?;
        let out = root.join("exports");
        assert_eq!(export(root, &out)?, 3);
        assert_eq!(fs::read(out.join(format!("scr/{keeper}.scr")))?[0], 42);
        let dlg = native::parse_dialogue(&fs::read(out.join(format!("dlg/{keeper}.dlg")))?)?;
        assert_eq!(dlg[1][5], "-2");
        assert!(export(root, &out).is_err());
        fs::create_dir(root.join("dup"))?;
        fs::write(root.join("dup/49001_reward_keeper.wscript"), "return;")?;
        assert!(build(root).is_err());
        Ok(())
    }
}
