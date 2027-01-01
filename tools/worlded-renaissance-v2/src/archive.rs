//! DAT1 writer. The table follows the payload length word and ends with a
//! GUID, the signature, the total filename buffer size and the index size.
use super::*;
use flate2::{write::ZlibEncoder, Compression};
use std::io::{BufWriter, Write};

fn include(name: &str) -> bool {
    !matches!(
        name.split('/').next(),
        Some("save" | "players" | "tigcache")
    )
}

fn put(out: &mut Vec<u8>, n: usize) -> Result<()> {
    out.extend(u32::try_from(n).context("DAT exceeds 4 GiB")?.to_le_bytes());
    Ok(())
}

impl Assets {
    fn encode_module(&mut self, file: File, folder: &Path) -> Result<u64> {
        let mut writer = BufWriter::new(file);
        let mut entries = BTreeMap::new();
        for path in self.files.keys().filter(|n| include(n)) {
            ensure!(
                path.split('/')
                    .all(|c| !c.is_empty() && c != "." && c != ".." && !c.contains([':', '\0'])),
                "Invalid module path"
            );
            let original = match &self.files[path] {
                Source::Loose(file) => file
                    .strip_prefix(folder)?
                    .to_str()
                    .context("Invalid filename")?
                    .replace('\\', "/"),
                Source::Packed { .. } => self
                    .archive_names
                    .as_ref()
                    .and_then(|n| n.get(path))
                    .context("Missing DAT filename")?
                    .clone(),
            };
            ensure!(
                key(&original) == *path
                    && !original.starts_with(['/', '.'])
                    && !original.contains("//"),
                "Invalid DAT path"
            );
            for (end, _) in original.match_indices('/') {
                let directory = &original[..end];
                let normalized = key(directory);
                ensure!(!self.files.contains_key(&normalized), "Ambiguous directory");
                entries
                    .entry(normalized)
                    .or_insert_with(|| (directory.to_owned(), true));
            }
            entries.insert(path.clone(), (original, false));
        }
        ensure!(!entries.is_empty(), "Empty module");
        let mut index = Vec::new();
        put(&mut index, entries.len())?;
        let mut offset = 0usize;
        let mut names = 0usize;
        // TIG compares names case-insensitively with backslash separators.
        let mut entries: Vec<_> = entries.into_iter().collect();
        entries.sort_by_cached_key(|(name, _)| name.replace('/', "\\"));
        for (name, (spelling, directory)) in entries {
            let path = spelling.replace('/', "\\");
            let (encoded, _, error) = WINDOWS_1252.encode(&path);
            ensure!(!error && encoded.len() < 260, "Invalid DAT filename {path}");
            put(&mut index, encoded.len() + 1)?;
            index.extend_from_slice(&encoded);
            index.push(0);
            names += encoded.len() + 1;
            put(&mut index, 0)?; // Reader replaces the in-memory name pointer.
            if directory {
                put(&mut index, 0x400)?;
                index.extend([0; 12]);
            } else {
                let plain = self.read(&name)?;
                let mut encoder = ZlibEncoder::new(Vec::new(), Compression::default());
                encoder.write_all(&plain)?;
                let compressed = encoder.finish()?;
                let (flags, bytes) = if compressed.len() < plain.len() {
                    (2, &compressed)
                } else {
                    (1, &plain)
                };
                for field in [flags, plain.len(), bytes.len(), offset] {
                    put(&mut index, field)?;
                }
                writer.write_all(bytes)?;
                offset += bytes.len();
            }
            ensure!(index.len() <= MAX_FILE - 28, "Oversize DAT index");
        }
        let length = u32::try_from(offset + 4)?;
        writer.write_all(&length.to_le_bytes())?;
        index.extend(crate::guid()?);
        index.extend(b"1TAD");
        put(&mut index, names)?;
        let size = index.len() + 4;
        put(&mut index, size)?;
        writer.write_all(&index)?;
        writer.flush()?;
        writer.get_ref().sync_all()?;
        Ok(u64::from(length) + size as u64)
    }

    pub fn pack_module(root: &Path, module: &str, replace: bool) -> Result<u64> {
        Self::write_module(root, module, replace, None)
    }

    pub(crate) fn export_module(root: &Path, module: &str, output: &Path) -> Result<u64> {
        Self::write_module(root, module, false, Some(output))
    }

