use super::*;
use std::fs;
use workspace::plan;

fn binary(source: &str) -> Result<Vec<u8>> {
    Ok(compiler::compile(source, &[])?.bytes)
}
fn inserted(base: &[u8]) -> Result<Edit> {
    let s = Script::parse(base)?;
    compile(
        &s,
        &draft(&s)?.replace("label row_1:", "do_nothing();\nlabel row_1:"),
    )
}

#[test]
fn conditional_metadata_and_both_arms_round_trip() -> Result<()> {
    let mut s = Script::parse(&binary("dialog(1);")?)?;
    s.header[0..9].copy_from_slice(b"12345678X");
    s.header[36..52].fill(0xae);
    s.header[56..60].copy_from_slice(&12_u32.to_le_bytes());
    s.header[60..64].fill(0xc3);
    let mut cond = Operation {
        opcode: 4,
        ..Default::default()
    };
    cond.types[..2].copy_from_slice(&[1, 3]);
    cond.values[..2].copy_from_slice(&[14, 10]);
    s.set_operation(0, 0, &cond)?;
    let mut no = Operation {
        opcode: 3,
        ..Default::default()
    };
    no.types[0] = 3;
    no.values[0] = 1;
    s.set_operation(0, 2, &no)?;
    s.rows[0][87] = 199;
    let code = draft(&s)?;
    assert_eq!(compile(&s, &code)?.script, s);
    let t = compile(&s, &code.replace("dialog(1)", "dialog(55)"))?;
    assert!(!t.moved());
    let mut expected = s.bytes()?;
    expected[64 + 44 + 12] = 55;
    assert_eq!(t.script.bytes()?, expected);
    let edit = inserted(&s.bytes()?)?;
    assert_eq!(edit.script.operation(0, 2)?.values[0], 2);
    assert_eq!(edit.script.header, s.header);
    Ok(())
}

#[test]
fn relocates_dialogue_native_and_source_callers_together() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let root = dir.path();
    fs::create_dir(root.join("scr"))?;
    fs::create_dir(root.join("dlg"))?;
    let path = root.join("scr/00123demo.scr");
    let base = binary("dialog(1);call_script(123,1,self,player);")?;
    fs::write(&path, &base)?;
    let dlg = root.join("dlg/00123other.dlg");
    let lines =
        "// comment\r\n{1}{Hello}{}{}{}{0}{}\r\n{2}{Yes}{}{1}{}{ -1 }{}\r\n{3}{No}{}{1}{}{1}{}";
    fs::write(&dlg, lines)?;
    let wdlg = root.join("dlg/00123demo.wdlg");
    fs::write(
        &wdlg,
        native::dialogue_source(&native::parse_dialogue(lines.as_bytes())?)?,
    )?;
    let calls="call_script(123,1,self,player); // untouched 1\r\ncall_script_in(123,1,self,player,60);call_script_at(123,1,self,player,90);call_script(555,1,self,player);";
    let other = root.join("scr/00456.scr");
    let mut s = Script::parse(&binary(calls)?)?;
    let op = s.operation(0, 1)?;
    s.set_operation(3, 2, &op)?;
    fs::write(&other, s.bytes()?)?;
    let source = other.with_extension("wscript");
    fs::write(&source, calls)?;
    let batch = plan(inserted(&base)?, &path, Some(&base), &path, None, None)?;
    assert_eq!(batch.changes.len(), 5);
    assert_eq!(fs::read_to_string(&dlg)?, lines);
    batch.publish()?;
    assert_eq!(fs::read_to_string(&dlg)?, lines.replace("-1", "-2"));
    assert_eq!(
        native::read_dialogue_source(&fs::read(&wdlg)?)?[1][5],
        " -2 "
    );
    assert_eq!(
        fs::read_to_string(&source)?,
        calls.replace("123,1", "123,2")
    );
    let other = Script::parse(&fs::read(other)?)?;
    for r in 0..3 {
        assert_eq!(other.operation(r, 1)?.values[1], 2);
    }
    assert_eq!(other.operation(3, 1)?.values[1], 1);
    assert_eq!(other.operation(3, 2)?.values[1], 2);
    let edited = Script::parse(&fs::read(path)?)?;
    assert_eq!(edited.operation(2, 1)?.values[1], 2);
    assert_eq!(edited.operation(0, 1)?.values[0], 1);
    Ok(())
}

#[test]
fn rejects_broken_links_and_rolls_back_after_conflict() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let path = dir.path().join("42.scr");
    let base = binary("dialog(1);")?;
    fs::write(&path, &base)?;
    let dlg = path.with_extension("dlg");
    let lines = b"{1}{}{}{}{}{-1}{}";
    fs::write(&dlg, lines)?;
    let s = Script::parse(&base)?;
    for src in [
        "label row_0: return;",
        "label row_1: return; label row_0: dialog(20);",
    ] {
        assert!(plan(compile(&s, src)?, &path, Some(&base), &path, None, None).is_err());
    }
    assert!(compile(&s, "label row_0: return; label row_0: return;").is_err());
    assert!(compile(&s, "goto row_1;").is_err());
    assert!(compile(&s, "SAT_GOTO(global(1));").is_err());
    let caller = dir.path().join("43.scr");
    fs::write(&caller, binary("call_script(42,global(1),self,player);")?)?;
    assert!(plan(inserted(&base)?, &path, Some(&base), &path, None, None).is_err());
    fs::write(&caller, binary("return;")?)?;
    let batch = plan(inserted(&base)?, &path, Some(&base), &path, None, None)?;
    fs::write(&path, b"newer")?;
    assert!(batch.publish().is_err());
    assert_eq!(fs::read(&path)?, b"newer");
    assert_eq!(fs::read(&dlg)?, lines);
    assert!(plan(inserted(&base)?, &path, Some(&base), &path, None, None).is_err());
    Ok(())
}

#[test]
fn event_entry_jumps_keep_indirect_calls_valid() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let path = dir.path().join("42.scr");
    let base = binary("goto reward; label reward: dialog(22);")?;
    fs::write(&path, &base)?;
    let caller = dir.path().join("43.scr");
    let call = binary("call_script_ex(self,9,1,player);")?;
    fs::write(&caller, &call)?;
    let batch = plan(inserted(&base)?, &path, Some(&base), &path, None, None)?;
    assert_eq!(batch.entries, 2);
    assert_eq!(batch.changes.len(), 1);
    let s = Script::parse(&batch.changes[0].bytes)?;
    assert_eq!(s.operation(0, 1)?.values[0], 2);
    assert_eq!(s.operation(1, 1)?.values[0], 4);
    assert_eq!(s.operation(2, 1)?.values[0], 4);
    assert_eq!(s.operation(4, 1)?.values[0], 22);
    assert_eq!(fs::read(&caller)?, call);
    Ok(())
}
