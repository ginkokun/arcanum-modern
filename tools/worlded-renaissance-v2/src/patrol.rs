//! WorldEd 004102F0, 0040FE50 and 004812F0. A patrol belongs to a
//! mobile, even when several characters share its tile.
use super::*;
use instances::Instance;
type Tile = (i32, i32);

#[derive(Clone, Default)]
pub(crate) struct Patrols {
    pub(crate) visible: VecDeque<Patrol>,
    active: Option<String>,
    next: usize,
}

#[derive(Clone)]
pub(crate) struct Patrol {
    name: String,
    sector: Tile,
    pub(crate) points: Vec<Tile>,
    pub(crate) color: u32,
}

// RGB triples at 0058103C. The color counter is independent of the
// number of displayed characters. The oldest of 32 entries expires first.
const COLORS: [u32; 16] = [
    0x0000ff, 0x00ff00, 0xff0000, 0xffff00, 0x00ffff, 0xff00ff, 0x000080, 0x008000, 0x800000,
    0x808000, 0x008080, 0x800080, 0x0080ff, 0x00ff80, 0xff8000, 0xffff80,
];

impl Patrols {
    pub(crate) fn placing(&self) -> bool {
        self.active.is_some()
    }

    pub(crate) fn has_destination(&mut self) -> bool {
        self.active_points().is_ok_and(|points| points.len() > 1)
    }
    fn active_points(&mut self) -> Result<&mut Vec<Tile>> {
        let name = self.active.as_deref().context("No NPC")?;
        self.visible
            .iter_mut()
            .find(|r| r.name == name)
            .map(|r| &mut r.points)
            .context("No patrol")
    }

    pub(crate) fn shown(&self, npc: &Instance) -> bool {
        npc.mobile_name()
            .is_some_and(|name| self.visible.iter().any(|r| r.name == name))
    }

    pub(crate) fn forget(&mut self, name: &str) {
        self.visible.retain(|p| p.name != name);
        if self.active.as_deref() == Some(name) {
            self.active = None;
        }
    }

    pub(crate) fn moved(&mut self, name: &str, sector: Tile) {
        if let Some(route) = self.visible.iter_mut().find(|r| r.name == name) {
            route.sector = sector;
        }
    }

    fn show(&mut self, name: String, sector: Tile, points: Vec<Tile>) {
        self.forget(&name);
        if self.visible.len() == 32 {
            self.visible.pop_front();
        }
        let color = COLORS[self.next];
        self.next = (self.next + 1) % COLORS.len();
        self.visible.push_back(Patrol {
            name,
            sector,
            points,
            color,
        });
    }

    pub(crate) fn toggle(&mut self, npc: &Instance) -> Result<()> {
        let name = npc.mobile_name().context("No NPC")?;
        if self.shown(npc) {
            self.forget(name);
        } else {
            self.show(
                name.to_owned(),
                (npc.obj.x >> 6, npc.obj.y >> 6),
                npc.waypoints(false)?,
            );
        }
        Ok(())
    }
}

impl Map {
    pub(crate) fn begin_patrol(&mut self, a: &mut Assets, mut npc: Instance) -> Result<()> {
        ensure!(npc.obj.kind == 16, "No NPC");
        let name = npc.mobile_name().context("No NPC")?.to_owned();
        let (x, y) = (npc.obj.x, npc.obj.y);
        let points = vec![(x, y)];
        npc.write_patrol(&points)?;
        self.update_instance(a, npc)?;
        self.patrols.show(name.clone(), (x >> 6, y >> 6), points);
        self.patrols.active = Some(name);
        Ok(())
    }

    fn patrol_owner(&mut self, a: &mut Assets) -> Result<Instance> {
        let name = self.patrols.active.as_deref().context("No NPC")?;
        let (sx, sy) = self
            .patrols
            .visible
            .iter()
            .find(|p| p.name == name)
            .context("No patrol")?
            .sector;
        let pos = self
            .mobile
            .get(&sector_id(sx, sy))
            .and_then(|list| list.iter().position(|m| m.name == name && m.obj.kind == 16))
            .context("NPC removed")?;
        let index = self.sector(a, sx, sy)?.records.len() + pos;
        self.instance_at(a, sx, sy, index)
    }

