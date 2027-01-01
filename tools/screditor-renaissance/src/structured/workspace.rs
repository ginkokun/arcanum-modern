//! Discover dependencies in the active project and module, then stage all
//! replacements before changing any file. Archive resources become loose files.
use super::*;
use crate::assets::Assets;
use std::{
    collections::BTreeSet,
    fs,
    io::Write,
    path::{Path, PathBuf},
};
use worlded_renaissance_v2::scripts::number;

pub struct Change {
    pub path: PathBuf,
    pub before: Option<Vec<u8>>,
    pub bytes: Vec<u8>,
    pub references: usize,
}

#[derive(Default)]
pub struct Plan {
    pub changes: Vec<Change>,
    pub entries: usize,
}

fn read(path: &Path) -> Result<Option<Vec<u8>>> {
    if !path.try_exists()? {
        return Ok(None);
    }
    ensure!(
        path.symlink_metadata()?.file_type().is_file(),
        "Expected regular file {}",
        path.display()
    );
    Ok(Some(fs::read(path)?))
}

impl Plan {
    pub fn report(&self) -> String {
        let mut lines = vec![];
        if self.entries > 0 {
            lines.push(format!(
                "{} compatibility jumps for event calls",
                self.entries
            ));
        }
        lines.extend(
            self.changes
                .iter()
                .map(|c| format!("{}  ({} references)", c.path.display(), c.references)),
        );
        lines.join("\n")
    }

    pub fn publish(&self) -> Result<()> {
        let mut staged = vec![];
        for c in &self.changes {
            let parent = c.path.parent().context("Missing parent")?;
            fs::create_dir_all(parent)?;
            let mut file = tempfile::NamedTempFile::new_in(parent)?;
            file.write_all(&c.bytes)?;
            file.as_file().sync_all()?;
            if c.before.is_some() {
                let perm = c.path.metadata()?.permissions();
                ensure!(!perm.readonly(), "Read-only file {}", c.path.display());
                file.as_file().set_permissions(perm)?;
            }
            staged.push(file);
        }
        for (i, (c, tmp)) in self.changes.iter().zip(staged).enumerate() {
            let result = (|| -> Result<()> {
                ensure!(read(&c.path)? == c.before, "File changed since review");
                if c.before.is_none() {
                    tmp.persist_noclobber(&c.path)?;
                } else {
                    tmp.persist(&c.path)?;
                }
                Ok(())
            })();
            if let Err(e) = result {
                let mut failed = Vec::new();
                for prev in self.changes[..i].iter().rev() {
                    let restored = match &prev.before {
                        Some(old) => crate::ui::write_file(&prev.path, old),
                        None => fs::remove_file(&prev.path).map_err(Into::into),
                    };
                    if let Err(err) = restored {
                        failed.push(format!("{}: {err}", prev.path.display()));
                    }
                }
                ensure!(
                    failed.is_empty(),
                    "Save failed ({e}). Rollback failed for {}",
                    failed.join(", ")
                );
                return Err(e).with_context(|| c.path.display().to_string());
            }
        }
        Ok(())
    }
}

fn ext(p: &Path) -> String {
    p.extension()
        .unwrap_or_default()
        .to_string_lossy()
        .to_ascii_lowercase()
}
fn same_stem(p: &Path, q: &Path) -> bool {
    p.file_stem()
        .zip(q.file_stem())
        .is_some_and(|(a, b)| a.eq_ignore_ascii_case(b))
}

fn siblings(path: &Path) -> Result<Vec<PathBuf>> {
    let dir = path.parent().context("Missing script folder")?;
    let mut dirs = vec![dir.to_owned()];
    if dir
        .file_name()
        .is_some_and(|s| s.eq_ignore_ascii_case("scr"))
    {
        if let Some(root) = dir.parent() {
            dirs.push(root.join("dlg"));
        }
    } else {
        dirs.extend([dir.join("dlg"), dir.join("scr")]);
    }
    let mut files = vec![];
    for d in dirs {
        if !d.try_exists()? {
            continue;
        }
        for e in fs::read_dir(d)? {
            let e = e?;
            if e.file_type()?.is_file()
                && matches!(ext(&e.path()).as_str(), "scr" | "dlg" | "wscript" | "wdlg")
            {
                files.push(e.path());
            }
        }
    }
    files.sort();
    Ok(files)
}

