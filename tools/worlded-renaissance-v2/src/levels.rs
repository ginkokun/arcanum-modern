//! WorldEd 00412DB0 (Relevel) and 00556110 (DLG_LEVEL) run the same
//! training snapshot, level reset, scheme purchases and training restoration.
use super::{instances::Instance, Map};
use crate::assets::Assets;
use anyhow::{ensure, Context, Result};

#[path = "level_effects.rs"]
mod level_effects;
use level_effects::Effects;

pub(crate) const PRIMARY: [&str; 8] = ["st", "dx", "cn", "be", "in", "pe", "wp", "ch"];
pub(crate) const SKILLS: [&str; 16] = [
    "bow",
    "dodge",
    "melee",
    "throwing",
    "backstab",
    "pickpocket",
    "prowling",
    "spottrap",
    "gambling",
    "haggle",
    "heal",
    "persuasion",
    "repair",
    "firearms",
    "picklock",
    "armtrap",
];
const KEY: [usize; 16] = [1, 1, 1, 1, 1, 1, 5, 5, 4, 6, 4, 7, 4, 5, 1, 5];
pub(crate) const COLLEGES: [&str; 16] = [
    "conveyance",
    "divination",
    "air",
    "earth",
    "fire",
    "water",
    "force",
    "mental",
    "meta",
    "morph",
    "nature",
    "necro_evil",
    "necro_good",
    "phantasm",
    "summoning",
    "temporal",
];
const TECH: [&str; 8] = [
    "anatomical",
    "chemistry",
    "electric",
    "explosives",
    "gun_smithy",
    "mechanical",
    "smithy",
    "therapeutics",
];
const REACTION: [i32; 19] = [
    -65, -52, -42, -33, -25, -18, -12, -7, -3, 0, 3, 7, 12, 18, 25, 33, 42, 52, 65,
];

fn read<const N: usize>(obj: &Instance, field: usize) -> Result<[i32; N]> {
    let mut result = [0; N];
    for (i, b) in obj.array(field)? {
        if i < N {
            result[i] = i32::from_le_bytes(b.as_slice().try_into()?);
        }
    }
    Ok(result)
}

fn write(obj: &mut Instance, field: usize, values: &[i32]) -> Result<()> {
    let mut rows = obj.array(field)?;
    rows.retain(|(n, _)| *n >= values.len());
    rows.extend(
        values
            .iter()
            .enumerate()
            .map(|(i, v)| (i, v.to_le_bytes().to_vec())),
    );
    obj.write_array(field, &rows, true)
}

fn limit(race: i32, stat: usize) -> i32 {
    match (race, stat) {
        (1 | 6, 0 | 2) | (2 | 8, 1 | 3 | 6) | (3, 1) => 21,
        (4, 6) | (5, 1) | (10, 0 | 2) => 22,
        (7, 0) => 24,
        (9, 0) => 26,
        (_, 8..=27) => [
            10000,
            50,
            95,
            100,
            6,
            20,
            200,
            7,
            100,
            51,
            2_000_000_000,
            1000,
            100,
            56,
            210,
            210,
            1000,
            1000,
            1,
            11,
        ][stat - 8],
        _ => 20,
    }
}

// WorldEd 0057AB5C and 0057ABCC. Apply limits after effects, except
// when the dialog explicitly asks for a base value (0041CE30).
const MINIMUM: [i32; 28] = [
    1, 1, 1, 1, 1, 1, 1, 1, 300, -50, -9, 1, 0, 1, -65, 1, -100, 0, 0, -1000, 0, 0, 0, 0, 0, 20, 0,
    0,
];

pub fn stat(obj: &Instance, i: usize) -> i32 {
    Sheet::from_object(obj, None).calculated(obj, i, false)
}

pub fn effective(obj: &Instance, assets: &mut Assets, i: usize) -> i32 {
    Sheet::from_object(obj, Some(assets)).calculated(obj, i, false)
}

pub fn effective_stats(obj: &Instance, assets: &mut Assets) -> [i32; 17] {
    let sheet = Sheet::from_object(obj, Some(assets));
    std::array::from_fn(|i| sheet.calculated(obj, i, false))
}

pub(crate) fn stat_rows(obj: &Instance, assets: &mut Assets) -> [(i32, i32); 17] {
    let sheet = Sheet::from_object(obj, Some(assets));
    std::array::from_fn(|i| {
        (
            sheet.calculated(obj, i, true),
            sheet.calculated(obj, i, false),
        )
    })
}

#[cfg(test)]
pub fn base_stat(obj: &Instance, assets: &mut Assets, i: usize) -> i32 {
    Sheet::from_object(obj, Some(assets)).calculated(obj, i, true)
}

// 0049C190 and its technology counterpart apply the governing attribute
// cap after effects. The upper training bits are not spent skill points.
pub fn effective_skill(obj: &Instance, assets: &mut Assets, i: usize) -> i32 {
    if !matches!(obj.obj.kind, 15 | 16) || i >= SKILLS.len() {
        return 0;
    }
    let mut sheet = Sheet::from_object(obj, Some(assets));
    if i < 12 {
        sheet.skills[i] = read::<12>(obj, 221).unwrap_or_default()[i];
    } else {
        sheet.skills[i] = read::<4>(obj, 222).unwrap_or_default()[i - 12];
    }
    sheet.skill(i)
}

pub fn effective_hp(obj: &Instance, assets: &mut Assets) -> (i32, i32, i32, i32) {
    if !matches!(obj.obj.kind, 15 | 16) {
        return hp(obj);
    }
    let sheet = Sheet::from_object(obj, Some(assets));
    let natural = sheet.natural(0);
    let invested = sheet.bought[0].saturating_mul(4);
    let max = sheet.total(0);
    (natural, invested, max, max.saturating_sub(obj.get(29)))
}

// The Spells dialog commits all 16 colleges in order when OK is
// pressed (0055D7F0). Only new spells raise prerequisites. Removing a
// spell refunds a magic point without lowering either attribute.
const SPELL_INTELLIGENCE: i32 = 5;
const SPELL_WILLPOWER: [i32; 5] = [6, 9, 12, 15, 18];

