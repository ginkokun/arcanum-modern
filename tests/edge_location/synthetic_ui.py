"""Draw imitations of the engine's screens in one SDL3 window, for an isolated display only.

Uses the repository's own UI plates and font at the positions in source/src/ui. The world
is a flat colour with a black sawtooth. No game data. Menu words that the engine loads
from the game's message files are stand-ins. A screen advances only when a full click
lands in the right button. Like the engine, it draws its own pointer, turns the pointed or
selected label red and outlines the pointed quick slot. Prints each screen and click.
"""
import ctypes as C
import sys
import time
from pathlib import Path

W, H = 1280, 800
D = H / 900
CW, CH = W / D, H / D
GOLD, IVORY, MUTED, CREAM = (210, 178, 105), (236, 216, 177), (163, 145, 111), (244, 225, 184)
RED, RED_BORDER = (240, 55, 40), (180, 40, 29)
P, F, I = C.c_void_p, C.c_float, C.c_int


class Rect(C.Structure):
    _fields_ = [(n, F) for n in "xywh"]


class Color(C.Structure):
    _fields_ = [(n, C.c_uint8) for n in "rgba"]


class Surface(C.Structure):
    _fields_ = [("flags", C.c_uint32), ("format", C.c_uint32), ("w", I), ("h", I), ("pitch", I), ("pixels", P)]


S, T = C.CDLL("libSDL3.so.0"), C.CDLL("libSDL3_ttf.so.0")
SP = C.POINTER(Surface)
for lib, name, result, args in [
    (S, "SDL_CreateWindow", P, [C.c_char_p, I, I, C.c_uint64]), (S, "SDL_CreateRenderer", P, [P, C.c_char_p]),
    (S, "SDL_GetError", C.c_char_p, []), (S, "SDL_SetRenderDrawColor", C.c_bool, [P] + [C.c_uint8] * 4),
    (S, "SDL_RenderClear", C.c_bool, [P]), (S, "SDL_RenderPresent", C.c_bool, [P]),
    (S, "SDL_RenderFillRect", C.c_bool, [P, C.POINTER(Rect)]), (S, "SDL_LoadPNG", SP, [C.c_char_p]),
    (S, "SDL_CreateTextureFromSurface", P, [P, SP]), (S, "SDL_DestroySurface", None, [SP]), (S, "SDL_DestroyTexture", None, [P]),
    (S, "SDL_RenderTexture", C.c_bool, [P, P, C.POINTER(Rect), C.POINTER(Rect)]), (S, "SDL_PollEvent", C.c_bool, [P]),
    (S, "SDL_GetMouseState", C.c_uint32, [C.POINTER(F), C.POINTER(F)]), (S, "SDL_RenderRect", C.c_bool, [P, C.POINTER(Rect)]),
    (S, "SDL_SetRenderLogicalPresentation", C.c_bool, [P, I, I, I]),
    (S, "SDL_SetRenderDrawBlendMode", C.c_bool, [P, C.c_uint32]), (S, "SDL_SetTextureColorMod", C.c_bool, [P] + [C.c_uint8] * 3),
    (T, "TTF_OpenFont", P, [C.c_char_p, F]), (T, "TTF_SetFontSize", C.c_bool, [P, F]), (T, "TTF_SetFontWrapAlignment", None, [P, I]),
    (T, "TTF_RenderText_Blended", SP, [P, C.c_char_p, C.c_size_t, Color]),
    (T, "TTF_RenderText_Blended_Wrapped", SP, [P, C.c_char_p, C.c_size_t, Color, I]),
]:
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args


