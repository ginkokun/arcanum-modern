//! Desktop workspace for standalone files, game resources and projects.
use crate::{assets::Assets, compiler, native, operations::*};
use anyhow::{bail, ensure, Context, Result};
use eframe::egui::{self, Key, Modifiers, Ui};
use rfd::{FileDialog, MessageButtons, MessageDialog, MessageDialogResult};
use std::{
    collections::BTreeMap,
    fs,
    io::Write,
    path::{Path, PathBuf},
};
mod document;
mod editor;
mod files;
pub(crate) use files::resources;
mod links;
mod structured;
use worlded_renaissance_v2::scripts::structured::{dialogue_target, DialogueTarget, Line};
use worlded_renaissance_v2::scripts::{Inbox, Navigation};
#[cfg(test)]
mod tests;
use document::{file_name, suffix, Body, Document};

/// Stage beside the destination, then replace it with a single rename.
pub fn write_file(path: &Path, bytes: &[u8]) -> Result<()> {
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let mut tmp = tempfile::NamedTempFile::new_in(parent)?;
    tmp.write_all(bytes)?;
    tmp.as_file().sync_all()?;
    tmp.persist(path).map_err(|e| e.error)?;
    Ok(())
}

pub fn run(
    path: Option<PathBuf>,
    game: Option<PathBuf>,
    module: &str,
    open: Option<Navigation>,
) -> Result<()> {
    if let Some(request) = &open {
        let root = game
            .as_deref()
            .context("Specify --game for a resource number")?;
        if std::env::var_os("SCREDITOR_SCREENSHOT").is_none()
            && Inbox::new(root, module)
                .and_then(|i| i.forward(request))
                .unwrap_or(false)
        {
            return Ok(());
        }
    }
    let mut app = Editor {
        screenshot: std::env::var_os("SCREDITOR_SCREENSHOT")
            .filter(|s| !s.is_empty())
            .map(PathBuf::from),
        ..Default::default()
    };
    if let Some(game) = game {
        app.install(&game, module)?;
    }
    if let Some(path) = path {
        if path.is_dir() {
            app.project(&path)?;
        } else {
            app.open_file(&path)?;
        }
    }
    if let Some(msg) = open {
        app.navigate(msg)?;
    }
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1240.0, 820.0])
            .with_min_inner_size([780.0, 520.0]),
        ..Default::default()
    };
    eframe::run_native(
        "ScrEditor Renaissance",
        options,
        Box::new(move |cc| {
            cc.egui_ctx.set_visuals(egui::Visuals::light());
            Ok(Box::new(app))
        }),
    )
    .map_err(|e| anyhow::anyhow!("{e}"))
}

#[derive(Default)]
struct Library {
    files: Vec<PathBuf>,
    resources: Vec<String>,
    modules: Vec<String>,
    search: String,
    project_only: bool,
    game_only: bool,
}

#[derive(Default)]
struct Editor {
    inbox: Option<Inbox>,
    usages: links::Usages,
    last_poll: Option<std::time::Instant>,
    serial: usize,
    active: usize,
    docs: Vec<Document>,
    status: String,
    game: Option<PathBuf>,
    module: String,
    root: Option<PathBuf>,
    assets: Option<Assets>,
    library: Library,
    labels: editor::Labels,
    screenshot: Option<PathBuf>,
}