pub(crate) fn spell_ranks(obj: &Instance) -> Result<[i32; 16]> {
    read(obj, 223)
}

pub(crate) fn set_spells(obj: &mut Instance, a: &mut Assets, ranks: [i32; 16]) -> Result<()> {
    let old = spell_ranks(obj)?;
    // Accepting the Spells dialog exits automatic leveling, even when
    // the selections have not changed (00555700 case 4F2).
    if old == ranks {
        return obj.set(245, 0);
    }
    let mut next = obj.clone();
    let mut sheet = Sheet::from_object(obj, Some(a));
    for (college, (&before, level)) in old.iter().zip(ranks).enumerate() {
        if level == before {
            continue;
        }
        ensure!(
            (0..=5).contains(&level) && (0..=5).contains(&before),
            "invalid spell rank"
        );
        sheet.stats[22] = sheet.stats[22]
            .saturating_add(level - before)
            .clamp(0, limit(sheet.stats[27], 22));
        next.put_array_int(220, 22, sheet.stats[22])?;
        if level > before {
            for (stat, minimum) in [
                (4, SPELL_INTELLIGENCE),
                (6, SPELL_WILLPOWER[level as usize - 1]),
            ] {
                let initial = sheet.stats[stat];
                for _ in 0..21 {
                    if sheet.primary(stat) >= minimum
                        || sheet.stats[stat] >= limit(sheet.stats[27], stat)
                    {
                        break;
                    }
                    sheet.stats[stat] += 1;
                }
                if sheet.stats[stat] != initial {
                    next.put_array_int(220, stat, sheet.stats[stat])?;
                }
            }
        }
        next.put_array_int(223, college, level)?;
    }
    next.set(245, 0)?;
    *obj = next;
    Ok(())
}

// Editor skill rows store points in bits 0..5 and training in bits 6..7.
// The read-only numeric control shows the effective score, never the word.
const TRAINING_MIN: [i32; 4] = [0, 1, 9, 18];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Skill {
    pub score: i32,
    pub training: usize,
}

#[derive(Clone, Copy)]
pub(crate) enum SkillControl {
    Points,
    Training,
}

fn skill_sheet(obj: &Instance, a: &mut Assets) -> Result<Sheet> {
    ensure!(matches!(obj.obj.kind, 15 | 16), "not a critter");
    let mut s = Sheet::from_object(obj, Some(a));
    s.skills[..12].copy_from_slice(&read::<12>(obj, 221)?);
    s.skills[12..].copy_from_slice(&read::<4>(obj, 222)?);
    Ok(s)
}

pub(crate) fn skill_rows(obj: &Instance, a: &mut Assets) -> Result<[Skill; 16]> {
    let s = skill_sheet(obj, a)?;
    Ok(std::array::from_fn(|i| s.skill_row(i)))
}

// 0055BA70, 0055C0E0 and 0055C1A0 check both spinners before each step.
// A blocked step leaves the inherited array untouched.
pub(crate) fn step_skill(
    obj: &mut Instance,
    a: &mut Assets,
    i: usize,
    control: SkillControl,
    up: bool,
) -> Result<Skill> {
    ensure!(i < 16, "invalid skill");
    let s = skill_sheet(obj, a)?;
    let row = s.skill_row(i);
    let old = s.skills[i];
    let delta = if up { 1 } else { -1 };
    let word = match control {
        SkillControl::Points => {
            let points = (old & 63) + delta;
            let cap = s.skill_cap(i);
            if !(0..=5).contains(&points)
                || points * 4 > cap
                || (up && row.score >= cap && cap < 20)
                || (!up && row.score - 4 < TRAINING_MIN[row.training])
            {
                return Ok(row);
            }
            (old & !63) | points
        }
        SkillControl::Training => {
            let target = row.training as i32 + delta;
            let stored_rank = (old >> 6) & 3;
            if !(0..=3).contains(&target)
                || target > stored_rank + 1
                || row.score < TRAINING_MIN[target as usize]
            {
                return Ok(row);
            }
            (old & !192) | (target << 6)
        }
    };
    let mut next = obj.clone();
    next.put_array_int(221 + i / 12, i % 12, word)?;
    if i >= 12 && matches!(control, SkillControl::Points) {
        let spent = s.stats[23]
            .saturating_add(delta)
            .clamp(0, limit(s.stats[27], 23));
        next.put_array_int(220, 23, spent)?;
    }
    let changed = skill_sheet(&next, a)?.skill_row(i);
    *obj = next;
    Ok(changed)
}

/// Natural hit points, points bought, maximum with adjustments, current.
pub fn hp(obj: &Instance) -> (i32, i32, i32, i32) {
    let (natural, invested) = if matches!(obj.obj.kind, 15 | 16) {
        (
            stat(obj, 6) + 2 * (stat(obj, 0) + stat(obj, 17)) + 4,
            obj.get(27).saturating_mul(4),
        )
    } else {
        (0, obj.get(27))
    };
    let max = natural.saturating_add(invested).saturating_add(obj.get(28));
    (natural, invested, max, max.saturating_sub(obj.get(29)))
}

#[derive(Default)]
struct Sheet {
    stats: [i32; 28],
    skills: [i32; 16],
    magic: [i32; 25],
    effects: Effects,
    bought: [i32; 2],
    adjustment: [i32; 2],
    monstrous: bool,
}

fn entries(text: &str) -> impl Iterator<Item = (String, i32)> + '_ {
    text.split(',').filter_map(|pair| {
        let mut words = pair.split_ascii_whitespace();
        Some((
            words.next()?.to_ascii_lowercase(),
            words.next()?.parse().ok()?,
        ))
    })
}

impl Sheet {
    fn new(level: i32) -> Self {
        let mut sheet = Self::default();
        sheet.stats[..8].fill(8);
        sheet.stats[17] = level;
        sheet.stats[21] = (5 + (level - 1).max(0) + level / 5).min(56);
        sheet.magic[16] = -1;
        sheet
    }