class Ui:
    def __init__(self, assets):
        if not S.SDL_Init(0x20) or not T.TTF_Init():
            sys.exit("init: " + S.SDL_GetError().decode())
        self.r = S.SDL_CreateRenderer(S.SDL_CreateWindow(b"synthetic-937", W, H, 0), None)
        self.font = T.TTF_OpenFont(str(assets / "Book.ttf").encode(), 42)
        if not self.r or not self.font:
            sys.exit("window: " + S.SDL_GetError().decode())
        self.art, self.cache, self.mouse = {}, {}, (-1, -1)
        for name in ("main-menu", "single-player", "menu-background", "confirmation", "bottom-bar"):
            surface = S.SDL_LoadPNG(str(assets / f"{name}.png").encode())
            if not surface:
                sys.exit("image: " + S.SDL_GetError().decode())
            self.art[name] = (S.SDL_CreateTextureFromSurface(self.r, surface), surface[0].w, surface[0].h)

    def rect(self, r):
        return C.byref(Rect(*(v * D for v in r)))

    def fill(self, r, color):
        S.SDL_SetRenderDrawColor(self.r, *color, 255)
        S.SDL_RenderFillRect(self.r, self.rect(r))

    def shade(self, r, color, alpha):
        S.SDL_SetRenderDrawBlendMode(self.r, 1)
        S.SDL_SetRenderDrawColor(self.r, *color, alpha)
        S.SDL_RenderFillRect(self.r, self.rect(r))
        S.SDL_SetRenderDrawBlendMode(self.r, 0)

    def outline(self, r, color):  # outline(), scaled by SDL as in the engine
        S.SDL_SetRenderLogicalPresentation(self.r, int(CW), int(CH), 2)
        S.SDL_SetRenderDrawColor(self.r, *color, 255)
        S.SDL_RenderRect(self.r, C.byref(Rect(*r)))
        S.SDL_SetRenderLogicalPresentation(self.r, 0, 0, 0)

    def hot(self, r):
        return r[0] <= self.mouse[0] < r[0] + r[2] and r[1] <= self.mouse[1] < r[1] + r[3]

    def pointer(self):  # render_cursor: 28x35 units, tip at the pointer; a stand-in arrow
        for i in range(35):
            w = 28 * min(i + 1, 25) / 25 if i < 25 else 28 * (35 - i) / 10
            self.fill((self.mouse[0], self.mouse[1] + i, w, 1), (30, 26, 20))
            if w > 4:
                self.fill((self.mouse[0] + 2, self.mouse[1] + i, w - 4, 1), (220, 214, 200))

    def image(self, name, dst, src=None, shade=255):
        texture = self.art[name][0]
        S.SDL_SetTextureColorMod(texture, shade, shade, shade)
        S.SDL_RenderTexture(self.r, texture, C.byref(Rect(*src)) if src else None, self.rect(dst))

    def ink(self, text, size, color, wrap=0, align=1):
        """Texture, width, height, first and last inked row, in output pixels."""
        key = (text, round(size, 2), color, round(wrap), align)
        if key not in self.cache:
            T.TTF_SetFontSize(self.font, size)
            T.TTF_SetFontWrapAlignment(self.font, align)
            raw, c = text.encode(), Color(*color, 255)
            s = T.TTF_RenderText_Blended_Wrapped(self.font, raw, 0, c, round(wrap)) if wrap else T.TTF_RenderText_Blended(self.font, raw, 0, c)
            w, h, pitch = s[0].w, s[0].h, s[0].pitch
            data = C.string_at(s[0].pixels, pitch * h)
            rows = [y for y in range(h) if any(data[y * pitch + 3:y * pitch + w * 4:4])]
            self.cache[key] = (S.SDL_CreateTextureFromSurface(self.r, s), w, h, rows[0], rows[-1] + 1)
            S.SDL_DestroySurface(s)
        return self.cache[key]

    def text(self, text, x, y, size, color, wrap=0, align=0):
        t, w, h, _, _ = self.ink(text, size * D, color, wrap * D, align)
        S.SDL_RenderTexture(self.r, t, None, C.byref(Rect(x * D, y * D, w, h)))
        return h / D

    def label(self, r, text, color, size=20):  # button_label, centred
        t, w, h, top, bottom = self.ink(text, size * D, color)
        s = min(1, r[2] * D / w)
        S.SDL_RenderTexture(self.r, t, None, C.byref(Rect((r[0] + r[2] / 2) * D - w * s / 2, (r[1] + r[3] / 2) * D - (top + bottom) * s / 2, w * s, h * s)))

    def plate_label(self, r, text, color):  # main_menu_label
        for shade, dy in (((12, 7, 3), 1.5), (color, 0)):
            t, w, h, top, bottom = self.ink(text, 42 * D, shade)
            s = min(1, (r[2] - r[3] * .65) * D / w, r[3] * .46 * D / (bottom - top))
            S.SDL_RenderTexture(self.r, t, None, C.byref(Rect((r[0] + r[2] / 2) * D - w * s / 2, (r[1] + r[3] / 2 + dy) * D - (top + bottom) * s / 2, w * s, h * s)))

    def plaque(self, r, hot=False):
        self.image("main-menu", r, (662, 432, 348, 83))
        if hot:
            self.outline((r[0] + 3, r[1] + 3, r[2] - 6, r[3] - 6), RED_BORDER)

    def button(self, r, word, color):
        self.plaque(r, self.hot(r))
        self.plate_label(r, word, RED if self.hot(r) else color)


