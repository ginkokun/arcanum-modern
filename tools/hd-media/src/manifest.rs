//! The published file list. Names become paths, so nothing here is trusted.
use anyhow::{ensure, Result};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// Three sizes of the same movies, then the pictures: each kind has a switch
/// of its own in the game and is installed and removed by itself.
pub const PRESETS: [&str; 6] = ["800", "1080", "1440", "portraits", "slides", "worldmap"];
/// The state and source namespace. Movies keep the legacy top-level format.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Component {
    #[default]
    Movies,
    Portraits,
    Slides,
    Worldmap,
    Textures,
}

impl Component {
    pub fn parse(name: &str) -> Result<Self> {
        match name {
            "movies" => Ok(Self::Movies),
            "portraits" => Ok(Self::Portraits),
            "slides" => Ok(Self::Slides),
            "worldmap" => Ok(Self::Worldmap),
            "textures" => Ok(Self::Textures),
            _ => anyhow::bail!("unknown component: {name}"),
        }
    }

    pub fn presets(self) -> &'static [&'static str] {
        match self {
            Self::Movies => &["800", "1080", "1440"],
            Self::Portraits => &["portraits"],
            Self::Slides => &["slides"],
            Self::Worldmap => &["worldmap"],
            Self::Textures => &["textures"],
        }
    }

    /// Of a component that belongs to the media.
    pub fn name(self) -> &'static str {
        if self == Self::Movies { "movies" } else { self.presets()[0] }
    }

    pub fn includes(self, preset: &str) -> bool {
        self.presets().contains(&preset)
    }

    pub fn check(self, manifest: &Manifest) -> Result<()> {
        ensure!(manifest.files.iter().all(|i| self.includes(&i.preset)),
            "manifest contains a preset outside {self:?}");
        Ok(())
    }
}

pub const MANIFEST: &str = "manifest.json";
pub const MANIFEST_LIMIT: u64 = 1 << 20;
const FILE_LIMIT: u64 = 8 << 30;

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub preset: String,
    pub name: String,
    pub bytes: u64,
    pub sha256: String,
}

impl Item {
    pub fn same_place(&self, other: &Item) -> bool {
        self.preset == other.preset && self.name.eq_ignore_ascii_case(&other.name)
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    pub format: u32,
    pub files: Vec<Item>,
}

pub fn preset(name: &str) -> Result<&'static str> {
    PRESETS
        .into_iter()
        .find(|p| *p == name)
        .ok_or_else(|| anyhow::anyhow!("unknown preset: {name}"))
}

/// A size of the movies, as opposed to a kind of picture.
pub fn movies(preset: &str) -> bool {
    preset.starts_with(|c: char| c.is_ascii_digit())
}

/// Where the game reads the files of this preset.
pub fn folder(preset: &str) -> String {
    let movies = if movies(preset) { "movies/" } else { "" };
    format!("modern-ui/hd-{movies}{preset}")
}

pub fn digest(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn file_name(preset: &str, name: &str) -> bool {
    let Some((stem, extension)) = name.rsplit_once('.') else {
        return false;
    };
    let upper = stem.to_ascii_uppercase();
    let device = matches!(upper.as_str(), "CON" | "PRN" | "AUX" | "NUL")
        || (upper.len() == 4 && (upper.starts_with("COM") || upper.starts_with("LPT")));
    // The game adds the ending of a picture itself.
    ((movies(preset) && extension.eq_ignore_ascii_case("bik"))
        || (!movies(preset) && extension == "png"))
        && (1..=64).contains(&stem.len())
        && !device
        && stem
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
}

impl Manifest {
    pub fn parse(data: &[u8]) -> Result<Self> {
        let manifest: Self = serde_json::from_slice(data)?;
        ensure!(manifest.format == 1, "unsupported manifest format");
        ensure!(!manifest.files.is_empty(), "the manifest lists no files");
        manifest.check()?;
        Ok(manifest)
    }

    pub fn check(&self) -> Result<()> {
        let mut seen = BTreeSet::new();
        for item in &self.files {
            preset(&item.preset)?;
            ensure!(file_name(&item.preset, &item.name), "invalid file name: {:?}", item.name);
            ensure!(
                (1..=FILE_LIMIT).contains(&item.bytes),
                "invalid size: {}",
                item.name
            );
            ensure!(digest(&item.sha256), "invalid SHA-256: {}", item.name);
            ensure!(
                seen.insert((item.preset.as_str(), item.name.to_ascii_lowercase())),
                "duplicate file: {}/{}",
                item.preset,
                item.name
            );
        }
        Ok(())
    }

    /// Partial files are named by content, so two equal movies of a preset take
    /// it from each other and the second is received again. Our releases have
    /// none, so the delivery service must not list any.
    pub fn distinct(&self) -> Result<()> {
        let mut seen = BTreeSet::new();
        for item in &self.files {
            ensure!(
                seen.insert((&item.preset, &item.sha256)),
                "the same movie twice: {}/{}",
                item.preset,
                item.name
            );
        }
        Ok(())
    }

    /// Where the file with this item's preset and name is listed.
    pub fn index(&self, item: &Item) -> Option<usize> {
        self.files.iter().position(|i| i.same_place(item))
    }

    pub fn of<'a>(&'a self, preset: &'a str) -> impl Iterator<Item = &'a Item> {
        self.files.iter().filter(move |item| item.preset == preset)
    }
}
