//! Stable CLI values used by the desktop launcher, helper and older installations.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Offer {
    French,
    English,
    FrenchHotfix,
    EnglishHotfix,
}

impl Offer {
    pub fn code(self) -> u8 {
        match self {
            Self::French => 20,
            Self::English => 21,
            Self::FrenchHotfix => 22,
            Self::EnglishHotfix => 23,
        }
    }

    pub fn language(self) -> &'static str {
        match self {
            Self::French | Self::FrenchHotfix => "fr",
            Self::English | Self::EnglishHotfix => "en",
        }
    }

    pub fn hotfix(self) -> bool {
        matches!(self, Self::EnglishHotfix | Self::FrenchHotfix)
    }

    pub fn response(self, install: bool) -> Mode {
        match (self.hotfix(), install) {
            (false, true) => Mode::Install,
            (false, false) => Mode::Decline,
            (true, true) => Mode::InstallHotfix,
            (true, false) => Mode::DeclineHotfix,
        }
    }
}

impl TryFrom<i32> for Offer {
    type Error = i32;

    fn try_from(code: i32) -> Result<Self, Self::Error> {
        [
            Self::French,
            Self::English,
            Self::FrenchHotfix,
            Self::EnglishHotfix,
        ]
        .into_iter()
        .find(|offer| i32::from(offer.code()) == code)
        .ok_or(code)
    }
}

/// Answers to `Mode::Available` beside the codes of the offers. An older helper does not know
/// the question and exits with 1.
pub const INSTALLED_FRENCH: u8 = 30;
pub const INSTALLED_ENGLISH: u8 = 31;
/// The game, or the patch that is there already, is not a known one.
pub const UNKNOWN_GAME: u8 = 32;
pub const UNKNOWN_PATCH: u8 = 33;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Mode {
    Probe,
    /// Like `Probe`, whatever was refused before, and with the reason if nothing is offered.
    Available,
    Install,
    Decline,
    InstallHotfix,
    DeclineHotfix,
    Localize,
}

impl Mode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Probe => "probe",
            Self::Available => "available",
            Self::Install => "install",
            Self::Decline => "decline",
            Self::InstallHotfix => "install-hotfix",
            Self::DeclineHotfix => "decline-hotfix",
            Self::Localize => "localize",
        }
    }

    pub fn parse(name: &str) -> Option<Self> {
        [
            Self::Probe,
            Self::Available,
            Self::Install,
            Self::Decline,
            Self::InstallHotfix,
            Self::DeclineHotfix,
            Self::Localize,
        ]
        .into_iter()
        .find(|mode| mode.as_str() == name)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn legacy_protocol() {
        for (code, lang, install, decline) in [
            (20, "fr", "install", "decline"),
            (21, "en", "install", "decline"),
            (22, "fr", "install-hotfix", "decline-hotfix"),
            (23, "en", "install-hotfix", "decline-hotfix"),
        ] {
            let offer = Offer::try_from(code).unwrap();
            assert_eq!(offer.language(), lang);
            assert_eq!(Mode::parse(install), Some(offer.response(true)));
            assert_eq!(Mode::parse(decline), Some(offer.response(false)));
        }
        assert_eq!(Mode::parse("probe"), Some(Mode::Probe));
        assert_eq!(Mode::parse("localize"), Some(Mode::Localize));
        assert_eq!(Mode::parse("available"), Some(Mode::Available));
        assert!(Mode::parse("unknown").is_none());
        for code in [-1, 0, 1, 19, 24, 30, 31, 32, 33, 276] {
            assert!(Offer::try_from(code).is_err());
        }
    }
}
