use super::*;
use eframe::egui::{Event, RawInput, Rect};

#[test]
fn captures_write_png_and_bmp() -> Result<()> {
    let folder = tempfile::tempdir()?;
    let image = egui::ColorImage::new([2, 3], egui::Color32::LIGHT_GRAY);
    for ext in ["png", "bmp"] {
        let path = folder.path().join(format!("capture.{ext}"));
        save_capture(&path, &image)?;
        assert_eq!(image::open(path)?.to_rgba8().dimensions(), (2, 3));
    }
    Ok(())
}

fn frame(editor: &mut Editor, ctx: &egui::Context, keys: &[(Key, Modifiers)]) -> Result<()> {
    let input = RawInput {
        screen_rect: Some(Rect::from_min_size(
            egui::Pos2::ZERO,
            egui::vec2(1240.0, 820.0),
        )),
        events: keys
            .iter()
            .map(|&(key, modifiers)| Event::Key {
                key,
                modifiers,
                physical_key: Some(key),
                pressed: true,
                repeat: false,
            })
            .collect(),
        ..Default::default()
    };
    let mut result = Ok(());
    let output = ctx.run(input, |ctx| {
        result = editor.frame(ctx);
    });
    result?;
    assert!(!output.shapes.is_empty());
    Ok(())
}

#[test]
fn desktop_tabs_shortcuts_and_dirty_state() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let file = dir.path().join("01999.wscript");
    let companion = dir.path().join("01999.scr");
    write_file(&file, b"dialog(1); label reward: return;")?;
    let mut original = native::empty_script();
    original[..4].copy_from_slice(&0x55ffu32.to_le_bytes());
    write_file(&companion, &original)?;
    let mut editor = Editor::default();
    let ctx = egui::Context::default();
    editor.project(dir.path())?;
    assert_eq!(editor.library.files.len(), 2);
    editor.open_file(&file)?;
    editor.open_file(&file)?;
    assert_eq!(editor.docs.len(), 1);
    frame(&mut editor, &ctx, &[])?;
    frame(&mut editor, &ctx, &[(Key::F7, Modifiers::NONE)])?;
    assert!(editor.docs[0].listing.as_ref().unwrap().contains("dialog"));
    frame(&mut editor, &ctx, &[(Key::Space, Modifiers::COMMAND)])?;
    assert!(editor.docs[0].completion.is_some());
    frame(&mut editor, &ctx, &[])?;
    editor.docs[0].completion = None;
    editor.docs[0].dirty = true;
    editor.action(Cmd::Save)?;
    assert!(!editor.docs[0].dirty);
    assert_eq!(
        native::inspect_script(&fs::read(&companion)?)?.local_flags,
        0x55ff
    );
    editor.open_file(&companion)?;
    editor.docs[1].props = Some(editor.docs[1].script.properties());
    frame(&mut editor, &ctx, &[])?;
    editor.action(Cmd::Close(1))?;
    assert_eq!(editor.active, 0);
    editor.new_doc("wdlg")?;
    editor.docs[1].name = "01999.wdlg".to_owned();
    let labels = editor.companion_labels(&editor.docs[1])?;
    assert_eq!(labels["reward"], 1);
    editor.docs[1].preview = Some(0);
    frame(&mut editor, &ctx, &[])?;
    editor.validate()?;
    editor.new_doc("scr")?;
    frame(&mut editor, &ctx, &[])?;
    assert!(editor.docs[2].dirty);
    Ok(())
}

#[test]
fn change_history_restores_header_and_instruction_bytes() -> Result<()> {
    let mut doc = Document::from_bytes(1, Path::new("a.scr"), &native::empty_script(), None)?;
    let mut next = doc.script.clone();
    next.rows.push([0x42; 132]);
    next.header[63] = 123;
    doc.edit(next.clone());
    assert!(doc.dirty);
    doc.history(false);
    assert_eq!(doc.script.bytes()?, native::empty_script());
    doc.history(true);
    assert_eq!(doc.script.bytes()?, next.bytes()?);
    Ok(())
}

