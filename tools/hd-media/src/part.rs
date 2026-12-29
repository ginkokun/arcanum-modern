//! Lays one received transfer file out as a part of the game's HD store.
//! The form is described in tools/arc-hd/README.md.
use crate::manifest::{digest, Item};
use crate::store::{fits, is_full, Stop, Store};
use anyhow::{bail, ensure, Context, Result};
use renaissance_desktop::desktop_fs::{private_dir_builder, private_file};
use serde::de::{Deserialize, Deserializer, Error as _, MapAccess, SeqAccess, Visitor};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, Read, Write};

const MARK: &[u8; 8] = b"ARCPART1";
pub const MANIFEST: u64 = 16 << 20; // as in the game
const IMAGE: u64 = 17 << 20; // as in the builder
/// What a file takes on the disk beyond its size, at most, on usual drives.
pub const BLOCK: u64 = 4096;

#[derive(Debug, PartialEq)]
pub enum Fault {
    /// Not damage: a newer helper can read it.
    UnknownForm,
    /// The bytes are the published ones, so another download cannot help.
    Release { part: String, why: String },
}

impl std::fmt::Display for Fault {
    fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        match self {
            Fault::UnknownForm => write!(f, "this build cannot unpack the set"),
            Fault::Release { part, why } => write!(f, "part {part} was published with an error: {why}"),
        }
    }
}
impl std::error::Error for Fault {}

#[derive(Debug, PartialEq)]
pub enum Outcome {
    LaidOut,
    /// It was in the store already and was not touched.
    Present,
}

/// JSON as the game reads it: a member that is there twice is an error, and a
/// list in place of an object is not taken for one.
pub enum Node {
    Other,
    Flag(bool),
    Whole(i64),
    Real(f64),
    Text(String),
    List(Vec<Node>),
    Object(BTreeMap<String, Node>),
}

/// The game's library refuses a document that holds one, also as an escape.
fn no_nul<E: serde::de::Error>(text: &str) -> Result<(), E> {
    if text.contains('\0') { Err(E::custom("a NUL")) } else { Ok(()) }
}

impl<'de> Deserialize<'de> for Node {
    fn deserialize<D: Deserializer<'de>>(from: D) -> Result<Self, D::Error> {
        struct Any;
        impl<'de> Visitor<'de> for Any {
            type Value = Node;
            fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
                f.write_str("JSON")
            }
            fn visit_unit<E>(self) -> Result<Node, E> {
                Ok(Node::Other)
            }
            fn visit_bool<E>(self, yes: bool) -> Result<Node, E> {
                Ok(Node::Flag(yes))
            }
            fn visit_i64<E>(self, n: i64) -> Result<Node, E> {
                Ok(Node::Whole(n))
            }
            fn visit_u64<E: serde::de::Error>(self, n: u64) -> Result<Node, E> {
                i64::try_from(n).map(Node::Whole).map_err(E::custom)
            }
            fn visit_f64<E: serde::de::Error>(self, n: f64) -> Result<Node, E> {
                // The game refuses a longer integer, which arrives here as well.
                // A real number of this size, which it takes, is of no use to us.
                if n.abs() >= 9.2e18 {
                    return Err(E::custom("a number too large"));
                }
                Ok(Node::Real(n))
            }
            fn visit_str<E: serde::de::Error>(self, text: &str) -> Result<Node, E> {
                no_nul(text)?;
                Ok(Node::Text(text.into()))
            }
            fn visit_seq<A: SeqAccess<'de>>(self, mut from: A) -> Result<Node, A::Error> {
                let mut list = Vec::new();
                while let Some(node) = from.next_element()? {
                    list.push(node);
                }
                Ok(Node::List(list))
            }
            fn visit_map<A: MapAccess<'de>>(self, mut from: A) -> Result<Node, A::Error> {
                let mut object = BTreeMap::new();
                while let Some((key, node)) = from.next_entry::<String, Node>()? {
                    no_nul(&key)?;
                    if object.insert(key, node).is_some() {
                        return Err(A::Error::custom("a member is there twice"));
                    }
                }
                Ok(Node::Object(object))
            }
        }
        from.deserialize_any(Any)
    }
}

impl Node {
    pub fn get(&self, key: &str) -> &Node {
        match self {
            Node::Object(members) => members.get(key).unwrap_or(&Node::Other),
            _ => &Node::Other,
        }
    }

    /// Exactly this many members. With the checks of each, none is unknown.
    fn members(&self, count: usize) -> bool {
        matches!(self, Node::Object(members) if members.len() == count)
    }

