// Compiled in each released launcher's install::tests module.
#[test]
fn distributed_package_upgrade() -> Result<()> {
    let path = std::env::var("RENAISSANCE_LAUNCHER_PACKAGE")?;
    let tag = std::env::var("RELEASE_TAG")?;
    assert_eq!(version(BUILD_VERSION), version(&std::env::var("OLD_VERSION")?));
    let payload = tempdir()?;
    let next = unpack(
        Path::new(&path),
        payload.path(),
        &tag,
        &manifest_digest(File::open(&path)?)?,
    )?;
    let installed = tempdir()?;
    let root = installed.path();
    fixture(root, BUILD_VERSION);
    let personal = [
        "modern-ui/launcher.json",
        "modern-ui/settings.ini",
        "modules/Arcanum/Save/SlotAuto.tfaf",
        "ArcanumModern/licenses/COPYING",
    ];
    for path in personal {
        put(root, path, b"preserve");
    }
    install(root, payload.path(), &next)?;
    assert_eq!(read_manifest(root)?.version, next.version);
    for path in personal {
        assert_eq!(fs::read(root.join(path))?, b"preserve");
    }
    for (name, hash) in next.sha256 {
        assert_eq!(file_hash(&root.join(&name))?, hash, "{name}");
    }
    Ok(())
}
