//! Small vector icons drawn at the active UI scale on all three platforms.
use super::*;
use egui::{Button, Pos2, Response, Stroke};

#[derive(Clone, Copy)]
pub(super) enum Icon {
    Save,
    Export,
    Undo,
    Redo,
    Select,
    Ground,
    Build,
    Tree,
    Chest,
    Actor,
    Light,
    Script,
    Erase,
    Plan,
    Play,
    World,
    Grid,
}
impl Icon {
    fn draw(self, ui: &Ui, at: Pos2, color: Color32) {
        let paint = ui.painter();
        let stroke = Stroke::new(1.45_f32, color);
        let point = |x: i8, y: i8| at + vec2(f32::from(x), f32::from(y));
        let path = |points: &[(i8, i8)]| {
            let points = points.iter().map(|&(x, y)| point(x, y)).collect();
            paint.add(egui::Shape::line(points, stroke));
        };
        let circle = |x, y, r| {
            paint.circle_stroke(point(x, y), r, stroke);
        };
        use Icon::*;
        match self {
            Save => {
                path(&[(2, 1), (11, 1), (15, 5), (15, 15), (2, 15), (2, 1)]);
                path(&[(5, 1), (5, 6), (10, 6), (10, 1)]);
                path(&[(5, 14), (5, 10), (12, 10), (12, 14)]);
            }
            Export => {
                path(&[(2, 10), (2, 15), (14, 15), (14, 10)]);
                path(&[(8, 11), (8, 1)]);
                path(&[(3, 6), (8, 1), (13, 6)]);
            }
            Undo | Redo => {
                let x = |n| if matches!(self, Undo) { n } else { 16 - n };
                path(&[(x(6), 2), (x(1), 7), (x(6), 12)]);
                path(&[(x(2), 7), (x(9), 7), (x(12), 8), (x(14), 10), (x(15), 14)]);
            }
            Select => path(&[
                (2, 1),
                (3, 14),
                (7, 10),
                (10, 15),
                (13, 13),
                (10, 8),
                (15, 7),
                (2, 1),
            ]),
            Ground => {
                path(&[(1, 6), (8, 2), (15, 6), (8, 10), (1, 6)]);
                path(&[(1, 10), (8, 14), (15, 10)]);
            }
            Build => {
                path(&[(1, 8), (8, 1), (15, 8)]);
                path(&[(3, 6), (3, 15), (13, 15), (13, 6)]);
                path(&[(7, 15), (7, 10), (10, 10), (10, 15)]);
            }
            Tree => {
                path(&[
                    (8, 1),
                    (3, 7),
                    (5, 7),
                    (1, 12),
                    (15, 12),
                    (11, 7),
                    (13, 7),
                    (8, 1),
                ]);
                path(&[(8, 12), (8, 16)]);
            }
            Chest => {
                path(&[(1, 14), (1, 6), (3, 3), (13, 3), (15, 6), (15, 14), (1, 14)]);
                path(&[(1, 8), (15, 8)]);
                path(&[(8, 7), (8, 11)]);
            }
            Actor => {
                circle(8, 4, 3.);
                path(&[
                    (2, 15),
                    (2, 13),
                    (4, 10),
                    (8, 9),
                    (12, 10),
                    (14, 13),
                    (14, 15),
                ]);
            }
            Light => {
                circle(8, 6, 4.7);
                path(&[(5, 12), (11, 12)]);
                path(&[(6, 15), (10, 15)]);
            }
            Script => {
                path(&[(5, 4), (1, 8), (5, 12)]);
                path(&[(11, 4), (15, 8), (11, 12)]);
                path(&[(10, 1), (6, 15)]);
            }
            Erase => {
                path(&[
                    (5, 14),
                    (1, 10),
                    (10, 1),
                    (15, 6),
                    (7, 14),
                    (5, 14),
                    (15, 14),
                ]);
                path(&[(5, 6), (10, 11)]);
            }
            Plan | Grid => {
                path(&[(1, 1), (15, 1), (15, 15), (1, 15), (1, 1)]);
                if matches!(self, Plan) {
                    path(&[(8, 1), (8, 9), (15, 9)]);
                    path(&[(1, 7), (5, 7)]);
                } else {
                    for i in [6, 10] {
                        path(&[(i, 1), (i, 15)]);
                        path(&[(1, i), (15, i)]);
                    }
                }
            }
            Play => path(&[(3, 1), (14, 8), (3, 15), (3, 1)]),
            World => {
                circle(8, 8, 7.);
                path(&[(1, 8), (15, 8)]);
                path(&[(8, 1), (5, 5), (5, 11), (8, 15), (11, 11), (11, 5), (8, 1)]);
            }
        }
    }

    pub(super) fn button(
        self,
        ui: &mut Ui,
        label: &str,
        show_text: bool,
        selected: bool,
        enabled: bool,
    ) -> Response {
        let font = egui::TextStyle::Button.resolve(ui.style());
        let title = if show_text { label } else { "" };
        let galley = ui
            .painter()
            .layout_no_wrap(title.to_owned(), font, Color32::PLACEHOLDER);
        let width = if show_text {
            33. + galley.size().x
        } else {
            28.
        };
        let response = ui.add_enabled(
            enabled,
            Button::new("")
                .selected(selected)
                .frame(selected)
                .min_size(vec2(width, 26.)),
        );
        response.widget_info(|| {
            egui::WidgetInfo::selected(egui::WidgetType::Button, enabled, selected, label)
        });
        if ui.is_rect_visible(response.rect) {
            let ink = if selected {
                ui.visuals().selection.stroke.color
            } else if !enabled {
                ui.visuals().weak_text_color()
            } else {
                ui.style().interact(&response).text_color()
            };
            let pos = response.rect.left_center() + vec2(6., -8.);
            self.draw(ui, pos, ink);
            if show_text {
                ui.painter().galley(
                    response.rect.left_center() + vec2(27., -galley.size().y * 0.5),
                    galley,
                    ink,
                );
            }
        }
        response
    }
}
