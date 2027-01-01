//! Round-trip a native script with explicit instruction identities.
use crate::{
    compiler,
    native::{self, Operation, Script},
    operations::*,
};
use anyhow::{bail, ensure, Context, Result};
use worlded_renaissance_v2::scripts::structured::{render, Line};

pub mod workspace;

pub fn text(lines: &[Line]) -> String {
    use std::fmt::Write;
    let mut result = String::new();
    let mut prev = None;
    for l in lines {
        if l.text.starts_with("label ") {
            continue;
        }
        if prev != Some(l.row) {
            write!(result, "label row_{}: ", l.row).unwrap();
            prev = Some(l.row);
        }
        writeln!(result, "{}", l.text).unwrap();
    }
    result
}

pub fn draft(script: &Script) -> Result<String> {
    Ok(text(&render(script, 0..script.rows.len())?))
}

pub struct Edit {
    pub script: Script,
    pub lines: Vec<usize>,
    pub map: Vec<Option<usize>>,
}

fn masks(part: usize, op: Operation) -> Result<(u8, u8)> {
    let (active, objects): (&[u8], &[u8]) = if part == 0 {
        (&CONDITION_MASKS, &CONDITION_OBJECTS)
    } else {
        (&ACTION_MASKS, &ACTION_OBJECTS)
    };
    let i = op.opcode as usize;
    Ok((
        *active
            .get(i)
            .context("Unknown opcode. Use Native for this script.")?,
        objects[i],
    ))
}

pub fn compile(base: &Script, source: &str) -> Result<Edit> {
    let mut reserved = [false; 10];
    for r in 0..base.rows.len() {
        for p in 0..3 {
            let op = base.operation(r, p)?;
            let (mask, obj) = masks(p, op)?;
            for i in 0..8 {
                if mask & !obj & (1 << i) != 0 && op.types[i] == 2 {
                    if let Some(slot) = reserved.get_mut(op.values[i] as usize) {
                        *slot = true;
                    }
                }
            }
        }
    }
    let built = compiler::compile_edit(source, &base.header, reserved)?;
    let mut next = Script::parse(&built.bytes)?;
    next.header = base.header;
    let mut map = vec![None; base.rows.len()];
    let mut assigned = vec![None; next.rows.len()];
    for (name, &new) in &built.labels {
        let Some(n) = name.strip_prefix("row_") else {
            continue;
        };
        let old = n
            .parse::<usize>()
            .context("Use row_N only for original instructions")?;
        ensure!(
            *name == format!("row_{old}") && old < map.len(),
            "Unknown original instruction {name}"
        );
        ensure!(
            new < assigned.len() && assigned[new].is_none(),
            "{name} must identify a distinct instruction"
        );
        assigned[new] = Some(old);
        map[old] = Some(new);
        for part in 0..3 {
            let before = base.operation(old, part)?;
            let mut op = next.operation(new, part)?;
            let (mask, objects) = masks(part, op)?;
            for i in 0..8 {
                // Inactive fields and the ignored indices of named focuses can
                // contain arbitrary data in original ScrMaker files.
                if mask & (1 << i) == 0 {
                    op.types[i] = before.types[i];
                    op.values[i] = before.values[i];
                } else if objects & (1 << i) != 0
                    && op.types[i] == before.types[i]
                    && matches!(op.types[i], 0 | 1 | 10 | 12 | 21)
                    && op.values[i] == 0
                {
                    op.values[i] = before.values[i];
                }
            }
            next.set_operation(new, part, &op)?;
        }
    }
    let edit = Edit {
        script: next,
        lines: built.source_lines,
        map,
    };
    for (row, old) in assigned.iter().enumerate() {
        for part in 0..=2 {
            let op = edit.script.operation(row, part)?;
            let previous = old.map(|r| base.operation(r, part)).transpose()?;
            let (_, objects) = masks(part, op)?;
            for i in 0..8 {
                if objects & (1 << i) != 0
                    && (op.types[i] >= 24
                        || op.values[i] < 0
                        || op.types[i] == 11 && op.values[i] >= 10)
                {
                    ensure!(
                        previous.is_some_and(
                            |p| p.types[i] == op.types[i] && p.values[i] == op.values[i]
                        ),
                        "Invalid object focus at instruction {row}"
                    );
                }
            }
            if part == 0 {
                continue;
            }
            if op.opcode == 14 {
                ensure!(
                    previous == Some(op),
                    "Division is unavailable in the original runtime"
                );
            }
            if op.opcode == 3 && op.types[0] == 3 && op.values[0] as usize >= edit.script.rows.len()
            {
                ensure!(
                    !edit.moved() && row < base.rows.len() && op == base.operation(row, part)?,
                    "Out-of-range jump at instruction {row} to {}. Check the original target.",
                    op.values[0]
                );
            }
        }
    }
    if edit.moved() {
        for row in 0..edit.script.rows.len() {
            for part in 1..=2 {
                let op = edit.script.operation(row, part)?;
                ensure!(
                    op.opcode != 3 || op.types[0] == 3,
                    "Computed goto at instruction {row}. Keep the original numbering."
                );
            }
        }
    }
    Ok(edit)
}

impl Edit {
    pub fn moved(&self) -> bool {
        self.map.iter().enumerate().any(|(i, r)| *r != Some(i))
    }
    fn target(&self, n: i32) -> Result<i32> {
        let target = self
            .map
            .get(n as usize)
            .with_context(|| format!("Invalid original target {n}"))?;
        Ok(target.with_context(||format!("Referenced instruction row_{n} was deleted. Restore its label on the intended instruction."))? as i32)
    }

    fn dialogue(&self, rows: &mut native::Dialogue) -> Result<usize> {
        let mut count = 0;
        for row in rows {
            let s = row[5].trim();
            if !s.starts_with('-') {
                continue;
            }
            let n = s
                .parse::<i32>()
                .with_context(|| format!("Invalid target at dialogue line {}", row[0]))?;
            if n == 0 {
                continue;
            }
            let new = self
                .target(n.checked_neg().context("Target overflow")?)
                .with_context(|| format!("Dialogue line {}", row[0]))?;
            ensure!(
                new > 0,
                "Dialogue line {} cannot resume at instruction zero",
                row[0]
            );
            if new != -n {
                row[5] = row[5].replacen(s, &format!("-{new}"), 1);
                count += 1;
            }
        }
        Ok(count)
    }

    fn calls(&self, caller: &mut Script, id: i32) -> Result<usize> {
        let mut count = 0;
        for row in 0..caller.rows.len() {
            for part in 1..=2 {
                let mut op = caller.operation(row, part)?;
                if !matches!(op.opcode, 7 | 54 | 55) || op.types[0] == 3 && op.values[0] != id {
                    continue;
                }
                ensure!(
                    op.types[1] == 3,
                    "Computed script line at instruction {row}. Keep the original numbering."
                );
                let n = op.values[1];
                if op.types[0] != 3 {
                    if self
                        .map
                        .get(n as usize)
                        .is_some_and(|v| *v != Some(n as usize))
                    {
                        bail!(
                            "Dynamic script at instruction {row} may use row_{n}. Keep its number."
                        );
                    }
                    continue;
                }
                let new = self
                    .target(n)
                    .with_context(|| format!("Call at instruction {row}"))?;
                if new != n {
                    op.values[1] = new;
                    caller.set_operation(row, part, &op)?;
                    count += 1;
                }
            }
        }
        Ok(count)
    }
}

#[cfg(test)]
mod tests;
