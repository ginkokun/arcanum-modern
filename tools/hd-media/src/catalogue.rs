//! The project's signed source list. It takes the place of the compiled one, so
//! that sources and versions can change without a new build. It says only where
//! files come from; what the player has agreed to is not its business.
use crate::manifest::{digest, Component};
use crate::source::{self, List, Source};
use crate::store::Store;
use anyhow::{bail, ensure, Context, Result};
use ring::signature::{UnparsedPublicKey, ED25519};
use serde::Deserialize;
use std::io::Read;
use std::rc::Rc;
use std::time::Duration;
use url::Url;

/// Whom this build trusts. A trial build has a file of its own instead; nothing
/// chooses another one when the helper runs.
#[cfg(not(feature = "stage"))]
const TRUST: &[u8] = include_bytes!("../catalogue.json");
#[cfg(feature = "stage")]
const TRUST: &[u8] = include_bytes!(env!("HD_MEDIA_STAGE_TRUST"));

pub const LIMIT: u64 = 64 << 10;
/// Precedes the signed bytes, so that a signature made with this key for
/// anything else is worth nothing here.
pub const PURPOSE: &[u8] = b"Arcanum Renaissance HD source catalogue\n";
/// The signature in hexadecimal digits and a line feed; then the exact bytes.
const HEAD: usize = 129;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Config {
    format: u32,
    /// The revision that the compiled list stands for. Older ones are refused.
    revision: u64,
    keys: Vec<String>,
    /// Copies of the same catalogue, best at different providers.
    addresses: Vec<String>,
    #[serde(default)]
    texture_addresses: Vec<String>,
    /// Where a catalogue may send the helper.
    origins: Vec<String>,
}

pub struct Trust {
    revision: u64,
    keys: Vec<Vec<u8>>,
    addresses: Vec<Url>,
    pub(crate) texture_addresses: Vec<Url>,
    origins: Vec<Url>,
    stage: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Catalogue {
    format: u32,
    revision: u64,
    /// Seconds since 1970. Nothing is downloaded by an older catalogue.
    expires: u64,
    sources: List,
}

/// What is on this computer.
enum Held {
    Nothing,
    /// There was one, so the compiled list may be out of date.
    Unusable(anyhow::Error),
    Valid(Vec<u8>, Catalogue),
}

pub(crate) fn now() -> u64 {
    std::time::UNIX_EPOCH.elapsed().map_or(0, |t| t.as_secs())
}

impl Trust {
    pub fn compiled() -> Result<Self> {
        Self::parse(TRUST, cfg!(feature = "stage"))
    }

    pub fn parse(data: &[u8], stage: bool) -> Result<Self> {
        let config: Config = serde_json::from_slice(data)?;
        ensure!(config.format == 1, "unsupported catalogue configuration");
        let keys = config.keys.iter().map(|key| {
            ensure!(digest(key), "a catalogue key is 32 bytes in lower case");
            Ok(hex::decode(key)?)
        });
        let urls = |list: &[String]| list.iter().map(|text| Ok(Url::parse(text)?)).collect::<Result<Vec<_>>>();
        let trust = Self {
            revision: config.revision,
            keys: keys.collect::<Result<_>>()?,
            addresses: urls(&config.addresses)?,
            texture_addresses: urls(&config.texture_addresses)?,
            origins: urls(&config.origins)?,
            stage,
        };
        ensure!(trust.keys.is_empty() == (trust.addresses.is_empty() && trust.texture_addresses.is_empty()), "a catalogue needs a key and an address");
        ensure!(trust.addresses.iter().chain(&trust.texture_addresses).chain(&trust.origins).all(|url| trust.scheme(url)), "a catalogue uses HTTPS");
        Ok(trust)
    }

    /// Without a key there is no catalogue, only the compiled list.
    fn active(&self) -> bool {
        !self.addresses.is_empty()
    }

    fn scheme(&self, url: &Url) -> bool {
        url.scheme() == "https" || (self.stage && url.scheme() == "http" && source::loopback(url))
    }

    pub fn approve(&self, base: &Url) -> Result<()> {
        ensure!(self.scheme(base), "listed sources use HTTPS");
        ensure!(self.origins.iter().any(|o| o.origin() == base.origin()), "not an approved source: {base}");
        Ok(())
    }

