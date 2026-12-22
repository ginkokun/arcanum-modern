"""Recognise the engine's own screens from text in fixed slots, and walk from launch to ordinary play.

Positions and the state order come from source/src/ui (modern_ui.c, mainmenu_ui.c,
modern_bottom_bar.inc, modern_startup.inc). A label only counts at the place where
the engine draws it: "Single Player" and "New Game" are each a button on one screen
and the title of the next. Anything unknown, partial or ambiguous is never clicked.
"""
from concurrent.futures import ThreadPoolExecutor
import re

# (state, may be absent). Clicks may only move forward through this list.
ORDER = (("maps_prompt", True), ("ai_prompt", True), ("tutorial_prompt", True), ("main_menu", False),
         ("single_player", False), ("new_or_ready", False), ("ready_character", False), ("play", False))
RANK = {name: i for i, (name, _) in enumerate(ORDER)}
STATUS = re.compile(r"^[^\W\d]{2,}( [^\W\d]+)* ?\d{1,3} ([01]\d|2[0-3]):[0-5]\d$")
COUNT = re.compile(r"^(\d{1,3}) ?/ ?(\d{1,3})$")
LIMITS = (90, 120, 25)  # seconds: startup films, world load, one menu step
MIN_LOOKS = 4  # a slow computer still gets this many looks at a step before the walk gives up


def density(height):
    return max(height / 900, 0.5)  # update_geometry: output pixels per canvas unit


class Stop(RuntimeError):
    """A named refusal. Carries no text read from the screen."""


def clean(text):
    """Lower case, without stray marks around words. Digits, letters and "/ : ?" stay."""
    return " ".join(re.sub(r"[^\w/:?]|_", " ", text.lower()).split())


class Screen:
    """`read(rect, mode)` returns [(text, centre x, centre y)] inside a rectangle, in canvas units."""

    def __init__(self, read, width, height):
        self.density = density(height)
        self.w, self.h = width / self.density, height / self.density
        self.read = read
        self.menu_scale = min(self.w / 1672, self.h / 941)

    def lines(self, rect):
        return [(t, x, y) for raw, x, y in self.read(rect, "block") if (t := clean(raw))]

    def one(self, rect, mode="slot"):
        """The single line in a slot, else None. OCR may return one line as several pieces."""
        found = sorted((x, y, t) for raw, x, y in self.read(rect, mode) if (t := clean(raw)))
        if not found or max(y for _, y, _ in found) - min(y for _, y, _ in found) > 8:
            return None
        return " ".join(t for _, _, t in found)

    def plate(self, rect):
        """The label of an ornate button, without the metal corners at its sides."""
        x, y, w, h = rect
        text = self.one((x + w * .09, y + h * .16, w * .82, h * .68), "plate")
        return text if text and sum(c.isalpha() for c in text) >= 2 else None

    def pixel(self, rect):
        x, y, w, h = rect
        return round((x + w / 2) * self.density), round((y + h / 2) * self.density)

    def menu(self, x, y, w, h):
        s = self.menu_scale
        return (self.w - 1672 * s) / 2 + x * s, (self.h - 941 * s) / 2 + y * s, w * s, h * s

    def bar(self, x, y, w, h):
        s = min(980, self.w - 16) / 2080
        return (self.w - 2080 * s) / 2 + x * s, self.h - 10 - 436 * s + y * s, w * s, h * s

    def status_rect(self):
        x, y, w, h = self.bar(558, 174, 963, 229)
        return x + 8, y + 4, w - 16, h - 8

    def column(self):  # startup prompts, inside their button corners
        return self.w / 2 - 180, 60, 360, self.h - 120

    # Each matcher returns the pixel to click, or None.
    def prompt(self, title, wanted, others):
        column = self.lines(self.column())

        def centred(text):
            return [(cx, cy) for t, cx, cy in column if t == text and abs(cx - self.w / 2) < 24]
        if len(centred(title)) != 1 or any(len(centred(o)) != 1 for o in others):
            return None
        hit = centred(wanted)
        return self.pixel((*hit[0], 0, 0)) if len(hit) == 1 else None

    def maps_prompt(self):
        return self.prompt("generate hd maps?", "play now", [])

    def ai_prompt(self):
        return self.prompt("new combat ai", "keep classic", ["enable expert"])

    def tutorial_prompt(self):
        return self.prompt("welcome to the island", "later", ["start tutorial"])

    def main_menu(self):
        rows = [self.menu(662, y, 348, 83) for y in (333, 432, 530, 628)]
        return self.pixel(rows[0]) if self.plate(rows[0]) == "single player" and all(map(self.plate, rows)) else None

    def navigation(self, title, count, tutorial):
        if self.one(self.menu(640, 162, 392, 83)) != title:
            return None
        first = 296 + (5 - count - tutorial) * 42
        rows = [self.menu(645, first + i * 84, 382, 72) for i in range(count + tutorial)]
        texts = []
        for r in rows:  # stop at the first gap: reading is the slow part
            texts.append(self.plate(r))
            if not texts[-1] or (tutorial and texts[0] != "tutorial"):
                return None
        return rows[tutorial:], texts[tutorial:]

    def single_player(self):
        for tutorial in (0, 1):
            found = self.navigation("single player", 5, tutorial)
            if found and found[1][0] == "new game" and found[1].count("new game") == 1:
                return self.pixel(found[0][0])
        return None

    def new_or_ready(self):
        # Row 0 opens the ready-made characters in mainmenu_ui_pick_new_or_pregen_buttons.
        found = self.navigation("new game", 3, 0)
        return self.pixel(found[0][0]) if found else None

    def ready_character(self):
        w = min(1360, self.w - 40)
        x, y = (self.w - w) / 2, (self.h - 800) / 2
        # The "n / total" counter is drawn only for ready-made characters.
        count = COUNT.match(self.one((x + 130, y + 266, 160, 28), "dim") or "")
        back, accept = (x + 30, y + 716, 280, 54), (x + w - 310, y + 716, 280, 54)
        if not count or not 1 <= int(count[1]) <= int(count[2]) or not self.plate(back) or not self.plate(accept):
            return None
        return self.pixel(accept)

    def play(self):
        """Ordinary play only: the level and clock line, alone in its HUD slot, with no dialogue above."""
        x, y, w, h = self.status_rect()
        text = self.one((x, y + h / 2 - 17, w, 34), "dim")
        if not text or not STATUS.match(text) or self.dialogue():
            return None
        # Any other line in the slot (message, hover text, real-time combat button) is a refusal.
        if any(abs(cy - (y + h / 2)) > 12 and sum(c.isalnum() for c in t) >= 3 for t, _, cy in self.lines((x, y, w, h))):
            return None
        return self.pixel(self.status_rect())

    def dialogue(self):
        # Replies sit directly above the HUD, which keeps showing the same status line.
        top = self.bar(0, 0, 0, 0)[1]
        band = ((self.w - min(1000, self.w - 140)) / 2, top - 243, 560, 227)
        return any(sum(c.isalnum() for c in t) >= 3 for t, _, _ in self.lines(band))

    def combat(self):
        # Drawn only by draw_tactical_bottom_content.
        return any(word in t for t, _, _ in self.lines(self.status_rect()) for word in ("end turn", "manual allies", "auto allies"))


