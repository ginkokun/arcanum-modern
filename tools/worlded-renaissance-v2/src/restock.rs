//! Map-wide inventory commands (00412ac0, 00412ca0). Work on the mobile
//! files, including hidden items and inactive sectors. Stage all writes until
//! every record has been checked, without creating any new sector files.
use super::*;
use crate::map::levels;
use std::collections::BTreeSet;
use std::time::{SystemTime, UNIX_EPOCH};

const GOLD: u32 = 9056 + 20;

#[derive(Clone, Default)]
struct Changes {
    writes: HashMap<String, Vec<u8>>,
    remove: HashSet<String>,
    picked_up: HashSet<String>,
    appearance: HashMap<String, Object>,
}

impl Changes {
    fn save(&mut self, name: String, obj: Instance) {
        let bytes = obj.current.encode();
        if bytes != obj.original || !matches!(obj.source, Target::Mobile(_)) {
            self.writes.insert(name, bytes);
        }
    }

    fn apply(self, map: &mut Map, assets: &Assets) {
        if !self.picked_up.is_empty() || !self.appearance.is_empty() {
            for (id, mobiles) in map.mobile.iter_mut() {
                let mut changed = false;
                for mobile in mobiles.iter_mut() {
                    if let Some(&updated) = self.appearance.get(&mobile.name) {
                        mobile.obj = updated;
                        changed = true;
                    }
                }
                if !changed && !mobiles.iter().any(|m| self.picked_up.contains(&m.name)) {
                    continue;
                }
                mobiles.retain(|m| !self.picked_up.contains(&m.name));
                if let Some(Ok(sector)) = map.sectors.get_mut(id) {
                    sector.objects.truncate(sector.records.len());
                    sector.objects.extend(mobiles.iter().map(|m| m.obj));
                }
            }
        }
        for name in self.remove {
            map.forget_item(assets, &name);
        }
        map.new_mobiles.extend(self.writes);
    }
}

/// 005598D0 regenerates inventory as soon as the source changes. The
/// property sheet owns this draft until OK, including any newly rolled IDs.
#[derive(Clone)]
pub(crate) struct InventoryPreview {
    owner: Instance,
    previous: Object,
    previous_flags: i32,
    check_wield_added: bool,
    load: Option<usize>,
    changes: Changes,
    pub(crate) items: Vec<Item>,
}

impl InventoryPreview {
    pub(crate) fn commit(
        self,
        map: &mut Map,
        assets: &mut Assets,
        mut edit: Instance,
        manual: Option<&[Item]>,
    ) -> Result<()> {
        let field = list_field(&edit)?;
        ensure!(
            self.owner.object_id() == edit.object_id()
                && self.owner.get(field + 1) == edit.get(field + 1),
            "inventory owner or source changed"
        );
        edit.set(field - 1, self.owner.get(field - 1))?;
        edit.set_array(field, &self.owner.array(field)?)?;
        if field == 238 {
            for f in 232..=236 {
                edit.set_ref(f, self.owner.reference(f).unwrap_or_default())?;
            }
            if self.owner.obj.art != self.previous.art && edit.obj.art == self.previous.art {
                edit.set(1, self.owner.obj.art as i32)?;
            }
            if let Some(level) = self.load {
                levels::apply_load(&mut edit, assets, level)?;
            }
            if self.check_wield_added {
                notify_insert(&mut edit)?;
            }
            let flags = self.owner.get(218) & WORN_LIGHT;
            if flags != (self.previous_flags & WORN_LIGHT)
                || self.owner.obj.light_art != self.previous.light_art
                || self.owner.obj.light_color != self.previous.light_color
                || self.owner.obj.light_flags != self.previous.light_flags
            {
                edit.set_explicit(218, (edit.get(218) & !WORN_LIGHT) | flags)?;
                for f in 13..=15 {
                    edit.set_explicit(f, self.owner.get(f))?;
                }
            }
        }
        if let Some(items) = manual {
            // edit_with_inventory validates equipped slots against the rolled
            // child records and restores the owner on failure.
            let before = map.new_mobiles.clone();
            self.changes.apply(map, assets);
            if let Err(e) = map.edit_with_inventory(assets, edit, items) {
                map.new_mobiles = before;
                return Err(e);
            }
        } else {
            map.update_instance(assets, edit)?;
            self.changes.apply(map, assets);
        }
        Ok(())
    }
}

impl Map {
    fn inventory_files(&self, assets: &Assets) -> BTreeSet<String> {
        let prefix = format!("maps/{}/", self.info.name);
        let mut files = BTreeSet::new();
        if !self.is_fresh() {
            for path in assets.list(&prefix) {
                if let Some(name) = path.rsplit('/').next().filter(|n| n.ends_with(".mob")) {
                    if !assets.contains(&format!("{}.del", path.trim_end_matches(".mob"))) {
                        files.insert(name.to_owned());
                    }
                }
            }
        }
        for name in self.new_mobiles.keys() {
            if name.ends_with(".mob") {
                files.insert(name.clone());
            }
        }
        files.retain(|name| {
            !self
                .new_mobiles
                .contains_key(&format!("{}.del", name.trim_end_matches(".mob")))
        });
        files
    }

    fn inventory_record(
        &self,
        assets: &mut Assets,
        name: &str,
        include_items: bool,
    ) -> Result<Option<Instance>> {
        let bytes = self.mobile_record(assets, name)?;
        let kind = u32::from_le_bytes(bytes.get(52..56).context("truncated mobile")?.try_into()?);
        if !matches!(kind, 2 | 15 | 16) && !(include_items && (5..=14).contains(&kind)) {
            return Ok(None);
        }
        let mut record = Instance::from_bytes(bytes, assets)?;
        record.source = Target::Mobile(name.to_owned());
        Ok(Some(record))
    }

