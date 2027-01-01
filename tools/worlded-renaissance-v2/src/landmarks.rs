//! Campaign destinations shared by project search, the world atlas and agents.
//! The game stores area coordinates in tiles and additional WorldEd notes in sectors.
use crate::assets::Assets;
use anyhow::{ensure, Context, Result};
use std::collections::BTreeMap;

pub const SIZE: i32 = 2000;
pub use crate::map::updates::housing::MAIN_MAP;
#[derive(Clone, Debug, serde::Serialize)]
pub struct Landmark {
    pub id: i32,
    pub name: String,
    pub description: String,
    pub x: i32,
    pub y: i32,
    pub west: i32,
    pub south: i32,
    pub source: &'static str,
}

pub fn fold(text: &str) -> String {
    text.to_lowercase()
        .chars()
        .map(|c| match c {
            'é' | 'è' | 'ê' | 'ë' => 'e',
            'à' | 'â' | 'ä' => 'a',
            'ç' => 'c',
            'î' | 'ï' => 'i',
            'ô' | 'ö' => 'o',
            'ù' | 'û' | 'ü' => 'u',
            '’' => '\'',
            _ => c,
        })
        .collect()
}
impl Landmark {
    fn new(
        id: i32,
        name: &str,
        description: &str,
        x: i32,
        y: i32,
        source: &'static str,
    ) -> Option<Self> {
        let name = name.trim();
        if name.is_empty()
            || !(0..SIZE * 64).contains(&x)
            || !(0..SIZE * 64).contains(&y)
            || (x, y) == (0, 0)
        {
            return None;
        }
        Some(Self {
            id,
            name: name.into(),
            description: description.trim().into(),
            x,
            y,
            west: x / 64,
            south: y / 64,
            source,
        })
    }
    fn area(id: i32, line: &str) -> Option<Self> {
        if id <= 0 {
            return None;
        }
        let mut fields = line.split('/');
        let mut coords = fields.next()?.split(',').map(str::trim);
        let x = coords.next()?.parse().ok()?;
        let y = coords.next()?.parse().ok()?;
        Self::new(
            id,
            fields.next()?,
            fields.next().unwrap_or_default(),
            x,
            y,
            "area",
        )
    }
    fn note(key: i32, line: &str, names: &BTreeMap<i32, String>) -> Option<Self> {
        let mut values = line.split(',').map(|s| s.trim().parse::<i32>().ok());
        let (x, y, n) = (values.next()??, values.next()??, values.next()??);
        if values.next().is_some()
            || !(0..=1_000_000).contains(&key)
            || !(0..SIZE).contains(&x)
            || !(0..SIZE).contains(&y)
        {
            return None;
        }
        Self::new(
            1_000_000 + key,
            names.get(&n)?,
            "",
            x * 64 + 32,
            y * 64 + 32,
            "worlded",
        )
    }
    pub fn label(&self) -> String {
        format!("{} · {} W  {} S", self.name, self.west, self.south)
    }
    pub fn matches(&self, query: &str) -> bool {
        if query.is_empty() {
            return true;
        }
        let s = fold(&format!(
            "{} #{} {} {} {} {}",
            self.label(),
            self.id,
            self.source,
            self.x,
            self.y,
            self.description
        ));
        fold(query).split([',', ' ']).all(|w| s.contains(w))
    }
}
pub fn list(a: &mut Assets) -> Result<Vec<Landmark>> {
    let mut places: Vec<_> = a
        .table("mes/gamearea.mes")?
        .iter()
        .filter_map(|(&k, v)| Landmark::area(k, v))
        .collect();
    if a.contains("rules/worlded_locations.mes") && a.contains("mes/worlded_location_names.mes") {
        let names = a.table("mes/worlded_location_names.mes")?.clone();
        places.extend(
            a.table("rules/worlded_locations.mes")?
                .iter()
                .filter_map(|(&k, v)| Landmark::note(k, v, &names)),
        );
    }
    places.sort_by_cached_key(|p| fold(&p.name));
    Ok(places)
}