    fn from_object(obj: &Instance, assets: Option<&mut Assets>) -> Self {
        let mut sheet = Self {
            stats: read::<28>(obj, 220).unwrap_or_default(),
            monstrous: obj.get(218) & 0x2000800c != 0,
            bought: [obj.get(27), obj.get(224)],
            adjustment: [obj.get(28), obj.get(225)],
            ..Self::default()
        };
        if let Some(assets) = assets {
            let _ = sheet.effects.load(obj, assets);
        }
        sheet
    }

    fn adjusted(&self, i: usize, value: i32) -> i32 {
        self.effects.stats[i]
            .apply(value)
            .clamp(MINIMUM[i], limit(self.stats[27], i))
    }

    fn primary(&self, i: usize) -> i32 {
        let penalty = if i <= 1 {
            (self.adjusted(24, self.stats[24]) / 100).min(3)
        } else {
            0
        };
        self.adjusted(i, self.stats[i].saturating_sub(penalty))
    }

    // 0041CE30 derives slots 8..=16 from effective stats. The corresponding
    // serialized values are placeholders. 0041CB80 adjusts the results.
    fn calculated(&self, obj: &Instance, i: usize, base: bool) -> i32 {
        if !matches!(obj.obj.kind, 15 | 16) || i >= 28 {
            return 0;
        }
        let value = match i {
            0..=7 => return if base { self.stats[i] } else { self.primary(i) },
            8 => 500 * self.primary(0),
            9 => match self.primary(0) {
                n if n < 10 => (n - 10) / 2,
                n if n >= 20 => 2 * (n - 10),
                n => n - 10,
            },
            10 => self.primary(1) - 10,
            11 => {
                self.primary(1) + 5 * i32::from(self.primary(1) >= 20)
                    - 5 * i32::from(!base && obj.get(218) & 0x400 != 0)
            }
            12 => (self.primary(2) + 1) / 3,
            13 => self.primary(2),
            14 => match self.primary(3) {
                n if n >= 20 => 10 * n - 100,
                n => REACTION[n as usize - 1],
            },
            15 => {
                let expert = read::<12>(obj, 221).is_ok_and(|v| v[11] & 128 != 0);
                self.primary(7) / 4 + i32::from(!base && expert)
            }
            16 => {
                // 0041CE30 adds 004B37D0's sector value before effect modifiers.
                let innate = (50 * self.adjusted(22, self.stats[22])
                    - 55 * self.adjusted(23, self.stats[23]))
                    / 10;
                innate.saturating_add(obj.sector_aptitude)
            }
            _ => self.stats[i],
        };
        if base {
            value
        } else {
            self.adjusted(i, value)
        }
    }

    fn increase(&mut self, i: usize) -> bool {
        if self.stats[i] >= limit(self.stats[27], i) {
            return false;
        }
        self.stats[i] += 1;
        self.stats[21] -= 1;
        true
    }

    fn skill_row(&self, i: usize) -> Skill {
        let score = self.skill(i);
        let training = if i == 2 && self.monstrous {
            (1..=3)
                .take_while(|&rank| {
                    score >= TRAINING_MIN[rank]
                        && self.adjusted(17, self.stats[17]) >= 10 * rank as i32
                })
                .count()
        } else {
            ((self.skills[i] >> 6) & 3) as usize
        };
        Skill { score, training }
    }

    fn skill_cap(&self, i: usize) -> i32 {
        match self.primary(KEY[i]) {
            ..=5 => 3,
            6..=8 => 7,
            9..=11 => 11,
            12..=14 => 15,
            15..=17 => 19,
            _ => 20,
        }
    }

    fn skill(&self, i: usize) -> i32 {
        let cap = self.skill_cap(i);
        let base = if self.monstrous && i == 2 {
            20
        } else {
            4 * (self.skills[i] & 63)
        };
        self.effects.skills[i].apply(base).clamp(0, cap)
    }

    fn skill_point(&mut self, i: usize) {
        self.skills[i] += 1;
        if i >= 12 {
            self.stats[23] += 1;
        }
    }

    fn natural(&self, i: usize) -> i32 {
        2 * (self.primary(i * 2) + self.adjusted(17, self.stats[17])) + self.primary(6) + 4
    }

    // 0045CEF0 adjusts the whole pool, including paid points and flat HP.
    fn total(&self, i: usize) -> i32 {
        self.effects.pools[i].apply(
            self.natural(i)
                .saturating_add(self.bought[i].saturating_mul(4))
                .saturating_add(self.adjustment[i]),
        )
    }

    // 004A0280 consumes comma-separated goals in order. A failed
    // prerequisite skips that goal. Running out of points ends the scheme.
    fn apply(
        &mut self,
        text: &str,
        mut changed: impl FnMut(&mut Self, i32) -> Result<()>,
    ) -> Result<bool> {
        for (token, target) in entries(text) {
            if self.stats[21] <= 0 {
                return Ok(false);
            }
            if let Some(i) = PRIMARY.iter().position(|&s| s == token) {
                while self.stats[21] > 0 && self.stats[i] < target {
                    let before = self.primary(0);
                    if !self.increase(i) {
                        break;
                    }
                    if i == 0 {
                        changed(self, before)?;
                    }
                }
            } else if let Some(i) = SKILLS.iter().position(|&s| s == token) {
                while self.stats[21] > 0 && self.skill(i) < target {
                    if self.skills[i] >= 5 {
                        break;
                    }
                    if self.primary(KEY[i]) < 6 + 3 * self.skills[i] {
                        if !self.increase(KEY[i]) {
                            break;
                        }
                    } else {
                        self.skill_point(i);
                        self.stats[21] -= 1;
                    }
                }
            } else if let Some(i) = COLLEGES.iter().position(|&s| s == token) {
                while self.stats[21] > 0 && self.magic[i] < target.min(5) {
                    let rank = self.magic[i] as usize;
                    if self.stats[17] < [1, 1, 5, 10, 15][rank] {
                        break;
                    }
                    if self.primary(4) < SPELL_INTELLIGENCE {
                        if !self.increase(4) {
                            break;
                        }
                    } else if self.primary(6) < SPELL_WILLPOWER[rank] {
                        if !self.increase(6) {
                            break;
                        }
                    } else {
                        self.magic[i] += 1;
                        self.stats[22] += 1;
                        self.stats[21] -= 1;
                    }
                }
            } else if let Some(i) = TECH.iter().position(|&s| s == token) {
                while self.stats[21] > 0 && self.magic[17 + i] < target.min(7) {
                    let rank = self.magic[17 + i] as usize;
                    if self.primary(4) < [5, 8, 11, 13, 15, 17, 19][rank] {
                        if !self.increase(4) {
                            break;
                        }
                    } else {
                        self.magic[17 + i] += 1;
                        self.stats[23] += 1;
                        self.stats[21] -= 1;
                    }
                }
            } else if matches!(token.as_str(), "maxhps" | "maxfatigue") {
                let i = usize::from(token == "maxfatigue");
                while self.stats[21] > 0 && self.total(i) < target {
                    self.bought[i] += 1;
                    self.stats[21] -= 1;
                }
            } else {
                return Ok(false);
            }
        }
        Ok(true)
    }

