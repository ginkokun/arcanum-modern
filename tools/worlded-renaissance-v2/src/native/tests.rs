use super::*;
use crate::assets::Assets;
use std::{collections::BTreeMap, path::Path};

#[test]
fn scr_preserves_opaque_words_and_unused_operands() -> Result<()> {
    let mut bytes = vec![0x81; HEADER + ROW];
    put(&mut bytes, 52, 1);
    put(&mut bytes, 56, 20);
    let mut script = Script::parse(&bytes)?;
    let mut info = script.properties();
    script.set_properties(&info)?;
    assert_eq!(script.bytes()?, bytes);
    let mut op = script.operation(0, 2)?;
    op.values[5] = -491;
    script.set_operation(0, 2, &op)?;
    put(&mut bytes, HEADER + 2 * PART + 12 + 5 * 4, (-491i32) as u32);
    assert_eq!(script.bytes()?, bytes);
    assert_eq!(script_warnings(&bytes)?.len(), 3);
    info.description = "Forêt".into();
    info.flags = 0x80000005;
    script.set_properties(&info)?;
    assert_eq!(script.properties(), info);
    assert_eq!(&script.header[8..14], b"For\xeat\0");
    info.description = "x".repeat(40);
    assert!(script.set_properties(&info).is_err());
    info.description = "猫".into();
    assert!(script.set_properties(&info).is_err());
    assert!(script.operation(1, 0).is_err());
    assert!(script.set_operation(0, 3, &op).is_err());
    assert!(inspect_script(&bytes[..bytes.len() - 1]).is_err());
    put(&mut bytes, 56, 0);
    assert!(inspect_script(&bytes).is_err());
    put(&mut bytes, 56, u32::MAX);
    assert!(inspect_script(&bytes).is_err());
    Ok(())
}

#[test]
fn reorder_moves_both_direct_branches_and_preserves_computed_jumps() -> Result<()> {
    let mut doc = Script::parse(&empty_script())?;
    doc.rows.resize(3, [0; ROW]);
    let mut op = Operation {
        opcode: 3,
        ..Default::default()
    };
    op.types[0] = 3;
    op.values[0] = 2;
    doc.set_operation(0, 1, &op)?;
    op.values[0] = 1;
    doc.set_operation(0, 2, &op)?;
    op.types[0] = 1;
    doc.set_operation(1, 1, &op)?;
    let bytes = doc.bytes()?;
    let changed = script_reorder(&bytes, &[2, -1, 0, 1], true)?;
    let edit = Script::parse(&changed)?;
    assert_eq!(edit.operation(2, 1)?.values[0], 0);
    assert_eq!(edit.operation(2, 2)?.values[0], 3);
    assert_eq!(edit.operation(3, 1)?, op);
    assert_eq!(edit.rows[1], [0; ROW]);
    assert_eq!(script_warnings(&changed)?.len(), 1);
    assert!(script_reorder(&bytes, &[0, 1], true).is_err());
    assert!(script_reorder(&bytes, &[1, 1], false).is_err());
    assert!(script_reorder(&bytes, &[-2], false).is_err());
    let dangling = script_reorder(&bytes, &[0, 1], false)?;
    assert!(script_warnings(&dangling).is_err());
    assert_eq!(Script::parse(&dangling)?.bytes()?, dangling);
    Ok(())
}

#[test]
fn native_dialogue_preserves_comments_and_line_endings() -> Result<()> {
    let input = b"// {comment}\n{1} {caf\xe9}{}{}{}{0}{}\r\n";
    let mut doc = NativeDialogue::parse(input)?;
    assert_eq!(doc.bytes()?, input);
    assert_eq!(doc.lines[0][1], "café");
    doc.lines[0][1] = "été".into();
    assert_eq!(
        doc.bytes()?,
        b"// {comment}\n{1} {\xe9t\xe9}{}{}{}{0}{}\r\n"
    );
    for incomplete in [&b"{1}{x}{}{}{}{}"[..], b"{2}{x}{}{1}{}12}{}"] {
        assert!(parse_dialogue(incomplete).is_err());
        let legacy = NativeDialogue::parse(incomplete)?;
        assert!(!legacy.warnings.is_empty());
        assert_eq!(legacy.bytes()?, incomplete);
    }
    assert!(NativeDialogue::parse(b"{1}{x").is_err());
    Ok(())
}

#[test]
fn compile_wdlg_and_check_symbolic_targets() -> Result<()> {
    let bytes = include_bytes!("../../../../examples/scripts/49001_reward_keeper.wdlg");
    let mut lines = read_dialogue_source(bytes)?;
    assert_eq!(read_dialogue_source(&dialogue_source(&lines)?)?, lines);
    assert!(compile_dialogue(bytes, &BTreeMap::new()).is_err());
    let mut labels = BTreeMap::from([("reward".into(), 0)]);
    assert!(compile_dialogue(bytes, &labels).is_err());
    labels.insert("reward".into(), 2);
    let compiled = compile_dialogue(bytes, &labels)?;
    assert_eq!(parse_dialogue(&compiled)?[1][5], "-2");
    assert_eq!(encode_dialogue(&parse_dialogue(&compiled)?)?, compiled);
    lines[1][5] = "99".into();
    assert!(encode_dialogue(&lines).is_err());
    lines[1][5] = "1".into();
    for bad in ["}".to_owned(), "x".repeat(1000), "猫".to_owned()] {
        lines[1][1] = bad;
        assert!(encode_dialogue(&lines).is_err());
    }
    Ok(())
}

#[test]
#[ignore = "requires local French and English Arcanum installations"]
fn installed_script_dialogue_roundtrips() -> Result<()> {
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    for edition in ["game", "game-en"] {
        let mut a = Assets::open(&repo.join(edition), "Arcanum")?;
        let mut scripts = 0;
        let mut dialogues = 0;
        let mut legacy = 0;
        for path in a.list("scr/").into_iter().filter(|p| p.ends_with(".scr")) {
            let bytes = a.read(&path)?;
            let mut script = Script::parse(&bytes).with_context(|| path.clone())?;
            script.set_properties(&script.properties())?;
            for row in 0..script.rows.len() {
                for part in 0..3 {
                    script.set_operation(row, part, &script.operation(row, part)?)?;
                }
            }
            ensure!(script.bytes()? == bytes, "Changed SCR: {path}");
            scripts += 1;
        }
        for path in a.list("dlg/").into_iter().filter(|p| p.ends_with(".dlg")) {
            let bytes = a.read(&path)?;
            let doc = NativeDialogue::parse(&bytes).with_context(|| path.clone())?;
            ensure!(doc.bytes()? == bytes, "Changed DLG: {path}");
            legacy += usize::from(!doc.warnings.is_empty());
            dialogues += 1;
        }
        ensure!(scripts > 0 && dialogues > 0, "Empty test installation");
        eprintln!("{edition}: {scripts} SCR, {dialogues} DLG, {legacy} incomplete DLG records");
    }
    Ok(())
}
