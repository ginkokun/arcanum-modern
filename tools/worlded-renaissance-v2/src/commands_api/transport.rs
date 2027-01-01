//! Stdio transport. A CLI, JSON-lines or MCP process owns one document.
use super::*;
use std::io::{self, BufRead, Write};

fn tools() -> Vec<Value> {
    let mut settings = schemars::generate::SchemaSettings::default();
    settings.inline_subschemas = true;
    let schema = serde_json::to_value(settings.into_generator().into_root_schema_for::<Command>())
        .expect("command schema");
    let alternatives = schema["oneOf"].as_array().expect("tagged command schema");
    alternatives
        .iter()
        .map(|variant| {
            let mut input = variant.clone();
            let name = input["properties"]["op"]["const"].clone();
            let description = input
                .as_object_mut()
                .unwrap()
                .remove("description")
                .unwrap_or(Value::Null);
            input["properties"].as_object_mut().unwrap().remove("op");
            input["required"]
                .as_array_mut()
                .unwrap()
                .retain(|v| v != "op");
            input["properties"]["if_revision"]=json!({"type":"integer","minimum":0,"description":"Reject this request if the map revision changed."});
            json!({"name":name,"description":description,"inputSchema":input})
        })
        .collect()
}

fn call(session: &mut Session, d: &mut Document, mut input: Value) -> Result<Value> {
    if let Some(expected) = input.as_object_mut().and_then(|o| o.remove("if_revision")) {
        ensure!(
            expected.as_u64() == Some(d.history.revision()),
            "Stale revision. Inspect the map again"
        );
    }
    let cmd = serde_json::from_value(input)?;
    session.execute(d, cmd)
}

fn mcp(session: &mut Session, d: &mut Document, request: Value) -> Option<Value> {
    let error = |code: i32, message: &str| json!({"jsonrpc":"2.0","id":request["id"],"error":{"code":code,"message":message}});
    if request["jsonrpc"] != "2.0" || !request["method"].is_string() {
        return Some(error(-32600, "Invalid request"));
    }
    let id = request.get("id")?;
    let result = match request["method"].as_str()? {
        "initialize" => json!({"protocolVersion":"2025-06-18","capabilities":{"tools":{}},
            "serverInfo":{"name":"worlded-renaissance-v2","version":env!("CARGO_PKG_VERSION")},
            "instructions":"Tile coordinates are absolute. Edits are in memory. Inspect status and validate before explicitly saving or exporting."}),
        "ping" => json!({}),
        "tools/list" => json!({"tools":tools()}),
        "tools/call" => {
            let p = &request["params"];
            let Some(name) = p["name"].as_str() else {
                return Some(error(-32602, "Missing tool name"));
            };
            let mut input = p.get("arguments").cloned().unwrap_or(json!({}));
            if !input.is_object() {
                return Some(error(-32602, "Expected an arguments object"));
            }
            input["op"] = json!(name);
            match call(session, d, input) {
                Ok(mut data) => {
                    if data["mimeType"] == "image/png" {
                        let png = data["data"].take();
                        data.as_object_mut().unwrap().remove("data");
                        json!({"content":[{"type":"image","data":png,"mimeType":"image/png"}],"structuredContent":data})
                    } else {
                        let text = data.to_string();
                        if !data.is_object() {
                            data = json!({"result":data});
                        }
                        json!({"content":[{"type":"text","text":text}],"structuredContent":data})
                    }
                }
                Err(e) => {
                    json!({"isError":true,"content":[{"type":"text","text":format!("{e:#}")}]})
                }
            }
        }
        _ => return Some(error(-32601, "Method not found")),
    };
    Some(json!({"jsonrpc":"2.0","id":id,"result":result}))
}

