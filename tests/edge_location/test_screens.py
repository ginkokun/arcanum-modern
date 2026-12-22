"""Offline: no window, OCR, image or game data. Labels are placed where the engine draws them."""
from contextlib import redirect_stderr, redirect_stdout
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import screens
import window

W, H = 1280, 800
G = screens.Screen(None, W, H)
UI = Path(__file__).parents[2] / "source/src/ui"


def mid(rect, text):
    return text, rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


class reader:
    def __init__(self, labels, slots=()):
        self.labels, self.slots = labels, [G.quick_slot(i) for i in slots]

    def __call__(self, r, mode):
        return [z for z in self.labels if r[0] <= z[1] <= r[0] + r[2] and r[1] <= z[2] <= r[1] + r[3]]

    def outlined(self, rect):
        return rect in self.slots


def main_menu(words=("Single Player", "Options", "Credits", "Exit Game")):
    return [mid(G.menu(662, y, 348, 83), t) for y, t in zip((333, 432, 530, 628), words) if t]


def navigation(title, words):
    first = 296 + (5 - len(words)) * 42
    return [mid(G.menu(640, 162, 392, 83), title)] + [mid(G.menu(645, first + i * 84, 382, 72), t) for i, t in enumerate(words) if t]


SINGLE = ["New Game", "Load Game", "Last Save", "View Intro", "Back"]
x, y, w, h = 40, 50, 1360, 800


def character(count="1 / 13", accept="Next"):
    return [z for z in (mid((x + 30, y + 269, 360, 22), count), mid((x + 30, y + 716, 280, 54), "Back"), mid((x + w - 310, y + 716, 280, 54), accept)) if z[0]]


def status(text="Level 1 · 14:05"):
    return [mid(G.status_rect(), text)]


def prompt(*lines):
    return [(t, G.w / 2, 200 + i * 60) for i, t in enumerate(lines)]


MAPS = prompt("Generate HD maps?", "Start generation…", "Play now", "Skip and don’t ask again")
AI = prompt("New combat AI", "Enable Expert", "Keep Classic")
TUTORIAL = prompt("Welcome to the island", "Start tutorial", "Later", "Don’t ask again")
MENUS = [main_menu(), navigation("Single Player", SINGLE), navigation("New Game", ["Choose Character", "New Character", "Back"]), character()]


def state(labels, slot=9, outlined=(9,)):
    return screens.classify(reader(labels, outlined), W, H, slot)


class Classify(unittest.TestCase):
    def test_each_screen_and_its_button(self):
        self.assertEqual([state(s)[0] for s in [MAPS, AI, TUTORIAL, *MENUS, status()]], [n for n, _ in screens.ORDER])
        self.assertEqual(state(MENUS[0])[1], G.pixel(G.menu(662, 333, 348, 83)))
        self.assertEqual(state(MENUS[1])[1], G.pixel(G.menu(645, 296, 382, 72)))
        self.assertEqual(state(MENUS[2])[1], G.pixel(G.menu(645, 380, 382, 72)))
        name, at = state(navigation("Single Player", ["Tutorial"] + SINGLE))
        self.assertEqual((name, at), ("single_player", G.pixel(G.menu(645, 338, 382, 72))))

    def test_title_is_not_a_button(self):
        self.assertEqual(state([mid(G.menu(640, 162, 392, 83), "Single Player")]), (None, None))
        self.assertEqual(state([mid(G.menu(645, 296, 382, 72), "New Game")]), (None, None))
        self.assertEqual(state([("New Game", 700, 300), ("Single Player", 200, 300)]), (None, None))

    def test_partial_or_repeated_labels(self):
        for screen in MENUS:
            for i in range(len(screen)):
                self.assertEqual(state(screen[:i] + screen[i + 1:]), (None, None), screen[i])
        self.assertEqual(state(navigation("Single Player", ["New Game", "New Game", "Last Save", "View Intro", "Back"])), (None, None))
        self.assertEqual(state(MENUS[0] + [MENUS[0][0]]), (None, None))
        self.assertEqual(state(AI + [("Keep Classic", G.w / 2, 700)]), (None, None))
        for screen in (MAPS, AI, TUTORIAL):
            for i in range(len(screen)):
                self.assertEqual(state(screen[:i] + screen[i + 1:]), (None, None), screen[i])

    def test_foreign_words_and_empty_ocr(self):
        self.assertEqual(state(main_menu(("Un joueur", "Options", "Crédits", "Quitter"))), (None, None))
        self.assertEqual(state([]), (None, None))

    def test_new_character_is_not_ready_made(self):
        for count in ("Import portrait…", "", "0 / 13", "14 / 13", "40/"):
            self.assertEqual(state(character(count)), (None, None), count)

    def test_two_screens_at_once(self):
        with self.assertRaisesRegex(screens.Stop, "screen_ambiguous"):
            state(MENUS[0] + [(t, G.w / 2, 100 + i * 25) for i, (t, _, _) in enumerate(AI)])


