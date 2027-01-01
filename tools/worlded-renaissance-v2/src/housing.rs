//! Edwin Harrow catalogue and scene writer. Identity slots are permanent.
//! Output is a reviewable overlay for resources/house, never an installation.
use super::*;

pub const MAIN_MAP: &str = "arcanum1-024-fixed";
pub const FIELDS: [&str; 5] = ["name", "standing", "description", "disclosure", "key"];
#[derive(Clone, serde::Serialize, serde::Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct Listing {
    pub id: String,
    pub slot: u32,
    pub globals: [u32; 2],
    pub key: u32,
    pub price: u32,
    pub text: [[String; 5]; 2],
    pub guards: HashSet<String>,
}
fn reserved_key(catalog: &Value, id: u32) -> bool {
    id == 61005 || catalog["seller"]["description_id"] == id
}

impl Listing {
    pub fn suggest(catalog: &Value) -> Result<Self> {
        let rows = catalog["properties"]
            .as_array()
            .context("Expected a Renaissance housing catalogue")?;
        ensure!(
            catalog["version"] == 1 && catalog["seller"].is_object(),
            "Invalid catalogue"
        );
        let taken = |key: &str, n: u32| rows.iter().any(|r| r[key] == n);
        let mut globals = (0..=1989)
            .rev()
            .filter(|&n| !taken("ownership_global", n) && !taken("discovery_global", n));
        Ok(Self {
            id: String::new(),
            slot: (0..100)
                .find(|&n| !taken("slot", n))
                .context("No free housing slots")?,
            globals: [
                globals.next().context("No free globals")?,
                globals.next().context("No free globals")?,
            ],
            key: (61003..65536)
                .find(|&n| !taken("key_id", n) && !reserved_key(catalog, n))
                .context("No free key IDs")?,
            price: 10000,
            text: Default::default(),
            guards: Default::default(),
        })
    }
    fn property(&self, catalog: &Value, sector: [u32; 2]) -> Result<Value> {
        let id = self.id.as_str();
        ensure!(
            identifier(id)
                && id.as_bytes()[0].is_ascii_lowercase()
                && id
                    .bytes()
                    .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || b"_-".contains(&c)),
            "Use a lowercase scene name starting with a letter"
        );
        ensure!(
            self.price > 0
                && self.price <= i32::MAX as u32
                && self.slot < 100
                && self.key > 0
                && self.key <= 65535
                && self.globals[0] != self.globals[1]
                && self.globals.iter().all(|g| *g < 2000),
            "Invalid price, slot, key or globals"
        );
        ensure!(
            !reserved_key(catalog, self.key),
            "Key ID reserved for the estate agent"
        );
        let mut text = json!({});
        for (i, lang) in ["en", "fr"].iter().enumerate() {
            for (field, v) in FIELDS.iter().zip(&self.text[i]) {
                ensure!(
                    !v.trim().is_empty()
                        && !v.contains(['{', '}', '\n', '\r', '\0'])
                        && !encoding_rs::WINDOWS_1252.encode(v).2,
                    "Missing or invalid {lang} {field}"
                );
                text[lang][field] = json!(v);
            }
        }
        let row = json!({"id":id,"scene":id,"price":self.price,"slot":self.slot,"standing":self.text[0][1],
            "ownership_global":self.globals[0],"discovery_global":self.globals[1],"key_id":self.key,"sector":sector,"text":text});
        for other in catalog["properties"]
            .as_array()
            .context("Invalid catalogue")?
        {
            for key in ["slot", "id", "scene", "sector", "key_id"] {
                ensure!(row[key] != other[key], "Catalogue collision: {key}");
            }
            for n in self.globals {
                ensure!(
                    other["ownership_global"] != n && other["discovery_global"] != n,
                    "Global {n} already reserved by another listing"
                );
            }
        }
        Ok(row)
    }
}
impl Map {
    /// Check the full candidate map including the fringe of terrain brushes and
    /// the destination of moved mobiles. An empty plot is valid during editing.
    pub(crate) fn check_plot(&mut self, a: &mut Assets, sector: [u32; 2]) -> Result<()> {
        let [x, y] = sector;
        ensure!(
            x < 2000 && y < 2000 && self.info.name.eq_ignore_ascii_case(MAIN_MAP),
            "Choose a sector on the main Arcanum map"
        );
        if !self.has_edits() {
            return Ok(());
        }
        let u = self.campaign_delta(a, "housing.draft")?;
        let id = (u64::from(y) << 26) | u64::from(x);
        ensure!(
            u.operations.iter().all(|op| op.sector == id),
            "Keep the whole edit inside plot {x}, {y}, including adjacent ground transitions"
        );
        u.check_house_operations()
    }
}
impl Update {
    fn check_house_operations(&self) -> Result<()> {
        ensure!(self.operations.iter().all(|o| matches!(o.kind,1|5..=7)),
            "Houses support new objects, ground, roofs and blocking. Keep original campaign objects unchanged.");
        Ok(())
    }
    pub fn house_summary(&self) -> String {
        let mut counts = BTreeMap::new();
        for op in &self.operations {
            let label = match (op.kind, op.target.kind) {
                (1, 1) => "Door or window",
                (1, 2) => "Container",
                (1, 16) => "NPC",
                (1, _) => "Object",
                (5, _) => "Ground",
                (6, _) => "Roof",
                (7, _) => "Blocking",
                _ => continue,
            };
            *counts.entry(label).or_insert(0) += 1;
        }
        counts
            .into_iter()
            .map(|(label, n)| format!("{label} × {n}"))
            .collect::<Vec<_>>()
            .join("   ·   ")
    }
    pub fn agents(&self) -> Vec<(String, u32, i32, i32)> {
        self.operations
            .iter()
            .filter(|o| o.kind == 1 && o.target.kind == 16)
            .filter_map(|o| {
                let record = Record::parse(self.files.get(&o.payload)?).ok()?;
                let loc = record.values.get(&2)?;
                Some((
                    o.target.guid.clone(),
                    o.target.prototype,
                    i32::from_le_bytes(loc.get(1..5)?.try_into().ok()?),
                    i32::from_le_bytes(loc.get(5..9)?.try_into().ok()?),
                ))
            })
            .collect()
    }
    pub fn house_sector(&self) -> Result<[u32; 2]> {
        ensure!(self.map == MAIN_MAP, "Choose the main Arcanum map");
        self.check_house_operations()?;
        let id = self.operations.first().context("No changes")?.sector;
        ensure!(
            self.operations.iter().all(|o| o.sector == id),
            "A property must fit in one 64 × 64 sector, including terrain transitions"
        );
        ensure!(
            self.operations.iter().any(|o| o.kind == 1),
            "Place at least one new object"
        );
        Ok([(id & 0x3ffffff) as u32, (id >> 26) as u32])
    }
    pub fn validate_house(&self, catalog: &Value, l: &Listing) -> Result<Value> {
        let row = l.property(catalog, self.house_sector()?)?;
        let guards = self.agents();
        ensure!(
            l.guards.iter().all(|id| guards.iter().any(|g| &g.0 == id)),
            "A selected guard is no longer present"
        );
        Ok(row)
    }
    pub fn export_house(&self, folder: &Path, catalog: &Value, l: &Listing) -> Result<()> {
        let sector = self.house_sector()?;
        let row = self.validate_house(catalog, l)?;
        let mut merged = catalog.clone();
        merged["properties"]
            .as_array_mut()
            .context("Missing catalogue")?
            .push(row);
        let mut scene = self.files.clone();
        let mut entries = format!("{{0}}{{1 {} {}}}\n", sector[0], sector[1]);
        let mut num = 100;
        let mut guards = l.guards.clone();
        let (mut terrain, mut roofs, mut blocking) = (String::new(), String::new(), String::new());
        for o in &self.operations {
            match o.kind{
                1=>{
                    let guid=&o.target.guid;
                    let role=match o.target.kind{1=>"portal",2=>"chest",16 if guards.remove(guid)=>"guard",_=>"object"};
                    entries.push_str(&format!("{{{num}}}{{{role} {guid}}}\n"));num+=1;
                }
                5..=7=>{
                    let mes=match o.kind{5=>&mut terrain,6=>&mut roofs,_=>&mut blocking};
                    mes.push_str(&format!("{{{}}}{{{}}}\n",o.index,o.after[0]));
                }
                _=>bail!("House export supports new objects, ground, roofs and blocking. Keep original campaign objects unchanged."),
            }
        }
        ensure!(guards.is_empty(), "A selected guard is no longer present");
        let (mut template, _) = self.encode()?;
        template["package_id"] = json!(format!("housing.{}", l.slot));
        template["housing_source_hashes"] = json!({});
        for (path, text) in [
            ("scene.mes", entries),
            ("terrain.mes", terrain),
            ("roofs.mes", roofs),
            ("blocking.mes", blocking),
            ("removed.mes", String::new()),
        ] {
            template["housing_source_hashes"][path] = json!(hex(&digest(text.as_bytes())));
            scene.insert(path.into(), text.into_bytes());
        }
        scene.insert(
            "update-template.json".into(),
            serde_json::to_vec_pretty(&template)?,
        );
        let mut out = BTreeMap::new();
        let mut json = serde_json::to_vec_pretty(&merged)?;
        json.push(b'\n');
        out.insert("resources/house/catalog.json".into(), json);
        for (p, data) in scene {
            out.insert(format!("resources/house/{}/{p}", l.id), data);
        }
        publish(folder, &out)
    }
}