    // 0049CF30 restores apprentice/expert/master after purchases, raising
    // the prerequisite stats and skill points without a second point charge.
    fn restore(&mut self, i: usize, old: i32) {
        let tier = (old >> 6) & 3;
        let needed = TRAINING_MIN[tier as usize];
        if tier == 0 {
            return;
        }
        if self.skill(i) < needed {
            let min = 3 + 3 * ((needed + 3) / 4);
            let key = KEY[i];
            while self.primary(key) < min && self.stats[key] < limit(self.stats[27], key) {
                self.stats[key] += 1;
            }
            while self.skill(i) < needed
                && self.skills[i] < 5
                && self.primary(key) >= 6 + 3 * self.skills[i]
            {
                self.skill_point(i);
            }
        }
        if self.skill(i) >= needed {
            self.skills[i] |= tier << 6;
        }
    }
}

type Rows = Vec<(usize, Vec<u8>)>;

fn effect_pairs(obj: &Instance) -> Result<(Rows, Rows)> {
    let effects = obj.array(228)?;
    let causes = obj.array(229)?;
    ensure!(
        effects.len() == causes.len()
            && effects
                .iter()
                .zip(&causes)
                .enumerate()
                .all(|(i, (e, c))| e.0 == i && c.0 == i),
        "invalid critter effect pairs"
    );
    Ok((effects, causes))
}

// 00493E30 and 005838E4. The comparison is strict after rounding
// down the capacity threshold. The last tier covers all loads >= 90%.
fn encumbrance(weight: i64, capacity: i64) -> usize {
    [15, 30, 45, 60, 75, 90]
        .into_iter()
        .take_while(|percent| weight >= capacity * percent / 100)
        .count()
}

pub(super) fn change_load(
    obj: &mut Instance,
    assets: &mut Assets,
    before: i64,
    after: i64,
    capacity: i64,
) -> Result<()> {
    let level = encumbrance(after, capacity);
    if encumbrance(before, capacity) == level {
        return Ok(());
    }
    apply_load(obj, assets, level)
}

const PENALTY: i32 = 158;

// A property sheet can change both inventory source and identity.
// Carry only the generated load penalty across the preview boundary.
pub(super) fn preview_load(before: &Instance, rolled: &Instance) -> Result<Option<usize>> {
    let effects = rolled.array(228)?;
    if before.array(228)? == effects && before.array(229)? == rolled.array(229)? {
        return Ok(None);
    }
    let count = effects
        .iter()
        .filter(|row| row.1 == PENALTY.to_le_bytes())
        .count();
    Ok(Some(count.min(6)))
}

pub(super) fn apply_load(obj: &mut Instance, assets: &mut Assets, level: usize) -> Result<()> {
    let mut sheet = Sheet::from_object(obj, None);
    sheet.effects.load(obj, assets)?;
    set_encumbrance(obj, assets, &mut sheet, level)
}

// Level purchases and identity effects can change carrying capacity
// without moving an item. 0041D070 checks every point of strength.
fn reweigh(
    obj: &mut Instance,
    assets: &mut Assets,
    sheet: &mut Sheet,
    weight: i64,
    old_strength: i32,
) -> Result<()> {
    let strength = sheet.primary(0);
    if weight == 0 || strength == old_strength {
        return Ok(());
    }
    let tier = |st| encumbrance(weight, i64::from(sheet.adjusted(8, 500 * st)));
    let level = tier(strength);
    if level != tier(old_strength) {
        set_encumbrance(obj, assets, sheet, level)?;
    }
    Ok(())
}

// 00493EC0 removes by effect number (not by cause) and appends one
// effect per tier, plus two more at the highest tier. Keep race, class
// and other item effects in their original order.
fn set_encumbrance(
    obj: &mut Instance,
    assets: &mut Assets,
    sheet: &mut Sheet,
    level: usize,
) -> Result<()> {
    const ITEM: i32 = 5;
    let (mut effects, mut causes) = effect_pairs(obj)?;
    let mut update_pools = |effects: &Rows| -> Result<()> {
        // A module may also modify maximum hit points or fatigue.
        // 004A75C0 and 004A7010 update damage after each individual change.
        let previous = [sheet.total(0), sheet.total(1)];
        sheet.effects = Effects::default();
        sheet.effects.load_rows(effects, assets)?;
        for (pool, field) in [29, 226].into_iter().enumerate() {
            let delta = sheet.total(pool).saturating_sub(previous[pool]);
            if delta != 0 {
                obj.set_explicit(field, obj.get(field).saturating_add(delta).max(0))?;
            }
        }
        Ok(())
    };
    while let Some(i) = effects
        .iter()
        .position(|row| row.1 == PENALTY.to_le_bytes())
    {
        effects.remove(i);
        causes.remove(i);
        update_pools(&effects)?;
    }
    for (i, (effect, cause)) in effects.iter_mut().zip(&mut causes).enumerate() {
        effect.0 = i;
        cause.0 = i;
    }
    let count = if level == 6 { 8 } else { level };
    for _ in 0..count {
        effects.push((effects.len(), PENALTY.to_le_bytes().to_vec()));
        causes.push((causes.len(), ITEM.to_le_bytes().to_vec()));
        update_pools(&effects)?;
    }
    obj.write_array(228, &effects, true)?;
    obj.write_array(229, &causes, true)
}

