//! Compile only the draft with the same catalogue compiler used by the game.
//! Both sources are part of the editor binary. No project code is executed.
use super::*;
use crate::map::updates::{housing::Listing, Update};
use serde_json::Value;

#[derive(Clone, Copy, serde::Deserialize, schemars::JsonSchema)]
#[serde(rename_all = "lowercase")]
pub enum Language {
    En,
    Fr,
}
impl Language {
    pub(super) fn code(self) -> &'static str {
        match self {
            Self::En => "en",
            Self::Fr => "fr",
        }
    }
}

pub struct Purchase {
    pub(super) language: Option<Language>,
    update: Update,
    catalog: Value,
    listing: Listing,
    automatic: bool,
}
impl Purchase {
    pub fn new(
        d: &mut Document,
        catalog: Value,
        listing: Listing,
        automatic: bool,
        language: Option<Language>,
    ) -> Result<Self> {
        ensure!(d.campaign(), "Open the Arcanum campaign");
        let u = d
            .map
            .as_mut()
            .context("No active map")?
            .campaign_update(&mut d.assets, "housing.preview")?;
        u.validate_house(&catalog, &listing)?;
        Ok(Self {
            language,
            update: u,
            catalog,
            listing,
            automatic,
        })
    }
    pub(super) fn spawn_point(&self, point: (i32, i32)) -> Result<(i32, i32)> {
        let [x, y] = self.update.house_sector()?.map(|n| n as i32);
        Ok(if (point.0 / 64, point.1 / 64) == (x, y) {
            point
        } else {
            (x * 64 + 32, y * 64 + 32)
        })
    }
    pub(super) fn build(mut self, dir: &Path, point: (i32, i32)) -> Result<()> {
        // Move only the test seller next to the player. Keep them on the plot.
        let seller = self
            .catalog
            .pointer_mut("/seller/position")
            .and_then(Value::as_object_mut)
            .context("Missing seller position in the catalogue")?;
        seller.insert(
            "x".into(),
            (point.0 + if point.0 % 64 < 62 { 2 } else { -2 }).into(),
        );
        seller.insert("y".into(), point.1.into());
        self.catalog["properties"] = serde_json::json!([]);
        let temp = tempfile::Builder::new()
            .prefix("worlded-listing-")
            .tempdir()?;
        let root = temp.path();
        let draft = root.join("draft");
        self.update
            .export_house(&draft, &self.catalog, &self.listing)?;
        let scenes = draft.join("resources/house");
        let tool = root.join("tools/house/build-content.py");
        let package = root.join("tools/world-updates/package.py");
        for file in [&tool, &package] {
            fs::create_dir_all(file.parent().unwrap())?;
        }
        fs::write(&tool, include_bytes!("../../../house/build-content.py"))?;
        fs::write(
            &package,
            include_bytes!("../../../world-updates/package.py"),
        )?;
        let dest = dir.join("ArcanumModern/house");
        let mut cmd = python()?;
        cmd.current_dir(root)
            .args(["-I", "-B"])
            .arg(&tool)
            .arg("--catalog")
            .arg(scenes.join("catalog.json"))
            .arg("--scenes")
            .arg(&scenes)
            .arg("--output")
            .arg(&dest)
            .stdin(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        let output = cmd
            .output()
            .context("Python 3 is required to build the test catalogue")?;
        if !output.status.success() {
            bail!(
                "House compiler: {}",
                String::from_utf8_lossy(&output.stderr)
                    .lines()
                    .last()
                    .unwrap_or("compilation failed")
            );
        }
        // Match the runtime package layout used by tools/package-windows.py.
        let updates = dir.join("ArcanumModern/world-updates");
        fs::rename(dest.join("base/world-updates"), &updates)?;
        fs::rename(updates.join("index.mes"), updates.join("bundled.mes"))?;
        fs::write(
            dir.join(".worlded-purchase"),
            format!("{} {}\n", self.listing.slot, u8::from(self.automatic)),
        )?;
        Ok(())
    }
}

#[cfg(windows)]
fn python() -> Result<Command> {
    let path = std::env::var_os("PATH").unwrap_or_default();
    for (name, launcher) in [("py.exe", true), ("python.exe", false)] {
        for dir in std::env::split_paths(&path).filter(|dir| dir.is_absolute()) {
            let path = dir.join(name);
            if path.is_file() {
                let mut cmd = Command::new(path);
                if launcher {
                    cmd.arg("-3");
                }
                return Ok(cmd);
            }
        }
    }
    bail!("Install Python 3 to build the test catalogue")
}

#[cfg(not(windows))]
fn python() -> Result<Command> {
    Ok(Command::new("python3"))
}
