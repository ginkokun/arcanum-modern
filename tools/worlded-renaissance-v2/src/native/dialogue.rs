use super::{encoded, WINDOWS_1252};
use anyhow::{bail, ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, BTreeSet},
    ops::Range,
};

/// ID, text, alternate text or gender, intelligence, condition, target, effect.
pub type Dialogue = Vec<[String; 7]>;

/// Native editing retains comments, line endings and field spacing. The
/// shipped archives also include six-field records and one missing opening
/// brace. These can be viewed and saved intact, with a diagnostic.
#[derive(Clone, Debug)]
pub struct NativeDialogue {
    pub lines: Dialogue,
    pub warnings: Vec<String>,
    original: Vec<u8>,
    fields: Vec<Range<usize>>,
}

impl NativeDialogue {
    pub fn parse(bytes: &[u8]) -> Result<Self> {
        let mut fields = Vec::new();
        let mut warnings = Vec::new();
        let mut i = 0;
        let mut last_end = 0;
        while i < bytes.len() {
            match bytes[i] {
                b'/' if bytes.get(i + 1) == Some(&b'/') => {
                    while i < bytes.len() && bytes[i] != b'\n' {
                        i += 1;
                    }
                }
                b'{' => {
                    let start = i + 1;
                    let end = bytes[start..]
                        .iter()
                        .position(|&b| b == b'}')
                        .context("Unclosed DLG field")?
                        + start;
                    fields.push(start..end);
                    i = end + 1;
                    last_end = i;
                }
                b'}' if fields.len() % 7 == 5
                    && bytes[last_end..i]
                        .iter()
                        .all(|b| b.is_ascii_digit() || matches!(b, b'-' | b'+')) =>
                {
                    warnings.push(format!("Missing opening brace at byte {last_end}"));
                    fields.push(last_end..i);
                    i += 1;
                    last_end = i;
                }
                b'}' => bail!("Unexpected closing brace at byte {i}"),
                _ => i += 1,
            }
        }
        if fields.len() == 6 {
            warnings.push("Missing final effect field".to_owned());
            fields.push(last_end..last_end);
        }
        ensure!(fields.len() % 7 == 0, "Each DLG entry needs seven fields");
        let lines = fields
            .chunks_exact(7)
            .map(|row| {
                std::array::from_fn(|i| {
                    WINDOWS_1252
                        .decode_without_bom_handling(&bytes[row[i].clone()])
                        .0
                        .into_owned()
                })
            })
            .collect();
        Ok(Self {
            lines,
            warnings,
            original: bytes.to_vec(),
            fields,
        })
    }

    /// Rewrite only modified fields. Changing the number of records requires
    /// a fresh encoding, since comments cannot be relocated unambiguously.
    pub fn bytes(&self) -> Result<Vec<u8>> {
        if self.lines.len() != self.fields.len() / 7 {
            return encode_dialogue(&self.lines);
        }
        let mut result = Vec::with_capacity(self.original.len());
        let mut at = 0;
        for (text, span) in self.lines.iter().flatten().zip(&self.fields) {
            let original = &self.original[span.clone()];
            if WINDOWS_1252.decode_without_bom_handling(original).0 != *text {
                ensure!(
                    self.warnings.is_empty(),
                    "Repair incomplete DLG records before editing"
                );
                result.extend_from_slice(&self.original[at..span.start]);
                result.extend_from_slice(&field_bytes(text)?);
                at = span.end;
            }
        }
        result.extend_from_slice(&self.original[at..]);
        Ok(result)
    }
}

/// Require well-formed seven-field records for new projects.
pub fn parse_dialogue(bytes: &[u8]) -> Result<Dialogue> {
    let doc = NativeDialogue::parse(bytes)?;
    ensure!(doc.warnings.is_empty(), "{}", doc.warnings.join(", "));
    Ok(doc.lines)
}

fn field_bytes(text: &str) -> Result<std::borrow::Cow<'_, [u8]>> {
    ensure!(
        !text.contains(['{', '}', '\0']),
        "DLG fields cannot contain braces or NUL"
    );
    let data = encoded(text)?;
    ensure!(data.len() <= 999, "DLG field exceeds 999 bytes");
    Ok(data)
}