impl Edit {
    fn patch(&self, path: &Path, data: &[u8], id: Option<i32>) -> Result<Option<(Vec<u8>, usize)>> {
        let (bytes, n) = match ext(path).as_str() {
            "wdlg" => {
                let mut rows = native::read_dialogue_source(data)?;
                let n = self.dialogue(&mut rows)?;
                (native::dialogue_source(&rows)?, n)
            }
            "dlg" => {
                let mut d = native::NativeDialogue::parse(data)?;
                let n = self.dialogue(&mut d.lines)?;
                (d.bytes()?, n)
            }
            "scr" => {
                let mut s = Script::parse(data)?;
                let n = self.calls(&mut s, id.context("Missing script ID")?)?;
                (s.bytes()?, n)
            }
            "wscript" => {
                let source = std::str::from_utf8(data)?.trim_start_matches('\u{feff}');
                let mut s = Script::parse(&compiler::compile(source, &[])?.bytes)?;
                let n = self.calls(&mut s, id.context("Missing script ID")?)?;
                if n == 0 {
                    return Ok(None);
                }
                let changed = compiler::rewrite_calls(source, &s)?;
                let mut out = data[..data.len() - source.len()].to_vec();
                out.extend(changed.as_bytes());
                (out, n)
            }
            _ => return Ok(None),
        };
        Ok((n != 0).then_some((bytes, n)))
    }
}

fn companion(p: &Path, src: &Path) -> bool {
    match ext(p).as_str() {
        "dlg" | "wdlg" => same_stem(p, src) || number(src).is_some_and(|id| number(p) == Some(id)),
        "scr" | "wscript" => number(src).is_some() || same_stem(p, src),
        _ => false,
    }
}

pub fn plan(
    mut edit: Edit,
    src: &Path,
    original: Option<&[u8]>,
    dest: &Path,
    project: Option<&Path>,
    assets: Option<&mut Assets>,
) -> Result<Plan> {
    ensure!(ext(dest) == "scr", "Expected a .scr destination");
    let id = number(src);
    let absolute = std::path::absolute(dest)?;
    let parent = absolute.parent().context("Missing output folder")?;
    let dest = parent
        .canonicalize()?
        .join(absolute.file_name().context("Missing file name")?);
    // Bare names identify archive tabs. Never pick up an unrelated file in
    // the editor's working directory when saving an archive copy.
    let input = if src.parent().is_some_and(|p| !p.as_os_str().is_empty()) {
        Some(src.canonicalize()?)
    } else {
        None
    };
    let before = read(&dest)?;
    if let Some(base) = original {
        if input.as_ref() == Some(&dest) || before.is_some() {
            ensure!(
                before.as_deref() == Some(base),
                "{} changed or differs from the original. Reopen it before saving.",
                dest.display()
            );
        }
    }
    let mut plan = Plan::default();

    let mut internal = 0;
    if edit.moved() {
        ensure!(
            id == number(&dest) && (id.is_some() || same_stem(src, &dest)),
            "Keep the original script ID when relocating instructions"
        );
        let mut inputs = vec![];
        let project = project.filter(|r| input.as_ref().unwrap_or(&dest).starts_with(r));
        let files = if let Some(root) = project {
            crate::ui::resources(root)?
        } else {
            siblings(input.as_deref().unwrap_or(&dest))?
        };
        let inplace = input.as_ref() == Some(&dest) || input.is_none() && project.is_some();
        let mut covered = BTreeSet::new();
        let mut paths = BTreeSet::new();
        for p in &files {
            if Some(p) == input.as_ref() || *p == dest || !companion(p, src) {
                continue;
            }
            if matches!(ext(p).as_str(), "wscript" | "scr") {
                ensure!(
                    !same_stem(p, src) && (id.is_none() || number(p) != id),
                    "Conflicting script {}. Edit its source or isolate the active resource.",
                    p.display()
                );
            }
            covered.insert(p.file_name().unwrap().to_string_lossy().to_lowercase());
            inputs.push((p.to_owned(), fs::read(p)?, true));
        }
        if let Some(a) = assets {
            for key in a.list("scr/").into_iter().chain(a.list("dlg/")) {
                let p = Path::new(&key);
                if p.components().count() != 2
                    || !companion(p, src)
                    || covered.contains(&p.file_name().unwrap().to_string_lossy().to_lowercase())
                {
                    continue;
                }
                if ext(p) == "scr" && number(p) == id {
                    continue;
                }
                if ext(p) == "dlg"
                    && id.is_some_and(|n| a.dialogue_path(n).as_deref() != Some(&key))
                {
                    continue;
                }
                inputs.push((p.to_owned(), a.read(&key)?, false));
            }
        }

        let mut entries = BTreeSet::new();
        event_entries(&edit.script, &mut entries)?;
        for (path, bytes, _) in &inputs {
            let script = match ext(path).as_str() {
                "scr" => Script::parse(bytes),
                "wscript" => Script::parse(
                    &compiler::compile(
                        std::str::from_utf8(bytes)?.trim_start_matches('\u{feff}'),
                        &[],
                    )?
                    .bytes,
                ),
                _ => continue,
            }
            .with_context(|| path.display().to_string())?;
            event_entries(&script, &mut entries).with_context(|| path.display().to_string())?;
        }
        plan.entries = edit.protect(&entries)?;
        if let Some(n) = id {
            let mut s = edit.script.clone();
            internal = edit.calls(&mut s, n)?;
            edit.script = s;
        }
        let mut process = |p: &Path, bytes: Vec<u8>, local: bool| -> Result<()> {
            let Some((updated, n)) = edit
                .patch(p, &bytes, id)
                .with_context(|| p.display().to_string())?
            else {
                return Ok(());
            };
            let path = if local && inplace {
                p.to_owned()
            } else {
                let folder = if matches!(ext(p).as_str(), "dlg" | "wdlg")
                    && parent
                        .file_name()
                        .is_some_and(|s| s.eq_ignore_ascii_case("scr"))
                {
                    dest.parent()
                        .unwrap()
                        .parent()
                        .context("Missing module folder")?
                        .join("dlg")
                } else {
                    dest.parent().unwrap().to_owned()
                };
                folder.join(p.file_name().context("Missing resource name")?)
            };
            ensure!(
                paths.insert(path.to_string_lossy().to_lowercase()),
                "Conflicting outputs for {}",
                path.display()
            );
            let prior = read(&path)?;
            ensure!(
                prior.is_none() || prior.as_ref() == Some(&bytes),
                "Conflicting local copy {}",
                path.display()
            );
            plan.changes.push(Change {
                path,
                before: prior,
                bytes: updated,
                references: n,
            });
            Ok(())
        };

        for (p, bytes, local) in inputs {
            process(&p, bytes, local)?;
        }
    }
    plan.changes.push(Change {
        path: dest,
        before,
        bytes: edit.script.bytes()?,
        references: internal,
    });
    Ok(plan)
}

