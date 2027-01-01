use super::*;
use crate::native::{self, NativeDialogue, Script, ScriptInfo};

pub(super) enum Body {
    Source(String),
    Native,
    Dialogue(NativeDialogue),
}

pub(super) struct Document {
    pub id: usize,
    pub name: String,
    pub path: Option<PathBuf>,
    pub origin: Option<String>,
    pub body: Body,
    pub script: Script,
    pub dirty: bool,
    pub row: usize,
    pub part: usize,
    pub props: Option<ScriptInfo>,
    pub listing: Option<String>,
    pub structured: Option<Vec<Line>>,
    pub draft: Option<String>,
    pub original: Option<Vec<u8>>,
    pub revision: usize,
    pub reveal: bool,
    pub follow: Option<DialogueTarget>,
    pub filter: String,
    pub completion: Option<String>,
    pub preview: Option<usize>,
    pub cursor: usize,
    pub undo: Vec<Script>,
    pub redo: Vec<Script>,
}

pub(super) fn suffix(path: &Path) -> String {
    path.extension()
        .unwrap_or_default()
        .to_string_lossy()
        .to_ascii_lowercase()
}

pub(super) fn file_name(path: &Path) -> String {
    path.file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .into_owned()
}

impl Document {
    pub fn from_bytes(id: usize, path: &Path, bytes: &[u8], header: Option<&[u8]>) -> Result<Self> {
        let empty = native::empty_script();
        let (body, script) = match suffix(path).as_str() {
            "scr" => (Body::Native, Script::parse(bytes)?),
            "wscript" => {
                let source = std::str::from_utf8(bytes)?
                    .trim_start_matches('\u{feff}')
                    .to_owned();
                (
                    Body::Source(source),
                    Script::parse(header.unwrap_or(&empty))?,
                )
            }
            "dlg" | "wdlg" => {
                let dlg = if suffix(path) == "wdlg" {
                    let mut dlg = NativeDialogue::parse(&[])?;
                    dlg.lines = native::read_dialogue_source(bytes)?;
                    dlg
                } else {
                    NativeDialogue::parse(bytes)?
                };
                (Body::Dialogue(dlg), Script::parse(&empty)?)
            }
            _ => bail!("Select an SCR, DLG, WSCRIPT or WDLG file"),
        };
        Ok(Self {
            id,
            name: file_name(path),
            path: None,
            origin: None,
            body,
            script,
            dirty: false,
            row: 0,
            part: 1,
            props: None,
            listing: None,
            structured: None,
            draft: None,
            original: (suffix(path) == "scr").then(|| bytes.to_vec()),
            revision: 0,
            reveal: false,
            follow: None,
            filter: String::new(),
            completion: None,
            preview: None,
            cursor: 0,
            undo: Vec::new(),
            redo: Vec::new(),
        })
    }

    pub fn stem(&self) -> String {
        Path::new(&self.name)
            .file_stem()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned()
    }

    pub fn edit(&mut self, next: Script) {
        if self.script == next {
            return;
        }
        self.undo.push(std::mem::replace(&mut self.script, next));
        if self.undo.len() > 100 {
            self.undo.remove(0);
        }
        self.redo.clear();
        self.mark();
    }

    pub fn mark(&mut self) {
        self.listing = None;
        if self.draft.is_none() {
            self.structured = None;
        }
        self.row = self.row.min(self.script.rows.len().saturating_sub(1));
        self.dirty = true;
    }

    pub fn history(&mut self, redo: bool) {
        let (from, to) = if redo {
            (&mut self.redo, &mut self.undo)
        } else {
            (&mut self.undo, &mut self.redo)
        };
        if let Some(script) = from.pop() {
            to.push(std::mem::replace(&mut self.script, script));
            self.mark();
        }
    }

