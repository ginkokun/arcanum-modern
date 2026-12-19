use super::*;
use crate::platform::wide;
use anyhow::{ensure, Context};
use std::{
    cell::{Cell, RefCell},
    collections::HashMap,
    io,
    mem::{size_of, zeroed},
    ptr::{null, null_mut},
    rc::Rc,
};
use windows_sys::Win32::{
    Foundation::{HWND, LPARAM, LRESULT, RECT, WPARAM},
    Graphics::{Dwm::DwmSetWindowAttribute, Gdi::*},
    System::LibraryLoader::GetModuleHandleW,
    UI::{
        Controls::{
            DRAWITEMSTRUCT, EM_SETLIMITTEXT, EM_SETMARGINS, MEASUREITEMSTRUCT, ODS_FOCUS,
            ODS_SELECTED,
        },
        Input::KeyboardAndMouse::{EnableWindow, GetFocus, SetFocus, VK_ESCAPE, VK_RETURN, VK_SPACE},
        Shell::{DefSubclassProc, RemoveWindowSubclass, SetWindowSubclass, ShellExecuteW},
        WindowsAndMessaging::*,
    },
};

const PLAY: i32 = 101;
const AUTO: i32 = 102;
const LANGUAGE: i32 = 103;
const NOTES: i32 = 104;
const INSTALL: i32 = 105;
const NEWS: i32 = 106;
const FEEDBACK: i32 = 107;
const EDIT: i32 = 108;
const SEND: i32 = 109;
const PRIVACY: i32 = 111;
const STATUS: i32 = 112;
const GITHUB: i32 = 113;
const RELEASES: i32 = 114;
const PACK: i32 = 115;
const LANGUAGE_LIST: i32 = 120;
const CLOSE_LANGUAGE_LIST: u32 = WM_APP + 1;
const PACK_ACTIONS: [&str; 5] = ["previous", "next", "apply", "remove", "refresh"];
const GOLD: u32 = 0x9fcef1;
const MUTED: u32 = 0x83999e;
const DARK: u32 = 0x0c1117;

struct Background {
    pixels: Vec<u8>,
    info: BITMAPINFO,
}
impl Background {
    fn decode() -> Result<Self> {
        let mut reader =
            png::Decoder::new(&include_bytes!("../assets/background.png")[..]).read_info()?;
        let mut bytes = vec![0; reader.output_buffer_size()];
        let frame = reader.next_frame(&mut bytes)?;
        ensure!(
            frame.color_type == png::ColorType::Rgb && frame.bit_depth == png::BitDepth::Eight,
            "invalid launcher background"
        );
        let pixels = bytes
            .chunks_exact(3)
            .flat_map(|rgb| [rgb[2], rgb[1], rgb[0], 255])
            .collect();
        let mut info: BITMAPINFO = unsafe { zeroed() };
        info.bmiHeader.biSize = size_of::<BITMAPINFOHEADER>() as u32;
        info.bmiHeader.biWidth = frame.width as i32;
        info.bmiHeader.biHeight = -(frame.height as i32);
        info.bmiHeader.biPlanes = 1;
        info.bmiHeader.biBitCount = 32;
        Ok(Self { pixels, info })
    }
}

struct Window {
    hwnd: HWND,
    scale: f64,
    font: HFONT,
    title_font: HFONT,
    small_font: HFONT,
    brush: HBRUSH,
    background: Background,
    ui: RefCell<Controls>,
    labels: RefCell<HashMap<i32, String>>,
    launch: Cell<bool>,
    picker_visible: Cell<bool>,
    picker_rows: RefCell<Vec<crate::packs::LanguageChoice>>,
    picker_press: Cell<Option<usize>>,
    picker_held_key: Cell<u16>,
    picker_dismiss_click: Cell<bool>,
}

// A Win32 call can synchronously re-enter the window procedure. Keep the
// window alive throughout dispatch without aliasing a mutable reference.
thread_local! { static ACTIVE:RefCell<Option<Rc<Window>>>=const{RefCell::new(None)}; }