class Play(unittest.TestCase):
    def test_status_line(self):
        for text in ("Level 1 · 14:05", "level1 - 00:07", "Level 50 · 23:59"):
            self.assertEqual(state(status(text))[0], "play", text)
        for text in ("Level 1 · 24:05", "Level 1 · 14:60", "14:05", "Level 14:05", "Level 1", "Level 1 1405", "You have found 3 at 14:05 today",
                     "Autosave complete", "AP 8 / 8"):
            self.assertEqual(state(status(text)), (None, None), text)

    def test_line_read_in_pieces(self):
        x, y, w, h = G.status_rect()
        cx, cy = x + w / 2, y + h / 2
        self.assertEqual(state([("14:05", cx + 40, cy), ("-", cx + 10, cy + 1), ("Level 1", cx - 40, cy)])[0], "play")
        self.assertEqual(state([("Level 1", cx - 40, cy - 6), ("14:05", cx + 40, cy + 6)]), (None, None))

    def test_anything_else_in_the_slot(self):
        x, y, w, h = G.status_rect()
        for other in (("Real time", x + w * .57, y + h - 15), ("A wooden crate", x + 80, y + 12)):
            self.assertEqual(state(status() + [other]), (None, None))

    def test_play_needs_the_outline_to_follow_the_pointer(self):
        self.assertEqual(state(status(), 7, (7,))[0], "play")
        # Dialogue whose replies OCR missed; an item worn in either slot; pointer not on a slot.
        for slot, outlined in ((9, ()), (9, (7,)), (9, (7, 9)), (7, (9,)), (7, (7, 9)), (None, (9,)), (None, ())):
            self.assertEqual(state(status(), slot, outlined), (None, None), (slot, outlined))

    def test_pointer_rests_away_from_text(self):
        s = [v / G.density for v in G.rest()]
        self.assertLess(s[0] + 28, (G.w - 1360) / 2)
        self.assertGreaterEqual(G.rest()[0], 8)  # handle_mouse_scroll in main.c
        for i in screens.PROBES:
            tip = [v / G.density for v in G.on_slot(i)]
            self.assertLess(tip[1] + 35, G.status_rect()[1])
            self.assertLess(tip[0] + 28, sum(G.quick_slot(i)[::2]) - 3)

    def test_dialogue_keeps_the_status_line(self):
        top = G.bar(0, 0, 0, 0)[1]
        for reply_y in (top - 30, top - 112, top - 230):
            self.assertEqual(state(status() + [("I have to go now.", 380, reply_y)]), (None, None))

    def test_combat_stops(self):
        x, y, w, h = G.status_rect()
        for word in ("End turn [Space]", "Manual allies", "Auto allies"):
            with self.assertRaisesRegex(screens.Stop, "combat_not_expected"):
                state([(word, x + w * .85, y + h - 15)])