    pub fn text(&self) -> &str {
        match self {
            Node::Text(text) => text,
            _ => "",
        }
    }

    pub fn list(&self) -> &[Node] {
        match self {
            Node::List(list) => list,
            _ => &[],
        }
    }

    /// The game takes 2.0 for 2 in a manifest.
    fn number(&self, low: i64, high: i64) -> Option<i64> {
        let n = match self {
            Node::Whole(n) => *n,
            Node::Real(n) if *n == n.trunc() && n.abs() < 1e15 => *n as i64,
            _ => return None,
        };
        (low..=high).contains(&n).then_some(n)
    }

    fn pair(&self, low: i64, high: i64) -> bool {
        self.list().len() == 2 && self.list().iter().all(|n| n.number(low, high).is_some())
    }

    pub fn size(&self, low: u64, high: u64) -> Option<u64> {
        match self {
            Node::Whole(n) => u64::try_from(*n).ok().filter(|n| (low..=high).contains(n)),
            _ => None,
        }
    }
}

fn plain(text: &str, more: &str) -> bool {
    text.bytes().all(|b| b.is_ascii_digit() || b.is_ascii_lowercase() || more.as_bytes().contains(&b))
}

/// `canonical` of hd_manifest.c.
pub fn path(text: &str, prefix: &str, ending: &str, file: &str) -> bool {
    let Some(inside) = text.strip_prefix(prefix).filter(|_| text.len() <= 512) else {
        return false;
    };
    let (folders, name) = inside.rsplit_once('/').map_or((None, inside), |(f, n)| (Some(f), n));
    let folders_ok = folders.is_none_or(|f| f.split('/').all(|s| !s.is_empty() && plain(s, "_-")));
    folders_ok && name.strip_suffix(ending).is_some_and(|stem| !stem.is_empty() && plain(stem, file))
}

/// Windows opens a device under these names, with any ending.
fn device(image: &str) -> bool {
    image.trim_end_matches(".png").split('/').any(|s| {
        matches!(s, "con" | "prn" | "aux" | "nul")
            || s.strip_prefix("com").or(s.strip_prefix("lpt")).is_some_and(|n| matches!(n.as_bytes(), [b'1'..=b'9']))
    })
}

/// The rules of hd_manifest.c, and two of our own for the images. Returns the
/// path and SHA-256 of each image in the order of the transfer file.
pub fn image_rows(manifest: &[u8]) -> Result<Vec<(String, String)>> {
    let doc: Node = serde_json::from_slice(manifest)?;
    let id = doc.get("pack_id").text();
    let version: Vec<_> = doc.get("pack_version").text().split('.').collect();
    let resources = doc.get("resources").list();
    ensure!(
        doc.members(5)
            && doc.get("schema_version").number(1, 1).is_some()
            && (1..=64).contains(&id.len()) && plain(id, "_-.") && !id.starts_with(['_', '-', '.'])
            && version.len() == 3 && version.iter().all(|n| !n.is_empty() && n.bytes().all(|b| b.is_ascii_digit()))
            && doc.get("pixel_format").text() == "rgba8-srgb-straight"
            && (1..=100_000).contains(&resources.len()),
        "invalid manifest"
    );
    let (mut arts, mut names, mut rows) = (BTreeSet::new(), BTreeSet::new(), Vec::new());
    for r in resources {
        let art = r.get("art_path").text();
        let (rotations, count) = (r.get("rotations").number(1, 8), r.get("frames_per_rotation").number(1, 4096));
        let frames = r.get("frames").list();
        let (Some(rotations @ (1 | 8)), Some(count)) = (rotations, count) else { bail!("invalid resource: {art:?}") };
        ensure!(
            r.members(8)
                && path(art, "art/", ".art", "_-.")
                && digest(r.get("source_sha256").text())
                && matches!(r.get("scale").number(2, 4), Some(2 | 4))
                && r.get("fps").number(1, 1000).is_some()
                && r.get("action_frame").number(-1, count).is_some()
                && (1..=131_072).contains(&frames.len()),
            "invalid resource: {art:?}"
        );
        ensure!(arts.insert(art), "a resource is there twice: {art}");
        let mut seen = BTreeSet::new();
        for f in frames {
            let place = (f.get("frame").number(0, count - 1), f.get("rotation").number(0, rotations - 1), f.get("palette").number(0, 3));
            let (image, sha) = (f.get("image").text(), f.get("image_sha256").text());
            ensure!(
                f.members(8)
                    && place.0.is_some() && place.1.is_some() && place.2.is_some()
                    && f.get("logical_size").pair(1, 16384)
                    && f.get("anchor").pair(i32::MIN.into(), i32::MAX.into())
                    && f.get("offset").pair(i32::MIN.into(), i32::MAX.into())
                    && path(image, "images/", ".png", "_-") && digest(sha)
                    && seen.insert(place),
                "invalid frame of {art}: {image:?}"
            );
            ensure!(names.insert(image), "an image is named twice: {image}");
            ensure!(!device(image), "a device name on Windows: {image}");
            rows.push((image.to_owned(), sha.to_owned()));
        }
    }
    Ok(rows)
}