impl Drop for Window {
    fn drop(&mut self) {
        unsafe {
            for h in [self.font, self.title_font, self.small_font, self.brush] {
                DeleteObject(h);
            }
        }
    }
}

impl Window {
    fn s(&self, n: i32) -> i32 {
        (f64::from(n) * self.scale) as i32
    }
    fn rect(&self, left: i32, top: i32, right: i32, bottom: i32) -> RECT {
        RECT {
            left: self.s(left),
            top: self.s(top),
            right: self.s(right),
            bottom: self.s(bottom),
        }
    }
    unsafe fn control(&self, id: i32) -> HWND {
        GetDlgItem(self.hwnd, id)
    }
    unsafe fn create_controls(&self) -> Result<()> {
        let create = |id: i32, class: &str, style: u32, x, y, width, height| -> Result<HWND> {
            let h = CreateWindowExW(
                0,
                wide(class).as_ptr(),
                wide("").as_ptr(),
                style | WS_CHILD | WS_VISIBLE,
                self.s(x),
                self.s(y),
                self.s(width),
                self.s(height),
                self.hwnd,
                id as HMENU,
                GetModuleHandleW(null()),
                null(),
            );
            if h.is_null() {
                return Err(io::Error::last_os_error().into());
            }
            SendMessageW(h, WM_SETFONT, self.font as usize, 1);
            Ok(h)
        };
        let button =
            |id, x, y, w, h| create(id, "BUTTON", WS_TABSTOP | BS_OWNERDRAW as u32, x, y, w, h);
        let edit = WS_VSCROLL | WS_TABSTOP | ES_AUTOVSCROLL as u32 | ES_MULTILINE as u32;
        let notes = create(NOTES, "EDIT", edit | ES_READONLY as u32, 82, 343, 736, 138)?;
        button(RELEASES, 82, 489, 736, 26)?;
        button(NEWS, 82, 303, 130, 30)?;
        button(FEEDBACK, 222, 303, 140, 30)?;
        let feedback = create(EDIT, "EDIT", edit | ES_WANTRETURN as u32, 82, 343, 736, 102)?;
        SendMessageW(feedback, EM_SETLIMITTEXT, 4000, 0);
        create(STATUS, "STATIC", 0, 82, 449, 736, 38)?;
        button(PRIVACY, 82, 489, 150, 26)?;
        button(GITHUB, 244, 489, 350, 26)?;
        button(SEND, 608, 489, 210, 26)?;
        let margin = self.s(10) as isize;
        SendMessageW(notes, EM_SETMARGINS, 3, margin | (margin << 16));
        button(PLAY, 562, 525, 256, 42)?;
        button(INSTALL, 82, 525, 210, 42)?;
        let auto = create(
            AUTO,
            "BUTTON",
            WS_TABSTOP | BS_AUTOCHECKBOX as u32,
            82,
            535,
            370,
            24,
        )?;
        SendMessageW(
            auto,
            BM_SETCHECK,
            self.ui.borrow().prefs.auto_play as usize,
            0,
        );
        button(LANGUAGE, 486, 33, 331, 28)?;
        for (i, (x, w)) in [(82, 61), (151, 61), (220, 202), (430, 162), (600, 218)]
            .into_iter()
            .enumerate()
        {
            button(PACK + i as i32, x, 489, w, 26)?;
        }
        // Keep the existing language/Cancel button and its tab stop. A native
        // list box can append to a fixed viewport while it owns input; a modal
        // TrackPopupMenu or a stock combo's popup controls selection/dismissal
        // outside this window's event loop.
        let picker = create(
            LANGUAGE_LIST,
            "LISTBOX",
            WS_TABSTOP | WS_BORDER | WS_VSCROLL | LBS_NOTIFY as u32
                | LBS_OWNERDRAWFIXED as u32 | LBS_HASSTRINGS as u32
                | LBS_NOINTEGRALHEIGHT as u32 | LBS_DISABLENOSCROLL as u32,
            486, 87, 331, 202,
        )?;
        ShowWindow(picker, SW_HIDE);
        ensure!(SetWindowSubclass(picker, Some(language_list_proc), 1, 0) != 0, "language list input");
        Ok(())
    }

