//! Shared mappings between WorldEd dialog labels and Arcanum object fields.
use crate::{assets::Assets, document::ScriptData, map::instances::Instance};
use anyhow::{ensure, Context, Result};
use std::collections::BTreeMap;

// 004FCDA0..004FD000 and 0055DD30. Keep the form separate from the
// record. A disabled generator starts with fresh settings, even if the
// previous generator's packed parameters are still present on the NPC.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Generator {
    pub enabled: bool,
    pub id: i32,
    pub concurrent: i32,
    pub total: i32,
    pub time: i32,
    pub inactive: bool,
    pub all: bool,
    pub unlimited: bool,
    pub rate: i32,
}
impl Generator {
    pub fn load(obj: &Instance, last_id: &mut i32) -> Self {
        let flags = obj.get(280);
        let enabled = flags & 0x80000 != 0;
        let packed = if enabled {
            obj.get(301) as u32
        } else {
            0xb8010080
        };
        // The original reuses its last generator ID for the next NPC.
        if enabled {
            *last_id = ((packed >> 19) & 255) as i32;
        }
        let time = ((packed >> 27) & 3) as i32;
        Self {
            enabled,
            id: *last_id,
            concurrent: ((packed >> 14) & 31) as i32,
            total: (((packed >> 7) & 127) as i32).max(1),
            time: if time == 0 { 3 } else { time },
            inactive: packed & (1 << 29) != 0,
            all: packed & (1 << 30) != 0,
            unlimited: packed & (1 << 31) != 0,
            rate: if enabled { (flags >> 21) & 7 } else { 2 },
        }
    }

    pub fn save(self, obj: &mut Instance, last_id: &mut i32) -> Result<()> {
        ensure!(obj.obj.kind == 16, "Error: monstergen_set failed");
        let flags = obj.get(280);
        let active = flags & 0x80000 != 0;
        if !self.enabled {
            if active {
                obj.set(280, flags & !0x80000)?;
                obj.set(19, obj.get(19) & !0x400002)?;
            }
            return Ok(());
        }
        let total = if self.unlimited { 1 } else { self.total };
        ensure!((0..=255).contains(&self.id)
                && (1..=31).contains(&self.concurrent)
                && (1..=127).contains(&total)
                && (1..=3).contains(&self.time)
                && (0..=7).contains(&self.rate),
                "ID must be between 0 and 255. Max concurrent must be between 1 and 31. Max total must be between 1 and 127.");
        // The low seven bits count previous spawns. Only an existing
        // generator carries its counter over to the next edit.
        let count = if active { obj.get(301) & 127 } else { 0 };
        let packed = (i32::from(self.unlimited) << 31)
            | (i32::from(self.all) << 30)
            | (i32::from(self.inactive) << 29)
            | (self.time << 27)
            | (self.id << 19)
            | (self.concurrent << 14)
            | (total << 7)
            | count;
        obj.set(280, (flags & !0xe00000) | 0x80000 | (self.rate << 21))?;
        obj.set(19, obj.get(19) | 0x400002)?;
        obj.set(301, packed)?;
        *last_id = self.id;
        Ok(())
    }
}

#[derive(Clone, Copy)]
pub(crate) struct Blend {
    pub enabled: bool,
    pub alpha: i32,
}
impl Blend {
    pub fn load(obj: &Instance) -> Self {
        Self {
            enabled: obj.get(9) & 0x100 != 0,
            alpha: obj.get(11),
        }
    }
    pub fn save(self, obj: &mut Instance) -> Result<()> {
        if self.enabled {
            ensure!(
                (0..=255).contains(&self.alpha),
                "Level must be between 0 and 255."
            );
            obj.set_explicit(11, self.alpha)?;
        }
        Property::Bits(9, 8, 1).write(obj, self.enabled as i32)
    }
}

// 005598D0 / 0055E8C0. Object scripts have a full 32-bit mask.
// Unlike tile scripts, detaching one retains its zeroed array entry.
pub(crate) const SCRIPT_WARNING: &str = "Can't get default variables for script.  Using zeros.";

