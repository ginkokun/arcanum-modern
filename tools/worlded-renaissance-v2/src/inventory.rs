//! Mobile inventory records and their corresponding GUID references.
use super::super::mobile;
use super::*;
#[path = "restock.rs"]
mod restock;
pub(crate) use restock::InventoryPreview;
#[path = "transfer.rs"]
mod transfer;

#[derive(Clone, Debug, Copy, PartialEq, Eq)]
pub struct Item {
    pub id: [u8; 24],
    pub proto: u32,
    /// -1 requests a free carried slot. 1000..=1008 are equipment slots.
    pub slot: i32,
}

pub(in crate::map) fn filename(id: &[u8; 24]) -> Result<String> {
    ensure!(id[..2] == [2, 0], "inventory item has no GUID");
    let [a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p]: [u8; 16] = id[8..].try_into()?;
    Ok(format!("g_{d:02x}{c:02x}{b:02x}{a:02x}_{f:02x}{e:02x}_{h:02x}{g:02x}_{i:02x}{j:02x}_{k:02x}{l:02x}{m:02x}{n:02x}{o:02x}{p:02x}.mob"))
}

fn list_field(owner: &Instance) -> Result<usize> {
    ensure!(
        matches!(owner.source, Target::Mobile(_)),
        "inventory requires a placed mobile"
    );
    match owner.obj.kind {
        2 => Ok(60),
        15 | 16 => Ok(238),
        _ => bail!("not an inventory owner"),
    }
}

fn display_slot(slot: i32) -> i32 {
    if (1000..=1008).contains(&slot) {
        slot
    } else {
        -1
    }
}

// 0048ac90 / 0048eec0: quantity on the stack, handle on its owner.
fn stack_fields(item: &Instance) -> Option<(usize, usize)> {
    match item.obj.kind {
        8 => Some((165, 232)),
        6 if (0..4).contains(&item.get(143)) => Some((142, 233 + item.get(143) as usize)),
        _ => None,
    }
}

// WorldEd 0048de50. A torch shares the shield slot. Armor
// coverage is encoded in the inventory art ID, not the world sprite.
pub(crate) fn fits_equipment(child: &Instance, slot: i32) -> bool {
    match child.obj.kind {
        5 => slot == 1004,
        7 => {
            let aid = child.get(93) as u32;
            let coverage = if aid >> 28 == 6 { aid >> 14 & 7 } else { 0 };
            matches!(
                (coverage, slot),
                (0, 1006)
                    | (1, 1005)
                    | (2, 1000)
                    | (3, 1007)
                    | (4, 1008)
                    | (5, 1001 | 1002)
                    | (6, 1003)
            )
        }
        14 => slot == 1005 && child.get(211) & 1 != 0,
        _ => false,
    }
}

// 0051d2f0: weapon and armor appearance comes from the item AID fragment,
// independently of the world sprite and inventory icon.
fn fragment(item: &Instance) -> u32 {
    let aid = item.get(95) as u32;
    if aid >> 28 == 6 {
        (aid >> 6) & 15
    } else {
        0
    }
}

fn worn_at<'a>(worn: &[&'a Instance], slot: i32) -> Option<&'a Instance> {
    worn.iter().copied().find(|i| i.get(94) == slot)
}

fn torso_art(owner: &Instance, armor: Option<&Instance>) -> Option<u32> {
    let art = owner.obj.art;
    let mask = match art >> 28 {
        2 => 15,
        12 => 7,
        _ => return None,
    };
    let (style, palette) = match armor {
        Some(item) => (fragment(item), item.get(95) as u32 & 0x30),
        None => (0, owner.get(24) as u32 & 0x30),
    };
    if style > mask.min(8) {
        return None;
    }
    Some((art & !((mask << 20) | 0x30)) | (style << 20) | palette)
}

fn hand_art(art: u32, weapon: u32, shield: bool) -> u32 {
    (art & !0x8000f) | weapon | ((shield as u32) << 19)
}

