//! Expose the same flag, stat, skill and spell controls as the object sheet.
use super::*;
use crate::{
    map::{instances::Instance, levels},
    schema::{self, Property},
};
use std::collections::BTreeMap;

#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct Flag {
    id: i32,
    enabled: bool,
}

#[derive(Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Spinner {
    Points,
    Training,
}

#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct SkillStep {
    name: String,
    control: Spinner,
    delta: i32,
}

#[derive(Default, Deserialize, JsonSchema)]
#[serde(default, deny_unknown_fields)]
pub struct Sheet {
    flags: Vec<Flag>,
    attributes: BTreeMap<String, i32>,
    spells: BTreeMap<String, i32>,
    skills: Vec<SkillStep>,
}

fn index(names: &[&str], name: &str) -> Result<usize> {
    names
        .iter()
        .position(|&n| n == name)
        .with_context(|| format!("Unknown character sheet entry {name}"))
}

pub(crate) fn inspect(edit: &Instance, a: &mut Assets) -> Result<Value> {
    let labels = a.table("oemes/oeflags.mes").ok();
    let mut flags = vec![];
    for (id, field, bit) in schema::flag_ids(edit.obj.kind) {
        let name = labels.and_then(|table| table.get(&id));
        let enabled = Property::Bits(field, bit, 1).read(edit)? != 0;
        flags.push(json!({"id":id,"name":name,"enabled":enabled}));
    }
    let mut sheet = json!({"flags":flags});
    if matches!(edit.obj.kind, 15 | 16) {
        let stats = levels::stat_rows(edit, a);
        let mut attributes = BTreeMap::new();
        for (i, name) in levels::PRIMARY.iter().enumerate() {
            let (base, effective) = stats[i];
            attributes.insert(
                name,
                json!({"base":base,"effective":effective,"stored":schema::int_at(edit,220,i)?}),
            );
        }
        let rows = levels::skill_rows(edit, a)?;
        let mut skills = BTreeMap::new();
        for (i, name) in levels::SKILLS.iter().enumerate() {
            let points = schema::int_at(edit, 221 + i / 12, i % 12)? & 63;
            skills.insert(
                name,
                json!({"score":rows[i].score,"training":rows[i].training,"points":points}),
            );
        }
        sheet["attributes"] = json!(attributes);
        sheet["skills"] = json!(skills);
        sheet["spells"] = json!(levels::COLLEGES
            .into_iter()
            .zip(levels::spell_ranks(edit)?)
            .collect::<BTreeMap<_, _>>());
    }
    Ok(sheet)
}

impl Sheet {
    pub(super) fn is_empty(&self) -> bool {
        self.flags.is_empty()
            && self.attributes.is_empty()
            && self.spells.is_empty()
            && self.skills.is_empty()
    }

    /// The caller commits the detached instance only after every step succeeds.
    pub(crate) fn apply(self, edit: &mut Instance, a: &mut Assets) -> Result<()> {
        let flags = schema::flag_ids(edit.obj.kind);
        ensure!(
            self.flags.len() <= flags.len() && self.skills.len() <= 128,
            "Too many sheet changes"
        );
        for flag in self.flags {
            let (_, field, bit) = flags
                .iter()
                .copied()
                .find(|r| r.0 == flag.id)
                .with_context(|| format!("Flag {} unavailable on this object", flag.id))?;
            Property::Bits(field, bit, 1).write(edit, flag.enabled as i32)?;
        }
        if self.attributes.is_empty() && self.spells.is_empty() && self.skills.is_empty() {
            return Ok(());
        }
        ensure!(matches!(edit.obj.kind, 15 | 16), "Character required");
        for (name, value) in self.attributes {
            ensure!((0..=1000).contains(&value), "Attribute outside 0..1000");
            Property::Element(220, index(&levels::PRIMARY, &name)?).write(edit, value)?;
        }
        if !self.spells.is_empty() {
            let mut ranks = levels::spell_ranks(edit)?;
            for (name, value) in self.spells {
                ensure!((0..=5).contains(&value), "Spell rank outside 0..5");
                ranks[index(&levels::COLLEGES, &name)?] = value;
            }
            levels::set_spells(edit, a, ranks)?;
        }
        for step in self.skills {
            let i = index(&levels::SKILLS, &step.name)?;
            let control = match step.control {
                Spinner::Points => levels::SkillControl::Points,
                Spinner::Training => levels::SkillControl::Training,
            };
            ensure!(
                (1..=5).contains(&step.delta.unsigned_abs()),
                "Expected 1 to 5 skill steps in either direction"
            );
            for _ in 0..step.delta.unsigned_abs() {
                let read = |o: &Instance| schema::int_at(o, 221 + i / 12, i % 12);
                let before = read(edit)?;
                levels::step_skill(edit, a, i, control, step.delta > 0)?;
                ensure!(
                    read(edit)? != before,
                    "Skill step blocked for {}",
                    step.name
                );
            }
        }
        Ok(())
    }
}