class Walk(unittest.TestCase):
    def walk(self, frames, advance=True, dialogue=False):
        """Shows frames[i]; a click moves on. A number after a frame moves on after that many looks."""
        self.clicks, self.parks, self.notes, box = [], [], [], {"i": 0, "looks": 0, "t": 0}

        def look():
            frame = frames[box["i"]]
            box["looks"] += 1
            if isinstance(frame, tuple):
                frame, limit = frame
                if box["looks"] >= limit:
                    box.update(i=box["i"] + 1, looks=0)
            under = [i for i in screens.PROBES if self.parks and self.parks[-1] == G.on_slot(i)]
            return reader(frame, () if dialogue else under), W, H

        def click(*at):
            self.clicks.append(at)
            if advance:
                box.update(i=min(box["i"] + 1, len(frames) - 1), looks=0)

        screens.walk(look, click, lambda *at: self.parks.append(at), lambda s: box.update(t=box["t"] + s), lambda: box["t"], self.notes.append)

    def stops(self, reason, frames, clicks, **more):
        with self.assertRaisesRegex(screens.Stop, f"^{reason}$"):
            self.walk(frames, **more)
        self.assertEqual(len(self.clicks), clicks)

    def test_whole_way(self):
        self.walk([([], 5), MAPS, AI, TUTORIAL, *MENUS, ([], 9), (status() + [("Hello there", 380, 600)], 4), status()])
        self.assertEqual(self.notes, [n for n, _ in screens.ORDER])
        self.assertEqual(len(self.clicks), 7)
        self.assertEqual(self.parks[:7], [G.rest()] * 7)
        self.assertEqual(set(self.parks[7:]), {G.on_slot(i) for i in screens.PROBES})
        self.walk([*MENUS, status()])
        self.assertEqual(len(self.clicks), 4)

    def test_refusals(self):
        self.stops("no_known_screen_after_launch", [[]], 0)
        self.stops("no_known_screen_after_main_menu", [MENUS[0]], 1, advance=False)
        self.stops("no_known_screen_after_ready_character", [*MENUS, []], 4)
        self.stops("no_known_screen_after_ready_character", [*MENUS, status() + [("Hello there", 380, 600)]], 4)
        self.stops("no_known_screen_after_ready_character", [*MENUS, status()], 4, dialogue=True)
        self.stops("went_back_to_main_menu", [MENUS[0], MENUS[1], MENUS[0]], 2)
        self.stops("skipped_single_player", [MENUS[0], MENUS[2]], 1)
        self.stops("no_known_screen_after_launch", [status()], 0)

    def test_slow_reading_still_gets_enough_looks_and_ends(self):
        time = iter(range(0, 10**6, 40))  # every reading of the clock is 40 s later
        looks = []

        def look():
            looks.append(1)
            return reader([]), W, H
        with self.assertRaisesRegex(screens.Stop, "after_launch"):
            screens.walk(look, None, lambda *at: None, lambda s: None, lambda: next(time))
        self.assertEqual(len(looks), screens.MIN_LOOKS + 1)  # the first only measures the window

    def test_one_look_is_not_enough(self):
        self.stops("no_known_screen_after_launch", [(MENUS[0], 2), []], 0)


class Source(unittest.TestCase):
    """The positions above are copies. If the engine moves something, this fails first."""

    def test_literals_still_in_the_engine(self):
        def flat(name):
            return re.sub(r"\s+", "", (UI / name).read_text(errors="replace"))
        for name, parts in ANCHORS.items():
            source = flat(name)
            for part in parts:
                self.assertIn(re.sub(r"\s+", "", part), source, name)


