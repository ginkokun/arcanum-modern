#!/usr/bin/env python3
"""Check that the credits viewer does not depend on localized bitmaps."""
from pathlib import Path
import re

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
viewer = (ui / "modern_credits.inc").read_text(encoding="utf-8")
pages = (ui / "modern_credit_pages.inc").read_text(encoding="utf-8")
labels = (ui / "modern_credit_team_labels.inc").read_text(encoding="utf-8")

assert [int(i) for i in re.findall(r"case (\d+):", pages)] == list(range(45, 56))
assert "SDL_LoadBMP" not in viewer and "tig_file_extract" not in viewer
assert "rw_sha256" not in viewer
assert "credit_pad_action(&gamepad)" in viewer
assert viewer.count("modern_pad_barrier(&gamepad)") == 2
assert 'tr("Contributeur principal","Core contributor")' in labels
roles = re.findall(r'tr\("([^"]*)","([^"]*)"\) : "([^"]*)"', pages)
assert len({en for _, en, _ in roles}) == 63
assert all(fr and en == fallback for fr, en, fallback in roles)
assert "menu_window(true," in viewer
assert "menu_well(panel)" in viewer
assert "credit_team_layout_in_panel_fallback" in viewer
assert "drawing_menu_window=false" in viewer
print("PASS native credits slides, localization and controller integration")