#[test]
#[ignore = "requires local French and English Arcanum installations"]
fn game_library_opens_read_only_documents() -> Result<()> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let mut editor = Editor::default();
    let ctx = egui::Context::default();
    for language in ["game", "game-en"] {
        editor.install(&root.join(language), "Arcanum")?;
        assert!(editor.library.resources.len() > 2000);
        for ext in [".dlg", ".scr"] {
            let resource = editor
                .library
                .resources
                .iter()
                .find(|s| s.ends_with(ext))
                .unwrap()
                .clone();
            editor.open_resource(&resource)?;
            let doc = &editor.docs[editor.active];
            assert!(doc.origin.is_some() && doc.path.is_none() && !doc.dirty);
            frame(&mut editor, &ctx, &[])?;
            editor.action(Cmd::Close(0))?;
        }
    }
    Ok(())
}

#[test]
fn world_editor_navigation_reuses_tabs_and_prioritizes_matching_source() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let module = root.join("modules/Fixture");
    let scr = module.join("scr");
    fs::create_dir_all(&scr)?;
    fs::write(scr.join("00014quest.scr"), native::empty_script())?;
    fs::write(scr.join("00140other.scr"), native::empty_script())?;
    fs::write(scr.join("00014quest.wscript"), b"return;")?;
    let mut editor = Editor::default();
    editor.install(root, "Fixture")?;
    editor.project(&module)?;
    editor.navigate(Navigation::Script(14))?;
    assert_eq!(editor.docs[0].name, "00014quest.wscript");
    editor.docs[0].dirty = true;
    editor.navigate(Navigation::Script(140))?;
    assert_eq!(editor.docs[1].name, "00140other.scr");
    editor.navigate(Navigation::Script(14))?;
    assert_eq!(editor.active, 0);
    assert!(editor.docs[0].dirty);
    assert!(editor.status.ends_with("00014quest.wscript"));
    editor.navigate(Navigation::Dialogue(14))?;
    editor.navigate(Navigation::Dialogue(14))?;
    assert_eq!(editor.docs[2].name, "00014.wdlg");
    editor.navigate(Navigation::Script(9999))?;
    editor.navigate(Navigation::Script(9999))?;
    assert_eq!(editor.docs.len(), 4);
    assert_eq!(editor.docs[3].name, "09999.wscript");
    assert!(editor.docs[3].dirty);
    frame(&mut editor, &egui::Context::default(), &[])?;
    assert!(!scr.join("09999.wscript").exists());
    Ok(())
}

#[test]
fn follow_dialogue_by_id_reuses_unsaved_tab_and_resets_filter() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let module = root.join("modules/Fixture");
    fs::create_dir_all(module.join("scr"))?;
    fs::create_dir_all(module.join("dlg"))?;
    let script = compiler::compile("dialog(701);", &native::empty_script())?.bytes;
    fs::write(module.join("scr/01009mayor.scr"), &script)?;
    let mut dlg = String::new();
    for i in 1..=90 {
        dlg.push_str(&format!("{{{i}}}{{NPC}}{{}}{{}}{{}}{{0}}{{}}\r\n"));
    }
    dlg.push_str("{701}{Last}{}{}{}{0}{}");
    fs::write(module.join("dlg/01009town.dlg"), dlg)?;
    let mut editor = Editor::default();
    editor.install(root, "Fixture")?;
    editor.navigate(Navigation::Script(1009))?;
    let ctx = egui::Context::default();
    let f12 = [(Key::F12, Modifiers::NONE)];
    frame(&mut editor, &ctx, &f12)?;
    assert_eq!(editor.active, 1);
    assert_eq!(editor.docs[1].row, 90);
    assert!(editor.docs[1].reveal);
    frame(&mut editor, &ctx, &[])?;
    assert!(!editor.docs[1].reveal);
    editor.docs[1].row = 3;
    editor.docs[1].filter = "wrong".into();
    editor.docs[1].dirty = true;
    editor.active = 0;
    editor.docs[0].set_structured(true)?;
    frame(&mut editor, &ctx, &f12)?;
    assert_eq!(editor.active, 1);
    assert_eq!(editor.docs.len(), 2);
    assert_eq!(editor.docs[1].row, 90);
    assert!(editor.docs[1].dirty && editor.docs[1].filter.is_empty());
    assert_eq!(editor.docs[0].script_bytes()?, script);
    assert!(!editor.docs[0].dirty);
    editor.active = 0;
    editor.follow_dialogue(DialogueTarget::Computed)?;
    assert!(editor.status.contains("runtime"));
    editor.active = 0;
    editor.follow_dialogue(DialogueTarget::Line(700))?;
    assert!(editor.status.contains("not found"));
    Ok(())
}