    /// Texture signatures are deliberately distinct from media signatures.
    pub(crate) fn texture_bytes<'a>(&self, data: &'a [u8]) -> Result<&'a [u8]> {
        ensure!(data.len() as u64 <= LIMIT && data.get(HEAD - 1) == Some(&b'\n'), "not a signed texture catalogue");
        let (signature, list) = (hex::decode(&data[..HEAD - 1]).context("signature")?, &data[HEAD..]);
        let message = [b"Arcanum Renaissance HD texture catalogue\n".as_slice(), list].concat();
        ensure!(self.keys.iter().any(|key| UnparsedPublicKey::new(&ED25519, key).verify(&message, &signature).is_ok()), "not signed by the project");
        Ok(list)
    }

    /// Nothing is read from a catalogue before its signature is known to be good.
    fn open(&self, data: &[u8]) -> Result<Catalogue> {
        ensure!(data.len() as u64 <= LIMIT, "catalogue too large");
        ensure!(data.get(HEAD - 1) == Some(&b'\n'), "not a signed catalogue");
        let (signature, list) = (hex::decode(&data[..HEAD - 1]).context("signature")?, &data[HEAD..]);
        let message = [PURPOSE, list].concat();
        let good = |key: &Vec<u8>| UnparsedPublicKey::new(&ED25519, key).verify(&message, &signature).is_ok();
        ensure!(self.keys.iter().any(good), "not signed by the project");
        let catalogue: Catalogue = serde_json::from_slice(list)?;
        ensure!(catalogue.format == 1 && catalogue.revision > 0, "unsupported catalogue");
        catalogue.sources.check(Some(self))?;
        Ok(catalogue)
    }

    /// The compiled list is in force only while nothing newer has been seen: a
    /// newer one may have stopped a source on purpose.
    fn held(&self, store: &Store) -> Held {
        match store.catalogue().and_then(|data| data.map(|d| Ok((self.open(&d)?, d))).transpose()) {
            Ok(Some((held, _))) if held.revision < self.revision => Held::Nothing,
            Ok(Some((held, data))) => Held::Valid(data, held),
            Ok(None) => Held::Nothing,
            Err(e) => Held::Unusable(e),
        }
    }

    /// Asks every address at once, so that one with an old copy or none does not
    /// hide the newest or cost more time.
    fn fetch(&self, timeout: Duration) -> Vec<Result<Vec<u8>>> {
        std::thread::scope(|scope| {
            let asked: Vec<_> = self.addresses.iter().map(|url| scope.spawn(move || get(url, timeout))).collect();
            asked.into_iter().map(|a| a.join().unwrap_or_else(|_| bail!("catalogue request failed"))).collect()
        })
    }

    /// Whether this may follow what is held. The same revision never has two contents.
    fn follows(&self, held: &Held, data: &[u8], new: &Catalogue) -> Result<()> {
        ensure!(new.expires > now(), "catalogue {} has expired", new.revision);
        ensure!(new.revision >= self.revision, "catalogue {} is older than this build", new.revision);
        if let Held::Valid(old, catalogue) = held {
            ensure!(new.revision >= catalogue.revision, "catalogue {} is older than {}", new.revision, catalogue.revision);
            ensure!(new.revision > catalogue.revision || data[HEAD..] == old[HEAD..],
                "another catalogue {}", new.revision);
        }
        Ok(())
    }
}

/// Exactly this address answers, in time and with the whole catalogue.
pub(crate) fn get(url: &Url, timeout: Duration) -> Result<Vec<u8>> {
    let response = source::agent(url, 0, timeout).get(url.as_str()).timeout(timeout).call()?;
    ensure!(response.status() == 200, "HTTP {}", response.status());
    let mut data = Vec::new();
    response.into_reader().take(LIMIT + 1).read_to_end(&mut data)?;
    Ok(data)
}

/// What asking for a newer catalogue has led to.
pub enum Answer {
    /// As from `Origin::known`.
    Known(Option<Vec<Source>>),
    /// The project's addresses contradict each other.
    Conflict,
}

/// What the addresses answered, so that several components ask them only once.
#[derive(Default)]
pub struct Answers(std::cell::RefCell<Option<Vec<Result<Vec<u8>, String>>>>);

/// Where the files of one component come from.
pub struct Origin {
    component: Component,
    /// Chosen on this computer or compiled in.
    fixed: Vec<Source>,
    trust: Option<Trust>,
    answers: Option<Rc<Answers>>,
}

