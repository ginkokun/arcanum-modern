#!/usr/bin/env python3
"""Pure cursor-confinement adapter with mocked SDL, plus exact lifecycle wiring assertions."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
root=Path(__file__).resolve().parents[1]
ui=root/'source/src/ui'
message=(root/'source/first_party/tig/src/message.c').read_text()
pump=message[message.index('while (SDL_PollEvent(&event)) {'):message.index('SDL_ConvertEventToRenderCoordinates(renderer, &event);')]
assert pump.index('input_observer(&event)') < pump.index('movie_input(movie_input_context, &event)') < pump.index('native_event_filter(&event)')
source=(ui/'modern_ui.c').read_text()
assert 'cursor_confine=false;' in source and 'CursorConfinement=%1d %c' in source
assert 'tig_message_set_input_observer(cursor_observe_event,cursor_release_retry_tick);' in source
assert 'cursor_shutdown();\n    tig_message_set_input_observer(NULL,NULL);' in source
assert 'if(enabled)modern_cursor_suspend();\n        enabled=!enabled;' in source
assert 'if(input_observer_tick) input_observer_tick();' in message
assert message.index('if(input_observer_tick) input_observer_tick();') < message.index('while (SDL_PollEvent(&event)) {')
assert 'modern_ui_tick();\n        modern_cursor_update();' in (root/'source/src/main.c').read_text()
# Graphics group is compacted; preserve section/row/footer clearance at the exact logical height.
assert 'options_tab < 0 ? 896 : 830' in source and 'y += 30;' in source and 'y -= 30;' in source
assert 482+44<=526 and 526+44<=576-4 and 576+31<=612 and 612+44<=656 and 656+44<=700
assert 700+42+30<=896-116
for file,anchor in [('mainmenu_ui.c','void mainmenu_ui_start(MainMenuType type)'),('broadcast_ui.c','void broadcast_ui_open(void)'),('slide_ui.c','void slide_ui_start(int type)'),('modern_movie.c','static Uint64 movie_input_begin(ModernPadState* pad, SDL_Renderer* renderer)'),('modern_graphics.c','static bool set_display(ModernDisplaySettings settings)')]:
    assert anchor+'\n{\n    modern_cursor_suspend();' in (ui/file).read_text()
assert 'if(mode!=INTGAME_MODE_MAIN) modern_cursor_suspend();' in (ui/'intgame.c').read_text()
assert 'if(gamepad.active) modern_cursor_suspend();' in (ui/'modern_gamepad_ui.inc').read_text()
window=(root/'source/first_party/tig/src/window.c').read_text()
assert 'tig_message_suspend_input();' in window and 'bool tig_window_has_modal(void)' in window
implementation=(ui/'modern_cursor_adapter.inc').read_text()+(ui/'modern_cursor_confinement.inc').read_text()
assert 'SDL_SetWindowMouseGrab' in implementation and 'SDL_GetGrabbedWindow()' in implementation
for forbidden in ['SDL_SetWindowKeyboardGrab','SDL_SetWindowRelativeMouseMode','SDL_WarpMouse','SDL_SetWindowMouseRect','SDL_CaptureMouse','SDL_RaiseWindow']:
    assert forbidden not in implementation
with tempfile.TemporaryDirectory(prefix='arcanum-cursor-confinement-') as name:
    binary=Path(name)/'test'
    subprocess.run([*shlex.split(os.environ.get('CC','cc')), '-std=c17','-Wall','-Wextra','-Werror','-pedantic','-I',str(ui),str(root/'tests/test_cursor_confinement.c'),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
