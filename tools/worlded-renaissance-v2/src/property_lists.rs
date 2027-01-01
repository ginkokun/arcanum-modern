//! Dynamic WorldEd lists. 00558280 assigns control IDs independently of the
//! static label IDs. 0055F000..0055F960 define their MES ranges and offsets.
use super::*;
use crate::schema::Source;

pub(super) fn read(h: HWND, id: i32) -> Result<i32> {
    let row = send(h, id, CB_GETCURSEL, 0, 0);
    ensure!(row >= 0, "CB_GETCURSEL {id}");
    Ok(send(h, id, CB_GETITEMDATA, row as usize, 0) as i32)
}

impl Sheet<'_> {
    fn selector(
        &mut self,
        h: HWND,
        anchor_id: i32,
        id: i32,
        width: i32,
        property: Property,
        source: Source,
    ) -> Result<()> {
        let Some([x, y, w, _]) = anchor(h, anchor_id) else {
            return Ok(());
        };
        let n = property.read(&self.edit)?;
        let (rows, extra) = source.rows(&mut self.editor.doc.assets, |offset| {
            self.editor.reference.text(offset)
        });
        let child = unsafe {
            control(
                h,
                id,
                "COMBOBOX",
                WS_TABSTOP | WS_VSCROLL | (CBS_DROPDOWNLIST | CBS_SORT) as u32,
                [x + w, y - 2, width, 190],
                "",
            )
        };
        ensure!(!child.is_null(), "COMBOBOX {id}");
        send(h, id, WM_SETREDRAW, 0, 0);
        let bytes = rows
            .values()
            .map(|name| 2 * (name.len() + 1))
            .sum::<usize>();
        send(h, id, CB_INITSTORAGE, rows.len() + 1, bytes as isize);
        let mut selection = None;
        // 00560140: sorted rows carry a numerical field value. Two entries
        // can share the same visible name, even in the stock archives.
        for (key, name) in rows {
            let row = send(h, id, CB_ADDSTRING, 0, wide(&name).as_ptr() as isize);
            ensure!(row >= 0, "CB_ADDSTRING {id}");
            send(h, id, CB_SETITEMDATA, row as usize, key as isize);
            if n == key {
                selection = Some(row);
            } else if let Some(prev) = &mut selection {
                if row <= *prev {
                    *prev += 1;
                }
            }
        }
        if let Some((key, name)) = extra {
            let row = send(h, id, CB_INSERTSTRING, 0, wide(&name).as_ptr() as isize);
            ensure!(row == 0, "CB_INSERTSTRING {id}");
            send(h, id, CB_SETITEMDATA, 0, key as isize);
            selection = if n == key {
                Some(0)
            } else {
                selection.map(|i| i + 1)
            };
        }
        // Keep unresolved module-specific IDs intact even without their MES.
        let row = if let Some(row) = selection {
            row
        } else {
            let row = send(
                h,
                id,
                CB_INSERTSTRING,
                usize::MAX,
                wide(&format!("[{n}]")).as_ptr() as isize,
            );
            ensure!(row >= 0, "CB_INSERTSTRING {id}");
            send(h, id, CB_SETITEMDATA, row as usize, n as isize);
            row
        };
        send(h, id, CB_SETCURSEL, row as usize, 0);
        send(h, id, WM_SETREDRAW, 1, 0);
        self.bindings.push((id, property, n, Input::List));
        Ok(())
    }

    pub(super) fn selectors(&mut self, h: HWND) -> Result<()> {
        let kind = self.edit.obj.kind;
        for (anchor, id, width, p, source) in schema::selectors(kind) {
            self.selector(h, anchor, id, width, p, source)?;
        }
        Ok(())
    }
}
