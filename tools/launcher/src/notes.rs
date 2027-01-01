//! Convert published Markdown to plain UTF-8 plus display ranges. The SDL
//! renderer never interprets HTML or downloads images. It can name one of `links`, which the
//! launcher then opens in the browser.
use crate::update::Release;
use pulldown_cmark::{Event, Options, Parser, Tag, TagEnd, TextMergeStream};
use std::fmt::Write;
use url::Url;

// Keep in sync with NoteStyle in the SDL renderer.
const STRONG: u8 = 1;
const ITALIC: u8 = 2;
const HEADING: u8 = 4;
const CODE: u8 = 8;
const LINK: u8 = 16;
const STRIKE: u8 = 32;
const VERSION: u8 = 64;

const SECURE: &str = "https://";
/// As in the SDL renderer.
const LINK_LIMIT: usize = 256;

/// The part of the text that opens an address, in UTF-8 bytes.
#[derive(Debug, PartialEq)]
pub struct Link {
    pub start: usize,
    pub end: usize,
    pub url: String,
}

/// Only what the player can read there: HTTPS, and the host as it is written.
fn address(written: &str) -> Option<String> {
    let host = written.strip_prefix(SECURE)?.to_ascii_lowercase();
    let url = Url::parse(written).ok()?;
    let plain = !written.contains(|c: char| c.is_control() || c.is_whitespace());
    let own = url.username().is_empty() && url.password().is_none() && host.starts_with(url.host_str()?);
    (plain && own && url.as_str().len() <= 2000).then(|| url.into())
}

/// The length of an address that stands alone in a sentence, without what ends the sentence.
fn bare_length(text: &str) -> usize {
    let end = text.find(|c: char| !c.is_ascii_graphic() || "<>\"`".contains(c)).unwrap_or(text.len());
    let mut address = &text[..end];
    while let Some(last) = address.chars().next_back() {
        let opened = address.matches('(').count() >= address.matches(')').count();
        if !"?!.,:;*_~'".contains(last) && (last != ')' || opened) {
            break;
        }
        address = &address[..address.len() - 1];
    }
    address.len()
}

#[derive(Default, Debug, PartialEq)]
pub struct Notes {
    pub text: String,
    // Optional header extension. Offsets refer to UTF-8 bytes in the last
    // field, so older renderers can still display the plain text.
    pub styles: String,
    pub links: Vec<Link>,
}

impl Notes {
    fn link(&mut self, start: usize, written: &str) {
        let end = self.text.len();
        if let (Some(url), true) = (address(written), end > start && self.links.len() < LINK_LIMIT) {
            self.links.push(Link { start, end, url });
        }
    }

    /// Text with addresses in it.
    fn prose(&mut self, mut text: &str, style: u8) {
        let mut from = 0;
        while let Some(at) = text[from..].find(SECURE).map(|at| at + from) {
            let length = bare_length(&text[at..]);
            from = at + length.max(SECURE.len());
            let begins = !text[..at].ends_with(|c: char| c.is_ascii_alphanumeric());
            if begins && address(&text[at..at + length]).is_some() {
                self.push(&text[..at], style);
                let start = self.text.len();
                self.push(&text[at..from], style | LINK);
                self.link(start, &text[at..from]);
                text = &text[from..];
                from = 0;
            }
        }
        self.push(text, style);
    }

    fn push(&mut self, value: &str, style: u8) {
        let start = self.text.len();
        self.text.extend(
            value
                .chars()
                .filter(|c| !c.is_control() || *c == '\n' || *c == '\t'),
        );
        let end = start + self.text[start..].trim_end_matches('\n').len();
        if style != 0 && end > start && self.styles.len() < 256 * 1024 {
            if self.styles.is_empty() {
                self.styles.push_str("|md1:");
            }
            write!(self.styles, "{start},{end},{style};").unwrap();
        }
    }

    fn line(&mut self) {
        if !self.text.is_empty() && !self.text.ends_with('\n') {
            self.text.push('\n');
        }
    }

