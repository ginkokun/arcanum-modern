//! Persistent critter effects. WorldEd 004A6CC0 separates the affected
//! attribute from the operation. 004A7760 stacks operations by type.
use super::{Assets, Instance, Result, PRIMARY, SKILLS};

const OTHER_STATS: [&str; 20] = [
    "carry",
    "damage",
    "ac",
    "speed",
    "healrate",
    "poisonrate",
    "beautyreaction",
    "maxfollowers",
    "aptitude",
    "level",
    "xpsunused",
    "alignment",
    "fateunused",
    "unspentunused",
    "magicpts",
    "techpts",
    "poisonlevel",
    "age",
    "gender",
    "race",
];

#[derive(Default)]
pub(super) struct Effects {
    pub stats: [Modifier; 28],
    pub skills: [Modifier; 16],
    pub pools: [Modifier; 2],
}

#[derive(Clone, Copy)]
pub(super) struct Modifier {
    percent: i32,
    multiply: i32,
    divide: i32,
    sum: i32,
    min: Option<i32>,
    max: Option<i32>,
}

impl Default for Modifier {
    fn default() -> Self {
        Self {
            percent: 0,
            multiply: 1,
            divide: 1,
            sum: 0,
            min: None,
            max: None,
        }
    }
}

impl Modifier {
    pub fn apply(self, value: i32) -> i32 {
        // Truncate at each step, including negative damage bonuses. Bound
        // intermediates for malformed module rules and ignore zero divisors.
        let adjusted = i64::from(value) * (100 + i64::from(self.percent)) / 100;
        let value = adjusted.clamp(i32::MIN.into(), i32::MAX.into()) as i32;
        value
            .saturating_mul(self.multiply)
            .saturating_div(self.divide)
            .saturating_add(self.sum)
            .max(self.min.unwrap_or(i32::MIN))
            .min(self.max.unwrap_or(i32::MAX))
    }

    fn merge(&mut self, operator: &str, value: i32) {
        match operator {
            "+" => self.sum = self.sum.saturating_add(value),
            "%" => self.percent = self.percent.saturating_add(value),
            "*" => self.multiply = self.multiply.saturating_mul(value),
            "/" if value != 0 => self.divide = self.divide.saturating_mul(value),
            "min" => self.min = Some(self.min.unwrap_or(i32::MIN).max(value)).filter(|&n| n != -1),
            "max" => self.max = Some(self.max.unwrap_or(i32::MAX).min(value)).filter(|&n| n != -1),
            _ => {}
        }
    }
}

impl Effects {
    pub fn load(&mut self, obj: &Instance, assets: &mut Assets) -> Result<()> {
        self.load_rows(&obj.array(228)?, assets)
    }

    pub(super) fn load_rows(
        &mut self,
        rows: &[(usize, Vec<u8>)],
        assets: &mut Assets,
    ) -> Result<()> {
        for (_, bytes) in rows {
            let key = i32::from_le_bytes(bytes.as_slice().try_into()?);
            // 004A6A90 loads 50..400 once. 004A6BE0 loads 0..50 per module.
            let path = match key {
                0..=49 => "rules/gameeffect.mes",
                50..=399 => "rules/effect.mes",
                _ => continue,
            };
            if assets.contains(path) {
                if let Some(text) = assets.table(path)?.get(&key) {
                    self.parse(text);
                }
            }
        }
        Ok(())
    }

    fn parse(&mut self, text: &str) {
        let mut words = text
            .split(|c: char| c == ',' || c.is_ascii_whitespace())
            .filter(|s| !s.is_empty());
        while let (Some(name), Some(op)) = (words.next(), words.next()) {
            let (operator, argument) =
                if op.eq_ignore_ascii_case("min") || op.eq_ignore_ascii_case("max") {
                    let Some(value) = words.next() else { break };
                    (
                        if op.eq_ignore_ascii_case("min") {
                            "min"
                        } else {
                            "max"
                        },
                        value,
                    )
                } else if op.starts_with(['+', '-']) {
                    match op.strip_suffix('%') {
                        Some(value) => ("%", value),
                        None => ("+", op),
                    }
                } else if op.starts_with(['*', '/']) {
                    op.split_at(1)
                } else {
                    continue;
                };
            let Ok(value) = argument.parse::<i32>() else {
                continue;
            };
            let matches = |s: &&str| s.eq_ignore_ascii_case(name);
            let modifier = if let Some(i) = PRIMARY.iter().chain(&OTHER_STATS).position(matches) {
                &mut self.stats[i]
            } else if let Some(i) = SKILLS.iter().position(matches) {
                &mut self.skills[i]
            } else if let Some(i) = ["maxhps", "maxfatigue"].iter().position(matches) {
                &mut self.pools[i]
            } else {
                continue;
            };
            modifier.merge(operator, value);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn minus_one_clears_an_effect_bound() {
        let mut effects = Effects::default();
        effects.parse("alignment min -1, aptitude max -1, damage max 4, damage max -1");
        assert_eq!(effects.stats[19].apply(-50), -50);
        assert_eq!(effects.stats[16].apply(50), 50);
        assert_eq!(effects.stats[9].apply(8), 8);
    }

    #[test]
    fn stacks_effects_before_applying_operations_in_engine_order() {
        let mut effects = Effects::default();
        effects.parse("st +3, st *3, damage -50%, ST /2, speed max 20, speed min 9");
        effects.parse("st +50% st -25%, speed min 10, speed max 14, age /0");
        assert_eq!(effects.stats[0].apply(7), 15);
        assert_eq!(effects.stats[9].apply(-3), -1);
        assert_eq!(effects.stats[11].apply(1), 10);
        assert_eq!(effects.stats[11].apply(99), 14);
        assert_eq!(effects.stats[25].apply(51), 51);
    }
}