    /// The four counters follow WorldEd's message at 00578854.
    pub fn align_inventory(&mut self, assets: &mut Assets) -> Result<[usize; 4]> {
        let mut changes = Changes::default();
        let mut counts = [0; 4];
        let mut claimed = HashSet::new();
        let mut owners = Vec::new();
        let mut children = HashMap::new();
        let live = self.inventory_files(assets);
        for name in live.iter().cloned() {
            let Some(obj) = self
                .inventory_record(assets, &name, true)
                .with_context(|| name.clone())?
            else {
                continue;
            };
            if matches!(obj.obj.kind, 2 | 15 | 16) {
                owners.push((name, obj));
            } else {
                children.insert(name, obj);
            }
        }
        // 0048ccf0 restores the parent, removes duplicate references and
        // picks up any listed items which ended up lying on the ground.
        for (name, mut owner) in owners {
            let field = list_field(&owner)?;
            if owner.value(field).is_none() && owner.get(field - 1) == 0 {
                continue;
            }
            let mut rows = Vec::new();
            for (_, data) in owner.array(field)? {
                let id: [u8; 24] = data.as_slice().try_into()?;
                let path = filename(&id)?;
                if !claimed.insert(path.clone()) {
                    counts[0] += 1;
                    continue;
                }
                let child = children
                    .get_mut(&path)
                    .with_context(|| format!("missing inventory item {path}"))?;
                ensure!(child.object_id()[8..] == id[8..], "item GUID mismatch");
                if child
                    .reference(88)
                    .is_none_or(|p| p[8..] != owner.object_id()[8..])
                {
                    child.set_ref(88, owner.object_id())?;
                }
                if child.get(19) & 0x1000 == 0 {
                    child.set(19, child.get(19) | 0x1000)?;
                    changes.picked_up.insert(path);
                    counts[1] += 1;
                }
                rows.push((rows.len(), data));
            }
            owner.set(field - 1, rows.len().try_into()?)?;
            owner.set_array(field, &rows)?;
            changes.save(name, owner);
        }
        // 0048cb40 tests reciprocal membership before deleting a disowned
        // record. Items with no live parent make up the orphan count.
        for (name, child) in children {
            if child.get(19) & 0x1000 != 0 && !claimed.contains(&name) {
                let parent = child.reference(88).and_then(|id| filename(&id).ok());
                if parent.is_some_and(|p| live.contains(&p)) {
                    counts[3] += 1;
                } else {
                    counts[2] += 1;
                }
                changes.remove.insert(name);
            } else {
                changes.save(name, child);
            }
        }
        changes.apply(self, assets);
        Ok(counts)
    }

    pub fn respawn_inventory(&mut self, assets: &mut Assets) -> Result<usize> {
        let mut changes = Changes::default();
        let mut count = 0;
        let mut random = Random(SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs() as u32);
        let mut sources = HashMap::new();
        let files = self.inventory_files(assets);
        for name in &files {
            let Some(mut owner) = self
                .inventory_record(assets, name, false)
                .with_context(|| name.clone())?
            else {
                continue;
            };
            let field = list_field(&owner)?;
            let id = owner.get(field + 1);
            if id == 0 {
                continue;
            }
            count += 1;
            // Editor mode leaves spawn-once chests for the game to generate.
            if field == 60 && owner.get(56) & 0x200 != 0 {
                continue;
            }
            if field == 238 && self.inside(owner.obj.x, owner.obj.y) {
                owner.sector_aptitude = self
                    .sector_properties(assets, owner.obj.x, owner.obj.y)?
                    .aptitude;
            }
            if let std::collections::hash_map::Entry::Vacant(slot) = sources.entry(id) {
                slot.insert(Source::read(assets, id)?);
            }
            let original = owner.obj;
            self.generate_stock(
                assets,
                &mut owner,
                &sources[&id],
                &mut random,
                &files,
                &mut changes,
            )
            .with_context(|| name.clone())?;
            if owner.obj != original {
                changes.appearance.insert(name.clone(), owner.obj);
            }
            changes.save(name.clone(), owner);
        }
        changes.apply(self, assets);
        Ok(count)
    }

    pub(crate) fn preview_inventory(
        &self,
        assets: &mut Assets,
        edit: &Instance,
        id: i32,
    ) -> Result<Option<InventoryPreview>> {
        let field = list_field(edit)?;
        if id == edit.get(field + 1) || (field == 60 && edit.get(56) & 0x200 != 0) {
            return Ok(None);
        }
        let source = Source::read(assets, id)?;
        let mut owner = edit.clone();
        owner.set(field + 1, id)?;
        let mut changes = Changes::default();
        let mut random = Random(SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs() as u32);
        let items = self.generate_stock(
            assets,
            &mut owner,
            &source,
            &mut random,
            &self.inventory_files(assets),
            &mut changes,
        )?;
        Ok(Some(InventoryPreview {
            load: if field == 238 {
                levels::preview_load(edit, &owner)?
            } else {
                None
            },
            check_wield_added: edit.obj.kind == 16
                && edit.get(280) & 0x40 == 0
                && owner.get(280) & 0x40 != 0,
            owner,
            previous: edit.obj,
            previous_flags: edit.get(218),
            changes,
            items,
        }))
    }

