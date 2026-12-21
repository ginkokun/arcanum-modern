//! Linux-only defaults for the existing opt-in HD loader. The engine is still
//! the only reader of the active slot and validator of its contents.
use std::{
    ffi::{OsStr, OsString},
    fs,
    os::unix::fs::MetadataExt,
    path::{Component, Path, PathBuf},
    process::Command,
};

const STORE: &str = "ARC_HD_STORE";
const FEATURES: [&str; 2] = ["ARC_HD_STATIC", "ARC_HD_ACTOR"];

fn data_home(xdg: Option<&OsStr>, home: Option<&OsStr>) -> Option<PathBuf> {
    if let Some(path) = xdg.map(Path::new).filter(|path| path.is_absolute()) {
        Some(path.to_owned())
    } else {
        home.map(Path::new)
            .filter(|path| path.is_absolute())
            .map(|path| path.join(".local/share"))
    }
}

fn trusted_store(root: &Path, base: &Path, uid: u32) -> Option<PathBuf> {
    let store = base.join("ArcanumRenaissance/hd-store");
    if !store.is_absolute() {
        return None;
    }

    // Reject links and unsafe parents. Do not repair permissions or read the
    // slot contents here. Root-owned system ancestors are allowed.
    let mut prefix = PathBuf::new();
    for component in store.components() {
        if !matches!(component, Component::RootDir | Component::Normal(_)) {
            return None;
        }
        prefix.push(component);
        let meta = fs::symlink_metadata(&prefix).ok()?;
        if !meta.is_dir() || (meta.uid() != uid && meta.uid() != 0) || meta.mode() & 0o022 != 0 {
            return None;
        }
        if (prefix == base || prefix == store || prefix == base.join("ArcanumRenaissance"))
            && meta.uid() != uid
        {
            return None;
        }
    }

    let install = root.canonicalize().ok()?;
    if store.starts_with(&install) || install.starts_with(&store) {
        return None;
    }
    let slot = fs::symlink_metadata(store.join("active")).ok()?;
    if !slot.is_file() || slot.uid() != uid || slot.mode() & 0o022 != 0 {
        return None;
    }
    Some(store)
}

fn configure(
    command: &mut Command,
    root: &Path,
    uid: u32,
    env: impl Fn(&str) -> Option<OsString>,
) {
    // Even an intentionally empty developer setting is an explicit override.
    if env(STORE).is_some() {
        return;
    }
    let xdg = env("XDG_DATA_HOME");
    let home = env("HOME");
    let Some(store) = data_home(xdg.as_deref(), home.as_deref())
        .and_then(|base| trusted_store(root, &base, uid))
    else {
        return;
    };

    command.env(STORE, store);
    for feature in FEATURES {
        if env(feature).is_none() {
            command.env(feature, "1");
        }
    }
}