impl ScriptData {
    pub(crate) fn attachment(rows: &[(usize, Vec<u8>)], index: usize) -> Self {
        let Some((_, b)) = rows.iter().find(|r| r.0 == index) else {
            return Self::default();
        };
        // Instance::array validates the width of OBJ_F_SCRIPTS_IDX.
        Self {
            flags: u32::from_le_bytes(b[0..4].try_into().unwrap()),
            counters: b[4..8].try_into().unwrap(),
            id: i32::from_le_bytes(b[8..12].try_into().unwrap()),
        }
    }

    /// The ID field is committed on focus loss. Retyping it preserves edits.
    pub(crate) fn assign(&mut self, a: &mut Assets, id: i32) -> Option<&'static str> {
        self.id = id;
        let header = a.script_defaults(id);
        let b = header.unwrap_or_default();
        self.flags = u32::from_le_bytes(b[..4].try_into().unwrap());
        self.counters.copy_from_slice(&b[4..]);
        (id != 0 && header.is_none()).then_some(SCRIPT_WARNING)
    }

    pub(crate) fn save_attachment(&self, obj: &mut Instance, index: usize) -> Result<()> {
        let mut rows = obj.array(32)?;
        if *self == Self::attachment(&rows, index) {
            return Ok(());
        }
        let mut data = self.flags.to_le_bytes().to_vec();
        data.extend(self.counters);
        data.extend(self.id.to_le_bytes());
        if let Some((_, bytes)) = rows.iter_mut().find(|r| r.0 == index) {
            *bytes = data;
        } else {
            rows.push((index, data));
        }
        obj.set_array(32, &rows)
    }
}

#[derive(Clone, Copy, Default, PartialEq, Eq)]
pub(crate) struct Attachment {
    pub event: usize,
    pub data: ScriptData,
    // Preserve the text of each counter until a different event is selected.
    #[cfg(test)]
    pub inputs: [i32; 4],
}
impl Attachment {
    pub fn load(obj: &Instance, event: usize) -> Result<Self> {
        let data = ScriptData::attachment(&obj.array(32)?, event);
        Ok(Self {
            event,
            #[cfg(test)]
            inputs: data.counters.map(i32::from),
            data,
        })
    }

    #[cfg(test)]
    pub fn assign(&mut self, a: &mut Assets, id: i32) -> Option<&'static str> {
        if self.data.id == id {
            return None;
        }
        let warning = self.data.assign(a, id);
        self.inputs = self.data.counters.map(i32::from);
        warning
    }

    // 005598D0 cases 15h..18h add a signed spinner value into
    // the packed word after clearing just the destination byte.
    #[cfg(test)]
    pub fn set_counter(&mut self, index: usize, value: i32) {
        if self.inputs[index] == value {
            return;
        }
        self.inputs[index] = value;
        let shift = index * 8;
        let old = u32::from_le_bytes(self.data.counters);
        let packed = (old & !(255 << shift)).wrapping_add((value as u32) << shift);
        self.data.counters = packed.to_le_bytes();
    }

    #[cfg(test)]
    pub fn save(&self, obj: &mut Instance) -> Result<()> {
        self.data.save_attachment(obj, self.event)
    }
}

// Commands 40153/40154 remember field 22 (004109D8), even if the
// NPC's internal name differs from the number of its prototype.
#[derive(Default)]
pub(crate) struct ObjectLinks {
    notify: i32,
    substitute: Option<[u8; 24]>,
}

impl ObjectLinks {
    pub(crate) fn remember_npc(&mut self, npc: &Instance) {
        self.notify = npc.get(22);
    }

    pub(crate) fn notify(&self, object: &mut Instance) -> Result<()> {
        ensure!(self.notify != 0, "First select an NPC");
        ensure!(
            matches!(object.obj.kind, 1 | 2),
            "Expected a portal or container"
        );
        object.set(if object.obj.kind == 1 { 49 } else { 62 }, self.notify)
    }

