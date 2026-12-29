//! Every library here is made up; no test looks at the Steam of the machine.
use super::*;
use std::{collections::BTreeMap, fs, os::unix::fs::symlink};

const STEAM: &str = ".local/share/Steam";

struct Home(tempfile::TempDir);

impl Home {
    fn new() -> Home {
        Home(tempfile::tempdir().unwrap())
    }

    fn at(&self, name: &str) -> PathBuf {
        self.0.path().canonicalize().unwrap().join(name)
    }

    fn put(&self, name: &str, data: &str) {
        let path = self.at(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, data).unwrap();
    }

    /// The list of libraries as Steam writes it now.
    fn libraries(&self, root: &str, paths: &[&Path]) {
        let mut list = "\"libraryfolders\"\n{\n\t\"contentstatsid\"\t\t\"-123\"\n".to_owned();
        fs::create_dir_all(self.at(root)).unwrap();
        for (n, path) in paths.iter().enumerate() {
            let here = path.join("steamapps/appmanifest_500810.acf").exists();
            // One that is away has the game, too.
            let app = if here || !path.exists() { "500810" } else { "1" };
            let path = path.to_str().unwrap().replace('\\', "\\\\").replace('"', "\\\"");
            list += &format!("\t\"{n}\"\n\t{{\n\t\t\"path\"\t\t\"{path}\"\n\t\t\"label\"\t\t\"\"\n\t\t\"apps\"\n\t\t{{\n\t\t\t\"228980\"\t\t\"1\"\n\t\t\t\"{app}\"\t\t\"1205548313\"\n\t\t}}\n\t}}\n");
        }
        self.put(&format!("{root}/steamapps/libraryfolders.vdf"), &(list + "}\n"));
    }

    fn state(&self, library: &str, folder: &str, flags: &str) {
        self.put(
            &format!("{library}/steamapps/appmanifest_500810.acf"),
            &format!("\"AppState\"\n{{\n\t\"appid\"\t\t\"500810\"\n\t\"name\"\t\t\"Arcanum: Of Steamworks and Magick Obscura\"\n\t\"StateFlags\"\t\t\"{flags}\"\n\t\"installdir\"\t\t\"{folder}\"\n\t\"UserConfig\"\n\t{{\n\t\t\"language\"\t\t\"english\"\n\t}}\n}}\n"),
        );
    }

    /// The folders as in build 1301960. Returns the one of the game.
    fn game(&self, library: &str) -> PathBuf {
        self.state(library, "Arcanum", "4");
        let app = format!("{library}/steamapps/common/Arcanum");
        self.put(&format!("{app}/SierraLauncher.exe"), "x");
        self.put(&format!("{app}/Arcanum/arcanum1.dat"), "x");
        self.at(&format!("{app}/Arcanum"))
    }

    fn find(&self) -> Search {
        let before = self.tree();
        let found = find(&self.at(""), None);
        assert_eq!(self.tree(), before, "something was written");
        found
    }

    fn tree(&self) -> BTreeMap<PathBuf, (std::time::SystemTime, Option<Vec<u8>>)> {
        fn walk(at: &Path, all: &mut BTreeMap<PathBuf, (std::time::SystemTime, Option<Vec<u8>>)>) {
            for entry in fs::read_dir(at).unwrap() {
                let path = entry.unwrap().path();
                let meta = path.symlink_metadata().unwrap();
                all.insert(path.clone(), (meta.modified().unwrap(), meta.is_file().then(|| fs::read(&path).unwrap())));
                if meta.is_dir() {
                    walk(&path, all);
                }
            }
        }
        let mut all = BTreeMap::new();
        walk(self.0.path(), &mut all);
        all
    }

    /// Nothing is found, and a note says why.
    fn refused(&self, why: &str) {
        let found = self.find();
        assert!(found.games.is_empty(), "{found:?}");
        assert!(found.notes.len() == 1 && found.notes[0].contains(why), "{found:?}");
        assert!(found.only().is_err());
    }
}

#[test]
fn the_game_is_found_once_through_all_links_of_steam() {
    let home = Home::new();
    let game = home.game(STEAM);
    fs::create_dir(home.at(".steam")).unwrap();
    symlink(home.at(STEAM), home.at(".steam/root")).unwrap();
    symlink(home.at(STEAM), home.at(".steam/steam")).unwrap();
    home.libraries(STEAM, &[&home.at(".steam/steam"), &home.at(STEAM)]);
    let found = home.find();
    assert_eq!(found, Search { games: vec![game.clone()], notes: vec![] });
    assert_eq!(found.only().unwrap(), game);
}

#[test]
fn the_game_is_found_in_every_place_of_steam() {
    for root in ROOTS {
        let home = Home::new();
        let game = home.game(root);
        assert_eq!(home.find().games, [game], "{root}");
    }
    let home = Home::new();
    let game = home.game("data/Steam");
    assert!(home.find().games.is_empty());
    assert_eq!(find(&home.at(""), Some(&home.at("data"))).games, [game]);
}