// 0049FE40 reapplies gender, then race. Each removal and addition adjusts
// fatigue damage separately, with a floor at zero even between two steps.
fn refresh_identity(
    obj: &mut Instance,
    assets: &mut Assets,
    sheet: &mut Sheet,
    weight: i64,
) -> Result<()> {
    let (mut effects, mut causes) = effect_pairs(obj)?;
    sheet.effects.load_rows(&effects, assets)?;
    let gender = (sheet.stats[26] == 0).then_some(330_i32);
    let race = 64 + sheet.stats[27].clamp(0, 11);
    for (cause, addition) in [(9_i32, gender), (0, Some(race))] {
        let cause = cause.to_le_bytes();
        for adding in [false, true] {
            let before = sheet.total(1);
            let strength = sheet.primary(0);
            if adding {
                let Some(effect) = addition else { continue };
                effects.push((effects.len(), effect.to_le_bytes().to_vec()));
                causes.push((causes.len(), cause.to_vec()));
            } else if let Some(i) = causes.iter().position(|row| row.1 == cause) {
                effects.remove(i);
                causes.remove(i);
                for (j, (e, c)) in effects.iter_mut().zip(&mut causes).enumerate().skip(i) {
                    e.0 = j;
                    c.0 = j;
                }
            } else {
                continue;
            }
            sheet.effects = Effects::default();
            sheet.effects.load_rows(&effects, assets)?;
            if weight != 0 && strength != sheet.primary(0) {
                obj.write_array(228, &effects, true)?;
                obj.write_array(229, &causes, true)?;
                reweigh(obj, assets, sheet, weight, strength)?;
                (effects, causes) = effect_pairs(obj)?;
            }
            let delta = sheet.total(1).saturating_sub(before);
            if delta != 0 {
                obj.set_explicit(226, obj.get(226).saturating_add(delta).max(0))?;
            }
        }
    }
    obj.write_array(228, &effects, true)?;
    obj.write_array(229, &causes, true)
}

pub fn set_level(obj: &mut Instance, assets: &mut Assets, level: i32) -> Result<()> {
    set_level_on_map(None, obj, assets, level)
}

pub(crate) fn set_level_on_map(
    map: Option<&Map>,
    obj: &mut Instance,
    assets: &mut Assets,
    level: i32,
) -> Result<()> {
    ensure!(matches!(obj.obj.kind, 15 | 16), "not a critter");
    let level = level.clamp(0, 51);
    let original = read::<28>(obj, 220)?;
    let mut sheet = Sheet::new(level);
    for i in [19, 25, 26, 27] {
        sheet.stats[i] = original[i];
    }
    sheet.monstrous = obj.get(218) & 0x2000800c != 0;
    sheet.adjustment = [obj.get(28), obj.get(225)];
    if level > 0 {
        sheet.stats[18] = assets
            .table("rules/xp_level.mes")?
            .get(&level)
            .context("missing XP threshold")?
            .trim()
            .parse::<i32>()?
            .clamp(0, 2_000_000_000);
    }
    let mut result = obj.clone();
    let weight = match map {
        Some(m) => m.carried_weight(assets, obj)?,
        None => 0,
    };
    refresh_identity(&mut result, assets, &mut sheet, weight)?;
    let scheme = obj.get(245);
    if (1..200).contains(&scheme) {
        for id in [scheme, 70] {
            let path = if id < 50 {
                "rules/userlevel.mes"
            } else {
                "rules/gamelevel.mes"
            };
            let Some(rule) = assets.table(path)?.get(&id).cloned() else {
                break;
            };
            let complete = sheet.apply(&rule, |sheet, st| {
                reweigh(&mut result, assets, sheet, weight, st)
            })?;
            if !complete || obj.obj.kind != 16 {
                break;
            }
        }
    }
    for (i, v) in read::<12>(obj, 221)?
        .into_iter()
        .chain(read::<4>(obj, 222)?)
        .enumerate()
    {
        sheet.restore(i, v);
    }
    write(&mut result, 220, &sheet.stats)?;
    write(&mut result, 221, &sheet.skills[..12])?;
    write(&mut result, 222, &sheet.skills[12..])?;
    write(&mut result, 223, &sheet.magic)?;
    result.set_explicit(27, sheet.bought[0])?;
    result.set_explicit(224, sheet.bought[1])?;
    result.set_explicit(29, 0)?;
    *obj = result;
    Ok(())
}