    fn label(ui: &Controls, id: i32) -> String {
        let lang = &ui.prefs.language;
        let v = &ui.view;
        match id {
            PLAY => v.play_label(lang),
            AUTO => ui.tr(
                "Lancer le jeu automatiquement",
                "Launch the game automatically",
            ),
            LANGUAGE if v.pack.picker_pending => ui.tr("Annuler", "Cancel"),
            LANGUAGE if !v.pack.picker_title.is_empty() => v.pack.picker_title.clone(),
            LANGUAGE => ui.tr("Langue du jeu", "Game language"),
            NOTES if v.pack.open => v.pack.text.clone(),
            NOTES => v.notes(lang),
            INSTALL => v.secondary_label(lang),
            NEWS => ui.tr("Actualités", "News"),
            FEEDBACK => ui.tr("Feedbacks", "Feedbacks"),
            SEND => ui.tr("Envoyer", "Send"),
            PRIVACY => ui.tr("Confidentialité", "Privacy"),
            STATUS => ui.feedback_label(),
            GITHUB => ui.tr(
                "Ça vous plaît ? Une étoile sur GitHub !",
                "You like it? Star it on GitHub!",
            ),
            RELEASES => ui.tr(
                "Versions plus anciennes sur GitHub",
                "Older releases on GitHub",
            ),
            115 => "<".into(),
            116 => ">".into(),
            117 => v.pack.action.clone(),
            118 => ui.tr("Retirer", "Remove"),
            119 => ui.tr("Actualiser", "Refresh"),
            _ => String::new(),
        }
    }

    unsafe fn refresh(&self) {
        let next = self.ui.borrow_mut().tick();
        if next != Next::Wait {
            self.launch.set(next == Next::Launch);
            KillTimer(self.hwnd, 1);
            DestroyWindow(self.hwnd);
            return;
        }
        let ui = self.ui.borrow();
        let v = &ui.view;
        // Don't reset the scroll position or replace the player's draft.
        for id in PLAY..=119 {
            if id == EDIT || id == 110 {
                continue;
            }
            let label = Self::label(&ui, id);
            let h = self.control(id);
            if self.labels.borrow().get(&id) != Some(&label) {
                SetWindowTextW(h, wide(&label).as_ptr());
                self.labels.borrow_mut().insert(id, label);
                InvalidateRect(h, null(), 1);
            }
        }
        let visible = |id, show| {
            let h = self.control(id);
            if (GetWindowLongW(h, GWL_STYLE) as u32 & WS_VISIBLE != 0) != show {
                ShowWindow(h, if show { SW_SHOWNORMAL } else { SW_HIDE });
            }
        };
        visible(NOTES, !ui.feedback);
        visible(RELEASES, !ui.feedback && !v.pack.open);
        for id in [EDIT, SEND, PRIVACY, GITHUB, STATUS] {
            visible(id, ui.feedback);
        }
        for id in PACK..=119 {
            visible(id, v.pack.open);
        }
        visible(AUTO, !v.phase.has_offer());
        visible(INSTALL, v.phase.has_offer());
        EnableWindow(self.control(PLAY), (!v.busy() && !v.phase.fatal()) as i32);
        EnableWindow(self.control(SEND), ui.can_send() as i32);
        EnableWindow(self.control(LANGUAGE), (v.pack.picker_pending
            || (v.ready && !v.busy() && !v.phase.has_offer() && !v.phase.fatal() && !ui.app.preview)) as i32);
        InvalidateRect(self.hwnd, null(), 0);
        let picker = v.pack.picker_open;
        let choices = v.pack.picker_choices.clone();
        let selected = v.pack.picker_selected.clone();
        drop(ui);
        self.refresh_language_list(picker, choices, &selected);
    }