fn number(text: &str) -> Result<i32> {
    if text.trim().is_empty() {
        return Ok(0);
    }
    text.trim()
        .parse()
        .with_context(|| format!("Invalid DLG integer {text:?}"))
}

pub fn validate_dialogue(lines: &Dialogue) -> Result<Vec<String>> {
    let mut ids = BTreeSet::new();
    let mut npcs = BTreeSet::new();
    let mut warnings = Vec::new();
    let mut responses = 0;
    for row in lines {
        let id = number(&row[0])?;
        ensure!(id > 0 && ids.insert(id), "Invalid or duplicate DLG ID {id}");
        if row[3].trim().is_empty() {
            npcs.insert(id);
            responses = 0;
        } else {
            ensure!(
                number(&row[3])? != 0,
                "NPC line {id} needs blank intelligence"
            );
            ensure!(
                matches!(number(&row[2])?, 0 | 1),
                "Invalid response gender at line {id}"
            );
            responses += 1;
            if npcs.is_empty() {
                warnings.push(format!("Response {id} has no preceding NPC line"));
            }
            if responses > 5 {
                warnings.push(format!("Line {id} exceeds five eligible responses"));
            }
        }
        number(&row[5])?;
        for text in row {
            field_bytes(text).with_context(|| format!("DLG line {id}"))?;
        }
    }
    ensure!(!npcs.is_empty(), "A dialogue needs at least one NPC line");
    for row in lines.iter().filter(|row| !row[3].trim().is_empty()) {
        let target = number(&row[5])?;
        ensure!(
            target <= 0 || npcs.contains(&target),
            "Response {} points to missing NPC line {target}",
            row[0]
        );
        if target < 0 {
            warnings.push(format!(
                "Response {} resumes script instruction {}",
                row[0],
                target.unsigned_abs()
            ));
        }
    }
    Ok(warnings)
}

pub fn encode_dialogue(lines: &Dialogue) -> Result<Vec<u8>> {
    let mut ordered = lines.clone();
    ordered.sort_by_key(|row| number(&row[0]).unwrap_or_default());
    validate_dialogue(&ordered)?;
    let mut out = Vec::new();
    for row in ordered {
        for text in row {
            out.push(b'{');
            out.extend_from_slice(&encoded(&text)?);
            out.push(b'}');
        }
        out.extend_from_slice(b"\r\n");
    }
    Ok(out)
}

const FORMAT: &str = "renaissance-dialogue-source";

#[derive(Deserialize, Serialize)]
struct Source {
    format: String,
    version: u32,
    lines: Dialogue,
}

pub fn read_dialogue_source(bytes: &[u8]) -> Result<Dialogue> {
    let source: Source =
        serde_json::from_slice(bytes.strip_prefix(&[0xef, 0xbb, 0xbf]).unwrap_or(bytes))?;
    ensure!(
        source.format == FORMAT && source.version == 1,
        "Unsupported WDLG format"
    );
    Ok(source.lines)
}

pub fn dialogue_source(lines: &Dialogue) -> Result<Vec<u8>> {
    let mut bytes = serde_json::to_vec_pretty(&Source {
        format: FORMAT.into(),
        version: 1,
        lines: lines.clone(),
    })?;
    bytes.push(b'\n');
    Ok(bytes)
}

/// Convert each @label to the corresponding negative native instruction.
/// A target of zero ends the dialogue and cannot refer to a script.
pub fn resolve_dialogue(mut lines: Dialogue, labels: &BTreeMap<String, usize>) -> Result<Dialogue> {
    for row in &mut lines {
        if let Some(label) = row[5].trim().strip_prefix('@') {
            let &index = labels
                .get(label)
                .with_context(|| format!("Unknown script label {label}"))?;
            ensure!(index > 0, "A dialogue cannot resume instruction zero");
            row[5] = (-i32::try_from(index)?).to_string();
        }
    }
    validate_dialogue(&lines)?;
    Ok(lines)
}

pub fn compile_dialogue(bytes: &[u8], labels: &BTreeMap<String, usize>) -> Result<Vec<u8>> {
    encode_dialogue(&resolve_dialogue(read_dialogue_source(bytes)?, labels)?)
}