/// What set.json says about one part.
#[derive(Clone, Debug, PartialEq)]
pub struct Described {
    pub id: String,
    pub manifest_bytes: u64,
    /// Of the part's folder, its manifest included.
    pub files: u64,
    pub bytes: u64,
}

impl Described {
    /// The form of the transfer file: mark, manifest, table, images.
    pub fn transfer_bytes(&self) -> u64 {
        MARK.len() as u64 + 4 * (self.files - 1) + self.bytes
    }

    /// Of a set whose bytes are verified. Sets without `files` and `bytes` were never published.
    pub fn all(set: &[u8]) -> Result<Vec<Self>> {
        let read = || -> Result<Vec<Self>> {
            let doc: Node = serde_json::from_slice(set)?;
            ensure!(doc.get("schema").size(1, 1).is_some() && !doc.get("parts").list().is_empty(), "schema or parts");
            let one = |p: &Node| {
                let id = Some(p.get("id").text()).filter(|id| digest(id))?;
                let manifest_bytes = p.get("manifest_bytes").size(1, MANIFEST)?;
                let files = p.get("files").size(2, u32::MAX.into())?;
                let bytes = p.get("bytes").size(manifest_bytes + 1, manifest_bytes + (files - 1) * IMAGE)?;
                Some(Self { id: id.into(), manifest_bytes, files, bytes })
            };
            doc.get("parts").list().iter().map(|p| one(p).context("a part")).collect()
        };
        read().context("this build cannot read the set")
    }
}

struct Image {
    name: String,
    sha256: String,
    bytes: u64,
}

struct Contents {
    manifest: Vec<u8>,
    images: Vec<Image>,
}

/// The next `count` bytes of a file that has `left` more.
fn take(file: &mut impl Read, left: &mut u64, count: u64) -> Result<Option<Vec<u8>>> {
    let Some(rest) = left.checked_sub(count) else { return Ok(None) };
    let mut data = vec![0; usize::try_from(count)?];
    file.read_exact(&mut data)?;
    *left = rest;
    Ok(Some(data))
}

impl Contents {
    /// Everything before the images. Nothing is written yet.
    fn read(file: &mut impl Read, size: u64, part: &Described) -> Result<Self> {
        let wrong = |why: &str| Fault::Release { part: part.id.clone(), why: why.into() };
        let short = || wrong("the file is too short");
        let mut left = size;
        let mark = take(file, &mut left, MARK.len() as u64)?.ok_or_else(short)?;
        ensure!(mark == MARK, Fault::UnknownForm);
        let manifest = take(file, &mut left, part.manifest_bytes)?.ok_or_else(short)?;
        ensure!(hex::encode(Sha256::digest(&manifest)) == part.id, wrong("another manifest"));
        let rows = image_rows(&manifest).map_err(|e| wrong(&format!("{e:#}")))?;
        ensure!(rows.len() as u64 + 1 == part.files, wrong("another number of files than in the set"));
        let table = take(file, &mut left, 4 * rows.len() as u64)?.ok_or_else(short)?;
        let sizes = table.chunks_exact(4).map(|n| u64::from(u32::from_le_bytes(n.try_into().unwrap())));
        let images: Vec<_> = rows.into_iter().zip(sizes).map(|((name, sha256), bytes)| Image { name, sha256, bytes }).collect();
        ensure!(images.iter().all(|i| (1..=IMAGE).contains(&i.bytes)), wrong("the size of an image"));
        let sum: u64 = images.iter().map(|i| i.bytes).sum();
        ensure!(sum == left, wrong("the sizes do not add up to the file"));
        ensure!(part.manifest_bytes + sum == part.bytes, wrong("another size than in the set"));
        Ok(Self { manifest, images })
    }