impl Map {
    pub fn relevel(&mut self, assets: &mut Assets) -> Result<usize> {
        // The global object iterator sees non-prototype NPCs. Locate each
        // mobile by sector and slot so co-located NPCs remain independent.
        let mut targets = Vec::new();
        for (&key, mobiles) in self.mobile.iter() {
            for (slot, mobile) in mobiles.iter().enumerate() {
                if mobile.obj.kind == 16 {
                    targets.push(((key & 0x3ffffff) as i32, (key >> 26) as i32, slot));
                }
            }
        }
        let mut updates = Vec::new();
        for (sx, sy, slot) in targets {
            let index = self.sector(assets, sx, sy)?.records.len() + slot;
            let mut obj = self.instance_at(assets, sx, sy, index)?;
            if obj.get(245) == 0 {
                continue;
            }
            let level = stat(&obj, 17);
            set_level_on_map(Some(self), &mut obj, assets, level)?;
            updates.push(obj);
        }
        let count = updates.len();
        for obj in updates {
            self.update_instance(assets, obj)?;
        }
        Ok(count)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::map::{instances::Record, mobile, MapInfo, Object};
    use std::fs;

    #[test]
    fn purchases_respect_prerequisites_and_spend_points_in_order() {
        let mut sheet = Sheet::new(5);
        assert_eq!(sheet.stats[21], 10);
        assert!(sheet
            .apply("MELEE 8, fire 2, Smithy 2", |_, _| Ok(()))
            .unwrap());
        assert_eq!((sheet.stats[1], sheet.skills[2]), (9, 2));
        assert_eq!((sheet.stats[6], sheet.magic[4]), (9, 2));
        assert_eq!(
            (sheet.magic[23], sheet.stats[22], sheet.stats[23]),
            (2, 2, 2)
        );
        assert_eq!(sheet.stats[21], 2);
        assert!(!sheet
            .apply("maxhps 100, maxfatigue 90", |_, _| Ok(()))
            .unwrap());
        assert_eq!(sheet.bought, [2, 0]);
        assert_eq!(sheet.total(0), 47);
        assert_eq!(sheet.stats[21], 0);
    }

    #[test]
    fn restore_training_raises_key_stat_without_charging_again() {
        let mut sheet = Sheet::new(1);
        sheet.restore(13, 3 << 6);
        assert_eq!(sheet.skills[13], (3 << 6) + 5);
        assert_eq!(sheet.stats[5], 18);
        assert_eq!(sheet.stats[23], 5);
        assert_eq!(sheet.stats[21], 5);
        sheet.restore(0, 2 << 6);
        assert_eq!(sheet.skills[0], (2 << 6) + 3);
        assert_eq!(sheet.stats[1], 12);
    }

    fn npc(assets: &mut Assets, scheme: i32, x: i32) -> Result<Instance> {
        let obj = Object {
            kind: 16,
            x,
            y: 64,
            proto: 17001,
            ..Object::default()
        };
        let mut record = Record::parse(&mobile::record(obj, [x as u8; 16])?)?;
        for field in [220, 221, 222, 223, 228, 229] {
            record.set(field, vec![0])?;
        }
        for (field, value) in [
            (27, 1),
            (28, 3),
            (29, 12),
            (218, 0),
            (224, 2),
            (225, 0),
            (226, 0),
            (245, scheme),
        ] {
            record.set(field, value.to_le_bytes().to_vec())?;
        }
        let mut obj = Instance::from_bytes(record.encode(), assets)?;
        let mut stats = Sheet::new(5).stats;
        stats[0] = 20;
        stats[1] = 20;
        stats[3] = 11;
        stats[19] = -50;
        stats[25] = 40;
        stats[26] = 1;
        write(&mut obj, 220, &stats)?;
        Ok(obj)
    }

    #[test]
    fn spells_adjust_magic_and_raise_only_the_required_attributes() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut a = Assets::open(tmp.path(), "")?;
        let mut obj = npc(&mut a, 0, 64)?;
        obj.put_array_int(220, 4, 3)?;
        obj.put_array_int(223, 16, -1)?;
        obj.put_array_int(223, 17, 3)?;
        let mut ranks = [0; 16];
        let before = obj.bytes()?;
        set_spells(&mut obj, &mut a, ranks)?;
        assert_eq!(obj.bytes()?, before);
        obj.set(245, 55)?;
        set_spells(&mut obj, &mut a, ranks)?;
        assert_eq!(obj.get(245), 0);
        ranks[0] = 5;
        ranks[15] = 2;
        set_spells(&mut obj, &mut a, ranks)?;
        let stats = read::<28>(&obj, 220)?;
        assert_eq!((stats[4], stats[6], stats[22]), (5, 18, 7));
        assert_eq!(effective(&obj, &mut a, 16), 35);
        ranks.swap(0, 15);
        set_spells(&mut obj, &mut a, ranks)?;
        assert_eq!(spell_ranks(&obj)?, ranks);
        assert_eq!(read::<28>(&obj, 220)?, stats);
        let before = obj.bytes()?;
        ranks[15] = 6;
        assert!(set_spells(&mut obj, &mut a, ranks).is_err());
        assert_eq!(obj.bytes()?, before);
        set_spells(&mut obj, &mut a, [0; 16])?;
        let stats = read::<28>(&obj, 220)?;
        assert_eq!((stats[4], stats[6], stats[22]), (5, 18, 0));
        assert_eq!(&read::<25>(&obj, 223)?[16..18], &[-1, 3]);
        assert_eq!(obj.array(223)?.len(), 4);
        Ok(())
    }

    #[test]
    fn agent_uses_sheet_controls_and_rejects_blocked_steps() -> Result<()> {
        use crate::commands_api::sheet::{inspect, Sheet as Edit};
        use serde_json::json;
        let temp = tempfile::tempdir()?;
        let mut a = Assets::open(temp.path(), "")?;
        let mut obj = npc(&mut a, 55, 64)?;
        obj.set(218, 1)?;
        let edit: Edit = serde_json::from_value(json!({
            "flags":[{"id":48,"enabled":true}],
            "attributes":{"st":15},
            "spells":{"fire":1},
            "skills":[{"name":"bow","control":"points","delta":1},
                      {"name":"bow","control":"training","delta":1}]
        }))?;
        edit.apply(&mut obj, &mut a)?;
        assert_eq!(obj.get(218), 5);
        assert_eq!(obj.get(245), 0);
        let sheet = inspect(&obj, &mut a)?;
        assert_eq!(sheet["attributes"]["st"]["stored"], 15);
        assert_eq!(sheet["spells"]["fire"], 1);
        assert_eq!(
            sheet["skills"]["bow"],
            json!({"points":1,"training":1,"score":4})
        );
        for args in [
            json!({"skills":[{"name":"bow","control":"points","delta":-1}]}),
            json!({"flags":[{"id":12,"enabled":true}]}),
            json!({"attributes":{"agility":20}}),
            json!({"spells":{"fire":6}}),
        ] {
            let edit: Edit = serde_json::from_value(args)?;
            assert!(edit.apply(&mut obj, &mut a).is_err());
        }
        Ok(())
    }