// 0048d5a0 checks a combat pose (0048d950), even while the owner is idle.
// The shield can be a torch, which has no shield overlay.
fn can_wield(
    assets: &mut Assets,
    owner: &Instance,
    item: &Instance,
    slot: i32,
    worn: &[&Instance],
) -> bool {
    if !matches!(owner.obj.kind, 15 | 16)
        || owner.get(20) & 0x2003c != 0
        || (item.obj.art >> 28 == 6 && item.obj.art & 0x400 != 0)
        || (item.get(96) > 0 && owner.obj.kind == 15 && owner.get(257) == 69)
        || !fits_equipment(item, slot)
    {
        return false;
    }
    let arms = owner.get(218) & 0x300;
    let weapon = worn_at(worn, 1004);
    let shield = worn_at(worn, 1005);
    let pose = (owner.obj.art & !0x7c0) | (20 << 6);
    let candidate = match slot {
        1004 => {
            if arms & 0x200 != 0
                || (item.get(112) & 12 == 12 && (arms != 0 || shield.is_some()))
                || fragment(item) > 14
            {
                return false;
            }
            hand_art(
                pose,
                fragment(item),
                shield.is_some_and(|s| s.obj.kind == 7),
            )
        }
        1005 => {
            if arms != 0 || weapon.is_some_and(|w| w.get(112) & 12 == 12) {
                return false;
            }
            if item.obj.kind != 7 {
                return true;
            }
            hand_art(pose, weapon.map_or(1, fragment), true)
        }
        1006 => {
            let flags = item.get(150);
            let size = match crate::map::levels::effective(owner, assets, 27) {
                1 | 4 | 5 => 1,
                7 | 9 => 4,
                _ => 2,
            };
            let gender = crate::map::levels::effective(owner, assets, 26);
            if flags & size == 0
                || (if flags & 8 != 0 {
                    gender != 1
                } else {
                    flags & 16 != 0 && gender != 0
                })
            {
                return false;
            }
            let Some(art) = torso_art(owner, Some(item)) else {
                return false;
            };
            art
        }
        _ => return true,
    };
    // Data-only modules may have no art resources to validate against.
    assets
        .sprite_path(candidate)
        .is_ok_and(|path| assets.contains(&path))
        || (item.get(95) == 0 && assets.list("art/").is_empty())
}

// 0048d8a0 uses the battle equipment only in combat mode. 0048e360
// restores the base palette when the torso slot is cleared.
fn update_appearance(owner: &mut Instance, worn: &[&Instance], changed_slot: i32) -> Result<()> {
    if !matches!(owner.obj.kind, 15 | 16) || !matches!(owner.obj.art >> 28, 2 | 12 | 13) {
        return Ok(());
    }
    let art = match changed_slot {
        1004 | 1005 => {
            let combat = owner.get(218) & 0x40000 != 0;
            let weapon = if combat {
                worn_at(worn, 1004).map_or(1, fragment).clamp(1, 14)
            } else {
                0
            };
            let shield = combat && worn_at(worn, 1005).is_some_and(|s| s.obj.kind == 7);
            hand_art(owner.obj.art, weapon, shield)
        }
        1006 => torso_art(owner, worn_at(worn, 1006)).unwrap_or(owner.obj.art),
        _ => return Ok(()),
    };
    owner.set_explicit(1, art as i32)
}

// Picking an item up removes its map light and four overlay lights.
// The inventory's light contribution is controlled by ITEM_FLAGS.
fn pickup(child: &mut Instance, owner: &Instance) -> Result<()> {
    child.set(19, child.get(19) | 0x1000)?;
    child.set_ref(88, owner.object_id())?;
    child.set_explicit(14, -1)?;
    let mut overlays = child.array(17)?;
    overlays.retain(|(index, _)| *index >= 4);
    overlays.extend((0..4).map(|i| (i, (-1i32).to_le_bytes().to_vec())));
    child.write_array(17, &overlays, true)
}

const ITEM_LIGHT: i32 = 0x1e00;
const WORN_LIGHT: i32 = 0x780000;

// 00489DC0 uses the fitted power itself, including on technological
// items. Weight and damage use its complement on technological gear.
fn fitted_power(complexity: i64, aptitude: i32) -> i64 {
    ((complexity + i64::from(aptitude)) / 2).clamp(complexity.min(0), complexity.max(0))
}