    unsafe fn refresh_language_list(
        &self,
        open: bool,
        rows: Vec<crate::packs::LanguageChoice>,
        selected: &str,
    ) {
        let list = self.control(LANGUAGE_LIST);
        if !open {
            if self.picker_visible.replace(false) {
                self.picker_press.set(None);
                if GetFocus() == list {
                    SetFocus(self.control(LANGUAGE));
                }
                ShowWindow(list, SW_HIDE);
                SendMessageW(list, LB_RESETCONTENT, 0, 0);
                self.picker_rows.borrow_mut().clear();
            }
            return;
        }

        let first = !self.picker_visible.get();
        if !first && self.picker_rows.borrow().as_slice() == rows.as_slice() {
            return;
        }
        let old_count = self.picker_rows.borrow().len();
        if old_count > rows.len()
            || !self.picker_rows.borrow().iter().zip(&rows).all(|(a, b)| a.id == b.id)
        {
            // Do not change any position in a visible list. The Rust model
            // only appends rows until dismissal.
            return;
        }
        let labels: Vec<_> = rows[old_count..].iter().map(|row| wide(&row.title)).collect();
        let initial = rows.iter().position(|row| !row.id.is_empty() && row.id == selected);
        self.picker_rows.replace(rows);
        for label in &labels {
            // Strings remain available to native accessibility. Owner drawing
            // projects the current label even if the kind changes in place.
            let index = SendMessageW(list, LB_ADDSTRING, 0, label.as_ptr() as LPARAM);
            if index < 0 {
                let count = SendMessageW(list, LB_GETCOUNT, 0, 0);
                self.picker_rows.borrow_mut().truncate(count.max(0) as usize);
                break;
            }
        }
        if first {
            if let Some(index) = initial {
                SendMessageW(list, LB_SETCURSEL, index, 0);
            }
            self.picker_visible.set(true);
            SetWindowPos(list, HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW);
            SetFocus(list);
        }
        InvalidateRect(list, null(), 1);
    }

    unsafe fn language_hit(&self, list: HWND, lp: LPARAM) -> Option<usize> {
        let index = SendMessageW(list, LB_ITEMFROMPOINT, 0, lp) as u32;
        if index >> 16 != 0 {
            return None;
        }
        let index = index as u16 as usize;
        let mut rect: RECT = zeroed();
        let x = lp as i16 as i32;
        let y = (lp >> 16) as i16 as i32;
        // LB_ITEMFROMPOINT returns the nearest row even in empty client space.
        if SendMessageW(list, LB_GETITEMRECT, index, (&mut rect as *mut RECT) as LPARAM) < 0
            || x < rect.left || x >= rect.right || y < rect.top || y >= rect.bottom
        {
            return None;
        }
        Some(index)
    }

    unsafe fn select_language_row(&self, row: usize) {
        let action = self.picker_rows.borrow().get(row).map(|row| row.command());
        if let Some(action) = action {
            self.ui.borrow_mut().action(&action);
            self.refresh();
        }
    }

    unsafe fn dismiss_picker_from_outside_click(&self, msg: &MSG) -> bool {
        if matches!(msg.message, WM_LBUTTONUP | WM_NCLBUTTONUP)
            && self.picker_dismiss_click.replace(false)
        {
            return true;
        }
        if matches!(msg.message, WM_LBUTTONDOWN | WM_NCLBUTTONDOWN) {
            self.picker_dismiss_click.set(false);
            if self.picker_visible.get()
                && msg.hwnd != self.control(LANGUAGE_LIST)
                && msg.hwnd != self.control(LANGUAGE)
            {
                // A click whose purpose is dismissal must not also press Play.
                self.picker_dismiss_click.set(true);
                self.ui.borrow_mut().action("close-picker");
                self.refresh();
                return true;
            }
        }
        false
    }