def menu_rect(x, y, w, h):
    s = min(CW / 1672, CH / 941)
    return (CW - 1672 * s) / 2 + x * s, (CH - 941 * s) / 2 + y * s, w * s, h * s


def bar(x, y, w, h):
    s = 980 / 2080
    return (CW - 980) / 2 + x * s, CH - 10 - 436 * s + y * s, w * s, h * s


def main_menu(ui, words=("Single Player", "Options", "Credits", "Exit Game")):
    ui.image("main-menu", menu_rect(0, 0, 1672, 941))
    rows = [menu_rect(662, y, 348, 83) for y in (333, 432, 530, 628)]
    for r, word in zip(rows, words):
        ui.button(r, word, CREAM)
    ui.text("v1.0.10", CW - 90, CH - 36, 20, MUTED)
    return rows[0]


def navigation(ui, title, words, wanted):
    ui.image("single-player", menu_rect(0, 0, 1672, 941))
    ui.plate_label(menu_rect(640, 162, 392, 83), title, GOLD)
    first = 296 + (5 - len(words)) * 42
    rows = [menu_rect(645, first + i * 84, 382, 72) for i in range(len(words))]
    for r, word in zip(rows, words):
        ui.button(r, word, IVORY)
    return rows[words.index(wanted)]


def startup(ui, title, body, choices, wanted, selected=None):
    ui.image("menu-background", (0, 0, CW, CH), shade=140)
    x, w = CW / 2 - 368, 736
    heights = [ui.ink(t, 20 * D, MUTED, 552 * D)[2] / D + 12 for t in body]
    first = 138 + 32 + sum(heights) + 22
    total = 360 + first + (len(choices) - 1) * 68 - 212
    y = (CH - total) / 2
    ui.image("confirmation", (x, y, w, 360), (0, 0, 1472, 720), 170)
    ui.fill((x + 40, y + 138, w - 80, total - 180), (24, 16, 10))
    ui.plate_label((CW / 2 - 105, y + 66, 210, 66), "Arcanum", GOLD)
    ui.label((x + 92, y + 138, 552, 32), title, IVORY, 24)
    top = y + 170
    for t, h in zip(body, heights):
        ui.text(t, x + 92, top + 12, 20, MUTED, 552, 1)
        top += h
    rows = [(CW / 2 - 210, y + first + i * 68, 420, 64) for i in range(len(choices))]
    for r, word in zip(rows, choices):
        hot = word == selected or ui.hot(r)
        ui.plaque(r, hot)
        ui.label(r, word, RED if hot else IVORY)
    return rows[choices.index(wanted)]


def character(ui, ready=True):
    ui.image("menu-background", (0, 0, CW, CH), shade=110)
    w = min(1360, CW - 40)
    x, y = (CW - w) / 2, (CH - 800) / 2
    left, right, rw = x + 30, x + 425, w - 455
    ui.image("single-player", (x, y, w, 800), (570, 70, 530, 670))  # frame(): panel wood under a dark wash
    ui.shade((x + 24, y + 24, w - 48, 752), (8, 5, 3), 165)
    ui.label((CW / 2 - 200, y + 18, 400, 40), "Choose Character", GOLD, 30)
    ui.fill((left + 98, y + 97, 164, 164), (70, 60, 50))
    if ready:
        ui.label((left, y + 269, 360, 22), "1 / 13", MUTED)
    else:
        ui.label((left, y + 267, 360, 30), "Import portrait…", IVORY)
    for i, t in enumerate(("Test Person", "Gender", "Male", "Race", "Human", "Background", "None")):
        ui.label((left, y + (315, 386, 424, 478, 516, 570, 616)[i], 360, 28), t, GOLD if i in (0, 2, 4, 6) else MUTED)
    for i, t in enumerate(("Strength", "Constitution", "Dexterity", "Beauty", "Intelligence", "Willpower", "Perception", "Charisma")):
        sx, sy = right + i // 4 * rw / 2, y + 145 + i % 4 * 39
        ui.text(t, sx, sy, 20, GOLD)
        ui.text("8", sx + rw / 2 - 55, sy, 24, GOLD)
    for r, t in (((left, y + 716, 280, 54), "Back"), ((x + w - 310, y + 716, 280, 54), "Next")):
        ui.button(r, t, IVORY)
    return x + w - 310, y + 716, 280, 54