    pub(crate) fn remember_container(&mut self, container: &Instance) {
        self.substitute = Some(container.object_id());
    }

    pub(crate) fn substitute(&self, npc: &mut Instance) -> Result<()> {
        let id = self.substitute.context("First select a container")?;
        npc.set_ref(294, id)
    }
}

// The armor template puts the final group title at y=227, over the
// first row at 225. Match the 15-unit inset of both preceding groups.
pub(crate) const ARMOR_RESISTANCE_Y: i32 = 210;

// 00556510, 005566D0, 005567D0, 005568E0 replace captions with current values.
// 00555700 updates only the preview buttons affected by each dialog.
// In particular, Spells refreshes the two stat groups but not Hit Points.
pub(crate) fn summaries(
    edit: &Instance,
    assets: &mut Assets,
    after: i32,
) -> Result<BTreeMap<i32, String>> {
    use crate::map::levels;
    let mut labels = BTreeMap::new();
    if matches!(after, 0 | 1185 | 1183 | 1254) {
        labels.insert(1185, levels::effective_hp(edit, assets).3.to_string());
    }
    if edit.obj.kind == 16 && matches!(after, 0 | 1183 | 1200 | 1254 | 1266 | 1267) {
        let stats = levels::effective_stats(edit, assets);
        for (id, range, cols) in [(1183, 0..8, 4), (1200, 8..17, 3)] {
            let values = stats[range]
                .iter()
                .map(|v| format!("{v:3}"))
                .collect::<Vec<_>>();
            labels.insert(
                id,
                values
                    .chunks(cols)
                    .map(|row| row.join(" "))
                    .collect::<Vec<_>>()
                    .join("\n"),
            );
        }
    } else if edit.obj.kind == 5 && matches!(after, 0 | 1082) {
        let mut rows = vec![];
        for f in 116..=118 {
            let mut row = vec![];
            for i in 0..5 {
                row.push(format!("{:3}", int_at(edit, f, i)?));
            }
            rows.push(row.join(" "));
        }
        labels.insert(1082, rows.join("\n") + "\n");
    }
    Ok(labels)
}

// 00557BE0 builds a standing humanoid wearing this armor.
pub(crate) fn armor_preview(edit: &Instance, palette: i32) -> i32 {
    let armor = edit.get(95) >> 6 & 15;
    0x20002000 | armor << 20 | (palette & 3) << 4
}

// Door frames 1..3 and 4..6 open on different axes. Windows have one open frame.
pub(crate) fn toggle_portal(edit: &mut Instance, count: u32) -> Result<()> {
    let art = edit.obj.art;
    ensure!(art >> 28 == 3, "expected portal art");
    if count <= 1 {
        return Ok(());
    }
    let door = art & 0x400 != 0;
    let flags = if door { 0x430 } else { 0x420 };
    let open = art & 0x7c000 == 0;
    let frame = if !open {
        0
    } else if !door {
        1
    } else if matches!((art >> 11) & 6, 0 | 6) {
        6
    } else {
        3
    };
    ensure!(frame < count, "missing portal frame");
    edit.set(
        19,
        if open {
            edit.get(19) | flags
        } else {
            edit.get(19) & !flags
        },
    )?;
    edit.set(1, ((art & !0x7c000) | (frame << 14)) as i32)
}
#[derive(Clone, Copy)]
pub(crate) enum Property {
    Number(usize),
    Element(usize, usize),
    Bits(usize, u32, u32),
}
use Property::*;
pub(crate) fn int_at(obj: &Instance, f: usize, i: usize) -> Result<i32> {
    Ok(obj
        .array(f)?
        .into_iter()
        .find(|row| row.0 == i)
        .map(|(_, b)| i32::from_le_bytes(b[..4].try_into().unwrap()))
        .unwrap_or(0))
}
impl Property {
    pub(crate) fn read(self, obj: &Instance) -> Result<i32> {
        Ok(match self {
            Number(f) => obj.get(f),
            Element(f, i) => int_at(obj, f, i)?,
            Bits(f, shift, mask) => ((obj.get(f) as u32 >> shift) & mask) as i32,
        })
    }
    pub(crate) fn write(self, obj: &mut Instance, n: i32) -> Result<()> {
        if self.read(obj)? == n {
            return Ok(());
        }
        match self {
            Number(f) => obj.set(f, n),
            Element(f, i) => obj.put_array_int(f, i, n),
            Bits(f, shift, mask) => {
                ensure!(n >= 0 && n as u32 <= mask, "0..{mask}");
                obj.set(
                    f,
                    ((obj.get(f) as u32 & !(mask << shift)) | ((n as u32) << shift)) as i32,
                )
            }
        }
    }
}
// 00556C40 uses a 70 DLU column and the height of the system font.
// Compress only when the last rows would fall outside the client area.
pub(crate) const FLAG_WIDTH: i32 = 70;
pub(crate) fn flag_pitch(available: i32, rows: usize, line_height: i32) -> i32 {
    (available / rows.max(1) as i32).clamp(1, line_height.max(1))
}