#[cfg(target_os = "linux")]
pub(super) fn configure_game(command: &mut Command, root: &Path) {
    configure(command, root, unsafe { libc::geteuid() }, |name| {
        std::env::var_os(name)
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        collections::BTreeMap,
        os::unix::fs::{symlink, PermissionsExt},
    };

    fn setup() -> (tempfile::TempDir, PathBuf, PathBuf) {
        // The entire candidate path is checked, so normal /tmp is not a
        // trusted ancestor. Only a fresh synthetic directory in HOME is used.
        let scratch = tempfile::tempdir_in(std::env::var_os("HOME").unwrap()).unwrap();
        let data = scratch.path().join("data");
        let game = scratch.path().join("game");
        fs::create_dir(&game).unwrap();
        (scratch, data, game)
    }

    fn set_up_store(data: &Path) -> PathBuf {
        let store = data.join("ArcanumRenaissance/hd-store");
        fs::create_dir_all(&store).unwrap();
        // Intentionally not a valid engine manifest. Discovery must not read,
        // rewrite or validate the contents of the slot.
        fs::write(store.join("active"), b"synthetic unread slot").unwrap();
        store
    }

    fn envs(command: &Command) -> BTreeMap<OsString, OsString> {
        command
            .get_envs()
            .filter_map(|(name, value)| Some((name.to_owned(), value?.to_owned())))
            .collect()
    }

    #[test]
    fn data_home_only_from_absolute_xdg_or_home() {
        assert_eq!(
            data_home(Some(OsStr::new("/data")), Some(OsStr::new("/home/test"))),
            Some("/data".into())
        );
        assert_eq!(
            data_home(Some(OsStr::new("relative")), Some(OsStr::new("/home/test"))),
            Some("/home/test/.local/share".into())
        );
        assert_eq!(data_home(Some(OsStr::new("")), Some(OsStr::new("relative"))), None);
        assert_eq!(data_home(None, None), None);
    }

    #[test]
    fn only_a_preexisting_trusted_slot_configures_a_command() {
        let (_scratch, data, game) = setup();
        let uid = unsafe { libc::geteuid() };
        let setting = |name: &str| {
            (name == "XDG_DATA_HOME").then(|| data.clone().into_os_string())
        };
        let mut command = Command::new("synthetic-no-spawn");
        configure(&mut command, &game, uid, setting);
        assert!(envs(&command).is_empty() && !data.exists());

        let store = set_up_store(&data);
        configure(&mut command, &game, uid, setting);
        let env = envs(&command);
        assert_eq!(env.get(OsStr::new(STORE)), Some(&store.clone().into_os_string()));
        assert_eq!(env.get(OsStr::new("ARC_HD_STATIC")), Some(&"1".into()));
        assert_eq!(env.get(OsStr::new("ARC_HD_ACTOR")), Some(&"1".into()));
        assert!(!env.contains_key(OsStr::new("ARC_HD_AMBIENT")));
        // The retry updates the original Command, so it must preserve the HD
        // attachment without resolving the store a second time.
        crate::platform::software(&mut command);
        let retry = envs(&command);
        for (name, value) in env {
            assert_eq!(retry.get(&name), Some(&value));
        }
        assert_eq!(retry.get(OsStr::new("SDL_RENDER_DRIVER")), Some(&"software".into()));
        assert_eq!(fs::read(store.join("active")).unwrap(), b"synthetic unread slot");

        let restricted = || trusted_store(&game, &data, uid);
        assert_eq!(restricted(), Some(store.clone()));
        assert_eq!(trusted_store(&store, &data, uid), None);
        assert_eq!(trusted_store(&game, &data.join("../data"), uid), None);
        assert_eq!(trusted_store(data.parent().unwrap(), &data, uid), None);
        assert_eq!(trusted_store(&game, &data, uid.wrapping_add(1)), None);
        fs::set_permissions(&data, fs::Permissions::from_mode(0o777)).unwrap();
        assert_eq!(restricted(), None);
        fs::set_permissions(&data, fs::Permissions::from_mode(0o700)).unwrap();
        fs::remove_file(store.join("active")).unwrap();
        assert_eq!(restricted(), None);
        symlink(game.join("not-present"), store.join("active")).unwrap();
        assert_eq!(restricted(), None);
        fs::remove_file(store.join("active")).unwrap();
        fs::create_dir(store.join("active")).unwrap();
        assert_eq!(restricted(), None);
        fs::remove_dir(store.join("active")).unwrap();
        fs::remove_dir(&store).unwrap();
        symlink(&game, &store).unwrap();
        assert_eq!(restricted(), None);
    }

    #[test]
    fn explicit_store_or_feature_values_are_never_overridden() {
        let (_scratch, data, game) = setup();
        let store = set_up_store(&data);
        let uid = unsafe { libc::geteuid() };
        for explicit in ["", "/developer/hd", "relative-developer-value"] {
            let mut command = Command::new("synthetic-no-spawn");
            command.env(STORE, explicit);
            configure(&mut command, &game, uid, |name| match name {
                STORE => Some(explicit.into()),
                "XDG_DATA_HOME" => Some(data.clone().into_os_string()),
                _ => None,
            });
            assert_eq!(
                envs(&command),
                BTreeMap::from([(STORE.into(), explicit.into())])
            );
        }
        let mut command = Command::new("synthetic-no-spawn");
        command.env("ARC_HD_ACTOR", "0").env("ARC_HD_AMBIENT", "1");
        configure(&mut command, &game, uid, |name| match name {
            "ARC_HD_ACTOR" => Some("0".into()),
            "ARC_HD_AMBIENT" => Some("1".into()),
            "XDG_DATA_HOME" => Some(data.clone().into_os_string()),
            _ => None,
        });
        let env = envs(&command);
        assert_eq!(env.get(OsStr::new(STORE)), Some(&store.into_os_string()));
        assert_eq!(env.get(OsStr::new("ARC_HD_ACTOR")), Some(&"0".into()));
        assert_eq!(env.get(OsStr::new("ARC_HD_STATIC")), Some(&"1".into()));
        assert_eq!(env.get(OsStr::new("ARC_HD_AMBIENT")), Some(&"1".into()));
    }
}