fn event_entries(s: &Script, entries: &mut BTreeSet<usize>) -> Result<()> {
    for row in 0..s.rows.len() {
        for part in 1..=2 {
            let op = s.operation(row, part)?;
            if op.opcode == 81 {
                ensure!(
                    op.types[2] == 3,
                    "Dynamic event line at instruction {row}. Keep the original numbering."
                );
                if op.values[2] > 0 {
                    entries.insert(op.values[2] as usize);
                }
            }
        }
    }
    Ok(())
}

impl Edit {
    // An event addresses an object's attached script, not a script ID.
    // Keep its possible entry points valid without rewriting unrelated callers.
    fn protect(&mut self, entries: &BTreeSet<usize>) -> Result<usize> {
        let mut size = 0;
        for &old in entries.range(..self.map.len()) {
            let new = self.target(old as i32)? as usize;
            if old != new {
                size = old + 1;
            }
        }
        if size == 0 {
            return Ok(0);
        }
        // Moving the body also shifts initially unchanged event targets.
        size = entries.range(..self.map.len()).next_back().unwrap() + 1;
        for row in 0..self.script.rows.len() {
            for part in 1..=2 {
                let mut op = self.script.operation(row, part)?;
                if op.opcode == 3 {
                    op.values[0] += size as i32;
                    self.script.set_operation(row, part, &op)?;
                }
            }
        }
        for r in self.map.iter_mut().flatten() {
            *r += size;
        }
        let mut body = std::mem::replace(&mut self.script.rows, vec![[0; 132]; size]);
        for row in 0..size {
            let mut jump = Operation {
                opcode: 3,
                ..Default::default()
            };
            jump.types[0] = 3;
            jump.values[0] = if row == 0 {
                size
            } else {
                self.map[row].unwrap_or(size)
            } as i32;
            self.script.set_operation(row, 1, &jump)?;
        }
        self.script.rows.append(&mut body);
        Ok(size)
    }
}