pub(crate) fn flag_ids(kind: u32) -> Vec<(i32, usize, u32)> {
    let mut list = Vec::new();
    let mut add = |id: i32, f, bits: &[u32]| {
        for (i, &bit) in bits.iter().enumerate() {
            list.push((id + i as i32, f, bit));
        }
    };
    add(1, 19, &[1, 2, 4, 5, 10, 11, 20, 22]);
    // 0055B750 skips MES entry 9 even though the bit table defines it.
    add(10, 20, &[15, 16]);
    match kind {
        1 | 2 => add(
            12,
            if kind == 1 { 46 } else { 56 },
            &[0, 1, 2, 3, 4, 5, 6, 7, 8],
        ),
        3 => add(21, 69, &[0, 2, 3, 4, 5]),
        5..=14 => {
            // Key rings put their own flag before the common item flags
            // (0055AF10). Generic items append theirs (0055AFE0).
            if kind == 12 {
                add(46, 193, &[0]);
            }
            add(26, 87, &[0, 1, 2, 3, 4, 5, 6, 7, 8, 13, 15, 17, 18, 19]);
            if kind == 5 {
                add(40, 112, &[0, 1, 2, 3, 4, 6]);
            } else if kind == 14 {
                add(47, 211, &[0]);
            }
        }
        16 => {
            add(48, 218, &[2, 3, 13, 23, 24, 27, 28, 29]);
            add(56, 219, &[6, 7, 8, 9, 13]);
            add(61, 280, &[1, 2, 8, 12, 13, 14, 17, 18]);
        }
        _ => {}
    }
    list
}

// 0055AA40 assigns slots by damage type, then low/high/magic within
// each type. The three stored arrays instead correspond to the rows.
pub(crate) fn damage_positions() -> impl Iterator<Item = (Property, i32, i32, i32)> {
    (0..15).map(|i| {
        let (col, row) = (i / 3, i % 3);
        (
            Property::Element(116 + row as usize, col as usize),
            7105 + 2 * i,
            40 + 35 * col,
            20 + 15 * row,
        )
    })
}

// Dynamic controls in 0055B150 and 0055B330, in dialog units.
pub(crate) fn stat_positions(basic: bool) -> impl Iterator<Item = (usize, i32, i32, i32)> {
    let (indices, x, y, cols, dx, dy, stride) = if basic {
        (0..8, 45, 20, 4, 45, 50, 3)
    } else {
        (8..17, 50, 25, 3, 55, 60, 2)
    };
    indices.enumerate().map(move |(j, index)| {
        let i = j as i32;
        (
            index,
            7200 + if basic { 0 } else { 24 } + stride * i,
            x + dx * (i % cols),
            y + dy * (i / cols),
        )
    })
}