    fn markdown(&mut self, raw: &str) {
        let mut style = 0;
        let mut stack = Vec::new();
        let mut lists = Vec::new();
        let mut link = None;
        let mut paragraph = false;
        let options = Options::ENABLE_STRIKETHROUGH | Options::ENABLE_TASKLISTS;
        for event in TextMergeStream::new(Parser::new_ext(raw, options)) {
            if paragraph && !matches!(event, Event::End(_)) {
                if lists.is_empty() && !self.text.ends_with("\n\n") {
                    self.text.push('\n');
                }
                paragraph = false;
            }
            match event {
                Event::Start(tag) => {
                    stack.push(style);
                    match tag {
                        Tag::Heading { .. } => style |= HEADING | STRONG,
                        Tag::Strong => style |= STRONG,
                        Tag::Emphasis | Tag::BlockQuote(_) => style |= ITALIC,
                        Tag::Strikethrough => style |= STRIKE,
                        Tag::CodeBlock(_) => style |= CODE,
                        Tag::List(start) => {
                            self.line();
                            lists.push(start);
                        }
                        Tag::Item => {
                            self.line();
                            self.text
                                .push_str(&"   ".repeat(lists.len().saturating_sub(1).min(8)));
                            if let Some(Some(n)) = lists.last_mut() {
                                self.push(&format!("{n}. "), STRONG);
                                *n = n.saturating_add(1);
                            } else {
                                self.push("• ", STRONG);
                            }
                        }
                        Tag::Link { dest_url, .. } => {
                            link = Some((self.text.len(), dest_url));
                            style |= LINK;
                        }
                        _ => {}
                    }
                }
                Event::End(tag) => {
                    style = stack.pop().unwrap_or_default();
                    match tag {
                        TagEnd::Link => {
                            if let Some((start, url)) = link.take() {
                                if !url.is_empty() && &self.text[start..] != url.as_ref() {
                                    self.push(&format!(" ({url})"), LINK);
                                }
                                self.link(start, &url);
                            }
                        }
                        TagEnd::List(_) => {
                            lists.pop();
                            paragraph = true;
                        }
                        TagEnd::Item => self.line(),
                        TagEnd::Paragraph | TagEnd::CodeBlock | TagEnd::Heading(_) => {
                            self.line();
                            paragraph = true;
                        }
                        _ => {}
                    }
                }
                Event::Text(s) if style & (LINK | CODE) == 0 => self.prose(&s, style),
                Event::Text(s) => self.push(&s, style),
                Event::Code(s) => self.push(&s, style | CODE),
                Event::SoftBreak | Event::HardBreak => self.text.push('\n'),
                Event::Rule => self.push("————————————————\n", VERSION),
                Event::TaskListMarker(done) => self.push(if done { "[x] " } else { "[ ] " }, CODE),
                _ => {}
            }
        }
        // Remove the synthetic paragraph terminator, keeping code ranges valid.
        if self.text.ends_with('\n') {
            self.text.pop();
        }
    }
}

pub fn release_text(raw: &str) -> Notes {
    let mut notes = Notes::default();
    notes.markdown(raw);
    notes
}

