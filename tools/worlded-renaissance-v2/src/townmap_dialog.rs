//! Dialog 138, control 1077. The worker temporarily owns the asset handles
//! and the active map, including unsaved edits needed for a sector export.
use super::*;
use crate::assets::Assets;
use std::{
    sync::{mpsc, Arc, Mutex},
    thread,
    time::Duration,
};

type Inputs = (Assets, Option<map::Map>);
type Output = (Inputs, Result<usize>);
#[derive(Default)]
struct Progress {
    name: String,
    index: usize,
    count: usize,
    written: bool,
}
pub(super) struct Export {
    pub(super) background: egui::layers::PaintList,
    worker: thread::JoinHandle<Output>,
    progress: Arc<Mutex<Progress>>,
}

impl Editor {
    pub(super) fn start_townmaps(&mut self, sector: Option<Tile>, overwrite: bool) -> Result<()> {
        ensure!(
            !self.d.campaign() && self.exporting.is_none(),
            "Cannot generate townmaps"
        );
        let d = &mut self.d;
        let dir = d.root.join("modules").join(&d.module);
        let view = d.view.clone();
        let progress = Arc::new(Mutex::new(Progress::default()));
        let current = progress.clone();
        let (send, recv) = mpsc::channel::<Inputs>();
        let worker = thread::Builder::new()
            .name("townmaps".into())
            .spawn(move || {
                let mut input = recv.recv().expect("map transfer");
                let report = |name: &str, index: usize, count: usize| {
                    let mut p = current.lock().unwrap_or_else(|e| e.into_inner());
                    if p.name != name {
                        name.clone_into(&mut p.name);
                    }
                    p.index = index;
                    p.count = count;
                    p.written |= index == count;
                };
                let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                    let (a, map) = &mut input;
                    if let Some((x, y)) = sector {
                        map::townmaps::generate_one(
                            map.as_mut().context("No map")?,
                            a,
                            &dir,
                            x,
                            y,
                            &view,
                            report,
                        )?;
                        Ok(1)
                    } else {
                        map::townmaps::generate(a, &dir, overwrite, report)
                    }
                }))
                .unwrap_or_else(|_| Err(anyhow::anyhow!("Townmap generation interrupted")));
                (input, result)
            })?;
        // Never take the live map until thread creation has succeeded.
        if let Err(e) = send.send((std::mem::take(&mut d.assets), d.map.take())) {
            (d.assets, d.map) = e.0;
            anyhow::bail!("Townmap worker did not start");
        }
        self.status.clear();
        self.exporting = Some(Export {
            worker,
            progress,
            background: Default::default(),
        });
        Ok(())
    }

    pub(super) fn poll_townmaps(&mut self, ctx: &Ctx) -> bool {
        let Some(job) = self.exporting.as_ref() else {
            return false;
        };
        if ctx.input(|i| i.viewport().close_requested()) {
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
        }
        if job.worker.is_finished() {
            let job = self.exporting.take().unwrap();
            let ((assets, map), result) = job.worker.join().expect("townmap worker");
            self.d.assets = assets;
            self.d.map = map;
            self.d.pending_pack |= job
                .progress
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .written;
            if let Err(e) = result {
                self.status = format!("{e:#}");
            }
            self.dirty = true;
            ctx.request_repaint();
            return true;
        }
        // Replay the editor behind the modal without dispatching tools or
        // asking the worker for the live map during an export.
        ctx.graphics_mut(|g| {
            g.entry(egui::LayerId::background())
                .clone_from(&job.background)
        });
        let (name, index, count) = {
            let p = job.progress.lock().unwrap_or_else(|e| e.into_inner());
            (p.name.clone(), p.index, p.count)
        };
        let format = map::townmaps::progress_text(&self.controls.data, index, count);
        egui::Window::new("Townmaps")
            .title_bar(false)
            .resizable(false)
            .frame(widgets::dialog_frame(ctx))
            .anchor(egui::Align2::CENTER_CENTER, vec2(0., 0.))
            .show(ctx, |ui| {
                widgets::dialog_caption(ui, &name, 300., None);
                let o = ui.cursor().min;
                ui.set_min_size(vec2(300., 85.));
                widgets::wrapped_text(ui, widgets::rect(o, 14, 10, 272, 66), &format);
            });
        ctx.request_repaint_after(Duration::from_millis(32));
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn townmap_worker_returns_unsaved_map_on_success_and_error() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let dir = temp.path().join("modules/Fixture");
        std::fs::create_dir_all(dir.join("rules"))?;
        std::fs::write(dir.join("rules/townmap.mes"), b"{2}{City}")?;
        std::fs::create_dir_all(dir.join("terrain"))?;
        std::fs::write(dir.join("terrain/terrain.mes"), b"{0}{grass}")?;
        let mut d = Document::open(temp.path(), "Fixture")?;
        d.blank()?;
        d.map.as_mut().unwrap().set_sector_properties(
            &mut d.assets,
            65,
            65,
            map::SectorProperties {
                townmap: 2,
                ..Default::default()
            },
        )?;
        let mut editor = Editor::new(d, vec![]);
        let ctx = Ctx::default();
        for point in [(1, 1), (65, 65)] {
            editor.start_townmaps(Some(point), true)?;
            assert!(editor.start_townmaps(None, true).is_err());
            let start = std::time::Instant::now();
            while editor.exporting.is_some() {
                let _ = ctx.run(Default::default(), |ctx| {
                    editor.poll_townmaps(ctx);
                });
                ensure!(start.elapsed().as_secs() < 60, "worker timeout");
                thread::sleep(Duration::from_millis(5));
            }
            assert!(editor.d.map.as_ref().unwrap().dirty());
            assert!(editor.d.assets.contains("rules/townmap.mes"));
            assert_eq!(
                editor.status.is_empty(),
                point == (65, 65),
                "{}",
                editor.status
            );
            assert_eq!(editor.d.pending_pack, point == (65, 65));
        }
        assert!(dir.join("townmap/City/City.tmi").is_file());
        Ok(())
    }
}