// 00560AE0 sends the signed edit value through UDM_SETPOS/GETPOS.
// The legacy up-down control uses only the low 16 bits.
pub(crate) fn spinner_value(text: &str) -> i32 {
    let text = text.trim();
    let value = if let Some(number) = text.strip_prefix('−') {
        format!("-{number}").parse::<i32>()
    } else {
        text.parse::<i32>()
    };
    i32::from(value.unwrap_or_default() as i16)
}

#[test]
fn signed_spinner_wraps_on_commit() {
    for (text, expected) in [
        ("32768", -32768),
        ("-32769", 32767),
        ("−17", -17),
        ("99999", -31073),
        ("", 0),
        ("12a", 0),
    ] {
        assert_eq!(spinner_value(text), expected);
    }
}

// Dynamic controls from 00558280 and 0055A7B0..0055B8E0. The sequence
// determines keyboard traversal. Each edit reserves the next ID for its spin.
pub(crate) fn numbers(k: u32) -> Vec<(i32, i32, Property)> {
    let mut list = Vec::new();
    for i in 0..5 {
        list.push((1010 + i, 7017 + 2 * i, Element(31, i as usize)));
    }
    list.push((1008, 7015, Number(26)));
    if (5..=14).contains(&k) {
        list.extend([
            (1004, 7059, Number(89)),
            (1015, 7061, Number(90)),
            (1017, 7063, Number(91)),
            (1018, 7065, Number(92)),
            (1021, 7067, Number(96)),
            (1044, 7074, Number(105)),
        ]);
    }
    match k {
        1 => list.extend([(1026, 7043, Number(47)), (1027, 7045, Number(48))]),
        2 => list.extend([(1029, 7048, Number(57)), (1030, 7050, Number(58))]),
        3 => list.extend([(1265, 7027, Number(33)), (1260, 7054, Number(71))]),
        5 => list.extend([
            (1023, 7076, Number(114)),
            (1024, 7078, Number(115)),
            (1028, 7080, Number(119)),
            (1029, 7082, Number(120)),
            (1030, 7084, Number(121)),
            (1031, 7086, Number(122)),
            (1032, 7088, Number(123)),
            (1033, 7090, Number(124)),
            (1038, 7095, Number(130)),
            (1041, 7100, Number(133)),
        ]),
        6 => list.push((1066, 7135, Number(142))),
        7 => {
            list.extend([
                (1068, 7139, Number(152)),
                (1069, 7141, Number(153)),
                (1070, 7143, Number(156)),
                (1071, 7145, Number(157)),
            ]);
            for (label, id, field) in [(1022, 7147, 154), (1028, 7157, 155)] {
                for i in 0..5 {
                    list.push((label + i, id + 2 * i, Element(field, i as usize)));
                }
            }
        }
        8 => list.push((1051, 7167, Number(165))),
        11 => list.push((1076, 7169, Number(186))),
        13 => list.extend([(1239, 7172, Number(203)), (1240, 7174, Number(204))]),
        16 => list.extend([
            (1255, 7029, Number(12)),
            (1216, 7188, Number(231)),
            (1212, 7184, Element(220, 24)),
            (1213, 7180, Element(220, 25)),
            (1211, 7182, Element(220, 19)),
            (1219, 7194, Number(282)),
            (1220, 7196, Number(295)),
            (1221, 7198, Number(293)),
        ]),
        17 => list.push((1294, 7242, Number(308))),
        _ => {}
    }
    list
}

pub(crate) fn lock_stat(kind: u32) -> Option<(i32, usize)> {
    match kind {
        1 => Some((7047, 49)),
        2 => Some((7052, 62)),
        _ => None,
    }
}