fn light_strength(item: &Instance, aptitude: i32) -> i32 {
    let complexity = i64::from(item.get(96));
    let ratio = if complexity == 0 {
        100
    } else {
        fitted_power(complexity, aptitude) * 100 / complexity
    };
    let shift = match ratio {
        ..=25 => 3,
        26..=50 => 2,
        51..=75 => 1,
        _ => 0,
    };
    (item.get(87) & ITEM_LIGHT) >> shift & ITEM_LIGHT
}

// 00490700 and 00494110. Only a change to luminous equipment replaces
// the actor's current light. The strongest remaining source wins.
fn equipment_light(owner: &mut Instance, worn: &[&Instance], aptitude: i32) -> Result<()> {
    let lights = worn
        .iter()
        .fold(0, |bits, item| bits | light_strength(item, aptitude));
    let (flag, color) = match lights {
        0x1000.. => (0x400000, 0xf4ffff),
        0x800.. => (0x200000, 0xffd6ac),
        0x400.. => (0x100000, 0xec8a55),
        0x200.. => (0x80000, 0xa7583a),
        _ => (0, 0),
    };
    owner.set_explicit(218, (owner.get(218) & !WORN_LIGHT) | flag)?;
    owner.set_explicit(13, 0)?;
    owner.set_explicit(14, if flag == 0 { -1 } else { 0x90080000u32 as i32 })?;
    owner.set_explicit(15, color)
}

// 0048F1C7 sets ONF_CHECK_WIELD after inserting a new inventory entry.
fn notify_insert(owner: &mut Instance) -> Result<()> {
    if owner.obj.kind == 16 {
        owner.set_explicit(280, owner.get(280) | 0x40)?;
    }
    Ok(())
}

// 00489d20 / 00489e10 use the creature's effective aptitude to scale
// a signed magical adjustment for either magical or technological gear.
fn adjustment(item: &Instance, aptitude: i32, value: i32) -> i32 {
    let complexity = i64::from(item.get(96));
    if complexity == 0 {
        return value;
    }
    let fitted = fitted_power(complexity, aptitude);
    let part = fitted * i64::from(value) / complexity;
    (if complexity < 0 {
        i64::from(value) - part
    } else {
        part
    }) as i32
}

fn item_weight(item: &Instance, aptitude: i32) -> i64 {
    if item.obj.kind == 8 {
        return 0;
    }
    let base = i64::from(item.get(89)) + i64::from(adjustment(item, aptitude, item.get(90)));
    if item.obj.kind == 6 {
        base.saturating_mul(i64::from(item.get(142))) / 4
    } else {
        base
    }
}

fn total_weight<'a>(items: impl Iterator<Item = &'a Instance>, aptitude: i32) -> i64 {
    items.fold(0i64, |sum, item| {
        sum.saturating_add(item_weight(item, aptitude))
    })
}

// Inventory slots are 32-pixel cells in ten columns, with twelve rows for a
// critter and ninety-six for a container. Preserve untouched placements.
struct Grid(Vec<bool>);
impl Grid {
    fn reserve(
        &mut self,
        assets: &mut Assets,
        item: &Instance,
        prior: Option<usize>,
    ) -> Result<usize> {
        let (w, h) = assets
            .sprite(item.get(93) as u32)
            .map(|s| (s.width.div_ceil(32), s.height.div_ceil(32)))
            .unwrap_or((1, 1));
        let fits = |slot: usize| slot % 10 + w <= 10 && slot / 10 + h <= self.0.len() / 10;
        let slot = if let Some(slot) = prior {
            ensure!(fits(slot), "existing inventory slot outside grid");
            slot
        } else {
            (0..self.0.len())
                .find(|&slot| {
                    fits(slot)
                        && (0..h).all(|row| {
                            let start = slot + 10 * row;
                            !self.0[start..start + w].contains(&true)
                        })
                })
                .context("inventory full")?
        };
        for row in 0..h {
            let start = slot + 10 * row;
            self.0[start..start + w].fill(true);
        }
        Ok(slot)
    }
}

impl Map {
    pub(in crate::map) fn carried_weight(
        &self,
        assets: &mut Assets,
        owner: &Instance,
    ) -> Result<i64> {
        if owner.get(237) == 0 || !matches!(owner.source, Target::Mobile(_)) {
            return Ok(0);
        }
        let aptitude = crate::map::levels::effective(owner, assets, 16);
        let contents = self.contents(assets, owner)?;
        Ok(total_weight(contents.iter().map(|(_, i)| i), aptitude))
    }