    #[test]
    fn skills_are_displayed_as_scores_and_training_blocks_point_removal() -> Result<()> {
        use SkillControl::{Points, Training};
        let tmp = tempfile::tempdir()?;
        let mut a = Assets::open(tmp.path(), "")?;
        let mut obj = npc(&mut a, 0, 64)?;
        write(&mut obj, 221, &[0x10000; 12])?;
        let original = obj.bytes()?;
        assert_eq!(step_skill(&mut obj, &mut a, 0, Training, true)?.training, 0);
        assert_eq!(obj.bytes()?, original);
        for (points, rank) in [(1, 1), (2, 1), (3, 2), (4, 2), (5, 3)] {
            let new = step_skill(&mut obj, &mut a, 0, Points, true)?;
            assert_eq!(new.score, points * 4);
            let row = step_skill(&mut obj, &mut a, 0, Training, true)?;
            assert_eq!(row.training, rank);
            assert_eq!(
                read::<12>(&obj, 221)?[0],
                0x10000 | points | ((rank as i32) << 6)
            );
        }
        let maxed = obj.bytes()?;
        for ctrl in [Points, Training] {
            assert_eq!(step_skill(&mut obj, &mut a, 0, ctrl, true)?.score, 20);
        }
        assert_eq!(step_skill(&mut obj, &mut a, 0, Points, false)?.score, 20);
        assert_eq!(obj.bytes()?, maxed);
        step_skill(&mut obj, &mut a, 0, Training, false)?;
        assert_eq!(step_skill(&mut obj, &mut a, 0, Points, false)?.score, 16);
        Ok(())
    }

    #[test]
    fn technical_skill_checks_its_attribute_and_changes_aptitude_only_on_points() -> Result<()> {
        use SkillControl::{Points, Training};
        let tmp = tempfile::tempdir()?;
        let mut a = Assets::open(tmp.path(), "")?;
        let mut obj = npc(&mut a, 0, 64)?;
        let before = read::<28>(&obj, 220)?;
        assert_eq!(before[4], 8);
        assert_eq!(step_skill(&mut obj, &mut a, 12, Points, true)?.score, 4);
        assert_eq!(step_skill(&mut obj, &mut a, 12, Points, true)?.score, 4);
        assert_eq!(
            step_skill(&mut obj, &mut a, 12, Training, true)?.training,
            1
        );
        assert_eq!(read::<4>(&obj, 222)?, [65, 0, 0, 0]);
        assert_eq!(read::<28>(&obj, 220)?[23], before[23] + 1);
        assert_eq!(effective(&obj, &mut a, 16), -5);
        assert_eq!(step_skill(&mut obj, &mut a, 12, Points, false)?.score, 4);
        step_skill(&mut obj, &mut a, 12, Training, false)?;
        assert_eq!(step_skill(&mut obj, &mut a, 12, Points, false)?.score, 0);
        assert_eq!(read::<28>(&obj, 220)?, before);
        assert_eq!(obj.array(222)?, [(0, vec![0; 4])]);
        assert!(step_skill(&mut obj, &mut a, 16, Points, true).is_err());
        // A pre-existing skill can exceed the current attribute cap.
        // The setter checks the new allocation in both directions.
        write(&mut obj, 222, &[3, 0, 0, 0])?;
        let over = obj.bytes()?;
        step_skill(&mut obj, &mut a, 12, Points, false)?;
        assert_eq!(obj.bytes()?, over);
        Ok(())
    }