pub(crate) enum Source {
    Table(&'static str, i32, i32, i32),
    Descriptions,
    Effects,
    Internal(u32),
    Spell,
    Ammo,
    Area,
    Scheme,
    Inventory,
}
use Source::*;

// 0055F510 reserves a different internal-name range for each object class.
fn name_range(kind: u32) -> (i32, i32) {
    let first = kind as i32 * 400;
    match kind {
        0..=2 => (first + 400, first + 799),
        3 => (1600, 1979),
        16 => (6400, 10000),
        17 => (10001, 10400),
        _ => (first, first + 399),
    }
}

impl Source {
    pub(crate) fn rows(
        self,
        assets: &mut Assets,
        text: impl Fn(usize) -> String,
    ) -> (BTreeMap<i32, String>, Option<(i32, String)>) {
        let mut rows = BTreeMap::new();
        let mut extend = |path, first, last, offset| {
            if let Ok(table) = assets.table(path) {
                rows.extend(
                    table
                        .range(first..=last)
                        .map(|(&n, s)| (n + offset, s.clone())),
                );
            }
        };
        let extra = match self {
            Table(path, first, last, offset) => {
                extend(path, first, last, offset);
                None
            }
            Descriptions | Effects => {
                let (base, game) = if matches!(self, Effects) {
                    ("mes/item_effect.mes", "mes/gameitemeffect.mes")
                } else {
                    ("mes/description.mes", "mes/gamedesc.mes")
                };
                extend(base, 1, 29999, 0);
                extend(game, 30000, 65535, 0);
                Some((0, 0x1a29b4))
            }
            Internal(kind) => {
                let (first, last) = name_range(kind);
                extend("oemes/oname.mes", first, last, 0);
                Some((0, 0x1a29c0))
            }
            Spell => {
                extend("mes/spell.mes", 0, 222, 0);
                Some((10000, 0x1a2990))
            }
            Ammo => {
                extend("mes/item.mes", 0, 3, 0);
                Some((10000, 0x17b680))
            }
            Scheme => {
                extend("mes/userlevelname.mes", 1, 49, 0);
                extend("mes/gamelevelname.mes", 50, 199, 0);
                Some((0, 0x1a29e0))
            }
            // 0055FDE0 and 0055FE50 iterate runtime arrays, starting at
            // 0 for areas and 1 for inventory sources.
            Area => {
                if let Ok(table) = assets.table("mes/gamearea.mes") {
                    for (n, (_, s)) in table.range(0..).enumerate() {
                        if let Some(name) = s.split('/').nth(1) {
                            rows.insert(n as i32, name.to_owned());
                        }
                    }
                }
                None
            }
            Inventory => {
                if let Ok(table) = assets.table("rules/invensource.mes") {
                    for (&n, s) in table.range(1..) {
                        if let Some((name, _)) = s.split_once(':') {
                            rows.insert(n, name.trim().to_owned());
                        }
                    }
                }
                Some((0, 0x1a29ec))
            }
        };
        (rows, extra.map(|(n, address)| (n, text(address))))
    }
}

pub(crate) fn selectors(kind: u32) -> Vec<(i32, i32, i32, Property, Source)> {
    let mut list = Vec::new();
    list.push((1223, 7000, 140, Number(23), Descriptions));
    list.push((1224, 7001, 140, Number(22), Internal(kind)));
    if (5..=14).contains(&kind) {
        list.push((1222, 7056, 140, Number(98), Descriptions));
        list.push((1225, 7057, 140, Number(99), Effects));
        for (i, label) in [1043, 1045, 1046, 1047, 1048].into_iter().enumerate() {
            list.push((label, 7069 + i as i32, 112, Number(100 + i), Spell));
        }
    }
    match kind {
        2 => list.push((1032, 7053, 120, Number(61), Inventory)),
        5 => {
            list.push((1034, 7092, 58, Number(125), Ammo));
            list.push((
                1037,
                7094,
                58,
                Number(129),
                Table("oemes/crit.mes", 0, 4, 0),
            ));
            list.push((
                1040,
                7099,
                58,
                Number(132),
                Table("oemes/crit.mes", 20, 28, -20),
            ));
        }
        6 => list.push((1067, 7137, 58, Number(143), Ammo)),
        13 => list.push((
            1238,
            7171,
            64,
            Number(202),
            Table("oemes/written.mes", 0, 6, 0),
        )),
        16 => {
            list.push((1222, 7176, 140, Number(240), Descriptions));
            list.push((
                1058,
                7179,
                64,
                Element(220, 26),
                Table("mes/stat.mes", 28, 29, -28),
            ));
            list.push((
                1057,
                7177,
                64,
                Element(220, 27),
                Table("mes/stat.mes", 30, 40, -30),
            ));
            list.push((
                1215,
                7178,
                64,
                Number(227),
                Table("oemes/crit.mes", 40, 45, -40),
            ));
            list.push((
                1065,
                7190,
                72,
                Number(296),
                Table("mes/critter.mes", 0, 10, 0),
            ));
            list.push((
                1214,
                7191,
                72,
                Number(300),
                Table("oemes/wait.mes", 0, 65535, 0),
            ));
            list.push((1253, 7186, 120, Number(245), Scheme));
            list.push((1252, 7187, 120, Number(239), Inventory));
            list.push((1217, 7192, 120, Number(291), Area));
            list.push((
                1218,
                7193,
                120,
                Number(292),
                Table("oemes/faction.mes", 0, 65535, 0),
            ));
        }
        _ => {}
    }
    list
}

pub(crate) const BASE: i32 = 7002;
pub(crate) const DESTROYED: i32 = 7003;
pub(crate) const ITEM: i32 = 7058;

pub(crate) fn select_picture(edit: &mut Instance, id: i32, art: i32) -> Result<()> {
    match id {
        DESTROYED => edit.set(25, art),
        BASE => {
            edit.set(24, art)?;
            edit.set(1, art)
        }
        ITEM => {
            // Art type 6 has four locations. Keep the palette selected
            // independently on the worn model (0051D2C0, 0051BBB0).
            ensure!((art as u32 >> 28) == 6, "item AID");
            let ground = art & !0x3000;
            edit.set(93, ground | 0x1000)?;
            edit.set(24, ground)?;
            edit.set(1, ground)?;
            if matches!(edit.obj.kind, 5 | 7) {
                let palette = edit.get(95) & 0x30;
                edit.set(95, (ground | 0x1000) & !0x30 | palette)?;
                edit.set(if edit.obj.kind == 5 { 113 } else { 151 }, ground | 0x2000)?;
            }
            Ok(())
        }
        _ => unreachable!(),
    }
}

#[cfg(test)]
mod selector_tests {
    use super::*;
    #[test]
    fn original_property_selectors_are_not_number_fields() {
        let mut controls = std::collections::BTreeSet::new();
        for kind in 0..=17 {
            let numbers = numbers(kind);
            for (anchor, id, _, _, _) in selectors(kind) {
                assert!(
                    !numbers.iter().any(|&(a, n, _)| a == anchor || n == id),
                    "{kind}: {anchor} / {id}"
                );
                controls.insert(id);
            }
        }
        // 0055A950 dispatches these controls to 0055F000..0055F960.
        assert_eq!(
            controls.into_iter().collect::<Vec<_>>(),
            [
                7000, 7001, 7053, 7056, 7057, 7069, 7070, 7071, 7072, 7073, 7092, 7094, 7099, 7137,
                7171, 7176, 7177, 7178, 7179, 7186, 7187, 7190, 7191, 7192, 7193
            ]
        );
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_property_choices() -> Result<()> {
        let mut a = Assets::open(
            std::path::Path::new(&std::env::var("WORLDED_GAME")?),
            "Arcanum",
        )?;
        for kind in [2, 5, 6, 7, 13, 16] {
            for (_, id, _, _, source) in selectors(kind) {
                let (rows, _) = source.rows(&mut a, |_| String::new());
                ensure!(
                    rows.values().any(|s| !s.trim().is_empty()),
                    "No names for {kind} / {id}"
                );
            }
        }
        Ok(())
    }
}