def world(ui):
    ui.fill((0, 0, CW, CH), (96, 80, 64))
    for y in range(0, round(CH), 2):
        x = CW * .62 + abs(y % 40 - 20) * 2
        ui.fill((x, y, CW - x, 2), (0, 0, 0))


def hud(ui, message="", combat=False, realtime=False, status="Level 1   ·   14:05", controls=True):
    for sx, sw, dx in ((0, 1045, 0), (1136, 1035, 1045)):
        ui.image("bottom-bar", bar(dx, 0, sw, 436), (sx, 0, sw, 436))
    for i, sx in enumerate((536, 641, 746, 850, 951, 1048, 1146, 1248, 1354, 1458)):
        x, y, w, h = bar(sx + 8, 19, 78, 78)
        slot = bar(sx, 11, (94, 94, 94, 93, 91, 91, 91, 94, 94, 93)[i], 94)  # top_bar_control
        if not controls:
            ui.shade(slot, (0, 0, 0), 95)
        elif ui.hot(slot):
            ui.outline((slot[0] + 2, slot[1] + 2, slot[2] - 4, slot[3] - 4), GOLD)
        ui.text(str((i + 1) % 10), x + 3, y + h - 24, 20, GOLD)
    ui.label(bar(37, 371, 92, 43), "40 / 40", GOLD)
    ui.label(bar(1951, 371, 92, 43), "35 / 35", GOLD)
    ui.label(bar(230, 198, 185, 51), "250", GOLD)
    x, y, w, h = bar(558, 174, 963, 229)
    x, y, w, h = x + 8, y + 4, w - 16, h - 8
    if combat:
        ui.text("Test Person", x + 52, y, 20, GOLD)
        ui.text("AP  8 / 8", x + 52, y + 24, 20, GOLD)
        for r, t in (((x, y + h - 30, w * .27, 30), "Manual allies"), ((x + w * .445, y + h - 30, w * .265, 30), "Turn-based"), ((x + w * .71 + 6, y + h - 30, w * .29 - 6, 30), "End turn [Space]")):
            ui.fill(r, (54, 38, 21))
            ui.label(r, t, IVORY, 18)
    else:
        if realtime:
            h -= 36
            ui.label((x + w * .445, y + h + 6, w * .265, 30), "Real time", IVORY, 18)
        if "\n" in message:
            ui.text(message, x, y, 20, GOLD, w, 0)
        else:
            ui.label((x, y, w, h), message or status, GOLD if message else MUTED)


def dialogue(ui, silent=False):
    world(ui)
    hud(ui, controls=False)
    if silent:  # as if OCR missed every reply
        return
    top = bar(0, 0, 0, 0)[1]
    ui.fill((202, top - 128, 1076, 112), (18, 14, 10))
    for i, t in enumerate(("Who are you?", "Tell me what happened here.", "I have to go now.")):
        ui.text(str(i + 1), 220, top - 112 + i * 32, 20, IVORY)
        ui.text(t, 260, top - 112 + i * 32, 20, IVORY)