    fn swallow_held_picker_key(&self, msg: &MSG) -> bool {
        let key = self.picker_held_key.get();
        if key == 0 || msg.wParam as u16 != key {
            return false;
        }
        match msg.message {
            WM_KEYUP => {
                self.picker_held_key.set(0);
                true
            }
            WM_KEYDOWN if msg.lParam & (1 << 30) != 0 => true,
            WM_KEYDOWN => {
                self.picker_held_key.set(0);
                false
            }
            WM_CHAR => true,
            _ => false,
        }
    }

    unsafe fn command(&self, id: i32) {
        let action = match id {
            1 | PLAY => "play",
            2 => {
                PostMessageW(self.hwnd, WM_CLOSE, 0, 0);
                return;
            }
            AUTO => "auto",
            INSTALL => "install",
            NEWS => "news",
            FEEDBACK => "feedback",
            LANGUAGE if self.ui.borrow().view.pack.picker_pending => "cancel-picker",
            LANGUAGE if self.ui.borrow().view.pack.picker_open => "close-picker",
            LANGUAGE => "game-language",
            115..=119 => PACK_ACTIONS[(id - PACK) as usize],
            SEND => {
                let mut buf = [0u16; 4097];
                let n = GetWindowTextW(self.control(EDIT), buf.as_mut_ptr(), buf.len() as i32);
                self.ui
                    .borrow_mut()
                    .send(String::from_utf16_lossy(&buf[..n as usize]));
                self.refresh();
                return;
            }
            PRIVACY => {
                let title = self.ui.borrow().tr("Confidentialité", "Privacy");
                let text = community_notice(&self.ui.borrow().prefs.language);
                MessageBoxW(self.hwnd, wide(&text).as_ptr(), wide(&title).as_ptr(), 0);
                return;
            }
            RELEASES | GITHUB => {
                let url = if id == RELEASES {
                    RELEASES_URL
                } else {
                    REPOSITORY_URL
                };
                ShellExecuteW(
                    self.hwnd,
                    wide("open").as_ptr(),
                    wide(url).as_ptr(),
                    null(),
                    null(),
                    SW_SHOWNORMAL,
                );
                return;
            }
            _ => return,
        };
        self.ui.borrow_mut().action(action);
        self.refresh();
    }

    unsafe fn text(dc: HDC, value: &str, mut r: RECT, font: HFONT, color: u32, flags: u32) {
        let old = SelectObject(dc, font);
        SetTextColor(dc, color);
        SetBkMode(dc, TRANSPARENT as i32);
        DrawTextW(dc, wide(value).as_ptr(), -1, &mut r, flags | DT_SINGLELINE);
        SelectObject(dc, old);
    }

    unsafe fn fill(dc: HDC, r: RECT, color: u32) {
        let brush = CreateSolidBrush(color);
        FillRect(dc, &r, brush);
        DeleteObject(brush);
    }

    unsafe fn draw_button(&self, item: &DRAWITEMSTRUCT) {
        let mut r = item.rcItem;
        Self::fill(
            item.hDC,
            r,
            if item.itemState & 1 != 0 {
                0x293c4c
            } else {
                0x182832
            },
        );
        let border = CreateSolidBrush(0x5c829c);
        FrameRect(item.hDC, &r, border);
        DeleteObject(border);
        let label = Self::label(&self.ui.borrow(), item.CtlID as i32);
        let tint = if item.itemState & 4 != 0 {
            0x677477
        } else {
            GOLD
        };
        Self::text(item.hDC, &label, r, self.font, tint, DT_CENTER | DT_VCENTER);
        if item.itemState & 0x10 != 0 {
            r.left += 4;
            r.top += 4;
            r.right -= 4;
            r.bottom -= 4;
            DrawFocusRect(item.hDC, &r);
        }
    }

