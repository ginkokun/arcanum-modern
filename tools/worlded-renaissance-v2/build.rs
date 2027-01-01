//! Both editors use the operation table generated from the engine headers.
use std::{env, fs, path::PathBuf};
fn main() {
    let path = "../worlded/src/script_labels.inc";
    println!("cargo:rerun-if-changed={path}");
    let header = fs::read_to_string(path).unwrap();
    let mut out = String::new();
    for (field, key, ty, count) in [
        ("conditionNames", "CONDITIONS", "&str", 53),
        ("actionNames", "ACTIONS", "&str", 142),
        ("conditionOperands", "CONDITION_MASKS", "u8", 53),
        ("actionOperands", "ACTION_MASKS", "u8", 142),
        ("conditionObjectOperands", "CONDITION_OBJECTS", "u8", 53),
        ("actionObjectOperands", "ACTION_OBJECTS", "u8", 142),
        ("attachmentNames", "ATTACHMENTS", "&str", 36),
    ] {
        let body = header
            .split_once(&format!("{field}[]="))
            .unwrap()
            .1
            .split_once('{')
            .unwrap()
            .1
            .split_once('}')
            .unwrap()
            .0;
        out.push_str(&format!("pub const {key}:[{ty};{count}]=[{body}];\n"));
    }
    let obj = "../../source/src/game/obj.h";
    println!("cargo:rerun-if-changed={obj}");
    let header = fs::read_to_string(obj).unwrap();
    let fields = header
        .lines()
        .map(str::trim)
        .skip_while(|s| *s != "OBJ_F_BEGIN,")
        .take_while(|s| *s != "OBJ_F_TRAP_END,")
        .filter_map(|s| s.strip_prefix("OBJ_F_")?.strip_suffix(','))
        .collect::<Vec<_>>();
    assert_eq!(fields[32], "SCRIPTS_IDX");
    assert_eq!(fields[238], "CRITTER_INVENTORY_LIST_IDX");
    out.push_str(&format!("pub const OBJECT_FIELDS:&[&str]=&{fields:?};\n"));
    fs::write(
        PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("operations.rs"),
        out,
    )
    .unwrap();
}