PROMPTS = {
    "maps_prompt": lambda ui: startup(ui, "Generate HD maps?", ["Maps are generated from your installed game files.", "5 to 10 min depending on your PC  ·  About 8 GB on disk", "Resume from Options > Graphics > HD maps."], ["Start generation…", "Play now", "Skip and don’t ask again"], "Play now", "Play now"),
    "ai_prompt": lambda ui: startup(ui, "New combat AI", ["Enemies and automatic allies consider light, obstacles and hazards. They plan their turn or reassess the situation between actions in real time.", "Companions can switch weapons and use consumables, including rare ones. Recognized quest items are protected. You can take manual control at any time.", "Game difficulty stays the same. You can adjust enemy and ally AI separately in Options, under Game."], ["Enable Expert", "Keep Classic"], "Keep Classic"),
    "tutorial_prompt": lambda ui: startup(ui, "Welcome to the island", ["Discover what makes Arcanum Renaissance different from the base game. Meet the guard and learn to travel and fight together."], ["Start tutorial", "Later", "Don’t ask again"], "Later"),
}
SINGLE = ["New Game", "Load Game", "Last Save", "View Intro", "Back"]
SCREENS = dict(
    PROMPTS, main_menu=main_menu,
    main_menu_foreign=lambda ui: main_menu(ui, ("Un joueur", "Options", "Crédits", "Quitter")),
    single_player=lambda ui: navigation(ui, "Single Player", SINGLE, "New Game"),
    single_player_tutorial=lambda ui: navigation(ui, "Single Player", ["Tutorial"] + SINGLE, "New Game"),
    new_or_ready=lambda ui: navigation(ui, "New Game", ["Choose Character", "New Character", "Back"], "Choose Character"),
    ready_character=character, new_character=lambda ui: character(ui, False),
    blank=lambda ui: ui.fill((0, 0, CW, CH), (0, 0, 0)), dialogue=dialogue,
    silent_dialogue=lambda ui: dialogue(ui, True),
    message=lambda ui: (world(ui), hud(ui, "You have found a hidden object."))[0],
    combat=lambda ui: (world(ui), hud(ui, combat=True))[0],
    realtime=lambda ui: (world(ui), hud(ui, realtime=True))[0],
    hover=lambda ui: (world(ui), hud(ui, "A wooden crate\nLevel 1   ·   14:05"))[0],
    no_hud=world, play=lambda ui: (world(ui), hud(ui))[0],
)
MENUS = ["main_menu", "single_player_tutorial", "new_or_ready", "ready_character"]
SCENARIOS = {
    "full": ["blank@3", "maps_prompt", "ai_prompt", "tutorial_prompt", *MENUS, "blank@3", "dialogue@9", "silent_dialogue@9", "message@6", "play"],
    "returning": ["main_menu", "single_player", "new_or_ready", "ready_character", "play"],
    "always_blank": ["blank"], "foreign": ["main_menu_foreign"], "frozen": ["main_menu@99"],
    "back": ["main_menu", "single_player", "main_menu"], "skipped": ["main_menu", "new_or_ready"],
    "wrong_character_screen": ["main_menu", "single_player", "new_or_ready", "new_character"],
    "only_dialogue": [*MENUS, "dialogue"], "only_silent_dialogue": [*MENUS, "silent_dialogue"], "only_combat": [*MENUS, "combat"], "only_no_hud": [*MENUS, "no_hud"],
}


def main(scenario, assets):
    ui = Ui(Path(assets))
    steps = SCENARIOS.get(scenario) or [scenario]
    event = (C.c_uint8 * 256)()
    index, entered, down = 0, time.monotonic(), False
    print("screen", steps[0], flush=True)
    while True:
        name, _, seconds = steps[index].partition("@")
        mx, my = F(), F()
        S.SDL_GetMouseState(C.byref(mx), C.byref(my))
        ui.mouse = mx.value / D, my.value / D
        S.SDL_SetRenderDrawColor(ui.r, 0, 0, 0, 255)
        S.SDL_RenderClear(ui.r)
        # "status=Level 7 · 09:41" shows ordinary play with that line.
        target = (world(ui), hud(ui, status=name[7:]))[0] if name.startswith("status=") else SCREENS[name](ui)
        ui.pointer()
        S.SDL_RenderPresent(ui.r)
        advance = bool(seconds) and time.monotonic() - entered > float(seconds)
        while S.SDL_PollEvent(event):
            kind = C.cast(event, C.POINTER(C.c_uint32))[0]
            if kind == 0x100:
                return
            if kind in (0x401, 0x402):
                x, y = (v / D for v in C.cast(event, C.POINTER(F))[7:9])
                hit = bool(target) and target[0] <= x < target[0] + target[2] and target[1] <= y < target[1] + target[3]
                if kind == 0x402:
                    print("click", name, "hit" if hit and down else "miss", flush=True)
                    advance |= hit and down and not seconds
                down = hit and kind == 0x401
        if advance and index + 1 < len(steps):
            index, entered, down = index + 1, time.monotonic(), False
            print("screen", steps[index], flush=True)
        time.sleep(.03)


if __name__ == "__main__":
    main(*sys.argv[1:])