    unsafe fn draw_language_choice(&self, item: &DRAWITEMSTRUCT) {
        let selected = item.itemState & ODS_SELECTED as u32 != 0;
        Self::fill(item.hDC, item.rcItem, if selected { 0x293c4c } else { 0x182832 });
        if let Some(row) = self.picker_rows.borrow().get(item.itemID as usize) {
            let mut r = item.rcItem;
            r.left += self.s(6);
            Self::text(item.hDC, &row.title, r, self.font, GOLD, DT_VCENTER | DT_END_ELLIPSIS | DT_NOPREFIX);
        }
        if item.itemState & ODS_FOCUS as u32 != 0 {
            DrawFocusRect(item.hDC, &item.rcItem);
        }
    }

    unsafe fn paint(&self) {
        let mut ps: PAINTSTRUCT = zeroed();
        let dc = BeginPaint(self.hwnd, &mut ps);
        let memory = CreateCompatibleDC(dc);
        let (width, height) = (self.s(900), self.s(620));
        let bitmap = CreateCompatibleBitmap(dc, width, height);
        let old = SelectObject(memory, bitmap);
        let bg = &self.background;
        SetStretchBltMode(memory, HALFTONE);
        StretchDIBits(
            memory,
            0,
            0,
            width,
            height,
            0,
            0,
            bg.info.bmiHeader.biWidth,
            -bg.info.bmiHeader.biHeight,
            bg.pixels.as_ptr().cast(),
            &bg.info,
            DIB_RGB_COLORS,
            SRCCOPY,
        );
        let ui = self.ui.borrow();
        let v = &ui.view;
        let lang = &ui.prefs.language;
        if !v.pack.picker_status.is_empty() {
            Self::text(
                memory,
                &v.pack.picker_status,
                if v.pack.picker_open { self.rect(486, 61, 817, 87) }
                else { self.rect(82, 208, 818, 236) },
                self.font,
                MUTED,
                DT_CENTER | DT_VCENTER | DT_END_ELLIPSIS | DT_NOPREFIX,
            );
        }
        Self::text(
            memory,
            &status_text(v, lang),
            self.rect(60, 238, 840, 270),
            self.title_font,
            GOLD,
            DT_CENTER | DT_VCENTER,
        );
        let mut track = self.rect(80, 282, 820, 287);
        Self::fill(memory, track, 0x26303c);
        if !v.ready {
            if matches!(v.phase, Phase::Downloading | Phase::Preparing(_)) {
                track.right = track.left + (track.right - track.left) * v.percent / 100;
            } else {
                let segment = self.s(95);
                let width = (track.right - track.left - segment).max(1);
                let ms = std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap_or_default()
                    .as_millis();
                track.left += ((ms / 12) % width as u128) as i32;
                track.right = track.left + segment;
            }
        }
        Self::fill(memory, track, 0x6199c1);
        if !ui.feedback && !v.pack.open {
            Self::text(
                memory,
                &v.heading(lang),
                self.rect(382, 307, 820, 332),
                self.small_font,
                MUTED,
                0,
            );
        }
        let version = ui
            .tr("Version installée : %s", "Installed version: %s")
            .replace("%s", &v.installed);
        Self::text(
            memory,
            &version,
            self.rect(80, 576, 820, 600),
            self.small_font,
            MUTED,
            0,
        );
        if ui.auto_start() && ui.ready_at.is_some() {
            let countdown = ui
                .tr("Lancement dans %d s", "Starting in %d s")
                .replace("%d", &ui.seconds_left().to_string());
            Self::text(
                memory,
                &countdown,
                self.rect(480, 576, 820, 600),
                self.small_font,
                GOLD,
                DT_RIGHT,
            );
        }
        BitBlt(dc, 0, 0, width, height, memory, 0, 0, SRCCOPY);
        SelectObject(memory, old);
        DeleteObject(bitmap);
        DeleteDC(memory);
        EndPaint(self.hwnd, &ps);
    }
}