#[test]
fn source_navigation_uses_the_caret_and_does_not_invent_dialogues() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let script = temp.path().join("quest.wscript");
    fs::write(&script, "dialog(1);\ndialog(9);")?;
    let mut editor = Editor::default();
    editor.open_file(&script)?;
    editor.docs[0].cursor = 14;
    editor.docs[0].follow_source()?;
    let target = editor.docs[0].follow.take().unwrap();
    assert_eq!(target, DialogueTarget::Line(9));
    assert!(editor.follow_dialogue(target).is_err());
    assert_eq!(editor.docs.len(), 1);
    let lines = vec![
        ["1", "Hello", "", "", "", "0", ""].map(String::from),
        ["9", "Goodbye", "", "", "", "0", ""].map(String::from),
    ];
    fs::write(
        script.with_extension("wdlg"),
        native::dialogue_source(&lines)?,
    )?;
    editor.follow_dialogue(target)?;
    assert_eq!(editor.docs[1].row, 1);
    let dirs = temp.path();
    fs::create_dir(dirs.join("scr"))?;
    fs::create_dir(dirs.join("dlg"))?;
    let file = dirs.join("scr/00100test.scr");
    fs::write(&file, native::empty_script())?;
    fs::write(dirs.join("dlg/100alternate.DLG"), b"{1}{Test}{}{}{}{0}{}")?;
    editor.open_file(&file)?;
    editor.follow_dialogue(DialogueTarget::Line(1))?;
    assert_eq!(editor.docs[editor.active].name, "100alternate.DLG");
    Ok(())
}

