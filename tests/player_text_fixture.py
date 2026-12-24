"""Production code that makes a stored name or note readable, for the UI tests."""


def function(text, signature):
    start = text.index(signature + '\n{')
    return text[start:text.index('\n}', start) + 2] + '\n'


def legacy_setting_source(ui):
    """The LegacyGameEncoding setting without the text conversion."""
    text = (ui / 'modern_player_text.inc').read_text(encoding='utf-8')
    return text[text.index('#define GAME_TEXT_LEGACY_ENCODING_ENV'):text.index('/* Classic can show')]


def player_text_source(ui):
    """modern_ui_player_text and everything it calls. Needs SDL's UTF-8 API,
    SDL_getenv and SDL_strcasecmp, and `static bool settings_loaded`."""
    floating = (ui / 'modern_floating_text.inc').read_text(encoding='utf-8')
    classic = (ui / 'modern_classic_text.inc').read_text(encoding='utf-8')
    return (
        (ui / 'modern_encoding.h').read_text(encoding='utf-8')
        + 'static bool floating_encoding_read;\nstatic GameTextEncoding floating_encoding_value;\n'
        + function(floating, 'static int floating_text_step(const char** text)')
        + function(floating, 'static GameTextEncoding floating_text_encoding(void)')
        + function(classic, 'static bool classic_utf8_tail(const char* p)')
        + (ui / 'modern_player_text.inc').read_text(encoding='utf-8'))