impl Origin {
    pub fn new(chosen: Option<&str>, component: Component) -> Result<Self> {
        let fixed = source::configured(chosen, component)?;
        // A trial source is that source and nothing else.
        let trust = if chosen.is_some_and(|s| !s.is_empty()) { None } else { Some(Trust::compiled()?) };
        Ok(Self::with(fixed, component, trust))
    }

    pub fn with(fixed: Vec<Source>, component: Component, trust: Option<Trust>) -> Self {
        Self { component, fixed, trust: trust.filter(Trust::active), answers: None }
    }

    pub fn sharing(self, answers: &Rc<Answers>) -> Self {
        Self { answers: Some(answers.clone()), ..self }
    }

    fn fetch(&self, trust: &Trust, timeout: Duration) -> Vec<Result<Vec<u8>>> {
        let Some(shared) = &self.answers else { return trust.fetch(timeout) };
        let mut kept = shared.0.borrow_mut();
        let answers = kept.get_or_insert_with(|| {
            trust.fetch(timeout).into_iter().map(|a| a.map_err(|e| format!("{e:#}"))).collect()
        });
        answers.iter().cloned().map(|a| a.map_err(anyhow::Error::msg)).collect()
    }

    /// Whether there can be a source at all. The game asks no further if not.
    pub fn possible(&self) -> bool {
        self.trust.is_some() || !self.fixed.is_empty()
    }

    fn listed(&self, trust: &Trust, catalogue: &Catalogue) -> Result<Option<Vec<Source>>> {
        Ok(match catalogue.expires > now() {
            true => Some(catalogue.sources.of(self.component, Some(trust))?),
            false => None,
        })
    }

    /// Without asking anybody. None: that cannot be said. Empty: there is none.
    pub fn known(&self, store: &Store) -> Result<Option<Vec<Source>>> {
        let Some(trust) = &self.trust else {
            return Ok(Some(self.fixed.clone()));
        };
        match trust.held(store) {
            Held::Nothing => Ok(Some(self.fixed.clone())),
            Held::Unusable(_) => Ok(None),
            Held::Valid(_, catalogue) => self.listed(trust, &catalogue),
        }
    }

    /// Like `known`, after a look for a newer catalogue. `record`: what cannot be
    /// kept is not used, or an older one could be accepted later.
    pub fn ask(&self, store: &Store, timeout: Duration, record: bool) -> Result<Answer> {
        let Some(trust) = &self.trust else {
            return Ok(Answer::Known(self.known(store)?));
        };
        let held = trust.held(store);
        if let Held::Unusable(e) = &held {
            store.log(format!("kept catalogue: {e:#}"));
        }
        let mut good: Vec<(Vec<u8>, Catalogue)> = Vec::new();
        for answer in self.fetch(trust, timeout) {
            let checked = answer.and_then(|data| {
                let catalogue = trust.open(&data)?;
                trust.follows(&held, &data, &catalogue)?;
                Ok((data, catalogue))
            });
            match checked {
                Ok(new) => good.push(new),
                Err(e) => store.log(format!("catalogue: {e:#}")),
            }
        }
        let newest = good.iter().map(|(_, c)| c.revision).max();
        good.retain(|(_, c)| Some(c.revision) == newest);
        // Which of two is meant cannot be known, nor whether what is held was
        // stopped by one of them. So nothing is downloaded this time.
        if good.windows(2).any(|pair| pair[0].0[HEAD..] != pair[1].0[HEAD..]) {
            store.log(format!("catalogue: two different catalogues {}", newest.unwrap_or_default()));
            return Ok(Answer::Conflict);
        }
        let Some((data, catalogue)) = good.pop() else {
            // Nothing newer is known, so what was in force stays in force.
            return Ok(Answer::Known(match held {
                Held::Nothing if self.fixed.is_empty() => None,
                _ => self.known(store)?,
            }));
        };
        if !matches!(&held, Held::Valid(_, old) if old.revision == catalogue.revision) {
            match store.keep_catalogue(&data) {
                Ok(()) => store.log(format!("catalogue {}", catalogue.revision)),
                Err(e) if record => return Err(e),
                Err(e) => store.log(format!("catalogue {}: {e:#}", catalogue.revision)),
            }
        }
        Ok(Answer::Known(self.listed(trust, &catalogue)?))
    }
}