#[test]
#[ignore = "requires installed game resources"]
fn installed_mayor_links_and_structured_scripts() -> Result<()> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    for folder in ["game", "game-en"] {
        let mut editor = Editor::default();
        editor.install(&root.join(folder), "Arcanum")?;
        editor.navigate(Navigation::Script(1009))?;
        editor.docs[0].set_structured(true)?;
        let lines = editor.docs[0].structured.as_ref().unwrap();
        assert_eq!(lines[0].text, "dialog(1);");
        assert_eq!(lines[1].text, "return;");
        editor.follow_dialogue(lines[0].dialogue.unwrap())?;
        assert_eq!(editor.docs[1].name, "01009mayor_blackroot.dlg");
        assert_eq!(editor.docs[1].row, 0);
        editor.active = 0;
        editor.docs[0].start_edit()?;
        let source = editor.docs[0].draft.as_mut().unwrap();
        *source = source.replace("label row_1:", "do_nothing();\nlabel row_1:");
        editor.validate()?;
        let export = tempfile::tempdir()?;
        let path = export.path().join(&editor.docs[0].name);
        let batch = editor.edit_plan(&path)?;
        batch.publish()?;
        let output = native::Script::parse(&fs::read(path)?)?;
        assert_eq!(output.operation(batch.entries, 1)?.opcode, 4);
        assert_eq!(output.operation(batch.entries + 2, 1)?.opcode, 1);
        assert_eq!(output.header[..52], editor.docs[0].script.header[..52]);
        // Exercise an actual negative reply and verify the referenced
        // instruction after inserting code before it, including event jumps.
        let mut checked = false;
        for id in 1001..1100 {
            let assets = editor.assets.as_mut().unwrap();
            let (Some(d), Some(s)) = (assets.dialogue_path(id), assets.script_path(id)) else {
                continue;
            };
            let lines = native::NativeDialogue::parse(&assets.read(&d)?)?.lines;
            let Some((line, target)) = lines.iter().enumerate().find_map(|(i, r)| {
                r[5].trim()
                    .parse::<i32>()
                    .ok()
                    .filter(|n| *n < 0)
                    .map(|n| (i, (-n) as usize))
            }) else {
                continue;
            };
            let base = native::Script::parse(&assets.read(&s)?)?;
            let label = format!("label row_{target}:");
            let code = crate::structured::draft(&base)?
                .replace(&label, &format!("do_nothing();\n{label}"));
            let edit = crate::structured::compile(&base, &code)?;
            let dir = tempfile::tempdir()?;
            let name = Path::new(&s).file_name().unwrap();
            let plan = crate::structured::workspace::plan(
                edit,
                Path::new(name),
                None,
                &dir.path().join(name),
                None,
                Some(assets),
            )?;
            plan.publish()?;
            let rewritten = native::NativeDialogue::parse(&fs::read(
                dir.path().join(Path::new(&d).file_name().unwrap()),
            )?)?;
            let new = target + 1 + plan.entries;
            assert_eq!(rewritten.lines[line][5].trim(), format!("-{new}"));
            let edited = native::Script::parse(&fs::read(dir.path().join(name))?)?;
            for part in 0..3 {
                assert_eq!(
                    edited.operation(new, part)?.opcode,
                    base.operation(target, part)?.opcode
                );
            }
            println!(
                "{folder} script {id}, dialogue entry {line} resumed at {new} instead of {target}"
            );
            checked = true;
            break;
        }
        assert!(checked);
        let mut count = 0;
        for path in editor
            .library
            .resources
            .iter()
            .filter(|s| s.ends_with(".scr"))
        {
            let bytes = editor.assets.as_mut().unwrap().read(path)?;
            let script = native::Script::parse(&bytes)?;
            let lines =
                worlded_renaissance_v2::scripts::structured::render(&script, 0..script.rows.len())?;
            assert!(lines.len() >= script.rows.len());
            let source = crate::structured::text(&lines);
            let edit =
                crate::structured::compile(&script, &source).with_context(|| path.clone())?;
            if let Some(index) = edit
                .script
                .bytes()?
                .iter()
                .zip(&bytes)
                .position(|(a, b)| a != b)
            {
                bail!(
                    "{path} changed byte {index}, row {}",
                    index.saturating_sub(64) / 132
                );
            }
            assert_eq!(script.bytes()?, bytes);
            count += 1;
        }
        println!("{folder}: {count} native scripts recompiled byte-for-byte");
    }
    Ok(())
}

#[test]
fn edit_native_in_structured_and_follow_unsaved_call() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let path = dir.path().join("520.scr");
    let bytes = compiler::compile("dialog(1);", &[])?.bytes;
    fs::write(&path, &bytes)?;
    let mut editor = Editor::default();
    editor.open_file(&path)?;
    let doc = &mut editor.docs[0];
    doc.set_structured(true)?;
    doc.start_edit()?;
    doc.draft = Some(
        doc.draft
            .as_ref()
            .unwrap()
            .replace("dialog(1)", "dialog(9)"),
    );
    doc.dirty = true;
    doc.follow_source()?;
    assert_eq!(doc.follow.take(), Some(DialogueTarget::Line(9)));
    assert!(doc.set_structured(false).is_err());
    editor.validate()?;
    assert_eq!(fs::read(&path)?, bytes);
    assert!(editor.save(Cmd::Save)?);
    let doc = &mut editor.docs[0];
    assert!(!doc.dirty);
    assert_eq!(doc.script.operation(0, 1)?.values[0], 9);
    doc.set_structured(false)?;
    doc.set_structured(true)?;
    doc.start_edit()?;
    doc.draft = Some("broken(".into());
    assert!(editor.save(Cmd::Save).is_err());
    assert_eq!(
        native::Script::parse(&fs::read(path)?)?
            .operation(0, 1)?
            .values[0],
        9
    );
    Ok(())
}