    fn generate_stock(
        &self,
        assets: &mut Assets,
        owner: &mut Instance,
        source: &Source,
        random: &mut Random,
        files: &BTreeSet<String>,
        changes: &mut Changes,
    ) -> Result<Vec<Item>> {
        let field = list_field(owner)?;
        let mut stock = Stock::new(owner, assets);
        let mut stripped = Vec::new();
        let mut lost_light = false;
        let contents = self.contents(assets, owner)?;
        let before = total_weight(contents.iter().map(|(_, i)| i), stock.aptitude);
        for (item, mut child) in contents {
            let path = filename(&item.id)?;
            if child.get(87) & 0x2000 != 0 || child.defaults.is_none() {
                child.source = Target::Mobile(path.clone());
                stock.retain(assets, path, child)?;
            } else {
                lost_light |= item.slot >= 1000 && child.get(87) & ITEM_LIGHT != 0;
                if (1004..=1006).contains(&item.slot) {
                    stripped.push(item.slot);
                }
                changes.remove.insert(path);
            }
        }
        if field == 238 {
            levels::change_load(owner, assets, before, stock.weight(), stock.capacity)?;
        }
        for slot in stripped {
            update_appearance(owner, &stock.worn(), slot)?;
        }
        if lost_light && field == 238 {
            equipment_light(owner, &stock.worn(), stock.aptitude)?;
        }
        let gold = random.between(source.min, source.max);
        if gold > 0 {
            stock.insert(assets, owner, GOLD, Some(gold))?;
        }
        for &(rate, proto) in &source.entries {
            if random.between(1, 100) <= rate {
                stock.insert(assets, owner, proto, None)?;
            }
        }
        // Rebuild stack references before choosing a weapon. 0048E0A0
        // reads the critter's linked stack, even with duplicate ammo piles.
        if field == 238 {
            for f in 232..=236 {
                owner.set_ref(f, [0; 24])?;
            }
            for (_, item) in &stock.items {
                if let Some((_, link)) = stack_fields(item) {
                    owner.set_ref(link, item.object_id())?;
                }
            }
        }
        if owner.obj.kind == 16 {
            stock.equip(assets, owner)?;
        }
        let mut items = Vec::with_capacity(stock.items.len());
        let mut rows = Vec::new();
        for (path, item) in stock.items {
            if matches!(item.source, Target::Detached) {
                ensure!(
                    !files.contains(&path) && !changes.writes.contains_key(&path),
                    "duplicate item GUID"
                );
            }
            items.push(Item {
                id: item.object_id(),
                proto: item.obj.proto,
                slot: display_slot(item.get(94)),
            });
            rows.push((rows.len(), item.object_id().to_vec()));
            changes.save(path, item);
        }
        owner.set(field - 1, rows.len().try_into()?)?;
        owner.set_array(field, &rows)?;
        Ok(items)
    }
}

// 004875e0 / 00487630 use an inclusive range, swapping reversed bounds.
struct Random(u32);
impl Random {
    fn between(&mut self, a: i32, b: i32) -> i32 {
        if a == b {
            return a;
        }
        self.0 = self.0.wrapping_mul(0x19660d).wrapping_add(0x3c6ef35f);
        let roll = (self.0 >> 8) & 0x7fff;
        a.min(b) + (u64::from(roll) % (u64::from(a.abs_diff(b)) + 1)) as i32
    }
}

struct Source {
    min: i32,
    max: i32,
    entries: Vec<(i32, u32)>,
}
impl Source {
    fn read(assets: &mut Assets, id: i32) -> Result<Self> {
        if id == 0 {
            return Ok(Self {
                min: 0,
                max: 0,
                entries: vec![],
            });
        }
        let raw = assets
            .table("rules/invensource.mes")?
            .get(&id)
            .with_context(|| format!("missing inventory source {id}"))?;
        ensure!(raw.contains(':'), "invalid inventory source {id}");
        Self::parse(raw).with_context(|| format!("inventory source {id}"))
    }
    fn parse(line: &str) -> Result<Self> {
        // Rates end at the comma. The next integer ends at whitespace,
        // accepting a trailing comma as atoi does in InvenSource.mes.
        fn number(s: &str) -> Result<i32> {
            let s = s.trim_start();
            let n = s
                .bytes()
                .take_while(|&b| b.is_ascii_digit() || b == b'-' || b == b'+')
                .count();
            Ok(s[..n].parse()?)
        }
        let mut input = line.split_once(':').map_or("", |(_, data)| data).trim();
        let mut pairs = Vec::new();
        while !input.is_empty() {
            let (left, right) = input.split_once(',').context("incomplete inventory pair")?;
            let right = right.trim_start();
            let end = right.find(char::is_whitespace).unwrap_or(right.len());
            pairs.push((number(left)?, number(&right[..end])?));
            ensure!(pairs.len() <= 301, "too many inventory entries");
            input = right[end..].trim_start();
        }
        let (min, max) = pairs.first().copied().unwrap_or_default();
        let mut entries = Vec::new();
        for (rate, bp) in pairs.into_iter().skip(1) {
            ensure!(bp > 0, "invalid inventory prototype");
            entries.push((rate, bp as u32 + 20));
        }
        Ok(Self { min, max, entries })
    }
}

pub(super) struct Stock {
    pub(super) items: Vec<(String, Instance)>,
    pub(super) grid: Grid,
    capacity: i64,
    aptitude: i32,
}

impl Stock {
    pub(super) fn new(owner: &Instance, assets: &mut Assets) -> Self {
        let container = owner.obj.kind == 2;
        Self {
            items: Vec::new(),
            grid: Grid(vec![false; if container { 960 } else { 120 }]),
            capacity: if container {
                i64::MAX
            } else {
                levels::effective(owner, assets, 8) as i64
            },
            aptitude: levels::effective(owner, assets, 16),
        }
    }