    pub(in crate::map) fn contents(
        &self,
        assets: &mut Assets,
        owner: &Instance,
    ) -> Result<Vec<(Item, Instance)>> {
        let field = list_field(owner)?;
        let entries = owner.array(field)?;
        ensure!(
            owner.get(field - 1) == entries.len() as i32,
            "inconsistent inventory count"
        );
        let mut contents = Vec::new();
        let mut seen = HashSet::new();
        for (_, bytes) in entries {
            let id: [u8; 24] = bytes
                .try_into()
                .map_err(|_| anyhow::anyhow!("object ID size"))?;
            let name = filename(&id)?;
            ensure!(seen.insert(name.clone()), "duplicate inventory reference");
            let item = Instance::from_bytes(self.mobile_record(assets, &name)?, assets)?;
            ensure!(
                item.object_id()[8..] == id[8..] && (5..=14).contains(&item.obj.kind),
                "invalid inventory item"
            );
            ensure!(
                item.reference(88)
                    .is_some_and(|p| p[8..] == owner.object_id()[8..]),
                "inventory owner mismatch"
            );
            contents.push((
                Item {
                    id,
                    proto: item.obj.proto,
                    slot: display_slot(item.get(94)),
                },
                item,
            ));
        }
        Ok(contents)
    }

    pub fn inventory(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<Vec<Item>> {
        let owner = self.instance(assets, x, y)?;
        Ok(self
            .contents(assets, &owner)?
            .into_iter()
            .map(|(item, _)| item)
            .collect())
    }

    pub fn replace_inventory(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        items: &[Item],
    ) -> Result<()> {
        let mut owner = self.instance(assets, x, y)?;
        let field = list_field(&owner)?;
        let before = self.contents(assets, &owner)?;
        if items
            .iter()
            .copied()
            .eq(before.iter().map(|(item, _)| *item))
        {
            return Ok(());
        }
        let aptitude = if field == 238 {
            crate::map::levels::effective(&owner, assets, 16)
        } else {
            0
        };
        let old_weight = total_weight(before.iter().map(|(_, i)| i), aptitude);
        let previous: HashMap<_, _> = before
            .iter()
            .filter(|(i, _)| i.slot >= 1000)
            .map(|(i, child)| (i.slot, (i.id, child.get(87) & ITEM_LIGHT)))
            .collect();
        let mut current: HashMap<_, _> = before
            .into_iter()
            .map(|(item, data)| (item.id, data))
            .collect();
        let mut taken = HashSet::new();
        let mut grid = Grid(vec![false; if field == 60 { 960 } else { 120 }]);
        let mut changes: Vec<(String, Instance, bool)> = Vec::new();
        let mut inserted = false;
        let mut refs = Vec::new();
        // Validate every child and reserve all existing grid cells before
        // allocating new slots. Nothing is changed on failure.
        for item in items {
            let (name, mut child) = if item.id == [0; 24] {
                let mut proto = Instance::prototype(assets, item.proto)?.obj;
                ensure!((5..=14).contains(&proto.kind), "not an item prototype");
                (proto.x, proto.y, proto.offset_x, proto.offset_y) = (x, y, 0, 0);
                let (guid, name) = mobile::new_id()?;
                ensure!(
                    !self.new_mobiles.contains_key(&name)
                        && !assets.contains(&format!("maps/{}/{name}", self.info.name)),
                    "duplicate GUID"
                );
                let mut child = Instance::from_bytes(mobile::record(proto, guid)?, assets)?;
                pickup(&mut child, &owner)?;
                (name, child)
            } else {
                let child = current.remove(&item.id).context("unknown inventory item")?;
                ensure!(
                    child.obj.proto == item.proto,
                    "inventory prototype mismatch"
                );
                (filename(&item.id)?, child)
            };
            if item.id == [0; 24] && item.slot == -1 {
                if let Some((qty, _)) = stack_fields(&child) {
                    if let Some((_, existing, _)) = changes
                        .iter_mut()
                        .find(|(_, i, _)| i.obj.proto == item.proto)
                    {
                        existing.set(
                            qty,
                            existing
                                .get(qty)
                                .checked_add(child.get(qty))
                                .context("stack overflow")?,
                        )?;
                        continue;
                    }
                }
            }
            let old_slot = child.get(94);
            inserted |= item.id == [0; 24] || item.slot != display_slot(old_slot);
            let assign = if item.slot != -1 {
                ensure!(
                    field == 238 && (1000..=1008).contains(&item.slot) && taken.insert(item.slot),
                    "invalid or occupied equipment slot"
                );
                ensure!(
                    (item.id != [0; 24] && old_slot == item.slot)
                        || fits_equipment(&child, item.slot),
                    "wrong equipment type"
                );
                child.set_explicit(94, item.slot)?;
                false
            } else if item.id != [0; 24] && display_slot(old_slot) == -1 {
                if (0..1000).contains(&old_slot) {
                    grid.reserve(assets, &child, Some(old_slot as usize))?;
                }
                false
            } else {
                true
            };
            refs.push((refs.len(), child.object_id().to_vec()));
            changes.push((name, child, assign));
        }
        if field == 238 {
            let capacity = i64::from(crate::map::levels::effective(&owner, assets, 8));
            let total = total_weight(changes.iter().map(|(_, item, _)| item), aptitude);
            if items.iter().any(|i| i.id == [0; 24]) {
                ensure!(total <= capacity, "inventory exceeds carrying capacity");
            }
            crate::map::levels::change_load(&mut owner, assets, old_weight, total, capacity)?;
            let worn: Vec<_> = changes
                .iter()
                .filter(|(_, i, assign)| !*assign && display_slot(i.get(94)) >= 0)
                .map(|(_, i, _)| i)
                .collect();
            let mut light_changed = false;
            for slot in 1000..=1008 {
                let new = worn_at(&worn, slot);
                let old = previous.get(&slot);
                if new.map(Instance::object_id) == old.map(|(id, _)| *id) {
                    continue;
                }
                if let Some(child) = new {
                    ensure!(
                        child.get(87) & 0x20 == 0 && can_wield(assets, &owner, child, slot, &worn),
                        "item cannot be equipped"
                    );
                }
                light_changed |= old.is_some_and(|(_, bits)| *bits != 0)
                    || new.is_some_and(|i| i.get(87) & ITEM_LIGHT != 0);
                update_appearance(&mut owner, &worn, slot)?;
            }
            if light_changed {
                equipment_light(&mut owner, &worn, aptitude)?;
            }
        }
        if inserted {
            notify_insert(&mut owner)?;
        }
        let mut writes = Vec::new();
        for (name, mut child, assign) in changes {
            if assign {
                let slot = grid.reserve(assets, &child, None)?;
                child.set_explicit(94, slot as i32)?;
            }
            if field == 238 {
                if let Some((_, handle)) = stack_fields(&child) {
                    owner.set_ref(handle, child.object_id())?;
                }
            }
            let bytes = child.bytes()?;
            if bytes != child.original {
                writes.push((name, bytes));
            }
        }
        let mut remove = Vec::new();
        for id in current.keys() {
            if field == 238 {
                for ref_field in 232..=236 {
                    if owner
                        .reference(ref_field)
                        .is_some_and(|p| p[8..] == id[8..])
                    {
                        owner.set_ref(ref_field, [0; 24])?;
                    }
                }
            }
            remove.push(filename(id)?);
        }
        owner.set(field - 1, refs.len().try_into()?)?;
        owner.set_array(field, &refs)?;
        self.update_instance(assets, owner)?;
        for name in remove {
            self.forget_item(assets, &name);
        }
        self.new_mobiles.extend(writes);
        Ok(())
    }

    // On the first save a dropped item still refers to its old owner.
    // Once that owner is gone, WorldEd resolves the handle to null on
    // the next save, even across Revert. Check the previous on-disk
    // inventory flag so a drop in this edit keeps its original handle.
    pub(in crate::map) fn resolve_ground_parents(&mut self, assets: &mut Assets) -> Result<()> {
        if self.fresh {
            return Ok(());
        }
        let prefix = format!("maps/{}/", self.info.name);
        for m in self.mobile.values().flatten() {
            if !(5..=14).contains(&m.obj.kind) || m.pending.is_some() {
                continue;
            }
            let path = format!("{prefix}{}", m.name);
            if !assets.contains(&path) {
                continue;
            }
            let bytes = assets.read(&path)?;
            // Bit 65 is OBJ_F_ITEM_PARENT. Most loose items never had one.
            if bytes.get(66).is_none_or(|b| b & 2 == 0) {
                continue;
            }
            let prior = Record::parse(&bytes)?;
            let Some(parent) = prior.values.get(&88) else {
                continue;
            };
            if parent.len() != 25
                || parent[1..3] != [2, 0]
                || prior.values.get(&19).is_some_and(|v| v[1] & 0x10 != 0)
            {
                continue;
            }
            let name = filename(&parent[1..].try_into()?)?;
            let marker = format!("{prefix}{}.del", name.trim_end_matches(".mob"));
            if (assets.contains(&format!("{prefix}{name}")) && !assets.contains(&marker))
                || self.new_mobiles.contains_key(&name)
            {
                continue;
            }
            let mut record = if let Some(changed) = self.new_mobiles.get(&m.name) {
                let current = Record::parse(changed)?;
                if current.values.get(&88) != Some(parent) {
                    continue;
                }
                current
            } else {
                prior
            };
            record.set(88, vec![0])?;
            self.new_mobiles.insert(m.name.clone(), record.encode());
        }
        Ok(())
    }

    // 0048bfb0 iterates backwards. Keep each item's mobile file and GUID,
    // including the overrides of previously equipped objects.
    pub fn drop_inventory(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<()> {
        let mut owner = self.instance(assets, x, y)?;
        let field = list_field(&owner)?;
        let contents = self.contents(assets, &owner)?;
        if contents.is_empty() {
            return Ok(());
        }
        let mut location = vec![1];
        location.extend(x.to_le_bytes());
        location.extend(y.to_le_bytes());
        let mut dropped = Vec::with_capacity(contents.len());
        if field == 238
            && contents
                .iter()
                .any(|(i, c)| i.slot >= 1000 && c.get(87) & ITEM_LIGHT != 0)
        {
            let aptitude = crate::map::levels::effective(&owner, assets, 16);
            equipment_light(&mut owner, &[], aptitude)?;
        }
        if field == 238 {
            let aptitude = crate::map::levels::effective(&owner, assets, 16);
            let capacity = i64::from(crate::map::levels::effective(&owner, assets, 8));
            let weight = total_weight(contents.iter().map(|(_, i)| i), aptitude);
            crate::map::levels::change_load(&mut owner, assets, weight, 0, capacity)?;
        }
        for (item, mut child) in contents.into_iter().rev() {
            update_appearance(&mut owner, &[], item.slot)?;
            let name = filename(&item.id)?;
            ensure!(child.get(19) & 0x1000 != 0, "inventory item already on map");
            child.set(19, child.get(19) & !0x1000)?;
            // WorldEd leaves OBJ_F_ITEM_PARENT in the MOB. item_parent()
            // ignores it once OF_INVENTORY is clear. Pickup replaces it.
            // Some FR inventory records have no matching shipped prototype.
            // A dropped item gets an explicit slot even without defaults.
            child.current.set(94, (-1i32).to_le_bytes().to_vec())?;
            child.current.set(2, location.clone())?;
            child.obj.x = x;
            child.obj.y = y;
            if child.get(3) != 0 {
                child.set(3, 0)?;
            }
            if child.get(4) != 0 {
                child.set(4, 0)?;
            }
            if field == 238 {
                for f in 232..=236 {
                    if owner.reference(f).is_some_and(|p| p[8..] == item.id[8..]) {
                        owner.set_ref(f, [0; 24])?;
                    }
                }
            }
            let pending = (!assets.contains(&format!("maps/{}/{name}", self.info.name)))
                .then(|| name.clone());
            dropped.push((
                mobile::Mobile {
                    name,
                    obj: child.obj,
                    pending,
                },
                child.bytes()?,
            ));
        }
        owner.set(field - 1, 0)?;
        // 0048BFB0 removes entries individually. The empty inventory
        // retains its allocated index bitmap when the owner survives.
        owner.write_array(field, &[], true)?;
        self.update_instance(assets, owner)?;
        let (sx, sy) = (x >> 6, y >> 6);
        self.sector(assets, sx, sy)?
            .objects
            .extend(dropped.iter().map(|(entry, _)| entry.obj));
        let list = self.mobile.entry(sector_id(sx, sy)).or_default();
        for (entry, bytes) in dropped {
            self.new_mobiles.insert(entry.name.clone(), bytes);
            list.push(entry);
        }
        Ok(())
    }

    // The object menu (004102f0) and Delete key (0040e720) spill the
    // inventory first, except for BP_JUNK_PILE. Sector reset uses the
    // separate delete_instance path and removes all owned records.
    pub fn delete_with_drop(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<()> {
        let (index, object) = self.picked(assets, x, y)?;
        // 00452360 converts the stored prototype number to a base ID.
        if matches!(object.kind, 2 | 15 | 16) && object.proto != 3023 + 20 {
            let (sx, sy) = (x >> 6, y >> 6);
            let owner = self.instance_at(assets, sx, sy, index)?;
            let field = list_field(&owner)?;
            if owner.get(field - 1) > 0 {
                // The spill appends mobiles and can change the owner's
                // sprite or light. Its index stays valid, its old sprite does not.
                self.drop_inventory(assets, x, y)?;
            }
        }
        self.delete_instance_at(assets, x, y, index)?;
        if self.selected == Some(object) {
            self.selected = None;
        }
        Ok(())
    }

    pub(super) fn remove_contents(&mut self, assets: &mut Assets, owner: &Instance) -> Result<()> {
        let field = list_field(owner)?;
        if owner.value(field).is_none() && owner.get(field - 1) == 0 {
            return Ok(());
        }
        let names = self
            .contents(assets, owner)?
            .into_iter()
            .map(|(item, _)| filename(&item.id))
            .collect::<Result<Vec<_>>>()?;
        for name in names {
            self.forget_item(assets, &name);
        }
        Ok(())
    }

    fn forget_item(&mut self, assets: &Assets, name: &str) {
        self.new_mobiles.remove(name);
        if assets.contains(&format!("maps/{}/{name}", self.info.name)) {
            self.new_mobiles
                .insert(format!("{}.del", name.trim_end_matches(".mob")), vec![1]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_inventory_drop() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let module = std::env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".to_owned());
        let mut assets = Assets::open(&root, &module)?;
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
        let prototypes = crate::palette::objects(&mut assets);
        let weapon = prototypes
            .iter()
            .find(|p| p.kind == 5)
            .context("no weapon")?;
        let npc = prototypes
            .iter()
            .filter(|p| p.kind == 16)
            .map(|p| map.protos.load(&mut assets, p.id))
            .find(|p| p.flags & 0x3200 == 0 && p.art != u32::MAX)
            .context("no NPC")?;
        let base = map.objects(&mut assets, 1, 1).len();
        map.place(&mut assets, 65, 66, npc.proto, npc.art)?;
        let carried = Item {
            id: [0; 24],
            proto: weapon.id,
            slot: -1,
        };
        map.replace_inventory(
            &mut assets,
            65,
            66,
            &[
                carried,
                Item {
                    slot: 1004,
                    ..carried
                },
            ],
        )?;
        let items = map.inventory(&mut assets, 65, 66)?;
        map.drop_inventory(&mut assets, 65, 66)?;
        assert_eq!(map.objects(&mut assets, 1, 1).len(), base + 3);
        let owner = map.instance_at(&mut assets, 1, 1, base)?;
        assert!(map.contents(&mut assets, &owner)?.is_empty());
        for (i, item) in items.iter().rev().enumerate() {
            let child = map.instance_at(&mut assets, 1, 1, base + i + 1)?;
            assert_eq!(child.object_id(), item.id);
            assert_eq!(child.get(19) & 0x1000, 0);
            assert_eq!(child.reference(88), Some(owner.object_id()));
            assert_eq!(child.get(94), -1);
            assert_eq!((child.obj.x, child.obj.y), (65, 66));
        }
        map.place(&mut assets, 66, 66, npc.proto, npc.art)?;
        map.replace_inventory(&mut assets, 66, 66, &[carried])?;
        let item = map.inventory(&mut assets, 66, 66)?[0];
        map.delete_with_drop(&mut assets, 66, 66)?;
        assert_eq!(map.instance(&mut assets, 66, 66)?.object_id(), item.id);
        assert_eq!(map.objects(&mut assets, 1, 1).len(), base + 4);
        Ok(())
    }
}