    pub(crate) fn append_waypoint(&mut self, a: &mut Assets, point: Tile) -> Result<()> {
        if !self.inside(point.0, point.1) {
            return Ok(());
        }
        let mut npc = self.patrol_owner(a)?;
        let mut points = npc.waypoints(false)?;
        points.push(point);
        npc.write_patrol(&points)?;
        self.update_instance(a, npc)?;
        *self.patrols.active_points()? = points;
        Ok(())
    }

    /// Returns false when the original would issue "Waypoints Invalid".
    pub(crate) fn finish_patrol(&mut self, a: &mut Assets) -> Result<bool> {
        let mut npc = self.patrol_owner(a)?;
        let points = npc.waypoints(false)?;
        let single = points.len() == 1;
        let valid = single || batch::valid_route(&points);
        if single || !valid {
            // 00466940 removes element zero, leaving allocated storage.
            // 00466C70 instead frees the whole field on a range failure.
            if single {
                npc.write_patrol(&[])?;
            } else {
                npc.set_array(287, &[])?;
            }
            self.update_instance(a, npc)?;
            self.patrols.active_points()?.clear();
        }
        self.patrols.active = None;
        Ok(valid)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::map::instances::tests::prototype_bytes;

    fn fixture(root: &Path) -> Result<(Map, Assets)> {
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        fs::write(
            root.join("data/proto/017087 - NPC.pro"),
            prototype_bytes(16, 17087, 0x20002000)?,
        )?;
        let mut a = Assets::open(root, "demo")?;
        let info = MapInfo {
            id: 1,
            name: "patrol".into(),
            x: 64,
            y: 64,
        };
        let mut m = Map::new(info, 128, 128, 0)?;
        m.place(&mut a, 64, 64, 17087, 0x20002000)?;
        Ok((m, a))
    }

    #[test]
    fn studio_invalid_or_cancelled_patrol_keeps_the_complete_previous_route() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let (mut m, mut a) = fixture(temp.path())?;
        let npc = m.instance(&mut a, 64, 64)?;
        m.begin_patrol(&mut a, npc)?;
        m.append_waypoint(&mut a, (63, 64))?;
        assert!(m.finish_patrol(&mut a)?);
        let before = m.instance(&mut a, 64, 64)?.bytes()?;
        let mut d = crate::document::Document::open(temp.path(), "demo")?;
        d.select(m, false);
        for action in 0..3 {
            d.begin_transaction("Set patrol")?;
            let m = d.map.as_mut().unwrap();
            let npc = m.instance(&mut d.assets, 64, 64)?;
            m.begin_patrol(&mut d.assets, npc)?;
            match action {
                0 => d.rollback()?,
                1 => d.complete_route()?,
                _ => {
                    m.append_waypoint(&mut d.assets, (95, 95))?;
                    m.append_waypoint(&mut d.assets, (96, 94))?;
                    assert!(d.complete_route().is_err());
                }
            }
            assert!(!d.history.in_transaction());
            let m = d.map.as_mut().unwrap();
            assert_eq!(m.instance(&mut d.assets, 64, 64)?.bytes()?, before);
            assert!(!m.patrols.placing());
        }
        Ok(())
    }