    // 0048ED90 checks capacity before merging stacks, even on a full grid.
    pub(super) fn can_carry<'a>(
        &self,
        child: &Instance,
        existing: impl Iterator<Item = &'a Instance>,
    ) -> bool {
        self.capacity == i64::MAX
            || existing.fold(item_weight(child, self.aptitude), |sum, item| {
                sum.saturating_add(item_weight(item, self.aptitude))
            }) <= self.capacity
    }

    fn worn(&self) -> Vec<&Instance> {
        self.items
            .iter()
            .map(|(_, i)| i)
            .filter(|i| display_slot(i.get(94)) >= 0)
            .collect()
    }

    fn retain(&mut self, assets: &mut Assets, name: String, mut item: Instance) -> Result<()> {
        let slot = item.get(94);
        if (0..1000).contains(&slot)
            && self
                .grid
                .reserve(assets, &item, Some(slot as usize))
                .is_err()
        {
            // Legacy inventories sometimes use a slot outside the current
            // owner's grid. Keep the item and move it to the first free cell.
            let free = self.grid.reserve(assets, &item, None)?;
            item.set(94, free as i32)?;
        }
        self.items.push((name, item));
        Ok(())
    }

    fn insert(
        &mut self,
        assets: &mut Assets,
        owner: &mut Instance,
        proto: u32,
        quantity: Option<i32>,
    ) -> Result<()> {
        // mp_object_create fails for unavailable prototypes. Continue with
        // the next source entry, as in 0048c6a0.
        if prototype_path(assets, proto).is_err() {
            return Ok(());
        }
        let mut obj = Instance::prototype(assets, proto)?.obj;
        if !(5..=14).contains(&obj.kind) {
            return Ok(());
        }
        (obj.x, obj.y, obj.offset_x, obj.offset_y) = (owner.obj.x, owner.obj.y, 0, 0);
        let (guid, name) = mobile::new_id()?;
        let mut child = Instance::from_bytes(mobile::record(obj, guid)?, assets)?;
        pickup(&mut child, owner)?;
        if let Some(q) = quantity {
            child.set(165, q)?;
        }
        if !self.can_carry(&child, self.items.iter().map(|(_, item)| item))
            || (owner.obj.kind == 15 && owner.get(257) == 72 && child.get(96) < 0)
        {
            return Ok(());
        }
        if matches!(obj.kind, 6 | 8) {
            let field = if obj.kind == 6 { 142 } else { 165 };
            if let Some((_, existing)) = self.items.iter_mut().find(|(_, i)| i.obj.proto == proto) {
                existing.set(
                    field,
                    existing
                        .get(field)
                        .checked_add(child.get(field))
                        .context("stack overflow")?,
                )?;
                return Ok(());
            }
        }
        let Ok(slot) = self.grid.reserve(assets, &child, None) else {
            return Ok(());
        };
        child.set_explicit(94, slot as i32)?;
        self.append(assets, owner, name, child)
    }

    fn weight(&self) -> i64 {
        total_weight(self.items.iter().map(|(_, item)| item), self.aptitude)
    }

    // 0048F1BF runs only for a new record in a critter inventory.
    // The stack-merge path returns before this call.
    pub(super) fn append(
        &mut self,
        assets: &mut Assets,
        owner: &mut Instance,
        name: String,
        child: Instance,
    ) -> Result<()> {
        if owner.obj.kind != 2 {
            let before = self.weight();
            let after = before.saturating_add(item_weight(&child, self.aptitude));
            levels::change_load(owner, assets, before, after, self.capacity)?;
        }
        self.items.push((name, child));
        notify_insert(owner)
    }

    // 0048d360, 0048d500. Replacing a worn item releases the candidate's
    // old cells before looking for room to put the old item back. Restore
    // the original loadout if the swap cannot be completed.
    fn swap(
        &mut self,
        assets: &mut Assets,
        owner: &mut Instance,
        slot: i32,
        current: Option<usize>,
        next: Option<usize>,
    ) -> Result<()> {
        if current == next
            || [current, next]
                .into_iter()
                .flatten()
                .any(|i| self.items[i].1.get(87) & 0x20 != 0)
        {
            return Ok(());
        }
        let light_changed = [current, next]
            .into_iter()
            .flatten()
            .any(|i| self.items[i].1.get(87) & ITEM_LIGHT != 0);
        if let Some(old) = current {
            let mut cells = Grid(vec![false; 120]);
            for (index, (_, item)) in self.items.iter().enumerate() {
                let pos = item.get(94);
                if Some(index) != next && (0..120).contains(&pos) {
                    cells.reserve(assets, item, Some(pos as usize))?;
                }
            }
            let Ok(free) = cells.reserve(assets, &self.items[old].1, None) else {
                return Ok(());
            };
            self.items[old].1.set(94, free as i32)?;
        }
        if let Some(new) = next {
            self.items[new].1.set(94, slot)?;
        }
        // item_insert appends the changed records to the inventory array.
        if let Some(old) = current {
            let item = self.items.remove(old);
            self.items.push(item);
        }
        if let Some(new) = next {
            let i = new - usize::from(current.is_some_and(|old| old < new));
            let item = self.items.remove(i);
            self.items.push(item);
        }
        notify_insert(owner)?;
        let worn = self.worn();
        update_appearance(owner, &worn, slot)?;
        if light_changed {
            equipment_light(owner, &worn, self.aptitude)?;
        }
        Ok(())
    }

    // 00411C80 stops at the first legal slot, even if occupied or if
    // the attempted swap fails (notably for the first of two rings).
    pub(super) fn equip_last(&mut self, assets: &mut Assets, owner: &mut Instance) -> Result<()> {
        let index = self.items.len() - 1;
        let worn = self.worn();
        let Some(slot) =
            (1000..=1008).find(|&slot| can_wield(assets, owner, &self.items[index].1, slot, &worn))
        else {
            return Ok(());
        };
        let current = self.items.iter().position(|(_, item)| item.get(94) == slot);
        self.swap(assets, owner, slot, current, Some(index))
    }

    fn ammunition(&self, owner: &Instance, kind: i32) -> i32 {
        if !(0..4).contains(&kind) {
            return 0;
        }
        let Some(id) = owner
            .reference(233 + kind as usize)
            .filter(|id| *id != [0; 24])
        else {
            return 0;
        };
        self.items
            .iter()
            .find(|(_, item)| item.obj.kind == 6 && item.get(143) == kind && item.object_id() == id)
            .map_or(0, |(_, item)| item.get(142))
    }

    // 0048dd70 processes all nine slots, rings included. A valid equipped
    // armor item wins a tie. Weapons are compared anew on every pass.
    fn equip(&mut self, assets: &mut Assets, owner: &mut Instance) -> Result<()> {
        let training = Training::read(owner, assets);
        // Use allocation order as the stable handle order for weapon ties.
        // Moving an item to a new slot changes its list index.
        let order: std::collections::HashMap<_, _> = self
            .items
            .iter()
            .enumerate()
            .map(|(i, (key, _))| (key.clone(), i))
            .collect();
        for slot in 1000..=1008 {
            let mut current = self.items.iter().position(|(_, i)| i.get(94) == slot);
            let mut best = None;
            if let Some(i) = current {
                let previous = &self.items[i].1;
                if previous.defaults.is_none() {
                    continue;
                }
                if !can_wield(assets, owner, previous, slot, &self.worn()) {
                    self.swap(assets, owner, slot, current, None)?;
                    current = self.items.iter().position(|(_, i)| i.get(94) == slot);
                } else if slot != 1004 {
                    best = Some((i64::from(worth(previous)), i));
                }
            }
            let worn = self.worn();
            for (index, (_, item)) in self.items.iter().enumerate() {
                if item.defaults.is_none() || !can_wield(assets, owner, item, slot, &worn) {
                    continue;
                }
                let score = if slot == 1004 {
                    let ammo = item.get(125);
                    let need = item.get(126);
                    if ammo != 10000 && self.ammunition(owner, ammo) < need {
                        continue;
                    }
                    training.weapon_score(item)?
                } else {
                    if display_slot(item.get(94)) >= 0 {
                        continue;
                    }
                    i64::from(worth(item))
                };
                if best.is_none_or(|(v, i)| {
                    score > v
                        || (score == v
                            && slot == 1004
                            && order[&self.items[index].0] > order[&self.items[i].0])
                }) {
                    best = Some((score, index));
                }
            }
            self.swap(assets, owner, slot, current, best.map(|(_, i)| i))?;
        }
        Ok(())
    }
}