def classify(read, width, height):
    """(state, click pixel), or (None, None) when nothing matches completely."""
    screen = Screen(read, width, height)
    if screen.combat():
        raise Stop("combat_not_expected")
    screen.lines(screen.column())  # read once, for all three prompts
    names = [name for name, _ in ORDER]
    with ThreadPoolExecutor(len(names)) as pool:  # each reads its slots with separate OCR processes
        places = list(pool.map(lambda name: getattr(screen, name)(), names))
    found = [(name, at) for name, at in zip(names, places) if at]
    if len(found) > 1:
        raise Stop("screen_ambiguous")
    return found[0] if found else (None, None)


def walk(look, click, park, sleep, clock, note=lambda state: None, limits=LIMITS):
    """Click through to ordinary play. `look` returns (read, width, height).

    A screen must be recognised twice in a row, at the same place, before any click.
    Each screen is clicked once. The play screen is never clicked.
    """
    done, since, previous, looks = -1, clock(), (None, None), 0
    while True:
        limit = limits[0 if done < 0 else 1 if done == RANK["ready_character"] else 2]
        if clock() - since > limit and looks >= MIN_LOOKS:
            raise Stop("no_known_screen_after_" + (ORDER[done][0] if done >= 0 else "launch"))
        looks += 1
        read, width, height = look()
        current = classify(read, width, height)
        state, at = current
        if state is None or current != previous:
            previous = current
            sleep(1)
            continue
        rank = RANK[state]
        if rank == done:  # still closing: wait, never click twice
            sleep(1)
            continue
        if rank < done:
            raise Stop("went_back_to_" + state)
        missed = [name for name, optional in ORDER[done + 1:rank] if not optional]
        if missed:
            raise Stop("skipped_" + missed[0])
        note(state)
        if state == "play":
            return
        click(*at)
        if state == "ready_character":
            # Over the HUD the engine shows no hover text, so the status line stays visible.
            screen = Screen(None, width, height)
            park(*screen.pixel(screen.status_rect()))
        done, since, previous, looks = rank, clock(), (None, None), 0