    #[test]
    fn module_and_global_effects_adjust_primary_stats_skills_and_total_hp() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-effects-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/rules"))?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(
            root.join("data/rules/gameeffect.mes"),
            b"{49}{poisonlevel +200, dx -50%, st +1, techpts +1, level +2}{50}{st -99}",
        )?;
        fs::write(root.join("data/rules/effect.mes"),
            b"{49}{dx -99}{50}{maxhps +50%, damage max 4, speed +100%, melee +3, firearms *2}{399}{age +80, maxhps +1}{400}{st -99}")?;
        let mut a = Assets::open(&root, "")?;
        let mut obj = npc(&mut a, 0, 64)?;
        write(&mut obj, 228, &[49, 50, 399, 400])?;
        let mut basic = [0; 12];
        basic[2] = 3 | (2 << 6);
        write(&mut obj, 221, &basic)?;
        write(&mut obj, 222, &[0, 1, 0, 0])?;
        assert_eq!(base_stat(&obj, &mut a, 1), 20);
        assert_eq!(effective(&obj, &mut a, 1), 9);
        assert_eq!(effective(&obj, &mut a, 0), 19);
        assert_eq!(effective(&obj, &mut a, 9), 4);
        assert_eq!(effective(&obj, &mut a, 11), 18);
        assert_eq!(effective(&obj, &mut a, 16), -5);
        assert_eq!(effective(&obj, &mut a, 25), 120);
        assert_eq!(effective_hp(&obj, &mut a), (64, 4, 107, 95));
        assert_eq!(effective_skill(&obj, &mut a, 2), 11);
        assert_eq!(effective_skill(&obj, &mut a, 13), 7);
        assert_eq!(effective_skill(&obj, &mut a, 16), 0);
        // Poison reduces DX before the leg injury and the speed multiplier.
        obj.set(218, 0x400)?;
        assert_eq!(effective(&obj, &mut a, 11), 8);
        obj.sector_aptitude = -12;
        assert_eq!(effective(&obj, &mut a, 16), -17);
        let followers = effective(&obj, &mut a, 15);
        for rank in 1..=3 {
            basic[11] = rank << 6;
            write(&mut obj, 221, &basic)?;
            assert_eq!(
                effective(&obj, &mut a, 15),
                followers + i32::from(rank >= 2)
            );
        }
        obj.set_array(228, &[])?;
        obj.set(218, 0x8000)?;
        assert_eq!(effective_skill(&obj, &mut a, 2), 20);
        fs::remove_dir_all(&root)?;
        Ok(())
    }

    #[test]
    fn confirming_current_level_resets_the_build_and_reapplies_identity() -> Result<()> {
        let root = tempfile::tempdir()?;
        let data = root.path().join("data");
        fs::create_dir_all(data.join("rules"))?;
        fs::create_dir_all(data.join("terrain"))?;
        fs::write(data.join("terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(data.join("rules/xp_level.mes"), b"{5}{12345}")?;
        fs::write(
            data.join("rules/effect.mes"),
            b"{330}{st -1, cn +1}{64}{be +1}{75}{st -1}",
        )?;
        let mut assets = Assets::open(root.path(), "")?;
        let mut obj = npc(&mut assets, 0, 65)?;
        obj.put_array_int(220, 26, 0)?;
        write(&mut obj, 228, &[330, 64, 75])?;
        write(&mut obj, 229, &[9, 0, 2])?;
        write(&mut obj, 221, &[3; 12])?;
        write(&mut obj, 223, &[4; 16])?;
        set_level(&mut obj, &mut assets, 5)?;
        let stats = read::<28>(&obj, 220)?;
        assert_eq!(&stats[..8], &[8; 8]);
        assert_eq!(&stats[17..22], &[5, 12345, -50, 0, 10]);
        assert_eq!(read::<12>(&obj, 221)?, [0; 12]);
        assert_eq!(read::<17>(&obj, 223)?[16], -1);
        assert_eq!(read::<16>(&obj, 223)?, [0; 16]);
        assert_eq!(read::<3>(&obj, 228)?, [75, 330, 64]);
        assert_eq!(read::<3>(&obj, 229)?, [2, 9, 0]);
        assert_eq!(
            (
                obj.get(27),
                obj.get(28),
                obj.get(29),
                obj.get(224),
                obj.get(226)
            ),
            (0, 3, 0, 0, 2)
        );
        let rows = stat_rows(&obj, &mut assets);
        assert_eq!(&rows[..4], &[(8, 6), (8, 8), (8, 9), (8, 9)]);
        let saved = obj.bytes()?;
        set_level(&mut obj, &mut assets, 5)?;
        assert_eq!(obj.bytes()?, saved);
        obj.put_array_int(220, 26, 1)?;
        set_level(&mut obj, &mut assets, 0)?;
        assert_eq!(read::<2>(&obj, 228)?, [75, 64]);
        assert_eq!(obj.array(229)?.len(), 2);
        assert_eq!(obj.get(226), 0);
        let mut malformed = obj.clone();
        write(&mut malformed, 229, &[2, 0, 0])?;
        let before = malformed.bytes()?;
        assert!(set_level(&mut malformed, &mut assets, 0).is_err());
        assert_eq!(before, malformed.bytes()?);
        Ok(())
    }

    #[test]
    fn relevel_skips_unschemed_mobiles_and_recalculates_hp() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-levels-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/rules"))?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(
            root.join("data/rules/gamelevel.mes"),
            b"{50}{st 12}{70}{Melee 4, maxhps 100}",
        )?;
        fs::write(root.join("data/rules/xp_level.mes"), b"{5}{12345}")?;
        fs::write(
            root.join("data/rules/effect.mes"),
            b"{51}{st -1, damage +2, techpts +3, maxhps +5}{52}{aptitude +50%}",
        )?;
        let mut assets = Assets::open(&root, "")?;
        let mut map = Map::new(
            MapInfo {
                id: 0,
                name: "test".into(),
                x: 65,
                y: 64,
            },
            128,
            128,
            0,
        )?;
        let active = npc(&mut assets, 50, 65)?;
        let idle = npc(&mut assets, 0, 66)?;
        let mut affected = active.clone();
        write(&mut affected, 228, &[51])?;
        assert_eq!(base_stat(&affected, &mut assets, 0), 20);
        assert_eq!(effective(&affected, &mut assets, 0), 19);
        assert_eq!(base_stat(&affected, &mut assets, 9), 9);
        assert_eq!(effective(&affected, &mut assets, 9), 11);
        assert_eq!(effective(&affected, &mut assets, 16), -16);
        assert_eq!(effective_hp(&affected, &mut assets), (60, 4, 72, 60));
        assert_eq!(
            (stat(&active, 9), stat(&active, 11), stat(&active, 14)),
            (20, 25, 3)
        );
        assert_eq!(hp(&active), (62, 4, 69, 57));
        for (name, item) in [("active.mob", &active), ("idle.mob", &idle)] {
            map.mobile
                .entry(crate::map::sector_id(1, 1))
                .or_default()
                .push(mobile::Mobile {
                    name: name.into(),
                    obj: item.obj,
                    pending: None,
                });
            map.new_mobiles.insert(name.into(), item.bytes()?);
        }
        let mut properties = map.sector_properties(&mut assets, 65, 64)?;
        properties.aptitude = -20;
        map.set_sector_properties(&mut assets, 65, 64, properties)?;
        let mut placed = map.instance(&mut assets, 65, 64)?;
        assert_eq!(placed.bytes()?, active.bytes()?);
        write(&mut placed, 228, &[51, 52])?;
        assert_eq!(base_stat(&placed, &mut assets, 16), -36);
        assert_eq!(effective(&placed, &mut assets, 16), -54);
        assert_eq!(map.relevel(&mut assets)?, 1);
        assert_eq!(map.new_mobiles["idle.mob"], idle.bytes()?);
        let changed = Instance::from_bytes(map.new_mobiles["active.mob"].clone(), &mut assets)?;
        assert_eq!(
            (
                stat(&changed, 0),
                stat(&changed, 18),
                stat(&changed, 19),
                stat(&changed, 25)
            ),
            (12, 12345, -50, 40)
        );
        assert_eq!(hp(&changed), (46, 20, 69, 69));
        assert_eq!(read::<12>(&changed, 221)?[2], 1);
        assert_eq!(map.relevel(&mut assets)?, 1);
        assert_eq!(map.new_mobiles["active.mob"], changed.bytes()?);
        fs::remove_dir_all(&root)?;
        Ok(())
    }
}