#[test]
fn the_game_is_found_on_a_card_with_a_difficult_name() {
    let home = Home::new();
    let card = "run/media/Моя \"карта\" \\ 1";
    let game = home.game(card);
    home.libraries(STEAM, &[&home.at(STEAM), &home.at(card)]);
    assert_eq!(home.find(), Search { games: vec![game.clone()], notes: vec![] });
    // The older form of the list.
    let path = home.at(card).to_str().unwrap().replace('\\', "\\\\").replace('"', "\\\"");
    home.put(
        &format!("{STEAM}/steamapps/libraryfolders.vdf"),
        &format!("\"LibraryFolders\"\n{{\n\t\"TimeNextStatsReport\"\t\t\"1\"\n\t\"1\"\t\t\"{path}\"\n}}\n"),
    );
    assert_eq!(home.find().games, [game]);
}

#[test]
fn a_card_that_is_not_there_is_named() {
    let home = Home::new();
    home.libraries(STEAM, &[&home.at("card")]);
    home.refused("card, which is not available now");
    // The folder of a drive that is not mounted.
    fs::create_dir(home.at("card")).unwrap();
    home.refused("card, which is not available now");
    // The older list does not say where the game is.
    let old = |path: PathBuf| format!("\"LibraryFolders\" {{ \"1\" \"{}\" }}", path.display());
    let list = format!("{STEAM}/steamapps/libraryfolders.vdf");
    home.put(&list, &old(home.at("no card")));
    home.refused("no card, which is not available now");
    home.put(&list, &old(home.at("card")));
    assert_eq!(home.find(), Search::default());
}

#[test]
fn a_copy_that_is_out_of_reach_leaves_the_choice_to_the_player() {
    let home = Home::new();
    let game = home.game(STEAM);
    home.libraries(STEAM, &[&home.at(STEAM), &home.at("card")]);
    let found = home.find();
    assert!(found.games == [game.clone()] && found.only().is_err(), "{found:?}");
    // The same while Steam is updating the other one.
    home.game("card");
    home.state("card", "Arcanum", "1030");
    let found = home.find();
    assert!(found.games == [game.clone()] && found.only().is_err(), "{found:?}");
    // A card that is away and never had the game does not matter.
    home.put(
        &format!("{STEAM}/steamapps/libraryfolders.vdf"),
        "\"libraryfolders\" { \"1\" { \"path\" \"/no such card\" \"apps\" { \"1\" \"1\" } } }",
    );
    assert_eq!(home.find().only().unwrap(), game);
}

#[test]
fn one_wrong_entry_does_not_hide_the_others() {
    let home = Home::new();
    let game = home.game("card");
    let card = home.at("card");
    home.put(
        &format!("{STEAM}/steamapps/libraryfolders.vdf"),
        &format!("\"libraryfolders\" {{ \"0\" {{ \"path\" \"card\" }} \"1\" {{ }} \"2\" {{ \"path\" \"{}\" }} }}", card.display()),
    );
    let found = home.find();
    assert!(found.games == [game] && found.notes.len() == 2, "{found:?}");
}

#[test]
fn between_two_copies_the_player_decides() {
    let home = Home::new();
    let games = [home.game(STEAM), home.game("card")];
    home.libraries(STEAM, &[&home.at(STEAM), &home.at("card")]);
    let found = home.find();
    assert_eq!(found.games, games);
    let error = found.only().unwrap_err().to_string();
    assert!(games.iter().all(|g| error.contains(g.to_str().unwrap())), "{error}");
    assert!(error.contains("--install-to"));
}

#[test]
fn without_steam_or_the_game_the_player_names_the_folder() {
    let home = Home::new();
    assert_eq!(home.find(), Search::default());
    home.put(
        &format!("{STEAM}/steamapps/libraryfolders.vdf"),
        &format!("\"libraryfolders\" {{ \"0\" {{ \"path\" \"{}\" \"apps\" {{ }} }} }}", home.at(STEAM).display()),
    );
    let found = home.find();
    assert_eq!(found, Search::default());
    assert!(found.only().unwrap_err().to_string().contains("--install-to"));
}

#[test]
fn a_game_that_steam_is_changing_is_left_alone() {
    let home = Home::new();
    let game = home.game(STEAM);
    // Installed, an update is waiting, the original game is running.
    for flags in ["4", "6", "8196", "8198"] {
        home.state(STEAM, "Arcanum", flags);
        assert_eq!(home.find().games, [game.clone()], "{flags}");
    }
    // Not installed, being updated, removed, checked, damaged.
    for flags in ["0", "2", "1026", "1030", "2052", "131076", "36", "132", "12", "20", "68"] {
        home.state(STEAM, "Arcanum", flags);
        home.refused("not ready");
    }
}