ANCHORS = {
    "modern_ui.c": ["controls_enabled=intgame_mode_get()!=INTGAME_MODE_DIALOG", "draw_bottom_bar(pc,controls_enabled,false)",
                    "GOLD = {210, 178, 105, 255}", "(SDL_FRect){x, y, 28, 35}",
                    "fminf(canvas_w/1672.0f,canvas_h/941.0f)", "rows[]={333,432,530,628}", "bounds.x+662*scale", "348*scale,83*scale",
                    "bounds.x+640*scale,bounds.y+162*scale,392*scale,83*scale", "type==MM_WINDOW_SINGLE_PLAYER?10:50", "first=296+(5-info->num_buttons-(int)replay)*42",
                    "bounds.x+645*scale,bounds.y+first*scale,382*scale,72*scale", 'tr("Tutoriel","Tutorial")', "first+=84",
                    'if(!c.editable) { char count[32];snprintf(count,sizeof(count),"%d / %d",c.index,c.count); centered(0,count,left+lw/2,y+269,MUTED);',
                    "{left,y+716,280,54},501,menu_text(7002)", "{x+w-310,y+716,280,54},500,menu_text(7003)"],
    "modern_top_bar.inc": ["if(!available)fill(r,(SDL_Color){0,0,0,95});", "outline((SDL_FRect){r.x+2,r.y+2,r.w-4,r.h-4},GOLD);"],
    "modern_bottom_bar.inc": ["slots[]={536,641,746,850,951,1048,1146,1248,1354,1458}", "widths[]={94,94,94,93,91,91,91,94,94,93}",
                              "bottom_bar_rect(slots[i],11,widths[i],94)", "top_bar_control(r,300+hotbar_offset()+i,available)",
                              "bottom_bar_rect(558,174,963,229)", "r.x+=8;r.y+=4;r.w-=16;r.h-=8", "BOTTOM_BAR_SOURCE_WIDTH 2080.0f"],
    "modern_panels.inc": ["fminf(1000,canvas_w-140)", "footer_top-view_height-32", "fminf(195,choices_height)"],
    "modern_combat.inc": ['"End turn"', '"Auto allies"', '"Manual allies"'],
    "modern_map_startup.inc": ['"Generate HD maps?"', '"Play now"'],
    "modern_expert_prompt.inc": ['"New combat AI"', '"Enable Expert"', '"Keep Classic"'],
    "modern_tutorial.inc": ['"Welcome to the island"', '"Start tutorial"', '"Later"'],
}


class Tools(unittest.TestCase):
    def outlined(self, inset=2, sides="ltr", color=window.GOLD, at=9, drawn=1):
        r, d = G.quick_slot(9), G.density
        left, top, right, bottom = (int(v * d) for v in (r[0] + inset, r[1] + inset, r[0] + r[2] - inset, r[1] + r[3] - inset))
        data = bytearray(W * H * 3)
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                if y > top + (bottom - top) * drawn:
                    continue
                if ("l" in sides and x == left) or ("r" in sides and x == right) or ("t" in sides and y == top):
                    data[(y * W + x) * 3:(y * W + x) * 3 + 3] = bytes(color)
        fake = window.Reader.__new__(window.Reader)
        fake.width, fake.height, fake.density, fake.data = W, H, d, bytes(data)
        return fake.outlined(G.quick_slot(at))

    def test_isolated_check_reports_tool_errors_on_stderr(self):
        import check_isolated
        failure = window.ToolError(["xdotool"], 1, b"broken")
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(check_isolated.subprocess, "Popen", return_value=mock.Mock(pid=937)), \
                mock.patch.object(check_isolated.window, "run", return_value="937"), mock.patch.object(check_isolated.time, "sleep"), \
                mock.patch.object(check_isolated.screens, "walk", side_effect=failure), redirect_stdout(out), redirect_stderr(err):
            self.assertFalse(check_isolated.check("full", ".", Path(tmp)))
        self.assertNotIn("broken", out.getvalue())
        self.assertIn("broken", err.getvalue())

    def test_outline_pixels(self):
        self.assertTrue(self.outlined())
        for bad in (dict(sides="lt"), dict(sides="tr"), dict(sides="lr"), dict(sides=""), dict(color=(180, 40, 29)),
                    dict(color=(132, 112, 66)), dict(color=(170, 138, 65)),
                    dict(inset=4.5), dict(inset=8), dict(at=7), dict(drawn=.6)):  # 4.5: about where a worn item is outlined
            self.assertFalse(self.outlined(**bad), bad)

    def test_error_keeps_stderr_never_stdout(self):
        with self.assertRaises(window.ToolError) as caught:
            window.run(["sh", "-c", "echo SECRET; echo broken >&2; exit 3"])
        self.assertEqual(caught.exception.detail, {"tool": "sh", "rc": 3, "stderr": "broken"})
        self.assertNotIn("SECRET", str(caught.exception) + repr(caught.exception.detail))
        with self.assertRaises(window.ToolError) as caught:
            window.run(["no-such-tool-937"])
        self.assertEqual(caught.exception.detail["rc"], "not_started")


if __name__ == "__main__":
    unittest.main()