// 0048a7a0 / 0048cbf0 value an unidentified magical item at 300.
fn worth(item: &Instance) -> i32 {
    if item.get(96) > 0 && item.get(87) & 1 == 0 {
        300
    } else {
        item.get(91).max(2)
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Skill {
    Bow,
    Melee,
    Throwing,
    Firearms,
}
impl Skill {
    fn for_item(item: &Instance) -> Self {
        // 0048e600 tests throwing before range, complexity and ammo.
        let ammo = item.get(125);
        if item.get(112) & 0x40 != 0 {
            Self::Throwing
        } else if item.get(96) < 0 && item.get(121) > 2 && (1..=3).contains(&ammo) {
            Self::Firearms
        } else if ammo == 0 {
            Self::Bow
        } else {
            Self::Melee
        }
    }
    fn index(self) -> usize {
        match self {
            Self::Bow => 0,
            Self::Melee => 2,
            Self::Throwing => 3,
            Self::Firearms => 13,
        }
    }
}

#[derive(Default)]
struct Training {
    levels: [i32; 4],
    intelligence: i32,
    aptitude: i32,
    strength_bonus: i32,
}

impl Training {
    fn read(owner: &Instance, assets: &mut Assets) -> Self {
        Self {
            levels: [Skill::Bow, Skill::Melee, Skill::Throwing, Skill::Firearms]
                .map(|s| levels::effective_skill(owner, assets, s.index())),
            intelligence: levels::effective(owner, assets, 4),
            aptitude: levels::effective(owner, assets, 16),
            strength_bonus: levels::effective(owner, assets, 9),
        }
    }

    // 0049c5c0, 0049ccd0, flags at 00583bc0. These four skills have
    // no 0x800 cap. Respawn passes a null target to the evaluator.
    fn effectiveness(&self, skill: Skill) -> i64 {
        let level = i64::from(self.levels[skill as usize]);
        if skill != Skill::Melee && level == 0 {
            return -1;
        }
        25 + level * (if skill == Skill::Throwing { 7 } else { 5 })
            + if self.intelligence >= 20 { 10 } else { 0 }
    }

    // 0048e7f0 rounds the average of each damage channel separately.
    // 0048d9f0 applies skill effectiveness to the resulting sum.
    fn weapon_score(&self, item: &Instance) -> Result<i64> {
        let skill = Skill::for_item(item);
        let mut damage = [[0i32; 5]; 3];
        for (row, field) in damage.iter_mut().zip([116, 117, 118]) {
            for (i, bytes) in item.array(field)? {
                if let Some(value) = row.get_mut(i) {
                    *value = i32::from_le_bytes(bytes.as_slice().try_into()?);
                }
            }
        }
        let mut total = 0;
        for i in 0..5 {
            let (mut lo, mut hi) = if skill == Skill::Throwing && item.get(112) & 0x10 == 0 {
                // 0048abb0, improvised thrown weapon.
                let weight = if i == 0 {
                    item_weight(item, self.aptitude)
                } else {
                    0
                };
                ((weight + 99) / 100, (weight + 49) / 50)
            } else {
                (i64::from(damage[0][i]), i64::from(damage[1][i]))
            };
            let cap = (hi * 3).max(0);
            if skill == Skill::Melee && matches!(i, 0 | 4) {
                let adjust = |v: i64| (v + i64::from(self.strength_bonus)).max(i64::from(v > 0));
                lo = adjust(lo);
                hi = adjust(hi);
            }
            let magic = i64::from(adjustment(item, self.aptitude, damage[2][i]));
            total += ((lo + magic).clamp(0, cap) + (hi + magic).clamp(0, cap)) / 2;
        }
        Ok(total * self.effectiveness(skill) / 100)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::map::instances::tests::prototype_bytes;

    #[test]
    fn worn_light_scales_with_signed_aptitude_and_keeps_strongest() -> Result<()> {
        let mut owner = mock(16, 0x20000000)?;
        owner.set(218, 0x40000)?;
        let mut lamp = mock(7, 0x60000000)?;
        lamp.set(87, 0x1000)?;
        let mut other = mock(5, 0x60000000)?;
        other.set(87, 0x400)?;
        for sign in [1, -1] {
            lamp.set(96, sign * 100)?;
            for (aptitude, flag, color) in [
                (-50, 0x80000, 0xa7583a),
                (-48, 0x100000, 0xec8a55),
                (0, 0x100000, 0xec8a55),
                (2, 0x200000, 0xffd6ac),
                (50, 0x200000, 0xffd6ac),
                (52, 0x400000, 0xf4ffff),
            ] {
                equipment_light(&mut owner, &[&lamp], aptitude * sign)?;
                assert_eq!((owner.get(218), owner.get(15)), (flag | 0x40000, color));
                equipment_light(&mut owner, &[&lamp, &other], aptitude * sign)?;
                assert_eq!(owner.get(218), flag.max(0x100000) | 0x40000);
            }
        }
        equipment_light(&mut owner, &[], 0)?;
        assert_eq!(
            (owner.get(218), owner.get(14), owner.get(15)),
            (0x40000, -1, 0)
        );
        Ok(())
    }

    fn mock(kind: u32, art: u32) -> Result<Instance> {
        let bytes = prototype_bytes(kind, kind * 1000 + 1000, art)?;
        let record = Record::parse(&bytes)?;
        Ok(Instance {
            obj: crate::map::prototype(&bytes)?,
            sector_aptitude: 0,
            source: Target::Detached,
            original: bytes,
            current: record.clone(),
            defaults: Some(record),
            check_palette: false,
        })
    }

    #[test]
    fn pickup_overrides_inherited_disabled_lights_without_copying_runtime_id() -> Result<()> {
        let owner = mock(16, 0x20000000)?;
        let mut item = mock(5, 0x60000000)?;
        let disabled: Vec<_> = (0..4).map(|i| (i, vec![255; 4])).collect();
        item.set_array(17, &disabled)?;
        let mut inherited = item.current.values.remove(&17).unwrap();
        inherited[9..13].copy_from_slice(&1234u32.to_le_bytes());
        item.defaults.as_mut().unwrap().values.insert(17, inherited);
        item.current.values.remove(&14);
        item.defaults
            .as_mut()
            .unwrap()
            .values
            .insert(14, vec![255; 4]);
        pickup(&mut item, &owner)?;
        assert_eq!(item.current.values[&14], [255; 4]);
        assert_eq!(&item.current.values[&17][9..13], &[0; 4]);
        assert_eq!(item.array(17)?, disabled);
        Ok(())
    }

    #[test]
    fn inventory_weapon_effectiveness_matches_weapon_class() -> Result<()> {
        let mut item = mock(5, 0x60000000)?;
        let training = Training {
            levels: [0, 12, 8, 4],
            strength_bonus: 4,
            aptitude: 25,
            intelligence: 20,
        };
        item.set_array(
            116,
            &[
                (0, 1i32.to_le_bytes().to_vec()),
                (1, 2i32.to_le_bytes().to_vec()),
            ],
        )?;
        item.set_array(
            117,
            &[
                (0, 2i32.to_le_bytes().to_vec()),
                (1, 5i32.to_le_bytes().to_vec()),
            ],
        )?;
        item.set(125, 10000)?;
        assert_eq!(Skill::for_item(&item), Skill::Melee);
        assert_eq!(training.weapon_score(&item)?, 7); // ((5+6)/2 + (2+5)/2) * 95 / 100
        item.set(125, 0)?;
        assert_eq!(Skill::for_item(&item), Skill::Bow);
        assert_eq!(training.effectiveness(Skill::Bow), -1);
        item.set(125, 1)?;
        item.set(121, 3)?;
        item.set(96, -50)?;
        assert_eq!(Skill::for_item(&item), Skill::Firearms);
        assert_eq!(training.weapon_score(&item)?, 2);
        assert_eq!(adjustment(&item, 25, 20), 16);
        item.set(112, 0x40)?;
        item.set(89, 200)?;
        assert_eq!(Skill::for_item(&item), Skill::Throwing);
        assert_eq!(training.weapon_score(&item)?, 2);
        item.set(96, 50)?;
        assert_eq!(adjustment(&item, 25, 20), 14);
        assert_eq!(adjustment(&item, -100, 20), 0);
        assert_eq!(adjustment(&item, 100, 20), 20);
        assert_eq!(worth(&item), 300);
        item.set(87, 1)?;
        assert_eq!(worth(&item), 2);
        Ok(())
    }

    #[test]
    fn inventory_automatic_equipment_replaces_and_releases_slots() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-wield-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/art/critter/hmm"))?;
        // Only these two combat poses and the leather idle are available.
        for art in ["hmmuwxcu", "hmmuwxdu", "hmmlaxca"] {
            fs::write(root.join(format!("data/art/critter/hmm/{art}.art")), [])?;
        }
        let mut assets = Assets::open(&root, "")?;
        let mut npc = mock(16, 0x28000000)?;
        npc.set(218, 0x40000)?;
        npc.set_array(
            220,
            &[
                (0, 10i32.to_le_bytes().to_vec()),
                (1, 15i32.to_le_bytes().to_vec()),
                (26, 1i32.to_le_bytes().to_vec()),
            ],
        )?;
        npc.set_array(221, &[(2, 4i32.to_le_bytes().to_vec())])?;
        let mut stock = Stock::new(&npc, &mut assets);
        let mut sword = mock(5, 0x60000000)?;
        sword.set(95, 0x60000080)?;
        sword.set(125, 10000)?;
        sword.set_array(117, &[(0, 16i32.to_le_bytes().to_vec())])?;
        sword.set(94, 0)?;
        assert!(can_wield(&mut assets, &npc, &sword, 1004, &[]));
        sword.set(1, 0x60000400)?;
        assert!(!can_wield(&mut assets, &npc, &sword, 1004, &[]));
        sword.set(1, 0x60000000)?;
        let mut old = sword.clone();
        old.set(95, 0x600000c0)?;
        old.set(94, 1004)?;
        old.set(125, 1)?;
        old.set(126, 1)?;
        old.set_array(117, &[(0, 50i32.to_le_bytes().to_vec())])?;
        stock.items.push(("weapon".into(), old));
        stock.items.push(("sword".into(), sword));
        let mut ring = mock(7, 0x60000000)?;
        ring.set(93, 0x60014000)?;
        for (slot, value) in [(1001, 20), (1, 40), (2, 30)] {
            ring.set(94, slot)?;
            ring.set(91, value)?;
            stock.items.push((format!("ring{value}"), ring.clone()));
        }
        stock.equip(&mut assets, &mut npc)?;
        let slot = |name: &str| stock.items.iter().find(|p| p.0 == name).unwrap().1.get(94);
        assert_eq!(slot("sword"), 1004);
        assert_eq!(slot("weapon"), 0);
        assert_eq!(slot("ring40"), 1001);
        assert_eq!(slot("ring30"), 1002);
        assert!(slot("ring20") < 120);
        assert_eq!(npc.obj.art, 0x28000002);
        let mut armor = mock(7, 0x60000000)?;
        armor.set(93, 0x60000000)?;
        armor.set(95, 0x600000a0)?;
        armor.set(150, 0x12)?;
        assert!(!can_wield(&mut assets, &npc, &armor, 1006, &stock.worn()));
        armor.set(150, 0x0a)?;
        assert!(can_wield(&mut assets, &npc, &armor, 1006, &stock.worn()));
        armor.set(94, 1006)?;
        update_appearance(&mut npc, &[&armor], 1006)?;
        assert_eq!(npc.obj.art, 0x28200022);
        update_appearance(&mut npc, &[], 1006)?;
        assert_eq!(npc.obj.art, 0x28000002);
        npc.set(218, 0)?;
        update_appearance(&mut npc, &stock.worn(), 1004)?;
        assert_eq!(npc.obj.art, 0x28000000);
        npc.set(218, 0x40000)?;
        let mut ammo = mock(6, 0x60000000)?;
        ammo.current.header[28] = 2;
        ammo.set(143, 1)?;
        ammo.set(142, 10)?;
        stock.items.push(("spare".into(), ammo.clone()));
        ammo.current.header[36] = 1;
        ammo.set(142, 0)?;
        npc.set_ref(234, ammo.object_id())?;
        stock.items.push(("linked".into(), ammo));
        assert_eq!(stock.ammunition(&npc, 1), 0);
        stock.equip(&mut assets, &mut npc)?;
        assert_eq!(
            stock
                .worn()
                .iter()
                .find(|i| i.get(94) == 1004)
                .unwrap()
                .get(125),
            10000
        );
        stock
            .items
            .iter_mut()
            .find(|(k, _)| k == "linked")
            .unwrap()
            .1
            .set(142, 1)?;
        stock.equip(&mut assets, &mut npc)?;
        assert_eq!(
            stock
                .worn()
                .iter()
                .find(|i| i.get(94) == 1004)
                .unwrap()
                .get(125),
            1
        );
        fs::remove_dir_all(&root)?;
        Ok(())
    }
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_inventory_commands() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let module = std::env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".into());
        let mut assets = Assets::open(&root, &module)?;
        let info = maps(&mut assets)?
            .into_iter()
            .next()
            .context("missing map")?;
        let mut map = Map::open(&mut assets, info)?;
        let fixes = map.align_inventory(&mut assets)?;
        let sources = map.respawn_inventory(&mut assets)?;
        let mut equipped = 0;
        for mobile in map.mobile.values().flatten().filter(|m| m.obj.kind == 16) {
            if !map.new_mobiles.contains_key(&mobile.name) {
                continue;
            }
            let owner = map
                .inventory_record(&mut assets, &mobile.name, false)?
                .context("missing NPC")?;
            if owner.get(239) == 0 {
                continue;
            }
            assert_eq!(owner.obj.art, mobile.obj.art);
            let mut used = HashSet::new();
            for (item, _) in map.contents(&mut assets, &owner)? {
                if item.slot != -1 {
                    ensure!(used.insert(item.slot), "duplicate equipment slot");
                    equipped += 1;
                }
            }
        }
        eprintln!(
            "{}: {fixes:?}, {sources} inventory sources, {equipped} equipped items",
            map.info.name
        );
        assert_eq!(map.align_inventory(&mut assets)?, [0; 4]);
        Ok(())
    }
    #[test]
    fn inventory_source_probabilities_and_prototype_numbers() -> Result<()> {
        let s = Source::parse("Test: 10,20 100,6030, 0, 6031")?;
        assert_eq!((s.min, s.max), (10, 20));
        assert_eq!(s.entries, [(100, 6050), (0, 6051)]);
        assert!(Source::parse("Test: 0,0 100,").is_err());
        let mut random = Random(1);
        assert_eq!(random.between(42, 42), 42);
        let mut reversed = Random(1);
        assert_eq!(random.between(2, 50), reversed.between(50, 2));
        Ok(())
    }

    #[test]
    fn align_and_restock_pending_mobiles() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-restock-{}", std::process::id()));
        fs::create_dir(&root)?;
        for dir in ["terrain", "proto", "rules"] {
            fs::create_dir_all(root.join("data").join(dir))?;
        }
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(
            root.join("data/rules/invensource.mes"),
            b"{1}{Test: 42,42 100,6030 0,6030}{2}{Bad: bad,42}{4}{Weight: 0,0 100,6031}",
        )?;
        for (kind, id, art) in [
            (2, 3001, 0x70000000),
            (5, 6050, 0x60000000),
            (5, 6051, 0x60000000),
            (8, GOLD, 0x60000000),
            (16, 17000, 0x28000000),
        ] {
            let mut p = Record::parse(&prototype_bytes(kind, id, art)?)?;
            if kind == 8 {
                p.set(165, 1i32.to_le_bytes().to_vec())?;
            }
            if kind == 5 {
                let weight: i32 = if id == 6051 { 150 } else { 20000 };
                p.set(89, weight.to_le_bytes().to_vec())?;
            }
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                p.encode(),
            )?;
        }
        let mut assets = Assets::open(&root, "")?;
        let mut map = Map::new(
            MapInfo {
                id: 0,
                name: "Test".into(),
                x: 65,
                y: 66,
            },
            128,
            128,
            0,
        )?;
        map.place(&mut assets, 65, 66, 3001, 0x70000000)?;
        let item = Item {
            id: [0; 24],
            slot: -1,
            proto: 6050,
        };
        map.replace_inventory(&mut assets, 65, 66, &[item, item, item])?;
        let mut owner = map.instance(&mut assets, 65, 66)?;
        let items = map.inventory(&mut assets, 65, 66)?;
        let orphan = filename(&items[1].id)?;
        let mut child = Instance::from_bytes(map.new_mobiles[&orphan].clone(), &mut assets)?;
        child.set_ref(88, [0; 24])?;
        map.new_mobiles.insert(orphan, child.bytes()?);
        let persistent = filename(&items[0].id)?;
        let mut child = Instance::from_bytes(map.new_mobiles[&persistent].clone(), &mut assets)?;
        child.set(87, 0x2000)?;
        map.new_mobiles.insert(persistent.clone(), child.bytes()?);
        map.place(&mut assets, 66, 66, 6050, 0x60000000)?;
        let loose = map.instance(&mut assets, 66, 66)?.object_id();
        owner.set_array(
            60,
            &[
                (0, items[0].id.to_vec()),
                (1, items[0].id.to_vec()),
                (2, loose.to_vec()),
            ],
        )?;
        owner.set(61, 1)?;
        map.update_instance(&mut assets, owner)?;
        assert_eq!(map.align_inventory(&mut assets)?, [1, 1, 1, 1]);
        assert!(map.hit(&mut assets, 66, 66).is_none());
        assert_eq!(map.align_inventory(&mut assets)?, [0; 4]);
        assert_eq!(map.respawn_inventory(&mut assets)?, 1);
        let owner = map.instance(&mut assets, 65, 66)?;
        let contents = map.contents(&mut assets, &owner)?;
        assert_eq!(contents.len(), 3);
        assert_eq!(contents[0].0.id, items[0].id);
        assert_eq!(contents[1].0.proto, GOLD);
        assert_eq!(contents[1].1.get(165), 42);
        assert_eq!(contents[2].0.proto, 6050);
        assert_eq!(map.align_inventory(&mut assets)?, [0; 4]);
        let mut owner = map.instance(&mut assets, 65, 66)?;
        owner.set(56, 0x200)?;
        map.update_instance(&mut assets, owner)?;
        let before = map.new_mobiles.clone();
        assert_eq!(map.respawn_inventory(&mut assets)?, 1);
        assert_eq!(map.new_mobiles, before);
        map.place(&mut assets, 67, 66, 17000, 0x28000000)?;
        let coin = Item {
            proto: GOLD,
            ..item
        };
        map.replace_inventory(&mut assets, 67, 66, &[coin, coin])?;
        let npc = map.instance(&mut assets, 67, 66)?;
        let money = map.contents(&mut assets, &npc)?;
        assert_eq!(money.len(), 1);
        assert_eq!(money[0].1.get(165), 2);
        assert_eq!(npc.reference(232), Some(money[0].0.id));
        let unchanged = map.new_mobiles.clone();
        assert!(map
            .replace_inventory(&mut assets, 67, 66, &[money[0].0, item])
            .is_err());
        assert_eq!(map.new_mobiles, unchanged);
        map.replace_inventory(&mut assets, 67, 66, &[])?;
        assert_eq!(map.instance(&mut assets, 67, 66)?.reference(232), None);

        // A single property sheet owns its roll. Changing the selected
        // source, cancelling and failed nested inventory edits must not
        // change another owner or leak GUIDs into the map.
        map.place(&mut assets, 68, 66, 3001, 0x70000000)?;
        let mut chest = map.instance(&mut assets, 68, 66)?;
        let before = map.new_mobiles.clone();
        assert!(map.preview_inventory(&mut assets, &chest, 0)?.is_none());
        assert!(map.preview_inventory(&mut assets, &chest, 2).is_err());
        assert!(map.preview_inventory(&mut assets, &chest, 3).is_err());
        drop(map.preview_inventory(&mut assets, &chest, 1)?);
        assert_eq!(map.new_mobiles, before);
        let preview = map.preview_inventory(&mut assets, &chest, 1)?.unwrap();
        assert_eq!(preview.items.len(), 2);
        let rolled = preview.items.clone();
        chest.set(61, 1)?;
        chest.set(26, 42)?;
        let bad = [rolled[0], rolled[0]];
        assert!(preview
            .clone()
            .commit(&mut map, &mut assets, chest.clone(), Some(&bad))
            .is_err());
        assert_eq!(map.new_mobiles, before);
        preview.commit(&mut map, &mut assets, chest, Some(&rolled[..1]))?;
        assert_eq!(map.inventory(&mut assets, 68, 66)?, rolled[..1]);
        let mut chest = map.instance(&mut assets, 68, 66)?;
        assert_eq!(chest.get(26), 42);
        assert_eq!(map.contents(&mut assets, &chest)?[0].1.get(165), 42);
        let preview = map.preview_inventory(&mut assets, &chest, 0)?.unwrap();
        chest.set(61, 0)?;
        preview.commit(&mut map, &mut assets, chest, None)?;
        assert!(map.inventory(&mut assets, 68, 66)?.is_empty());
        assert!(map.inventory(&mut assets, 67, 66)?.is_empty());
        assert_eq!(map.inventory(&mut assets, 65, 66)?.len(), 3);

        map.place(&mut assets, 69, 66, 17000, 0x28000000)?;
        let mut npc = map.instance(&mut assets, 69, 66)?;
        let before = map.new_mobiles.clone();
        let preview = map.preview_inventory(&mut assets, &npc, 4)?.unwrap();
        assert_eq!(preview.items.len(), 1);
        assert_eq!(preview.owner.array(228)?.len(), 2);
        assert_eq!(map.new_mobiles, before);
        npc.set(239, 4)?;
        npc.set(26, 42)?;
        npc.put_array_int(228, 0, 64)?;
        npc.put_array_int(229, 0, 0)?;
        preview.commit(&mut map, &mut assets, npc, None)?;
        let mut npc = map.instance(&mut assets, 69, 66)?;
        assert_eq!(npc.get(26), 42);
        assert_eq!(
            npc.array(228)?,
            vec![
                (0, 64i32.to_le_bytes().to_vec()),
                (1, 158i32.to_le_bytes().to_vec()),
                (2, 158i32.to_le_bytes().to_vec())
            ]
        );
        let preview = map.preview_inventory(&mut assets, &npc, 0)?.unwrap();
        npc.set(239, 0)?;
        preview.commit(&mut map, &mut assets, npc, None)?;
        let npc = map.instance(&mut assets, 69, 66)?;
        assert_eq!(npc.array(228)?, vec![(0, 64i32.to_le_bytes().to_vec())]);
        assert_eq!(npc.array(229)?, vec![(0, 0i32.to_le_bytes().to_vec())]);
        fs::remove_dir_all(root)?;
        Ok(())
    }
}