fn serve(
    session: &mut Session,
    d: &mut Document,
    protocol: bool,
    reader: impl BufRead,
    mut out: impl Write,
) -> Result<()> {
    for line in reader.lines() {
        let line = line?;
        if line.trim().is_empty() {
            continue;
        }
        let reply = if protocol {
            match serde_json::from_str(&line) {
                Ok(value) => match mcp(session, d, value) {
                    Some(r) => r,
                    None => continue,
                },
                Err(_) => {
                    json!({"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}})
                }
            }
        } else {
            let result = serde_json::from_str(&line)
                .map_err(anyhow::Error::from)
                .and_then(|v| call(session, d, v));
            match result {
                Ok(data) => json!({"ok":true,"revision":d.history.revision(),"result":data}),
                Err(e) => {
                    json!({"ok":false,"revision":d.history.revision(),"error":format!("{e:#}")})
                }
            }
        };
        serde_json::to_writer(&mut out, &reply)?;
        writeln!(out)?;
        out.flush()?;
    }
    Ok(())
}

#[derive(Default)]
struct Options {
    game: Option<PathBuf>,
    attach: Option<String>,
    names_from: Option<PathBuf>,
    module: String,
    map: Option<String>,
    mode: String,
    args: serde_json::Map<String, Value>,
    session: Session,
    input: Option<PathBuf>,
    save: bool,
    output: Option<PathBuf>,
}

fn parse(args: Vec<String>) -> Result<Options> {
    let mut opt = Options::default();
    let mut iter = args.into_iter().peekable();
    while let Some(token) = iter.next() {
        let mut next = || {
            iter.next()
                .with_context(|| format!("Missing value for {token}"))
        };
        match token.as_str() {
            "--game" => opt.game = Some(next()?.into()),
            "--attach" => opt.attach = Some(next()?),
            "--names-from" => opt.names_from = Some(next()?.into()),
            "--module" => opt.module = next()?,
            "--map" => opt.map = Some(next()?),
            "--campaign" | "--house" => {
                opt.module = "Arcanum".into();
            }
            "--output-root" => opt.session.output = Some(next()?.into()),
            "--catalog" => opt.session.catalog = Some(next()?.into()),
            "--write" => opt.session.allow_save = true,
            "--allow-playtest" => opt.session.allow_playtest = true,
            "--save" => opt.save = true,
            "--output" => opt.output = Some(next()?.into()),
            "--input" => opt.input = Some(next()?.into()),
            "--json" => (),
            "--mcp" | "--jsonl" | "--schema" | "--help" => {
                ensure!(opt.mode.is_empty(), "Multiple modes");
                opt.mode = token[2..].to_string();
            }
            _ if token.starts_with("--") => {
                let key = token[2..].replace('-', "_");
                let raw = if iter.peek().is_none_or(|s| s.starts_with("--")) {
                    "true".to_owned()
                } else {
                    iter.next().unwrap()
                };
                let value = if matches!(key.as_str(), "name" | "id" | "query" | "label" | "type")
                    && !(key == "id"
                        && matches!(
                            opt.mode.as_str(),
                            "set_script"
                                | "read_dialogue"
                                | "compile_dialogue"
                                | "read_script"
                                | "compile_script"
                                | "script_references"
                                | "reload_script"
                                | "go_landmark"
                                | "landmarks_go"
                        )) {
                    Value::String(raw)
                } else {
                    serde_json::from_str(&raw).unwrap_or(Value::String(raw))
                };
                ensure!(
                    opt.args.insert(key, value).is_none(),
                    "Duplicate argument {token}"
                );
            }
            _ => {
                if !opt.mode.is_empty() {
                    opt.mode.push('_');
                }
                opt.mode.push_str(&token.replace('-', "_"));
            }
        }
    }
    opt.mode = match opt.mode.as_str() {
        "search" => "search_project",
        "validate" => "validate_map",
        "modules_list" => "list_modules",
        "maps_list" => "list_maps",
        "landmarks_list" | "landmarks" => "list_landmarks",
        "landmarks_go" => "go_landmark",
        "objects_search" => "search_objects",
        "prototypes_search" => "search_prototypes",
        "inspect" => "inspect_region",
        "place" => "place_object",
        "terrain_paint" => "paint_ground",
        "render" => "render_region",
        _ => &opt.mode,
    }
    .to_owned();
    if matches!(opt.mode.as_str(), "search_objects" | "search_prototypes") {
        if let Some(name) = opt.args.remove("name") {
            ensure!(
                opt.args.insert("query".into(), name).is_none(),
                "Specify either --name or --query"
            );
        }
    }
    if opt.mode == "export_patch" {
        ensure!(
            !opt.save && opt.attach.is_none(),
            "Export a campaign patch without --save or --attach"
        );
        if let Some(output) = opt.output.take() {
            ensure!(
                opt.session.output.is_none(),
                "Use either --output DIR or --output-root DIR and --id ID"
            );
            let id = output
                .file_name()
                .and_then(|s| s.to_str())
                .context("Choose a new directory named after the patch ID")?;
            ensure!(
                map::valid_name(id) && output.ends_with(id),
                "Invalid patch directory"
            );
            if let Some(explicit) = opt.args.insert("id".into(), json!(id)) {
                ensure!(explicit == id, "The directory name must match --id");
            }
            opt.session.output = Some(
                output
                    .parent()
                    .filter(|p| !p.as_os_str().is_empty())
                    .unwrap_or_else(|| std::path::Path::new("."))
                    .to_path_buf(),
            );
        }
    }
    Ok(opt)
}

fn start(mut opt: Options) -> Result<()> {
    if opt.mode == "help" {
        println!("worlded-renaissance-v2 --game DIR --module NAME [--map NAME] COMMAND [--field VALUE...]
  --schema                list typed tools and arguments
  --mcp | --jsonl         stateful standard input/output sessions
  batch --input FILE      run a JSON array atomically in memory
  --campaign validate patch --id ID --input FILE
  --campaign export patch --input FILE --output DIRECTORY
                          apply the JSON array in memory and export under the directory name
  render difference --input FILE --center [x,y] --output FILE.png
  --write --save          explicitly persist pending module changes
  --campaign landmarks [--query NAME]  list world map destinations
  --campaign landmarks go --id ID     centre on a destination
  --names-from DIR        include translated prototype names from another edition
  --attach SESSION        use the private copy shared by the desktop editor
  --allow-playtest        allow an isolated Renaissance game in stateful sessions
  --output-root DIR       allow new modules, patches, houses and resources under DIR
  render --center [x,y] --output FILE.png");
        return Ok(());
    }
    if opt.mode == "schema" {
        println!("{}", json!({"tools":tools()}));
        return Ok(());
    }
    let exe = std::env::current_exe()?;
    let cwd = std::env::current_dir()?;
    let game = opt
        .game
        .or_else(|| {
            exe.ancestors()
                .skip(1)
                .chain(cwd.ancestors())
                .flat_map(|p| [p.to_owned(), p.join("game")])
                .find(|p| crate::installed_file(p, "arcanum1.dat").is_some())
        })
        .context("Pass --game DIR")?
        .canonicalize()?;
    ensure!(
        map::valid_name(&opt.module) || (opt.module.is_empty() && opt.mode == "list_modules"),
        "Pass --module NAME or --campaign"
    );
    ensure!(
        !opt.save || opt.session.allow_save,
        "--save requires --write"
    );
    ensure!(
        opt.output.is_none()
            || matches!(
                opt.mode.as_str(),
                "render_region" | "render_difference" | "get_sprite"
            ),
        "Unexpected --output"
    );
    let mut d = Document::open(&game, &opt.module)?;
    if let Some(name) = opt.map.as_deref().or_else(|| {
        (opt.attach.is_none() && d.campaign()).then_some(map::updates::housing::MAIN_MAP)
    }) {
        let resolved = name
            .parse::<i32>()
            .ok()
            .and_then(|id| d.maps.iter().find(|m| m.id == id))
            .map(|m| m.name.clone());
        d.load(resolved.as_deref().unwrap_or(name))?;
    }
    ensure!(
        !opt.session.allow_playtest || matches!(opt.mode.as_str(), "jsonl" | "mcp"),
        "Use --allow-playtest with --jsonl or --mcp"
    );
    let session = &mut opt.session;
    if let Some(other) = opt.names_from {
        let mut list = palette::objects(&mut d.assets);
        palette::alternate_names(&mut list, &other, &d.module)?;
        session.prototypes = Some(list);
    }
    if let Some(name) = opt.attach {
        ensure!(
            !session.allow_save && !session.allow_playtest && session.output.is_none(),
            "Use --attach without write, export or launch permissions"
        );
        session.attachment = Some(live::Client::connect(&mut d, &name)?);
    }
    if opt.mode == "mcp" || opt.mode == "jsonl" {
        ensure!(
            opt.args.is_empty() && !opt.save && opt.output.is_none() && opt.input.is_none(),
            "Unexpected session argument"
        );
        return serve(
            session,
            &mut d,
            opt.mode == "mcp",
            io::stdin().lock(),
            io::stdout().lock(),
        );
    }
    let batch = opt.mode == "batch";
    let mut outputs = Vec::new();
    if batch || opt.input.is_some() {
        ensure!(!batch || opt.args.is_empty(), "Unexpected batch argument");
        ensure!(
            batch
                || matches!(
                    opt.mode.as_str(),
                    "render_region"
                        | "render_difference"
                        | "validate_patch"
                        | "export_patch"
                        | "list_changes"
                        | "validate_map"
                        | "validate_house"
                        | "export_house"
                        | "suggest_house"
                ),
            "Use --input with batch, validation, rendering or export"
        );
        let inputs: Vec<Value> =
            serde_json::from_slice(&std::fs::read(opt.input.context("Expected --input FILE")?)?)?;
        ensure!(!inputs.is_empty(), "Empty command list");
        d.begin_transaction("Batch")?;
        for (index, item) in inputs.into_iter().enumerate() {
            let op = item["op"].as_str().context("Expected op")?;
            ensure!(
                !matches!(
                    op,
                    "commit_transaction"
                        | "rollback"
                        | "begin_transaction"
                        | "open_map"
                        | "new_map"
                        | "save_map_as"
                        | "create_module"
                        | "propose_changes"
                        | "refresh_attachment"
                        | "save_map"
                        | "export_module"
                        | "export_house"
                        | "export_patch"
                ),
                "Use a session for {op}"
            );
            ensure!(
                !(matches!(op, "compile_script" | "compile_dialogue") && item["export"] == true),
                "Export outside a batch"
            );
            let output =
                call(session, &mut d, item).with_context(|| format!("Operation {}", index + 1))?;
            if batch {
                outputs.push(output);
            }
        }
        d.commit_transaction()?;
    }
    let mut result = if batch {
        json!({"results":outputs})
    } else {
        opt.args.insert("op".into(), json!(opt.mode));
        call(session, &mut d, Value::Object(opt.args))?
    };
    if let Some(output) = opt.output {
        ensure!(
            result["mimeType"] == "image/png",
            "Use --output with render_region, render_difference or get_sprite"
        );
        let parent = output
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .unwrap_or(std::path::Path::new("."))
            .canonicalize()?;
        ensure!(
            !parent.starts_with(game.join("modules")) && !parent.starts_with(game.join("data")),
            "Write previews outside game data"
        );
        ensure!(
            output
                .extension()
                .is_some_and(|s| s.eq_ignore_ascii_case("png")),
            "Expected a .png output file"
        );
        let png = STANDARD.decode(result["data"].as_str().context("No image")?)?;
        std::fs::File::create_new(&output)?.write_all(&png)?;
        result.as_object_mut().unwrap().remove("data");
        result["path"] = json!(output);
    }
    if !result.is_object() && (opt.save || d.map.as_ref().is_some_and(Map::has_edits)) {
        result = json!({"result":result});
    }
    if opt.save {
        session.execute(&mut d, Command::SaveMap {})?;
        result["saved"] = json!(true);
    }
    if matches!(opt.mode.as_str(), "export_patch" | "export_house") {
        result["campaign_saved"] = json!(false);
    } else if d.map.as_ref().is_some_and(Map::has_edits) {
        result["in_memory_only"] = json!(true);
    }
    println!("{result}");
    Ok(())
}

pub fn run() -> bool {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let mut it = args.iter();
    let mut headless = false;
    while let Some(s) = it.next() {
        match s.as_str() {
            "--module" | "--map" | "--game" | "--reference" => {
                it.next();
            }
            "--campaign" | "--house" | "-unassigned" => (),
            _ if s.starts_with("-mod:") => (),
            _ => {
                headless = true;
                break;
            }
        }
    }
    if !headless {
        return false;
    }
    #[cfg(windows)]
    unsafe {
        use windows_sys::Win32::System::Console::{AttachConsole, ATTACH_PARENT_PROCESS};
        AttachConsole(ATTACH_PARENT_PROCESS);
    }
    if let Err(e) = parse(args).and_then(start) {
        eprintln!("{}", json!({"error":format!("{e:#}")}));
        std::process::exit(1);
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn create_register_and_reopen_module_through_json() -> Result<()> {
        let root = tempfile::tempdir()?;
        let data = root.path().join("data/module template");
        std::fs::create_dir_all(data.join("terrain"))?;
        std::fs::write(data.join("terrain/terrain.mes"), b"{0}{grass}\n{1}{dirt}")?;
        std::fs::create_dir_all(data.join("dlg"))?;
        std::fs::write(
            data.join("dlg/00012_Hello.dlg"),
            b"{1}{Hello}{}{}{}{0}{}\r\n",
        )?;
        let mut d = Document::open(root.path(), "Fixture")?;
        let mut session = Session::default();
        let create = json!({"op":"create_module","multiplayer":true});
        assert!(call(&mut session, &mut d, create.clone()).is_err());
        assert!(!root.path().join("modules/Fixture").exists());
        session.allow_save = true;
        call(&mut session, &mut d, create.clone())?;
        assert!(call(&mut session, &mut d, create).is_err());
        assert!(root.path().join("modules/Fixture/mp.txt").is_file());
        let mut run = |cmd: Value| call(&mut session, &mut d, cmd);
        assert!(run(json!({"op":"new_map","width":127,"height":128})).is_err());
        run(json!({"op":"new_map","width":128,"height":128}))?;
        run(json!({"op":"paint_terrain","sx":0,"sy":0,"terrain":1}))?;
        run(json!({"op":"set_start","x":11,"y":12}))?;
        assert!(run(json!({"op":"new_map","width":128,"height":128})).is_err());
        let save = json!({"op":"save_map_as","name":"Landing"});
        run(save.clone())?;
        assert!(run(save).is_err());
        let dlg = run(json!({"op":"read_dialogue","id":12}))?;
        let compiled = run(json!({"op":"compile_dialogue","source":dlg["source"]}))?;
        assert_eq!(compiled["dlg"], dlg["dlg"]);
        let mut reopened = Document::open(root.path(), "Fixture")?;
        reopened.load("Landing")?;
        let m = reopened.map.as_ref().unwrap();
        assert_eq!((m.info.x, m.info.y), (11, 12));
        let info = call(
            &mut session,
            &mut reopened,
            json!({"op":"inspect_terrain","sx":0,"sy":0}),
        )?;
        assert_eq!(info["primary"], 1);
        Ok(())
    }

    #[test]
    fn cli_patch_directory_is_the_package_name() -> Result<()> {
        let options =
            |args: &str| parse(args.split_ascii_whitespace().map(str::to_owned).collect());
        let opt =
            options("--campaign export patch --input edits.json --output review/test.garden")?;
        assert_eq!(opt.mode, "export_patch");
        assert_eq!(opt.args["id"], "test.garden");
        assert_eq!(opt.session.output, Some(PathBuf::from("review")));
        assert!(opt.output.is_none());
        assert!(options("export patch --id other --output test.garden").is_err());
        assert!(options("export patch --output-root review --output test.garden").is_err());
        assert!(options("export patch --output test.garden --save").is_err());
        assert!(options("export patch --output ..").is_err());
        Ok(())
    }

    fn fixture() -> (tempfile::TempDir, Document) {
        let root = tempfile::tempdir().unwrap();
        let data = root.path().join("modules/Fixture/terrain");
        std::fs::create_dir_all(&data).unwrap();
        std::fs::write(data.join("terrain.mes"), b"{0}{grass}").unwrap();
        let mut d = Document::open(root.path(), "Fixture").unwrap();
        d.blank().unwrap();
        (root, d)
    }

    #[test]
    fn landmarks_preserve_unsaved_edits_on_the_campaign_map() -> Result<()> {
        let root = tempfile::tempdir()?;
        let data = root.path().join("modules/Arcanum");
        std::fs::create_dir_all(data.join("mes"))?;
        std::fs::create_dir_all(data.join("terrain"))?;
        std::fs::write(data.join("terrain/terrain.mes"), b"{0}{grass}")?;
        std::fs::write(
            data.join("mes/gamearea.mes"),
            b"{0}{0,0,0,0/Unknown/}\n{1}{286,110,-90,0/Lake/West bank}\n{8}{789,721,0,0/Camp/}",
        )?;
        let mut d = Document::open(root.path(), "Arcanum")?;
        d.blank()?;
        d.map.as_mut().unwrap().info.name = crate::landmarks::MAIN_MAP.to_owned();
        let before = d.map.as_ref().unwrap().pending_files();
        let mut session = Session::default();
        let mut run = |cmd: Value| call(&mut session, &mut d, cmd);
        let all = run(json!({"op":"list_landmarks"}))?;
        assert_eq!(all["total"], 2);
        let row = run(json!({"op":"list_landmarks","query":"west"}))?;
        assert_eq!(row["results"][0]["id"], 1);
        run(json!({"op":"set_script","id":9,"x":286,"y":110}))?;
        let jump = |id: i32| json!({"op":"go_landmark","id":id});
        assert_eq!(run(jump(8))?["center"], json!([789, 721]));
        assert!(run(jump(0)).is_err());
        assert_eq!(run(jump(1))?["center"], json!([286, 110]));
        let tile = json!({"op":"inspect_region","x":286,"y":110});
        assert_eq!(run(tile)?["tiles"][0]["script"]["id"], 9);
        run(json!({"op":"undo"}))?;
        assert_eq!(d.map.as_ref().unwrap().pending_files(), before);
        Ok(())
    }
    #[test]
    fn tools_have_independent_schemas() {
        let mut names = std::collections::HashSet::new();
        for tool in tools() {
            let name = tool["name"].as_str().unwrap();
            assert!(names.insert(name.to_owned()));
            let schema = &tool["inputSchema"];
            assert_eq!(schema["type"], "object");
            assert!(schema["properties"]["op"].is_null());
            assert!(!schema.to_string().contains("#/$defs/"), "{name}");
            assert!(tool["description"].is_string(), "{name}");
        }
        assert!(names.contains("set_script"));
    }
    #[test]
    fn playtest_requires_explicit_session_permission() {
        let (_root, mut d) = fixture();
        let mut session = Session::default();
        for name in ["start_playtest", "playtest_status", "stop_playtest"] {
            assert!(tools().iter().any(|t| t["name"] == name));
        }
        let start = || json!({"op":"start_playtest","at":[1,2],"hour":10});
        let err = call(&mut session, &mut d, start()).unwrap_err();
        assert!(err.to_string().contains("--allow-playtest"));
        session.allow_playtest = true;
        assert!(call(&mut session, &mut d, start())
            .unwrap_err()
            .to_string()
            .contains("Register"));
        assert!(!session.player.running());
    }
    #[test]
    fn mcp_notifications_errors_and_revision_guards() {
        let (_root, mut d) = fixture();
        let mut session = Session::default();
        let request = |name: &str, args: Value| json!({"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":name,"arguments":args}});
        let revision = d.history.revision();
        let requests = [
            json!({"jsonrpc":"2.0","id":1,"method":"initialize"}),
            json!({"jsonrpc":"2.0","method":"notifications/initialized"}),
            json!({"jsonrpc":"2.0","id":2,"method":"ping"}),
            request("begin_transaction", json!({"label":"Test"})),
            request(
                "set_blocked",
                json!({"x":12,"y":14,"blocked":true,"if_revision":revision}),
            ),
            request("commit_transaction", json!({})),
            request("undo", json!({"if_revision":revision})),
            request("undo", json!({})),
            request("redo", json!({})),
            request("set_blocked", json!({"x":-1,"y":14,"blocked":false})),
            request("save_map", json!({})),
            request("status", json!({"unknown":1})),
        ];
        let stream = requests
            .iter()
            .map(Value::to_string)
            .collect::<Vec<_>>()
            .join("\n");
        let mut reply = vec![];
        serve(&mut session, &mut d, true, stream.as_bytes(), &mut reply).unwrap();
        let rows: Vec<Value> = String::from_utf8(reply)
            .unwrap()
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert_eq!(rows.len(), 11);
        assert_eq!(rows[0]["result"]["protocolVersion"], "2025-06-18");
        assert_eq!(rows[1]["result"], json!({}));
        for (i, r) in rows.iter().enumerate().skip(2) {
            assert_eq!(
                r["result"]["isError"] == true,
                matches!(i, 5 | 8..=10),
                "{i} {r}"
            );
        }
        assert_eq!(
            rows[7]["result"]["structuredContent"]["history"],
            json!(["Test"])
        );
    }
}

#[cfg(test)]
mod scripts_test {
    use super::*;
    #[test]
    fn unsaved_references_and_script_compilation() -> Result<()> {
        let root = tempfile::tempdir()?;
        let data = root.path().join("modules/Fixture");
        std::fs::create_dir_all(data.join("terrain"))?;
        std::fs::create_dir_all(data.join("scr"))?;
        std::fs::write(data.join("terrain/terrain.mes"), b"{0}{grass}")?;
        std::fs::write(
            data.join("scr/00121fixture.scr"),
            crate::compiler::compile("return;", &[])?.bytes,
        )?;
        let mut d = Document::open(root.path(), "Fixture")?;
        d.blank()?;
        let mut session = Session::default();
        let preview = call(&mut session, &mut d, json!({"op":"read_script","id":121}))?;
        assert_eq!(preview["archive"], false);
        assert!(preview["lines"].as_u64().unwrap() > 0);
        let mut run = |cmd: Value| call(&mut session, &mut d, cmd);
        let refs = json!({"op":"script_references","all":false,"id":121});
        run(json!({"op":"begin_transaction"}))?;
        run(json!({"op":"set_script","id":190,"x":17,"y":32,"flags":6,"counters":[3,5,7,9]}))?;
        run(json!({"op":"set_script","id":121,"x":17,"y":32}))?;
        let row = run(refs.clone())?;
        assert_eq!(row["results"][0]["kind"], "tile");
        assert_eq!(row["results"][0]["x"], 17);
        let tile = run(json!({"op":"inspect_region","x":17,"y":32}))?;
        assert_eq!(tile["tiles"][0]["script"]["counters"], json!([3, 5, 7, 9]));
        run(json!({"op":"rollback"}))?;
        assert_eq!(run(refs)?["results"], json!([]));
        assert!(
            run(json!({"op":"compile_script","source":"return;","id":121,"export":true})).is_err()
        );
        Ok(())
    }
}
