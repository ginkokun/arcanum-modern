use super::*;
use map::instances::impact::Impact;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread::JoinHandle;

pub(super) struct Review {
    cancel: Arc<AtomicBool>,
    job: Option<JoinHandle<Result<Impact>>>,
    report: Option<Result<Impact>>,
}
impl Drop for Review {
    fn drop(&mut self) {
        self.cancel.store(true, Ordering::Relaxed);
    }
}
impl Review {
    pub fn start(editor: &Editor, edit: Instance) -> Self {
        let d = &editor.d;
        let open = editor.studio.open_maps(d);
        let (root, module, maps) = (d.root.clone(), d.module.clone(), d.maps.clone());
        let cancel = Arc::new(AtomicBool::new(false));
        let flag = cancel.clone();
        let job = std::thread::spawn(move || {
            let mut a = crate::assets::Assets::open(&root, &module)?;
            edit.impact(&mut a, &maps, open, || flag.load(Ordering::Relaxed))
        });
        Self {
            cancel,
            job: Some(job),
            report: None,
        }
    }

    pub fn show(&mut self, ctx: &Ctx, id: u32) -> Option<bool> {
        if self.job.as_ref().is_some_and(|j| j.is_finished()) {
            self.report = Some(
                self.job
                    .take()
                    .unwrap()
                    .join()
                    .unwrap_or_else(|_| Err(anyhow::anyhow!("Review interrupted"))),
            );
        }
        let mut choice = None;
        let mut open = true;
        egui::Window::new(format!("Module prototype #{id}"))
            .open(&mut open)
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_CENTER, vec2(0., 0.))
            .show(ctx, |ui| {
                ui.memory_mut(|m| m.set_modal_layer(ui.layer_id()));
                ui.set_width((ctx.screen_rect().width() - 72.).clamp(280., 530.));
                ui.label(
                    "Saving writes the module prototype immediately. Map undo cannot restore it.",
                );
                ui.separator();
                let mut ready = false;
                match &self.report {
                    None => {
                        ui.horizontal(|ui| {
                            ui.spinner();
                            ui.label("Checking maps and inventories…");
                        });
                        ctx.request_repaint_after(std::time::Duration::from_millis(100));
                    }
                    Some(Err(e)) => {
                        ui.colored_label(ui.visuals().error_fg_color, format!("{e:#}"));
                    }
                    Some(Ok(r)) => {
                        let affected: usize = r.maps.iter().map(|m| m.affected).sum();
                        let uses: usize = r.maps.iter().map(|m| m.uses).sum();
                        ui.strong(format!(
                            "{affected} of {uses} instances will change across {} maps checked",
                            r.scanned
                        ));
                        ui.label("Explicit values on individual objects are preserved.");
                        ready = !r.changes.is_empty() && r.errors.is_empty();
                        egui::ScrollArea::both()
                            .max_height((ctx.screen_rect().height() - 270.).clamp(80., 330.))
                            .show(ui, |ui| {
                                for e in &r.errors {
                                    ui.colored_label(ui.visuals().error_fg_color, e);
                                }
                                for f in &r.changes {
                                    ui.horizontal(|ui| {
                                        ui.strong(format!("{} · {}", f.field, f.name));
                                        ui.monospace(format!("{} → {}", f.before, f.after));
                                        ui.label(format!("{} inherited", f.inherited));
                                    });
                                }
                                if !r.maps.is_empty() {
                                    ui.separator();
                                    for row in &r.maps {
                                        ui.label(format!(
                                            "{}   ·   {} of {} affected",
                                            row.name, row.affected, row.uses
                                        ));
                                    }
                                }
                            });
                    }
                }
                ui.separator();
                ui.horizontal_wrapped(|ui| {
                    if ui.button("Back to editing").clicked() {
                        choice = Some(false);
                    }
                    if ui
                        .add_enabled(ready, egui::Button::new("Save module prototype"))
                        .clicked()
                    {
                        choice = Some(true);
                    }
                });
            });
        if !open || ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            choice = Some(false);
        }
        choice
    }
}