    pub fn script_bytes(&self) -> Result<Vec<u8>> {
        match &self.body {
            Body::Source(text) => Ok(compiler::compile(text, &self.script.header)?.bytes),
            Body::Native if self.draft.is_some() => self.compiled_edit()?.script.bytes(),
            Body::Native => self.script.bytes(),
            _ => bail!("Not a script"),
        }
    }
}

impl Editor {
    pub fn companion_labels(&self, doc: &Document) -> Result<BTreeMap<String, usize>> {
        let stem = doc.stem();
        for other in &self.docs {
            if let Body::Source(source) = &other.body {
                if other.stem().eq_ignore_ascii_case(&stem) {
                    return Ok(compiler::compile(source, &other.script.header)?.labels);
                }
            }
        }
        let mut candidates = Vec::new();
        if let Some(path) = &doc.path {
            candidates.push(path.with_extension("wscript"));
        }
        if let Some(root) = &self.root {
            candidates.push(root.join("script-sources").join(format!("{stem}.wscript")));
            candidates.push(root.join(format!("{stem}.wscript")));
        }
        if let Some(path) = candidates.into_iter().find(|p| p.is_file()) {
            let text = fs::read_to_string(path)?;
            return Ok(compiler::compile(&text, &native::empty_script())?.labels);
        }
        Ok(BTreeMap::new())
    }

    pub fn resolved(&self, doc: &Document, dlg: &NativeDialogue) -> Result<native::Dialogue> {
        let mut lines = dlg.lines.clone();
        if lines.iter().any(|r| r[5].trim().starts_with('@')) {
            lines = native::resolve_dialogue(lines, &self.companion_labels(doc)?)?;
        }
        Ok(lines)
    }

    pub fn open_file(&mut self, path: &Path) -> Result<()> {
        let path = path.canonicalize()?;
        if let Some(i) = self
            .docs
            .iter()
            .position(|d| d.path.as_ref() == Some(&path))
        {
            self.active = i;
            return Ok(());
        }
        let header = if suffix(&path) == "wscript" {
            let companion = path.with_extension("scr");
            let mut candidates = vec![companion.clone()];
            if let Some(root) = &self.root {
                candidates.push(root.join("exports/scr").join(file_name(&companion)));
            }
            candidates
                .into_iter()
                .find(|p| p.is_file())
                .map(fs::read)
                .transpose()?
        } else {
            None
        };
        let mut doc =
            Document::from_bytes(self.serial, &path, &fs::read(&path)?, header.as_deref())?;
        doc.path = Some(path);
        self.push(doc);
        Ok(())
    }

    pub fn open_resource(&mut self, path: &str) -> Result<()> {
        let origin = format!(
            "{} / {} / {path}",
            self.game.as_deref().unwrap_or(Path::new("")).display(),
            self.module
        );
        if let Some(i) = self
            .docs
            .iter()
            .position(|d| d.origin.as_ref() == Some(&origin))
        {
            self.active = i;
            return Ok(());
        }
        let bytes = self
            .assets
            .as_mut()
            .context("Select a game folder first")?
            .read(path)?;
        let mut doc = Document::from_bytes(self.serial, Path::new(path), &bytes, None)?;
        doc.origin = Some(origin);
        self.push(doc);
        Ok(())
    }

    pub fn push(&mut self, doc: Document) {
        self.serial += 1;
        self.active = self.docs.len();
        self.status = doc.origin.clone().unwrap_or_else(|| doc.name.clone());
        self.docs.push(doc);
    }

    pub fn new_doc(&mut self, ext: &str) -> Result<()> {
        let bytes = match ext {
            "scr" => native::empty_script(),
            "wscript" => b"return;\n".to_vec(),
            _ => native::dialogue_source(&vec![["1", "", "", "", "", "0", ""].map(String::from)])?,
        };
        let mut doc = Document::from_bytes(
            self.serial,
            Path::new(&format!("untitled-{}.{ext}", self.serial)),
            &bytes,
            None,
        )?;
        doc.dirty = true;
        self.push(doc);
        Ok(())
    }
}