#[derive(Clone, Copy)]
enum Cmd {
    New(&'static str),
    Open,
    Project,
    Install,
    Save,
    SaveAs,
    Export,
    Build,
    Validate,
    Close(usize),
    Complete,
    Follow(DialogueTarget),
}

impl Editor {
    fn action(&mut self, cmd: Cmd) -> Result<()> {
        match cmd {
            Cmd::New(ext) => self.new_doc(ext)?,
            Cmd::Open => {
                if let Some(path) = FileDialog::new()
                    .add_filter("Scripts and dialogues", &["scr", "dlg", "wscript", "wdlg"])
                    .pick_file()
                {
                    self.open_file(&path)?;
                }
            }
            Cmd::Project => {
                if let Some(path) = FileDialog::new().pick_folder() {
                    self.project(&path)?;
                }
            }
            Cmd::Install => {
                if let Some(path) = FileDialog::new().pick_folder() {
                    self.install(&path, "Arcanum")?;
                }
            }
            Cmd::Save | Cmd::SaveAs | Cmd::Export => {
                self.save(cmd)?;
            }
            Cmd::Build => {
                let root = self
                    .root
                    .as_deref()
                    .context("Open a project folder first")?;
                ensure!(
                    !self
                        .docs
                        .iter()
                        .any(|d| d.dirty && d.path.as_ref().is_some_and(|p| p.starts_with(root))),
                    "Save project changes before building"
                );
                if let Some(path) = FileDialog::new()
                    .set_title("Select an empty export folder")
                    .pick_folder()
                {
                    let n = crate::project::export(root, &path)?;
                    self.status = format!("{n} resources built in {}", path.display());
                }
            }
            Cmd::Validate => self.validate()?,
            Cmd::Close(i) => {
                if self.allow_close(i)? {
                    self.docs.remove(i);
                    self.active = self
                        .active
                        .saturating_sub(usize::from(i < self.active))
                        .min(self.docs.len().saturating_sub(1));
                }
            }
            Cmd::Follow(target) => self.follow_dialogue(target)?,
            Cmd::Complete => {
                if let Some(d) = self.docs.get_mut(self.active) {
                    if d.draft.is_some() || matches!(d.body, Body::Source(_)) {
                        d.completion = Some(String::new());
                    }
                }
            }
        }
        Ok(())
    }

    fn allow_close(&mut self, index: usize) -> Result<bool> {
        let doc = &self.docs[index];
        if !doc.dirty {
            return Ok(true);
        }
        match MessageDialog::new()
            .set_title("Unsaved changes")
            .set_description(format!("Save changes to {} before closing?", doc.name))
            .set_buttons(MessageButtons::YesNoCancel)
            .show()
        {
            MessageDialogResult::Yes => {
                self.active = index;
                self.save(Cmd::Save)
            }
            MessageDialogResult::No => Ok(true),
            _ => Ok(false),
        }
    }