    fn write_module(
        root: &Path,
        module: &str,
        replace: bool,
        output: Option<&Path>,
    ) -> Result<u64> {
        ensure!(
            Path::new(module).file_name().and_then(|v| v.to_str()) == Some(module)
                && !module.contains(['/', '\\', ':'])
                && !module.ends_with(['.', ' ']),
            "Invalid module name"
        );
        ensure!(
            !matches!(
                module.to_lowercase().as_str(),
                "arcanum" | "vormantown" | "vormantown (français)"
            ),
            "Protected module"
        );
        let parent = root.join("modules");
        let folder = parent.join(module);
        let archive = format!("{module}.dat");
        let dest = crate::installed_file(&parent, &archive).unwrap_or_else(|| parent.join(archive));
        ensure!(
            !parent.is_symlink() && !folder.is_symlink() && !dest.is_symlink(),
            "Linked module"
        );
        let mut source = Self {
            archive_names: Some(HashMap::new()),
            ..Self::default()
        };
        if dest.try_exists()? {
            ensure!(replace || output.is_some(), "Archive exists");
            source.mount(&dest)?;
        }
        let dest = if let Some(path) = output {
            ensure!(!path.try_exists()? && !path.is_symlink(), "Archive exists");
            path.to_owned()
        } else {
            dest
        };
        source.module_files(&folder)?;
        let deleted: Vec<_> = source
            .files
            .keys()
            .filter_map(|path| {
                path.strip_suffix(".del")
                    .filter(|p| p.starts_with("maps/"))
                    .map(str::to_owned)
            })
            .collect();
        for path in deleted {
            if path.ends_with(".sec") {
                source.files.remove(&path);
            } else {
                source.files.remove(&format!("{path}.mob"));
            }
            source.files.remove(&format!("{path}.del"));
        }
        ensure!(
            crate::map::registry::start_map(&mut source)?.is_some(),
            "Missing start map"
        );
        let temp = dest
            .parent()
            .context("Missing archive directory")?
            .join(format!(".worlded-{}.tmp", std::process::id()));
        let file = File::create_new(&temp)?;
        let result = (|| -> Result<u64> {
            let length = source.encode_module(file, &folder)?;
            let mut verify = Self::default();
            verify.mount(&temp)?;
            for name in source.list("").iter().filter(|n| include(n)) {
                ensure!(
                    source.read(name)? == verify.read(name)?,
                    "Verification failed for {name}"
                );
            }
            drop(verify);
            drop(source);
            if replace {
                fs::rename(&temp, &dest)?;
            } else {
                #[cfg(windows)]
                {
                    use std::os::windows::ffi::OsStrExt;
                    use windows_sys::Win32::Storage::FileSystem::MoveFileW;
                    let wide =
                        |p: &Path| p.as_os_str().encode_wide().chain([0]).collect::<Vec<_>>();
                    // MoveFileW fails if another writer has created the destination.
                    let (from, to) = (wide(&temp), wide(&dest));
                    if unsafe { MoveFileW(from.as_ptr(), to.as_ptr()) } == 0 {
                        return Err(std::io::Error::last_os_error().into());
                    }
                }
                #[cfg(not(windows))]
                {
                    fs::hard_link(&temp, &dest)?;
                    fs::remove_file(&temp)?;
                }
            }
            Ok(length)
        })();
        if result.is_err() {
            let _ = fs::remove_file(temp);
        }
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn archive_roundtrip_preserves_entries_and_excludes_saves() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-dat-{}", std::process::id()));
        fs::create_dir(&root)?;
        let folder = root.join("modules/demo");
        for name in ["rules", "maps/sample", "Save", "TIGCache"] {
            fs::create_dir_all(folder.join(name))?;
        }
        fs::write(
            folder.join("rules/maplist.mes"),
            b"{5000}{sample, 7, 9, Type: START_MAP}",
        )?;
        fs::write(folder.join("maps/sample/Test"), [55; 11000])?;
        fs::write(folder.join("Save/ignored"), b"ignore")?;
        fs::write(folder.join("TIGCache/ignored"), b"ignore")?;
        let size = Assets::pack_module(&root, "demo", false).context("First archive")?;
        assert!(size < 11000);
        assert!(Assets::pack_module(&root, "demo", false).is_err());
        assert!(Assets::pack_module(&root, "Arcanum", true).is_err());
        fs::remove_file(folder.join("maps/sample/Test"))?;
        fs::write(folder.join("maps/sample/next"), [7])?;
        Assets::pack_module(&root, "demo", true).context("Update archive")?;
        let mut data = Assets::default();
        data.mount(&root.join("modules/demo.dat"))?;
        assert_eq!(data.files.len(), 3);
        assert!(fs::read(root.join("modules/demo.dat"))?
            .windows(16)
            .any(|p| p == b"maps\\sample\\Test"));
        assert_eq!(data.read("maps/sample/Test")?, [55; 11000]);
        assert_eq!(data.read("maps/sample/next")?, [7]);
        drop(data);
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_module_template() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let mut data = Assets::open(&root, "")?;
        let temp = std::env::temp_dir().join(format!("worlded-template-{}", std::process::id()));
        fs::create_dir(&temp)?;
        let folder = temp.join("modules/demo");
        data.create_module(&folder, Some("tag"))?;
        assert!(data.create_module(&folder, None).is_err());
        assert_eq!(fs::read(folder.join("mp.txt"))?, b"tag");
        let mut installed = Assets::open(&temp, "demo")?;
        assert!(!crate::map::maps(&mut installed)?.is_empty());
        fs::remove_dir_all(temp)?;
        Ok(())
    }
}
