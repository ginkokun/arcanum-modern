//! Native ScrMaker resources. SCR uses fixed 32-bit on-disk fields even
//! when compiled on a 64-bit host. See script.h and script_file_load_code.
use anyhow::{ensure, Context, Result};
use encoding_rs::WINDOWS_1252;

#[path = "native/dialogue.rs"]
mod dialogue;
pub use dialogue::*;

#[cfg(test)]
#[path = "native/tests.rs"]
mod tests;

const HEADER: usize = 64;
const ROW: usize = 132;
const PART: usize = 44;
const MAX_ROWS: usize = 64 * 1024 * 1024 / ROW;

fn word(data: &[u8], at: usize) -> u32 {
    u32::from_le_bytes(data[at..at + 4].try_into().unwrap())
}

fn put(data: &mut [u8], at: usize, n: u32) {
    data[at..at + 4].copy_from_slice(&n.to_le_bytes());
}

fn encoded(text: &str) -> Result<std::borrow::Cow<'_, [u8]>> {
    let (bytes, _, replaced) = WINDOWS_1252.encode(text);
    ensure!(!replaced, "Text cannot be represented in Windows-1252");
    Ok(bytes)
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ScriptInfo {
    pub description: String,
    pub local_flags: u32,
    /// Four independent counters, packed in little-endian order.
    pub counters: u32,
    pub flags: u32,
    pub lines: u32,
    pub capacity: u32,
}

fn properties(header: &[u8], lines: u32) -> ScriptInfo {
    let text = header[8..48].split(|&c| c == 0).next().unwrap();
    ScriptInfo {
        description: WINDOWS_1252
            .decode_without_bom_handling(text)
            .0
            .into_owned(),
        local_flags: word(header, 0),
        counters: word(header, 4),
        flags: word(header, 48),
        lines,
        capacity: word(header, 56).max(lines),
    }
}

/// Check the declared bounds without allocating the spare capacity.
pub fn inspect_script(bytes: &[u8]) -> Result<ScriptInfo> {
    ensure!(bytes.len() >= HEADER, "Truncated SCR header");
    let lines = word(bytes, 52);
    let capacity = word(bytes, 56);
    ensure!(
        lines <= capacity && capacity as usize <= MAX_ROWS,
        "Invalid SCR line capacity"
    );
    ensure!(
        bytes.len() == HEADER + ROW * lines as usize,
        "SCR instruction count does not match file size"
    );
    Ok(properties(bytes, lines))
}

pub fn empty_script() -> Vec<u8> {
    vec![0; HEADER]
}

/// One condition or action. Unused operands are part of the native file.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Operation {
    pub opcode: u32,
    pub types: [u8; 8],
    pub values: [i32; 8],
}

/// Retain the spare capacity, padding and opaque pointer word at offset 60.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Script {
    pub header: [u8; HEADER],
    pub rows: Vec<[u8; ROW]>,
}

impl Script {
    pub fn parse(bytes: &[u8]) -> Result<Self> {
        inspect_script(bytes)?;
        Ok(Self {
            header: bytes[..HEADER].try_into()?,
            rows: bytes[HEADER..]
                .chunks_exact(ROW)
                .map(|row| row.try_into().unwrap())
                .collect(),
        })
    }

    pub fn bytes(&self) -> Result<Vec<u8>> {
        ensure!(self.rows.len() <= MAX_ROWS, "Too many SCR instructions");
        let count = self.rows.len() as u32;
        let capacity = word(&self.header, 56).max(count);
        ensure!(capacity as usize <= MAX_ROWS, "Invalid SCR line capacity");
        let mut out = Vec::with_capacity(HEADER + ROW * self.rows.len());
        out.extend(self.header);
        put(&mut out, 52, count);
        put(&mut out, 56, capacity);
        for row in &self.rows {
            out.extend_from_slice(row);
        }
        Ok(out)
    }

    pub fn properties(&self) -> ScriptInfo {
        properties(&self.header, self.rows.len() as u32)
    }