    fn frame(&mut self, ctx: &egui::Context) -> Result<()> {
        let mut action = None;
        let has = !self.docs.is_empty();
        let shortcuts = [
            (Modifiers::COMMAND, Key::N, Cmd::New("wscript")),
            (Modifiers::COMMAND, Key::O, Cmd::Open),
            (Modifiers::COMMAND | Modifiers::SHIFT, Key::S, Cmd::SaveAs),
            (Modifiers::COMMAND, Key::S, Cmd::Save),
            (Modifiers::COMMAND, Key::W, Cmd::Close(self.active)),
            (Modifiers::COMMAND, Key::F7, Cmd::Build),
            (Modifiers::NONE, Key::F7, Cmd::Validate),
            (Modifiers::COMMAND, Key::Space, Cmd::Complete),
        ];
        for (m, k, c) in shortcuts {
            if ctx.input_mut(|i| i.consume_key(m, k))
                && (has || matches!(c, Cmd::New(_) | Cmd::Open | Cmd::Build))
            {
                action = Some(c);
                break;
            }
        }
        egui::TopBottomPanel::top("commands").show(ctx, |ui| {
            egui::menu::bar(ui, |ui| {
                ui.menu_button("File", |ui| {
                    for (text, cmd) in [
                        ("New structured script    Ctrl+N", Cmd::New("wscript")),
                        ("New native script", Cmd::New("scr")),
                        ("New dialogue", Cmd::New("wdlg")),
                        ("Open file…    Ctrl+O", Cmd::Open),
                        ("Open project folder…", Cmd::Project),
                        ("Select game folder…", Cmd::Install),
                        ("Save    Ctrl+S", Cmd::Save),
                        ("Save as…    Ctrl+Shift+S", Cmd::SaveAs),
                        ("Export game resource…", Cmd::Export),
                        ("Close tab    Ctrl+W", Cmd::Close(self.active)),
                    ] {
                        let enabled = has
                            || matches!(cmd, Cmd::New(_) | Cmd::Open | Cmd::Project | Cmd::Install);
                        if ui.add_enabled(enabled, egui::Button::new(text)).clicked() {
                            action = Some(cmd);
                            ui.close_menu();
                        }
                    }
                });
                ui.separator();
                for (title, c) in [
                    ("Open…", Cmd::Open),
                    ("Save", Cmd::Save),
                    ("Compile / validate   F7", Cmd::Validate),
                    ("Export…", Cmd::Export),
                    ("Build project…   Ctrl+F7", Cmd::Build),
                ] {
                    let on = match c {
                        Cmd::Open => true,
                        Cmd::Build => self.root.is_some(),
                        _ => has,
                    };
                    if ui.add_enabled(on, egui::Button::new(title)).clicked() {
                        action = Some(c);
                    }
                }
                self.usage_button(ui);
            });
        });
        egui::TopBottomPanel::bottom("status").show(ctx, |ui| {
            egui::ScrollArea::vertical()
                .max_height(90.0)
                .show(ui, |ui| {
                    ui.label(if self.status.is_empty() {
                        "Ready"
                    } else {
                        &self.status
                    });
                });
        });
        self.usage_panel(ctx);
        egui::SidePanel::left("scripts")
            .default_width(260.0)
            .width_range(180.0..=540.0)
            .show(ctx, |ui| self.library_ui(ui, &mut action))
            .inner?;
        egui::CentralPanel::default()
            .show(ctx, |ui| -> Result<()> {
                if self.docs.is_empty() {
                    ui.vertical_centered(|ui| {
                        ui.add_space(ui.available_height() * 0.22);
                        ui.heading("ScrEditor Renaissance");
                        ui.add_space(16.0);
                        for (text, cmd) in [
                            ("New structured script", Cmd::New("wscript")),
                            ("New native script", Cmd::New("scr")),
                            ("New dialogue", Cmd::New("wdlg")),
                            ("Open file…", Cmd::Open),
                            ("Open project…", Cmd::Project),
                        ] {
                            if ui
                                .add_sized([210.0, 28.0], egui::Button::new(text))
                                .clicked()
                            {
                                action = Some(cmd);
                            }
                            ui.add_space(3.0);
                        }
                    });
                    return Ok(());
                }
                egui::ScrollArea::horizontal()
                    .id_salt("tabs")
                    .show(ui, |ui| {
                        ui.horizontal(|ui| {
                            for (i, doc) in self.docs.iter().enumerate() {
                                let text =
                                    format!("{}{}", doc.name, if doc.dirty { " *" } else { "" });
                                if ui.selectable_label(i == self.active, text).clicked() {
                                    self.active = i;
                                }
                                if ui.small_button("×").on_hover_text("Close tab").clicked() {
                                    action = Some(Cmd::Close(i));
                                }
                                ui.separator();
                            }
                        });
                    });
                ui.separator();
                let doc = &mut self.docs[self.active];
                ui.push_id(doc.id, |ui| doc.display(ui, &self.labels, &mut self.status))
                    .inner?;
                if let Some(target) = doc.follow.take() {
                    action = Some(Cmd::Follow(target));
                }
                Ok::<_, anyhow::Error>(())
            })
            .inner?;
        if let Some(cmd) = action {
            self.action(cmd)?;
            ctx.request_repaint();
        }
        Ok(())
    }
}

impl eframe::App for Editor {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if ctx.input(|i| i.viewport().close_requested()) {
            for index in 0..self.docs.len() {
                match self.allow_close(index) {
                    Ok(true) => continue,
                    Ok(false) => {}
                    Err(e) => self.status = format!("{e:#}"),
                }
                ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
                break;
            }
        }
        self.poll_links(ctx);
        if let Err(e) = self.frame(ctx) {
            self.status = format!("{e:#}");
            ctx.request_repaint();
        }
        if let Some(path) = &self.screenshot {
            if let Some(image) = ctx.input(|i| {
                i.events.iter().find_map(|e| match e {
                    egui::Event::Screenshot { image, .. } => Some(image.clone()),
                    _ => None,
                })
            }) {
                if let Err(error) = save_capture(path, &image) {
                    eprintln!("{}: {error:#}", path.display());
                }
                self.screenshot = None;
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            } else {
                // Allow the initial font atlas and both panels to settle.
                if ctx.cumulative_pass_nr() >= 3 {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
                }
                ctx.request_repaint();
            }
        }
    }
}

fn save_capture(path: &Path, image: &egui::ColorImage) -> Result<()> {
    let format = match suffix(path).as_str() {
        "bmp" => image::ImageFormat::Bmp,
        "png" => image::ImageFormat::Png,
        _ => bail!("Choose a .png or .bmp capture"),
    };
    let size = image.size;
    let pixels = image
        .pixels
        .iter()
        .flat_map(|p| p.to_srgba_unmultiplied())
        .collect();
    let rgba = image::RgbaImage::from_raw(size[0].try_into()?, size[1].try_into()?, pixels)
        .context("Invalid screenshot dimensions")?;
    let mut data = std::io::Cursor::new(Vec::new());
    rgba.write_to(&mut data, format)?;
    write_file(path, data.get_ref())
}