    #[test]
    fn patrol_round_trip_and_distinct_empty_encodings() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let (mut m, mut a) = fixture(temp.path())?;
        let npc = m.instance(&mut a, 64, 64)?;
        let original_len = npc.bytes()?.len();
        m.begin_patrol(&mut a, npc)?;
        m.append_waypoint(&mut a, (62, 66))?;
        m.append_waypoint(&mut a, (66, 67))?;
        assert!(m.finish_patrol(&mut a)?);
        assert!(!m.patrols.placing());
        let points = [(64, 64), (62, 66), (66, 67)];
        assert_eq!(m.patrols.visible[0].points, points);
        let dir = temp.path().join("modules/demo");
        m.save(&dir)?;
        a.index_map(&dir, "patrol")?;
        let mut m = Map::open(&mut a, m.info)?;
        let npc = m.instance(&mut a, 64, 64)?;
        assert_eq!(npc.waypoints(false)?, points);
        assert_eq!(npc.bytes()?.len(), original_len + 49);
        assert!(!m.patrols.shown(&npc));
        m.patrols.toggle(&npc)?;
        assert_eq!(m.patrols.visible[0].points, points);
        m.begin_patrol(&mut a, npc)?;
        assert_eq!(m.patrols.visible.len(), 1);
        assert!(m.finish_patrol(&mut a)?);
        let npc = m.instance(&mut a, 64, 64)?;
        assert!(m.patrols.shown(&npc));
        assert!(npc.waypoints(false)?.is_empty());
        assert_eq!(npc.bytes()?.len(), original_len + 25);
        assert_eq!(&npc.bytes()?[95..104], &[1, 8, 0, 0, 0, 0, 0, 0, 0]);
        m.begin_patrol(&mut a, npc)?;
        m.append_waypoint(&mut a, (95, 95))?;
        m.append_waypoint(&mut a, (96, 94))?;
        assert!(!m.finish_patrol(&mut a)?);
        let npc = m.instance(&mut a, 64, 64)?;
        assert_eq!(npc.bytes()?.len(), original_len + 1);
        assert_eq!(npc.bytes()?[95], 0);
        assert!(npc.waypoints(false)?.is_empty());
        assert!(m.patrols.visible[0].points.is_empty());
        m.patrols.toggle(&npc)?;
        assert!(m.patrols.visible.is_empty());
        Ok(())
    }

    #[test]
    fn patrol_edit_keeps_ai_settings_and_targets_the_active_mobile() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let (mut m, mut a) = fixture(temp.path())?;
        let mut npc = m.instance(&mut a, 64, 64)?;
        npc.set(280, 4)?;
        npc.set(288, 5)?;
        m.begin_patrol(&mut a, npc)?;
        m.patrols.show("another.mob".into(), (1, 1), vec![(64, 64)]);
        m.append_waypoint(&mut a, (65, 66))?;
        assert!(m.finish_patrol(&mut a)?);
        let npc = m.instance(&mut a, 64, 64)?;
        assert_eq!((npc.get(280), npc.get(288)), (4, 5));
        assert_eq!(m.patrols.visible[0].points, [(64, 64), (65, 66)]);
        assert_eq!(m.patrols.visible[1].points, [(64, 64)]);
        m.delete_instance(&mut a, 64, 64)?;
        assert_eq!(m.patrols.visible.len(), 1);
        assert!(!m.patrols.shown(&npc));
        Ok(())
    }

    #[test]
    fn patrol_palette_wraps_and_oldest_expires() {
        let mut routes = Patrols::default();
        for n in 0..33 {
            routes.show(n.to_string(), (0, 0), vec![]);
            assert_eq!(routes.visible.back().unwrap().color, COLORS[n % 16]);
        }
        assert_eq!(routes.visible.len(), 32);
        assert_eq!(routes.visible[0].name, "1");
        routes.forget("3");
        routes.show("4".into(), (1, 1), vec![]);
        assert_eq!(routes.visible.len(), 31);
        assert_eq!(routes.visible.back().unwrap().color, 0x00ff00);
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_patrol_art_and_display() -> Result<()> {
        use crate::render::{Renderer, View};
        let mut a = Assets::open(
            Path::new(&std::env::var("WORLDED_GAME")?),
            &std::env::var("WORLDED_MODULE")?,
        )?;
        let base = 0x52a00000;
        let count = a.frame_count(base)?;
        assert_eq!(count, 16);
        let sprite = a.sprite(base)?;
        assert_eq!(
            (
                sprite.width,
                sprite.height,
                sprite.center_x,
                sprite.center_y
            ),
            (78, 40, 39, 39)
        );
        let mut m = Map::new(
            MapInfo {
                id: 1,
                name: "patrol".into(),
                x: 64,
                y: 64,
            },
            128,
            128,
            0,
        )?;
        m.patrols
            .show("npc.mob".into(), (1, 1), vec![(64, 64), (62, 66), (66, 67)]);
        let mut renderer = Renderer::default();
        let mut v = View {
            width: 480,
            height: 320,
            x: 64,
            y: 64,
            waypoints: false,
            ..View::default()
        };
        for top in [false, true] {
            v.top_down = top;
            v.waypoints = false;
            let plain = renderer.draw(&mut m, &mut a, &v).to_vec();
            v.waypoints = true;
            let overlay = renderer.draw(&mut m, &mut a, &v);
            let mut changed = 0;
            for (p, q) in overlay.iter().zip(&plain) {
                if p != q {
                    changed += 1;
                    assert_eq!(p & 0xffff00, q & 0xffff00);
                }
            }
            if top {
                assert_eq!(changed, 0);
            } else {
                assert!(changed > 100);
            }
        }
        Ok(())
    }
}
