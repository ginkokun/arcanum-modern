//! Picture controls in 0055B820, 005576A0, 00557B20 and 005598D0.
use super::*;
use crate::schema::select_picture as select;
pub(super) use crate::schema::{BASE, DESTROYED, ITEM, USE};

impl Sheet<'_> {
    pub(super) unsafe fn pictures(&self, h: HWND) {
        let below = |id| {
            let mut r = RECT::default();
            if GetWindowRect(GetDlgItem(h, id), &mut r) == 0 {
                return None;
            }
            let mut pt = POINT {
                x: r.left,
                y: r.bottom,
            };
            ScreenToClient(h, &mut pt);
            let mut bounds = RECT {
                left: 0,
                top: 2,
                right: 36,
                bottom: 36,
            };
            MapDialogRect(h, &mut bounds);
            bounds.left = pt.x;
            bounds.top += pt.y;
            Some(bounds)
        };
        let Some(r) = below(1002) else {
            return;
        };
        let item = (5..=14).contains(&self.edit.obj.kind);
        let button = |id| pixel_control(h, id, "BUTTON", WS_TABSTOP | BS_OWNERDRAW as u32, r, "");
        button(if item { ITEM } else { BASE });
        if !item && !GetDlgItem(h, 1243).is_null() {
            ShowWindow(button(DESTROYED), SW_HIDE);
        }
        if self.edit.obj.kind == 7 {
            if let Some(r) = below(1053) {
                pixel_control(h, USE, "STATIC", SS_OWNERDRAW, r, "");
            }
        }
    }

    pub(super) fn picture(&self, h: HWND, id: i32) -> u32 {
        let art = match id {
            ITEM => self.edit.get(93),
            BASE => self.edit.get(24),
            DESTROYED => self.edit.get(25),
            USE => schema::armor_preview(&self.edit, selected(h, 1246, 4)),
            _ => -1,
        };
        art as u32
    }

    pub(super) fn pick_picture(&mut self, h: HWND, id: i32) -> Result<()> {
        let mut art = self.picture(h, id);
        if matches!(art, 0 | u32::MAX) {
            art = self.edit.obj.art;
        }
        let mut list = palette::property_appearances(&mut self.editor.doc.assets, art);
        if list.is_empty() {
            if self.editor.prototypes.is_empty() {
                self.editor.prototypes = palette::objects(&mut self.editor.doc.assets);
            }
            list.extend(
                self.editor
                    .prototypes
                    .iter()
                    .filter(|p| p.kind == self.edit.obj.kind)
                    .map(|p| (p.art, p.name.clone())),
            );
        }
        if !list.is_empty() {
            if let Some(i) = self.editor.art_picker(h, Some(&list))? {
                select(&mut self.edit, id, list[i].0 as i32)?;
                unsafe {
                    invalidate(GetDlgItem(h, id));
                    if self.edit.obj.kind == 7 {
                        invalidate(GetDlgItem(h, USE));
                    }
                }
            }
        }
        Ok(())
    }
}

#[cfg(test)]
pub(super) fn check(edit: &Instance) -> Result<()> {
    let mut copy = edit.clone();
    match edit.obj.kind {
        5 | 7 => {
            copy.set(95, 0x60001030)?;
            select(&mut copy, ITEM, 0x60021010)?;
            assert_eq!(copy.get(1), 0x60020010);
            assert_eq!(copy.get(24), 0x60020010);
            assert_eq!(copy.get(93), 0x60021010);
            assert_eq!(copy.get(95), 0x60021030);
            assert_eq!(
                copy.get(if edit.obj.kind == 5 { 113 } else { 151 }),
                0x60022010
            );
        }
        2 | 3 | 17 => {
            select(&mut copy, DESTROYED, 0x40000040)?;
            assert_eq!(copy.get(1), edit.get(1));
            select(&mut copy, BASE, 0x40000080)?;
            assert_eq!(copy.get(1), 0x40000080);
            assert_eq!(copy.get(24), 0x40000080);
            assert_eq!(copy.get(25), 0x40000040);
        }
        _ => {}
    }
    Ok(())
}