pub fn atlas(a: &mut Assets) -> Result<image::RgbImage> {
    let config = a
        .table("worldmap/worldmap.mes")?
        .get(&50)
        .context("Missing world map configuration")?;
    let mut parts = config.split([',', ' ', '\t']).filter(|s| !s.is_empty());
    let cols: u32 = parts.next().context("Missing width")?.parse()?;
    let rows: u32 = parts.next().context("Missing height")?.parse()?;
    let prefix = parts
        .next()
        .context("Missing world map pattern")?
        .to_owned();
    let size = SIZE as u32;
    ensure!(
        (1..=256).contains(&cols)
            && (1..=256).contains(&rows)
            && cols * rows <= 256
            && size % cols == 0
            && size % rows == 0,
        "Invalid world map grid"
    );
    let (w, h) = (size / cols, size / rows);
    let mut world = image::RgbImage::new(size, size);
    for i in 0..cols * rows {
        let path = format!("worldmap/{prefix}{:03}.bmp", i + 1);
        let bytes = a.read(&path)?;
        let mut reader =
            image::ImageReader::with_format(std::io::Cursor::new(bytes), image::ImageFormat::Bmp);
        let mut limits = image::Limits::default();
        limits.max_image_width = Some(w);
        limits.max_image_height = Some(h);
        reader.limits(limits);
        let part = reader.decode().with_context(|| path.clone())?.into_rgb8();
        ensure!(
            part.dimensions() == (w, h),
            "Mismatched world map tile {path}"
        );
        image::imageops::replace(
            &mut world,
            &part,
            ((i % cols) * w).into(),
            ((i / cols) * h).into(),
        );
    }
    Ok(world)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn labels_do_not_shift_destinations() {
        let line = " 641,1289, -140,0 / Château d’Été / Entrée sud / Radius: 3";
        let p = Landmark::area(9, line).unwrap();
        assert_eq!((p.x, p.y, p.west, p.south), (641, 1289, 10, 20));
        assert!(p.matches("chateau d'ete"));
        assert!(p.matches("10,20"));
        assert!(Landmark::area(0, line).is_none());
        assert!(Landmark::area(1, "128000,0/test/").is_none());
        let names = BTreeMap::from([(81, "Pier".into())]);
        let n = Landmark::note(42, "10,20,81", &names).unwrap();
        assert_eq!((n.id, n.x, n.y), (1000042, 672, 1312));
        for line in [
            "-1,2,81",
            "2000,2,81",
            "0,0,9",
            "1,2,81,3",
            "2147483647,0,81",
        ] {
            assert!(Landmark::note(0, line, &names).is_none());
        }
    }
    #[test]
    #[ignore = "requires WORLDED_GAME"]
    fn campaign_atlas() -> Result<()> {
        let mut a = Assets::open(
            std::path::Path::new(&std::env::var("WORLDED_GAME")?),
            "Arcanum",
        )?;
        let entries = list(&mut a)?;
        for (&k, v) in a.table("mes/gamearea.mes")? {
            if Landmark::area(k, v).is_none() {
                eprintln!(
                    "Unpositioned {k}: {}",
                    v.split('/').take(2).collect::<Vec<_>>().join("/")
                );
            }
        }
        eprintln!(
            "{} entries, {} markers",
            a.table("mes/gamearea.mes")?.len(),
            entries.len()
        );
        for p in entries
            .iter()
            .filter(|p| p.matches("tarant") || p.matches("shrouded"))
            .take(4)
        {
            eprintln!("{} #{} ({},{})", p.label(), p.id, p.x, p.y);
        }
        assert!(entries.iter().any(|p| p.matches("tarant")));
        assert_eq!(atlas(&mut a)?.dimensions(), (2000, 2000));
        Ok(())
    }
}