pub fn history_text(items: &[Release]) -> Notes {
    let mut notes = Notes::default();
    for item in items {
        if !notes.text.is_empty() {
            notes.text.push_str("\n\n");
        }
        notes.push(&item.tag_name, VERSION | STRONG);
        let body = item.body.trim();
        if body.is_empty() {
            continue;
        }
        let compact = !body.contains('\n') && body.chars().count() <= 80 && !body.starts_with('#');
        notes.text.push_str(if compact { " · " } else { "\n" });
        notes.markdown(body);
    }
    notes
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inline_styles_are_utf8_byte_ranges() {
        let n = release_text("## Élan\n\n- **A *B*** and `C`\n- ~~old~~");
        assert_eq!(n.text, "Élan\n\n• A B and C\n• old");
        assert_eq!(
            n.styles,
            "|md1:0,5,5;7,11,1;11,13,1;13,14,3;19,20,8;21,25,1;25,28,32;"
        );
    }

    #[test]
    fn lists_links_and_code_are_inert() {
        let n =
            release_text("3. [Link](https://example.org)\r\n4. **Next**\n\n```\n**literal**\n```");
        assert_eq!(
            n.text,
            "3. Link (https://example.org)\n4. Next\n\n**literal**"
        );
        assert!(!n.styles.contains(['\n', '\t']));
        assert_eq!(
            release_text("<https://example.org>").text,
            "https://example.org"
        );
        assert_eq!(release_text("![alt](remote.png)").text, "alt");
    }

    /// The words of each link, and where it leads.
    fn links(raw: &str) -> Vec<(String, String)> {
        let notes = release_text(raw);
        notes.links.iter().map(|l| (notes.text[l.start..l.end].into(), l.url.clone())).collect()
    }

    #[test]
    fn links_open_what_is_written_there() {
        for (raw, words, url) in [
            ("Élan: [the **new** WorldED](https://example.org/a)!", "the new WorldED (https://example.org/a)", "https://example.org/a"),
            ("[two\nlines](https://example.org/a)", "two\nlines (https://example.org/a)", "https://example.org/a"),
            ("<https://example.org/a>", "https://example.org/a", "https://example.org/a"),
            ("See https://example.org/a_b_c?d=1&e=2#f.", "https://example.org/a_b_c?d=1&e=2#f", "https://example.org/a_b_c?d=1&e=2#f"),
            ("(https://example.org/a_(b)), then", "https://example.org/a_(b)", "https://example.org/a_(b)"),
            ("**https://example.org/a**", "https://example.org/a", "https://example.org/a"),
            ("新版はhttps://example.org/a。", "https://example.org/a", "https://example.org/a"),
            ("[wiki](https://Example.org/Арканум)", "wiki (https://Example.org/Арканум)", "https://example.org/%D0%90%D1%80%D0%BA%D0%B0%D0%BD%D1%83%D0%BC"),
            ("[![badge](a.png)](https://example.org/a)", "badge (https://example.org/a)", "https://example.org/a"),
        ] {
            assert_eq!(links(raw), [(words.to_owned(), url.to_owned())], "{raw}");
        }
        let two = "https://example.org/a https://example.org/b\n\n- https://example.org/c";
        assert_eq!(links(two).iter().map(|l| &*l.0).collect::<String>().matches("https://").count(), 3);
        assert_eq!(release_text("A https://example.org/a.").styles, "|md1:2,23,16;");
        // The ranges are those of all releases together.
        let releases = ["v2", "v1"].map(|tag| Release::preview(tag, "é [a](https://example.org/a)".into()));
        let notes = history_text(&releases);
        assert_eq!(notes.links.len(), 2);
        assert!(notes.links.iter().all(|l| &notes.text[l.start..l.end] == "a (https://example.org/a)"));
        assert_eq!(release_text(&"https://example.org/a ".repeat(300)).links.len(), LINK_LIMIT);
    }

    #[test]
    fn everything_else_stays_text() {
        for raw in [
            "[a](http://example.org)", "http://example.org", "[a](HTTPS://example.org)", "[a](//example.org)", "[a](file:///C:/a.exe)",
            "[a](javascript:alert(1))", "[a](ms-settings:about)", "[a](steam://run/1)", "[a](mailto:a@example.org)", "[a](/releases)", "[a]()",
            // Not the host that it seems to be.
            "[a](https://github.com@example.org)", "[a](https://a:b@example.org/)", "https://github.com@example.org/",
            "[a](https:///example.org)", "[a](https://\\example.org)", "[a](https://еxample.org/)", "[a](https://1/)",
            "[a](https://)", "https://", "https://.", "xhttps://example.org", "![a](https://example.org/a.png)",
            "<a href=\"https://example.org\">a</a>", "`https://example.org`", "```\nhttps://example.org\n```",
            "[a](<https://example.org/a b>)", "[a](https://example.org/&#10;b)",
        ] {
            assert!(links(raw).is_empty(), "{raw}");
        }
        assert!(links(&format!("https://example.org/{}", "a".repeat(2000))).is_empty());
        assert_eq!(release_text("xhttps://example.org, `https://a.b`").text, "xhttps://example.org, https://a.b");
    }
}