    /// Change descriptive fields only. An unchanged legacy 40-byte
    /// description and all bytes following a terminating NUL survive.
    pub fn set_properties(&mut self, info: &ScriptInfo) -> Result<()> {
        if self.properties().description != info.description {
            let bytes = encoded(&info.description)?;
            ensure!(
                bytes.len() <= 39 && !bytes.contains(&0),
                "Description must fit 39 Windows-1252 bytes and contain no NUL"
            );
            self.header[8..48].fill(0);
            self.header[8..8 + bytes.len()].copy_from_slice(&bytes);
        }
        put(&mut self.header, 0, info.local_flags);
        put(&mut self.header, 4, info.counters);
        put(&mut self.header, 48, info.flags);
        Ok(())
    }

    /// Row and part are zero-based. Parts 0, 1, 2 mean condition, then, else.
    pub fn operation(&self, row: usize, part: usize) -> Result<Operation> {
        ensure!(part < 3, "Invalid SCR instruction part");
        let bytes = self.rows.get(row).context("Invalid SCR row")?;
        let at = part * PART;
        Ok(Operation {
            opcode: word(bytes, at),
            types: bytes[at + 4..at + 12].try_into()?,
            values: std::array::from_fn(|i| word(bytes, at + 12 + i * 4) as i32),
        })
    }

    /// Start with the existing operation when changing individual operands.
    pub fn set_operation(&mut self, row: usize, part: usize, op: &Operation) -> Result<()> {
        ensure!(part < 3, "Invalid SCR instruction part");
        let bytes = self.rows.get_mut(row).context("Invalid SCR row")?;
        let at = part * PART;
        put(bytes, at, op.opcode);
        bytes[at + 4..at + 12].copy_from_slice(&op.types);
        for (i, &v) in op.values.iter().enumerate() {
            put(bytes, at + 12 + 4 * i, v as u32);
        }
        Ok(())
    }
}

/// Each entry names an old row, or -1 to insert a blank instruction.
/// Only direct SAT_GOTO destinations are unambiguous within a single file.
pub fn script_reorder(bytes: &[u8], order: &[i32], relocate: bool) -> Result<Vec<u8>> {
    ensure!(order.len() <= MAX_ROWS, "Too many SCR instructions");
    let mut script = Script::parse(bytes)?;
    let old = std::mem::take(&mut script.rows);
    let mut mapping = vec![None; old.len()];
    for (new, &index) in order.iter().enumerate() {
        if index == -1 {
            script.rows.push([0; ROW]);
        } else {
            let slot = mapping
                .get_mut(index as usize)
                .context("Invalid SCR row permutation")?;
            ensure!(
                slot.replace(new as u32).is_none(),
                "Repeated SCR row {index}"
            );
            script.rows.push(old[index as usize]);
        }
    }
    if relocate {
        for row in &mut script.rows {
            for at in [PART, 2 * PART] {
                if word(row, at) == 3 && row[at + 4] == 3 {
                    let old_target = word(row, at + 12) as usize;
                    let new_target =
                        mapping
                            .get(old_target)
                            .copied()
                            .flatten()
                            .with_context(|| {
                                format!("Jump targets missing instruction {old_target}")
                            })?;
                    put(row, at + 12, new_target);
                }
            }
        }
    }
    script.bytes()
}

/// Explicit validation is stricter than loading existing game resources.
pub fn script_warnings(bytes: &[u8]) -> Result<Vec<String>> {
    let info = inspect_script(bytes)?;
    let mut warnings = Vec::new();
    for (index, row) in bytes[HEADER..].chunks_exact(ROW).enumerate() {
        for (part, op) in row.chunks_exact(PART).enumerate() {
            let code = word(op, 0);
            if code >= if part == 0 { 53 } else { 142 } {
                warnings.push(format!(
                    "Instruction {index}: unknown opcode {code} is preserved"
                ));
            } else if part != 0 && code == 3 {
                if op[4] != 3 {
                    warnings.push(format!(
                        "Instruction {index} has a computed jump. Check it after moving lines."
                    ));
                } else {
                    ensure!(
                        word(op, 12) < info.lines,
                        "Instruction {index} jumps outside this script"
                    );
                }
            } else if part != 0 && matches!(code, 7 | 54 | 55) {
                warnings.push(format!("Instruction {index} calls another script by instruction number. Check external references."));
            }
        }
    }
    Ok(warnings)
}