    /// Puts all files into the new, empty folder `to`.
    fn write(&self, store: &Store, file: &mut impl Read, to: &std::path::Path, part: &Described) -> Result<()> {
        let put = |name: &str, data: &[u8]| -> Result<()> {
            store.step();
            #[cfg(test)]
            crate::folder::countdown(&FAIL_FILE)?;
            let path = to.join(name);
            private_dir_builder(true).create(path.parent().context("folder")?)?;
            Ok(private_file(&path, true)?.write_all(data)?)
        };
        for image in &self.images {
            let mut data = vec![0; usize::try_from(image.bytes)?];
            file.read_exact(&mut data)?;
            let why = || format!("another image: {}", image.name);
            ensure!(hex::encode(Sha256::digest(&data)) == image.sha256, Fault::Release { part: part.id.clone(), why: why() });
            put(&image.name, &data)?;
        }
        put("manifest.json", &self.manifest)?;
        reach_disk(to, self)
    }
}

/// Before the folder gets its final name, which says that it is complete.
/// One call for thousands of small files, where there is one.
#[cfg(target_os = "linux")]
fn reach_disk(folder: &std::path::Path, _: &Contents) -> Result<()> {
    use std::os::fd::AsRawFd;
    let open = std::fs::File::open(folder)?;
    #[cfg(test)]
    crate::store::FLUSHED.set(crate::store::FLUSHED.get() + 1);
    // SAFETY: the descriptor is open for the duration of the call.
    ensure!(unsafe { libc::syncfs(open.as_raw_fd()) } == 0, io::Error::last_os_error());
    Ok(())
}

#[cfg(not(target_os = "linux"))]
fn reach_disk(folder: &std::path::Path, contents: &Contents) -> Result<()> {
    for image in &contents.images {
        // Windows flushes only what is open for writing.
        let open = std::fs::OpenOptions::new().write(true).open(folder.join(&image.name))?;
        // The drive itself is told once, by the last call.
        #[cfg(unix)]
        // SAFETY: the descriptor is open for the duration of the call.
        ensure!(unsafe { libc::fsync(std::os::fd::AsRawFd::as_raw_fd(&open)) } == 0, io::Error::last_os_error());
        #[cfg(windows)]
        crate::store::flush(&open)?;
    }
    Ok(crate::store::flush(&std::fs::OpenOptions::new().write(true).open(folder.join("manifest.json"))?)?)
}

#[cfg(test)]
thread_local! {
    /// Lets this many more files be written, then the disk is full.
    pub static FAIL_FILE: std::cell::Cell<Option<(usize, bool)>> = const { std::cell::Cell::new(None) };
}

/// Lays out the complete transfer file of `part` that `item` lists. The caller
/// holds the lock. The transfer file stays, whatever happens; the part is
/// there whole or not at all.
pub fn lay_out(store: &Store, item: &Item, part: &Described) -> Result<Outcome> {
    ensure!(item.name == part.id, "not the transfer file of this part");
    store.part_clear()?;
    if store.part_present(&part.id)? {
        return Ok(Outcome::Present);
    }
    // The same open file is hashed whole and then read.
    let mut file = io::BufReader::new(store.texture_open(item)?);
    let contents = Contents::read(&mut file, item.bytes, part)?;
    fits(part.bytes + part.files * BLOCK, store.free()?)?;
    store.check_drive()?;
    let result = store
        .part_scratch()
        .and_then(|to| contents.write(store, &mut file, &to, part))
        .and_then(|_| store.part_publish(&part.id));
    if let Err(e) = result {
        if let Err(e) = store.part_clear() {
            store.log(format!("part {}: {e:#}", part.id));
        }
        let full = e.downcast_ref::<io::Error>().is_some_and(is_full);
        return Err(if full { Stop::NoSpace { missing: 0 }.into() } else { e });
    }
    Ok(Outcome::LaidOut)
}

/// The part in the store still has the published bytes. A file that cannot be
/// read counts as damaged: the same bytes will replace it.
pub fn whole(store: &Store, id: &str) -> bool {
    let has = |name: &str, limit: u64, sha: &str| {
        let data = store.part_file(id, name, limit).ok().flatten()?;
        (hex::encode(Sha256::digest(&data)) == sha).then_some(data)
    };
    let rows = has("manifest.json", MANIFEST, id).and_then(|m| image_rows(&m).ok());
    // The game also minds a second file whose name differs in case only.
    let only = |rows: &[(String, String)]| {
        let named: BTreeSet<_> = rows.iter().map(|(n, _)| n.clone()).chain(["manifest.json".into()]).collect();
        store.part_names(id).is_ok_and(|found| found == named)
    };
    rows.is_some_and(|rows| only(&rows) && rows.iter().all(|(name, sha)| has(name, IMAGE, sha).is_some()))
}

#[cfg(test)]
#[path = "part_tests.rs"]
mod tests;
