//! Read-only WScript rendering. Keep native instruction numbers separate
//! from source lines since recompiling an if statement can introduce jumps.
use super::*;
use native::{Operation, Script};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DialogueTarget {
    Line(i32),
    Computed,
}

pub fn dialogue_target(part: usize, op: Operation) -> Option<DialogueTarget> {
    if part == 0 || op.opcode != 4 {
        return None;
    }
    Some(if op.types[0] == 3 {
        DialogueTarget::Line(op.values[0])
    } else {
        DialogueTarget::Computed
    })
}

fn focus(k: u8, n: i32) -> String {
    match k {
        0 => "triggerer".into(),
        1 => "self".into(),
        10 => "current".into(),
        12 => "extra".into(),
        21 => "player".into(),
        _ => format!("object({k}, {n})"),
    }
}

fn number(k: u8, n: i32) -> String {
    match k {
        0 if (0..4).contains(&n) => format!("counter({n})"),
        1 if (0..2000).contains(&n) => format!("global({n})"),
        3 => n.to_string(),
        4 if (0..3200).contains(&n) => format!("flag({n})"),
        5 | 6 if (0..24).contains(&(n >> 16)) => {
            let f = focus((n >> 16) as u8, 0);
            let name = if k == 5 { "pc_var" } else { "pc_flag" };
            format!("{name}({f}, {})", n as u16)
        }
        _ => format!("raw({k}, {n})"),
    }
}

fn call(part: usize, op: Operation) -> String {
    let (active, objects): (&[u8], &[u8]) = if part == 0 {
        (&CONDITION_MASKS, &CONDITION_OBJECTS)
    } else {
        (&ACTION_MASKS, &ACTION_OBJECTS)
    };
    let code = op.opcode as usize;
    let mask = active.get(code).copied().unwrap_or(255);
    let obj = objects.get(code).copied().unwrap_or(0);
    let args = (0..8)
        .filter(|i| mask & (1 << i) != 0)
        .map(|i| {
            if obj & (1 << i) != 0 {
                focus(op.types[i], op.values[i])
            } else {
                number(op.types[i], op.values[i])
            }
        })
        .collect::<Vec<_>>()
        .join(", ");
    let name = operation_name(part, op.opcode);
    let name = if name == "Unknown" {
        format!("unknown_{}", op.opcode)
    } else {
        name[4..].to_ascii_lowercase()
    };
    format!("{name}({args})")
}

fn action(op: Operation, count: usize) -> String {
    match op.opcode {
        1 => "return;".into(),
        2 => "return default;".into(),
        3 if op.types[0] == 3 && (op.values[0] as usize) < count => {
            format!("goto row_{};", op.values[0])
        }
        3 => format!("SAT_GOTO({});", number(op.types[0], op.values[0])),
        _ => format!("{};", call(1, op)),
    }
}

#[derive(Debug)]
pub struct Line {
    pub row: usize,
    pub part: usize,
    pub text: String,
    pub dialogue: Option<DialogueTarget>,
}

pub fn render(script: &Script, range: std::ops::Range<usize>) -> Result<Vec<Line>> {
    let mut targets = BTreeSet::new();
    for row in 0..script.rows.len() {
        for part in 1..=2 {
            let op = script.operation(row, part)?;
            if op.opcode == 3 && op.types[0] == 3 && range.contains(&(op.values[0] as usize)) {
                targets.insert(op.values[0] as usize);
            }
        }
    }
    let mut lines = vec![];
    for row in range {
        let condition = script.operation(row, 0)?;
        let yes = script.operation(row, 1)?;
        let no = script.operation(row, 2)?;
        let mut push = |part, text, dialogue| {
            lines.push(Line {
                row,
                part,
                text,
                dialogue,
            })
        };
        if targets.contains(&row) {
            push(0, format!("label row_{row}:"), None);
        }
        let then = action(yes, script.rows.len());
        if condition.opcode == 0 && no.opcode == 0 {
            push(1, then, dialogue_target(1, yes));
        } else {
            let test = if condition.opcode == 0 {
                "true".to_owned()
            } else {
                call(0, condition)
            };
            push(0, format!("if ({test}) {{"), None);
            push(1, format!("    {then}"), dialogue_target(1, yes));
            if no.opcode != 0 {
                push(0, "} else {".to_owned(), None);
                push(
                    2,
                    format!("    {}", action(no, script.rows.len())),
                    dialogue_target(2, no),
                );
            }
            push(0, "}".to_owned(), None);
        }
    }
    Ok(lines)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn mayor_and_conditional_dialogues_keep_native_targets() -> Result<()> {
        let mut script =
            Script::parse(&crate::compiler::compile("dialog(1);", &native::empty_script())?.bytes)?;
        let before = script.bytes()?;
        let lines = render(&script, 0..2)?;
        assert_eq!(lines[0].text, "dialog(1);");
        assert_eq!(lines[0].dialogue, Some(DialogueTarget::Line(1)));
        assert_eq!(lines[1].text, "return;");
        assert_eq!(script.bytes()?, before);
        let mut cond = Operation {
            opcode: 4,
            ..Default::default()
        };
        cond.types[..2].copy_from_slice(&[1, 3]);
        cond.values[..2].copy_from_slice(&[34, 9]);
        script.set_operation(0, 0, &cond)?;
        let mut other = script.operation(0, 1)?;
        other.types[0] = 0;
        script.set_operation(0, 2, &other)?;
        let lines = render(&script, 0..2)?;
        assert_eq!(lines[0].text, "if (eq(global(34), 9)) {");
        assert_eq!(lines[0].dialogue, None);
        assert_eq!(lines[3].text, "    dialog(counter(1));");
        assert_eq!(lines[3].part, 2);
        assert_eq!(lines[3].dialogue, Some(DialogueTarget::Computed));
        other.opcode = 3;
        other.types[0] = 3;
        other.values[0] = 0;
        script.set_operation(0, 2, &other)?;
        let lines = render(&script, 0..2)?;
        assert_eq!(lines[0].text, "label row_0:");
        assert_eq!(lines[4].text, "    goto row_0;");
        let text = lines
            .iter()
            .map(|l| l.text.as_str())
            .collect::<Vec<_>>()
            .join("\n");
        crate::compiler::compile(&text, &script.header)?;
        Ok(())
    }
}