#[test]
fn a_folder_outside_the_library_is_refused() {
    let home = Home::new();
    home.game(STEAM);
    home.put("arcanum1.dat", "x");
    for name in ["..", ".", "", "a/b", "Arcanum/", "/", "../../../../.."] {
        home.state(STEAM, name, "4");
        home.refused("unexpected folder name");
    }
}

#[test]
fn a_folder_without_the_original_game_is_refused() {
    let home = Home::new();
    let game = home.game(STEAM);
    fs::remove_file(game.join("arcanum1.dat")).unwrap();
    home.refused("Arcanum/Arcanum");
    fs::remove_dir_all(game.parent().unwrap()).unwrap();
    home.refused("Arcanum");
    home.put(&format!("{STEAM}/steamapps/common/Arcanum/Arcanum/ARCANUM1.DAT"), "x");
    assert_eq!(home.find().games, [game.clone()]);
    // A player may have moved the game up, or copied it there.
    let app = game.parent().unwrap().to_owned();
    fs::write(app.join("arcanum1.dat"), "x").unwrap();
    let found = home.find();
    assert!(found.games == [game.clone(), app.clone()] && found.only().is_err());
    fs::remove_dir_all(&game).unwrap();
    assert_eq!(home.find().only().unwrap(), app);
}

#[test]
fn a_damaged_list_does_not_hide_another_library() {
    let home = Home::new();
    let game = home.game(STEAM);
    for list in ["\"libraryfolders\" {", "", "\"libraryfolders\" { \"0\" { \"path\" \"card\" } }"] {
        home.put(&format!("{STEAM}/steamapps/libraryfolders.vdf"), list);
        let found = home.find();
        assert!(found.games == [game.clone()] && found.notes.len() == 1, "{found:?}");
        // Another copy may be in the part that cannot be read.
        assert!(found.only().unwrap_err().to_string().contains(game.to_str().unwrap()));
    }
    let list = home.at(STEAM).join("steamapps/libraryfolders.vdf");
    fs::write(&list, vec![b' '; MAX_LIST as usize + 1]).unwrap();
    assert!(home.find().notes[0].contains("too long"));
    fs::remove_file(&list).unwrap();
    fs::create_dir(&list).unwrap();
    assert!(home.find().notes[0].contains("not a file"));
    // The list of another game under this name.
    let state = format!("{STEAM}/steamapps/appmanifest_500810.acf");
    home.put(&state, "\"AppState\" { \"appid\" \"1\" \"StateFlags\" \"4\" \"installdir\" \"Arcanum\" }");
    fs::remove_dir(&list).unwrap();
    home.refused("another game");
}

#[test]
fn only_a_whole_list_is_read() {
    let entry = |name: &str, value| (name.to_owned(), value);
    let word = |text: &str| Value::Text(text.to_owned());
    assert_eq!(
        parse("\u{feff}\"a\"{\"b\" \"1\\\\\\\"\\n\\t\"\r\n\"c\"{}}\"d\"\"\"").unwrap(),
        [
            entry("a", Value::Block(vec![entry("b", word("1\\\"\n\t")), entry("c", Value::Block(vec![]))])),
            entry("d", word("")),
        ]
    );
    for bad in ["\"a\"", "\"a", "\"a\\", "\"a\" {", "}", "{}", "\"a\" { \"b\" }", "a \"b\"", "\"a\" \"\\x\""] {
        assert!(parse(bad).is_err(), "{bad}");
    }
    let deep = |n| "\"a\"{".repeat(n) + &"}".repeat(n);
    assert!(parse(&deep(MAX_DEPTH)).is_ok() && parse(&deep(MAX_DEPTH + 1)).is_err());
    let twice = parse("\"a\" \"1\" \"A\" \"2\"").unwrap();
    assert!(text(&twice, "a").is_err());
}

#[test]
fn a_steam_that_another_one_lists_is_read_as_well() {
    // The first list names the folder of the second Steam as a library.
    let home = Home::new();
    let flatpak = ".var/app/com.valvesoftware.Steam/.local/share/Steam";
    let game = home.game("card");
    fs::create_dir_all(home.at(flatpak)).unwrap();
    home.libraries(STEAM, &[&home.at(STEAM), &home.at(flatpak)]);
    home.libraries(flatpak, &[&home.at(flatpak), &home.at("card")]);
    assert_eq!(home.find(), Search { games: vec![game], notes: vec![] });
}

#[test]
fn the_named_folder_can_be_copied_into_a_shell() {
    let game = PathBuf::from("/a card/$(x) it's `y`");
    let found = Search { games: vec![game], notes: vec!["a note".into()] };
    let error = found.only().unwrap_err().to_string();
    assert!(error.ends_with(r"--install-to '/a card/$(x) it'\''s `y`'"), "{error}");
}