unsafe extern "system" fn language_list_proc(
    hwnd: HWND, msg: u32, wp: WPARAM, lp: LPARAM, id: usize, _: usize,
) -> LRESULT {
    let Some(w) = ACTIVE.with(|active| active.borrow().clone()) else {
        return DefSubclassProc(hwnd, msg, wp, lp);
    };
    let activation = matches!(wp as u16, VK_RETURN | VK_SPACE | VK_ESCAPE);
    match msg {
        WM_GETDLGCODE if activation => {
            return DefSubclassProc(hwnd, msg, wp, lp) | DLGC_WANTMESSAGE as LRESULT;
        }
        WM_KEYDOWN if activation => {
            if lp & (1 << 30) == 0 {
                w.picker_held_key.set(wp as u16);
                if wp as u16 == VK_ESCAPE {
                    w.ui.borrow_mut().action("close-picker");
                    w.refresh();
                } else {
                    let row = SendMessageW(hwnd, LB_GETCURSEL, 0, 0);
                    if row >= 0 {
                        w.select_language_row(row as usize);
                    }
                }
            }
            return 0;
        }
        WM_LBUTTONDOWN => w.picker_press.set(w.language_hit(hwnd, lp)),
        WM_LBUTTONUP => {
            let pressed = w.picker_press.take();
            let released = w.language_hit(hwnd, lp);
            let result = DefSubclassProc(hwnd, msg, wp, lp);
            if let Some(row) = pressed.filter(|row| Some(*row) == released) {
                w.select_language_row(row);
            }
            return result;
        }
        WM_CANCELMODE | WM_CAPTURECHANGED => w.picker_press.set(None),
        WM_KILLFOCUS if wp as HWND != w.control(LANGUAGE) => {
            PostMessageW(w.hwnd, CLOSE_LANGUAGE_LIST, 0, 0);
        }
        WM_NCDESTROY => {
            RemoveWindowSubclass(hwnd, Some(language_list_proc), id);
        }
        _ => {}
    }
    DefSubclassProc(hwnd, msg, wp, lp)
}

unsafe extern "system" fn window_proc(hwnd: HWND, msg: u32, wp: WPARAM, lp: LPARAM) -> LRESULT {
    let Some(w) = ACTIVE.with(|active| active.borrow().clone()) else {
        return DefWindowProcW(hwnd, msg, wp, lp);
    };
    match msg {
        WM_ERASEBKGND => return 1,
        WM_PAINT => w.paint(),
        WM_TIMER => w.refresh(),
        WM_DRAWITEM => {
            if lp != 0 {
                let item = &*(lp as *const DRAWITEMSTRUCT);
                if item.CtlID == LANGUAGE_LIST as u32 {
                    w.draw_language_choice(item);
                } else {
                    w.draw_button(item);
                }
            }
            return 1;
        }
        WM_MEASUREITEM if wp == LANGUAGE_LIST as usize && lp != 0 => {
            (*(lp as *mut MEASUREITEMSTRUCT)).itemHeight = w.s(25) as u32;
            return 1;
        }
        WM_CTLCOLORSTATIC | WM_CTLCOLOREDIT | WM_CTLCOLORLISTBOX => {
            SetTextColor(wp as HDC, 0xb0c9dc);
            SetBkColor(wp as HDC, DARK);
            return w.brush as isize;
        }
        WM_COMMAND => w.command((wp & 0xffff) as i32),
        CLOSE_LANGUAGE_LIST => {
            if w.picker_visible.get() && GetFocus() != w.control(LANGUAGE_LIST) {
                w.ui.borrow_mut().action("close-picker");
                w.refresh();
            }
        }
        WM_CLOSE => {
            w.ui.borrow_mut().action("quit");
            w.refresh();
        }
        WM_DESTROY => PostQuitMessage(0),
        _ => return DefWindowProcW(hwnd, msg, wp, lp),
    }
    0
}

