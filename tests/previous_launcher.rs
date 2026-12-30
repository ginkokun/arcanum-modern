// Compiled inside the last public launcher's install::tests module.
// HTTP responses use the real index, checksums and runtime from CI.
#[test]
fn previous_launcher_upgrade() -> Result<()> {
    // Check that an already installed reader can still understand the public file.
    let config = fs::read(std::env::var_os("CANDIDATE_LAUNCHER_CONFIG").unwrap())?;
    assert!(config.len() <= 8192);
    crate::source::Source::parse(&config)?;
    let dir = tempdir()?;
    let root = dir.path();
    let packages = std::path::PathBuf::from(std::env::var_os("RENAISSANCE_UPDATE_DIR").unwrap());
    let index = fs::read(packages.join("renaissance-update.json"))?;
    let metadata: serde_json::Value = serde_json::from_slice(&index)?;
    let tag = metadata["tag"].as_str().unwrap();
    let package = metadata["packages"].as_array().unwrap().iter()
        .find(|p| p["target"] == TARGET).unwrap();
    let name = package["archive"].as_str().unwrap();
    assert_eq!(std::path::Path::new(name).file_name().unwrap(), name);
    let zip = fs::read(packages.join(name))?;
    let sums = fs::read(packages.join("SHA256SUMS.txt"))?;
    fixture(root, BUILD_VERSION);
    put(root, "modern-ui/launcher.json", b"{}");
    let mut app = App::new(root.into(), vec![], false);
    let responses = &mut Arc::get_mut(&mut app).unwrap().responses;
    // Older launchers should keep using the compatible top-level feed.
    let mut routed: serde_json::Value = serde_json::from_slice(crate::source::GITHUB_FIXTURE)?;
    routed["routes"] = serde_json::json!([{
        "minimum": tag.trim_start_matches('v'),
        "source": {"format": 1, "repository": "https://github.com/example/next"}
    }]);
    responses.insert(crate::source::LOCATION.into(), serde_json::to_vec(&routed)?);
    let mut assets = Vec::new();
    for (file, bytes) in [(name, zip), ("renaissance-update.json", index.clone()), ("SHA256SUMS.txt", sums)] {
        let url = format!("https://github.com/adraenor/arcanum-modern/releases/download/{tag}/{file}");
        assets.push(serde_json::json!({"name":file,"size":bytes.len(),"browser_download_url":url}));
        responses.insert(url, bytes);
    }
    let api = "https://api.github.com/repos/adraenor/arcanum-modern/releases";
    let release = serde_json::json!({"tag_name":tag,"published_at":"today","body":"Candidate","assets":assets});
    responses.insert(format!("{api}/latest"), serde_json::to_vec(&release)?);
    responses.insert(format!("{api}?per_page=30&page=1"), serde_json::to_vec(&[release])?);
    app.update();
    assert_eq!(app.phase(), Phase::RestartPending, "upgrade {BUILD_VERSION} -> {tag}");
    let manifest = read_manifest(root)?;
    assert_eq!(format!("v{}", manifest.version), tag);
    assert_eq!(fs::read(root.join("modern-ui/launcher.json"))?, b"{}");
    for (path, expected) in &manifest.sha256 {
        assert_eq!(&file_hash(&root.join(path))?, expected, "{path}");
    }
    println!("Verified {BUILD_VERSION} -> {tag} for {TARGET} ({} files)", manifest.sha256.len());
    Ok(())
}
