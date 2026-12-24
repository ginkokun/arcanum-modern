/* Names, save descriptions and map notes typed by the player stay in saves in
 * the encoding used when they were typed, and saves do not record it. With
 * UTF-8 game text and a configured legacy code page, this gives a readable copy
 * of one such field. The stored bytes, file names and game rules keep using the
 * original. It must run on the field alone, before it is put into a sentence. */

#define GAME_TEXT_LEGACY_ENCODING_ENV "ARCANUM_LEGACY_GAME_ENCODING"

static char configured_legacy_encoding[GAME_TEXT_ENCODING_NAME_CAPACITY];
static bool legacy_encoding_known, legacy_encoding_read;
static GameTextEncoding legacy_encoding;

static bool read_legacy_encoding_line(const char* line)
{
    return sscanf(line, " LegacyGameEncoding = %31s", configured_legacy_encoding) == 1;
}

/* Only an exact code page name is a hint. Anything else gives false: a default
 * here would guess the encoding of the player's saves. */
static bool parse_legacy_encoding(const char* name, GameTextEncoding* encoding)
{
    if (!SDL_strcasecmp(name, "windows-1250") || !SDL_strcasecmp(name, "cp1250"))
        *encoding = GAME_TEXT_CP1250;
    else if (!SDL_strcasecmp(name, "windows-1251") || !SDL_strcasecmp(name, "cp1251"))
        *encoding = GAME_TEXT_CP1251;
    else if (!SDL_strcasecmp(name, "windows-1252") || !SDL_strcasecmp(name, "cp1252"))
        *encoding = GAME_TEXT_CP1252;
    else
        return false;
    return true;
}

static void select_legacy_encoding(void)
{
    legacy_encoding_known = parse_legacy_encoding(
        game_text_select_encoding(SDL_getenv(GAME_TEXT_LEGACY_ENCODING_ENV), configured_legacy_encoding),
        &legacy_encoding);
    legacy_encoding_read = true;
}

/* Classic can show a name before the other settings are loaded. */
static bool player_text_legacy(void)
{
    if (!legacy_encoding_read) {
        FILE* file = fopen(GAME_TEXT_SETTINGS_PATH, "r");
        if (file) {
            char line[GAME_TEXT_SETTINGS_LINE_CAPACITY];
            while (fgets(line, sizeof(line), file))
                read_legacy_encoding_line(line);
            fclose(file);
        }
        select_legacy_encoding();
    }
    return legacy_encoding_known;
}

bool modern_ui_player_text_active(void)
{
    return floating_text_encoding() == GAME_TEXT_UTF8 && player_text_legacy();
}

/* Returns `raw` itself when there is nothing to convert, else `buffer`.
 * `limit` is the length at which old versions stopped input at a byte, not at a
 * letter; one more byte could still be inserted before the end. At these two
 * lengths, a field that has a complete UTF-8 letter and ends in the start of
 * another is cut UTF-8. At any other length it is legacy text: "Jos\xE9". */
const char* modern_ui_player_text(const char* raw, size_t limit, char* buffer, size_t capacity)
{
    if (!raw || !capacity) return raw;
    const char* p = raw;
    while (*p && !((unsigned char)*p & 0x80)) p++;
    if (!*p || !modern_ui_player_text_active()) return raw;
    bool letters = false;
    while (*p) {
        const char* current = p;
        int code = floating_text_step(&p);
        if (code < 0) {
            size_t length = (size_t)(current - raw);
            size_t size = strlen(raw);
            if (letters && classic_utf8_tail(current) && (size == limit || size == limit + 1) && length < capacity) {
                memcpy(buffer, raw, length);
                buffer[length] = '\0';
            } else {
                from_encoding(legacy_encoding, raw, buffer, capacity);
            }
            return buffer;
        }
        if (code >= 0x80) letters = true;
    }
    return raw;
}