unsafe fn create_window(app: &Arc<App>, prefs: Preferences) -> Result<Rc<Window>> {
    SetProcessDPIAware();
    let background = Background::decode()?;
    let screen_w = GetSystemMetrics(SM_CXSCREEN);
    let screen_h = GetSystemMetrics(SM_CYSCREEN);
    let dc = GetDC(null_mut());
    let dpi = GetDeviceCaps(dc, LOGPIXELSY as i32);
    ReleaseDC(null_mut(), dc);
    let scale = (f64::from(dpi) / 96.)
        .min(f64::from(screen_h - 90) / 620.)
        .min(f64::from(screen_w - 60) / 900.);
    ensure!(scale > 0.0, "invalid screen size");
    let instance = GetModuleHandleW(null());
    let name = wide("RenaissanceLauncherWindow");
    let wc = WNDCLASSEXW {
        cbSize: size_of::<WNDCLASSEXW>() as u32,
        hInstance: instance,
        hCursor: LoadCursorW(null_mut(), IDC_ARROW),
        lpszClassName: name.as_ptr(),
        lpfnWndProc: Some(window_proc),
        ..zeroed()
    };
    if RegisterClassExW(&wc) == 0 {
        return Err(io::Error::last_os_error().into());
    }
    let style = WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX | WS_CLIPCHILDREN;
    let mut r = RECT {
        left: 0,
        top: 0,
        right: (scale * 900.) as i32,
        bottom: (scale * 620.) as i32,
    };
    AdjustWindowRect(&mut r, style, 0);
    let width = r.right - r.left;
    let height = r.bottom - r.top;
    let hwnd = CreateWindowExW(
        0,
        name.as_ptr(),
        wide("Arcanum Renaissance").as_ptr(),
        style,
        (screen_w - width) / 2,
        (screen_h - height) / 2,
        width,
        height,
        null_mut(),
        null_mut(),
        instance,
        null(),
    );
    if hwnd.is_null() {
        return Err(io::Error::last_os_error().into());
    }
    let dark = 1i32;
    DwmSetWindowAttribute(hwnd, 20, (&dark as *const i32).cast(), 4);
    let font = |height: f64| {
        CreateFontW(
            -(scale * height) as i32,
            0,
            0,
            0,
            400,
            0,
            0,
            0,
            1,
            0,
            0,
            5,
            0,
            wide("Segoe UI").as_ptr(),
        )
    };
    Ok(Rc::new(Window {
        hwnd,
        scale,
        background,
        font: font(16.),
        title_font: font(20.),
        small_font: font(13.),
        brush: CreateSolidBrush(DARK),
        ui: RefCell::new(Controls::new(app, prefs)),
        labels: RefCell::new(HashMap::new()),
        launch: Cell::new(false),
        picker_visible: Cell::new(false),
        picker_rows: RefCell::new(Vec::new()),
        picker_press: Cell::new(None),
        picker_held_key: Cell::new(0),
        picker_dismiss_click: Cell::new(false),
    }))
}

unsafe fn message_loop(window: &Window) -> Result<()> {
    window.create_controls()?;
    ShowWindow(window.hwnd, SW_SHOWNORMAL);
    if SetTimer(window.hwnd, 1, TICK_MS, None) == 0 {
        return Err(io::Error::last_os_error().into());
    }
    window.refresh();
    let mut msg: MSG = zeroed();
    loop {
        match GetMessageW(&mut msg, null_mut(), 0, 0) {
            0 => return Ok(()),
            -1 => return Err(io::Error::last_os_error().into()),
            _ => {}
        }
        if window.swallow_held_picker_key(&msg) || window.dismiss_picker_from_outside_click(&msg) {
            continue;
        }
        if IsDialogMessageW(window.hwnd, &msg) == 0 {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }
}

pub fn show_launcher(app: &Arc<App>, prefs: Preferences) -> Result<()> {
    let launch = unsafe {
        let w = create_window(app, prefs)?;
        ACTIVE.with(|active| active.replace(Some(w.clone())));
        let result = message_loop(&w);
        if result.is_err() {
            DestroyWindow(w.hwnd);
        }
        ACTIVE.with(|active| active.replace(None));
        UnregisterClassW(
            wide("RenaissanceLauncherWindow").as_ptr(),
            GetModuleHandleW(null()),
        );
        result.context("launcher window")?;
        w.launch.get()
    };
    if launch {
        app.launch()?;
    }
    Ok(())
}
