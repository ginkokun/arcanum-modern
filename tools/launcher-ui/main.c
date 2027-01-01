/* Native, portable launcher presentation. Update logic lives in tools/launcher.
 * State is private UTF-8 text; stdout pipes actions and submitted feedback to the launcher. */
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#include "stb_image.h"
#define STB_TRUETYPE_IMPLEMENTATION
#include "stb_truetype.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "window_fit.h"
#include "paint.h"
#include "notes.h"

// The website, Discord and GitHub as brass signs, see export-signs.py.
extern const unsigned char modern_signs_png[];
extern const size_t modern_signs_png_size;
static const char* const sign_actions[] = {"website", "discord", "github"};

/* ---- What the launcher says ---- */
static char *state, *status_text, *version_text, *heading, *play_text, *auto_text, *state_notes;
static int percent, automatic, playable, closable = 1, offer;
static int packs_tab, feedback_tab, community_available, community_busy, language;
static int picker_tab, picker_index, picker_cell, picker_scroll, picker_enabled, picker_pending;
static char removal[16]; // The language whose removal is asked about.
static char picker_caption[256] = "Game language";
static char picker_status[4096], picker_cancel[64] = "Cancel";
/* Match the order of CHROME_LABELS in the Rust state producer. */
enum ChromeLabel {
    LABEL_NEWS, LABEL_FEEDBACKS, LABEL_REMOVE, LABEL_REFRESH,
    LABEL_RELEASES, LABEL_SEND, LABEL_PRIVACY, LABEL_GITHUB, LABEL_COUNT
};
enum { LABEL_LIMIT = 128 };
static const char* chrome_labels[LABEL_COUNT];
static const char* const default_labels[LABEL_COUNT][3] = {
    {"News", "Actualités", "Noticias"},
    {"Feedbacks", "Feedbacks", "Opiniones"},
    {"Remove", "Retirer", "Quitar"},
    {"Refresh", "Actualiser", "Actualizar lista"},
    {"Older releases on GitHub", "Anciennes versions sur GitHub", "Versiones anteriores en GitHub"},
    {"Send", "Envoyer", "Enviar"},
    {"Privacy", "Confidentialité", "Privacidad"},
    {"You like it? Star it on GitHub!", "Ça vous plaît ? Une étoile sur GitHub !", "¿Te gusta? ¡Dale una estrella en GitHub!"},
};

/* state.txt.window: what the older window did not know. An older launcher does not write it. */
enum { HD_CARD, PATCH_CARD, CARD_COUNT, MOVIE_LIMIT = 6, PACK_LIMIT = 64, LINK_LIMIT = 256 };
typedef struct Card { const char *kind, *title, *size, *text, *note, *button; } Card;
static struct {
    char* data; // All strings below are parts of it.
    const char *play, *first, *second, *advice, *caption, *name, *selected;
    const char *again, *again_command; // The key beside the lines of a failure.
    const char* draft;                 // Of the message, from the last time.
    const char *improvements, *release_notes, *notes_title, *languages, *auto_start;
    const char *news, *news_styles, *movies;
    const char* questions;           // How many are open. A launcher that says it takes answers by name.
    const char* answers[CARD_COUNT]; // The name of each card that can be installed.
    const char *with, *only;         // The patch with a language: the answer, and the key for the patch alone.
    bool slow, warning, movies_warning, movies_tight, can_choose, improvements_open;
    Card cards[CARD_COUNT];
    struct { const char *command, *title, *size; bool chosen; } movie[MOVIE_LIMIT];
    int movie_count;
    // The list of languages: its keys and the line above them, what belongs to the rows of
    // `state_notes`, and the files that were put into the folder.
    struct { const char *refresh, *zip, *cancel, *note; bool warning, busy; } list;
    struct { const char *command, *id, *version, *update, *remove; } pack[PACK_LIMIT];
    struct { const char *command, *name, *state; bool fits; } zip[PACK_LIMIT];
    int pack_count, zip_count;
    struct { size_t start, end; const char* url; } link[LINK_LIMIT]; // In the published text.
    int link_count;
} extra;

static void action(const char* name) { puts(name); fflush(stdout); }

static const char* default_label(const char* const words[3]) { return words[language == 2 ? 2 : language ? 1 : 0]; }
static const char* chrome_label(enum ChromeLabel label)
{
    return chrome_labels[label] ? chrome_labels[label] : default_label(default_labels[label]);
}

static void read_chrome_labels(char* header)
{
    static const char prefix[] = "\tlabels-v1\t";
    memset(chrome_labels, 0, sizeof(chrome_labels));
    char* field = strchr(header, '\t');
    if (!field || strncmp(field, prefix, sizeof(prefix) - 1) != 0) return;
    field += sizeof(prefix) - 1;
    const char* next_labels[LABEL_COUNT] = {0};
    for (int i = 0; i < LABEL_COUNT; ++i) {
        char* end = strchr(field, '\t');
        if ((end != NULL) != (i < LABEL_COUNT - 1)) return;
        if (end) *end = 0;
        if (strlen(field) > LABEL_LIMIT || strchr(field, '\r')) return;
        for (const char* scan = field; *scan;) {
            const char* before = scan;
            if (SDL_StepUTF8(&scan, NULL) == SDL_INVALID_UNICODE_CODEPOINT && scan == before + 1)
                return;
        }
        if (*field) next_labels[i] = field;
        if (end) field = end + 1;
    }
    memcpy(chrome_labels, next_labels, sizeof(chrome_labels));
}

static char* load_beside(const char* path, const char* suffix, size_t limit)
{
    char name[4096];
    if (snprintf(name, sizeof(name), "%s%s", path, suffix) >= (int)sizeof(name)) return NULL;
    size_t size;
    char* data = SDL_LoadFile(name, &size);
    if (data && size > limit) {
        SDL_free(data);
        data = NULL;
    }
    return data;
}

// True if it is not the same as before.
static bool read_picker(const char* path)
{
    static char* seen;
    char* data = load_beside(path, ".language", 65535);
    if (!data) return false;
    if (seen && !strcmp(seen, data)) {
        SDL_free(data);
        return false;
    }
    char* copy = SDL_strdup(data);
    char* title = strchr(data, '\n');
    char* status = title ? strchr(title + 1, '\n') : NULL;
    char* cancel = status ? strchr(status + 1, '\n') : NULL;
    int enabled, pending;
    bool complete = copy && cancel && sscanf(data, "%d %d", &enabled, &pending) == 2;
    if (complete) {
        *title++ = 0;
        *status++ = 0;
        *cancel++ = 0;
        picker_enabled = enabled;
        picker_pending = pending;
        SDL_utf8strlcpy(picker_caption, title, sizeof(picker_caption));
        SDL_utf8strlcpy(picker_status, status, sizeof(picker_status));
        SDL_utf8strlcpy(picker_cancel, cancel, sizeof(picker_cancel));
        SDL_free(seen);
        seen = copy;
    } else SDL_free(copy);
    SDL_free(data);
    return complete;
}

static void unescape(char* text)
{
    char* out = text;
    for (const char* p = text; *p; ++p) {
        if (*p == '\\' && p[1]) {
            ++p;
            *out++ = *p == 'n' ? '\n' : *p == 't' ? '\t' : *p;
        } else *out++ = *p;
    }
    *out = 0;
}

/* One line for each thing: its name and its values between tabs. Unknown names are skipped. */
static void read_extra(char* data)
{
    enum { FIELD_LIMIT = 8 };
    SDL_free(extra.data);
    SDL_zero(extra);
    extra.data = data;
    for (char* line = data; line && *line;) {
        char* next = strchr(line, '\n');
        if (next) *next++ = 0;
        char* field[FIELD_LIMIT];
        int count = 0;
        for (char* p = line; count < FIELD_LIMIT; ) {
            field[count++] = p;
            p = strchr(p, '\t');
            if (!p) break;
            *p++ = 0;
        }
        for (int i = 0; i < count; ++i) unescape(field[i]);
        const char* name = field[0];
        if (!strcmp(name, "play") && count == 3) {
            extra.play = field[1];
            extra.slow = *field[2] == '1';
        } else if (!strcmp(name, "status") && count == 4) {
            extra.warning = *field[1] == '1';
            extra.first = field[2];
            extra.second = field[3];
        } else if (!strcmp(name, "advice") && count == 2) extra.advice = field[1];
        else if (!strcmp(name, "again") && count == 3) {
            extra.again = field[1];
            extra.again_command = field[2];
        } else if (!strcmp(name, "language") && count == 5) {
            extra.caption = field[1];
            extra.name = field[2];
            extra.selected = field[3];
            extra.can_choose = *field[4] == '1';
        } else if (!strcmp(name, "draft") && count == 2) extra.draft = field[1];
        else if (!strcmp(name, "improvements") && count == 2) extra.improvements = field[1];
        else if (!strcmp(name, "release-notes") && count == 3) {
            extra.release_notes = field[1];
            extra.notes_title = field[2];
        } else if (!strcmp(name, "auto") && count == 2) extra.auto_start = field[1];
        else if (!strcmp(name, "languages") && count == 2) extra.languages = field[1];
        else if (!strcmp(name, "page") && count == 2) extra.improvements_open = !strcmp(field[1], "improvements");
        else if (!strcmp(name, "news") && count == 3) {
            extra.news_styles = field[1];
            extra.news = field[2];
        } else if (!strcmp(name, "link") && count == 4 && extra.link_count < LINK_LIMIT) {
            int i = extra.link_count++;
            extra.link[i].start = strtoul(field[1], NULL, 10);
            extra.link[i].end = strtoul(field[2], NULL, 10);
            extra.link[i].url = field[3];
        } else if (!strcmp(name, "card") && count == 8) {
            int place = !strcmp(field[1], "hd") ? HD_CARD : !strcmp(field[1], "patch") ? PATCH_CARD : CARD_COUNT;
            if (place < CARD_COUNT)
                extra.cards[place] = (Card){field[2], field[3], field[4], field[5], field[6], field[7]};
        } else if (!strcmp(name, "questions") && count == 2) extra.questions = field[1];
        else if (!strcmp(name, "answer") && count == 3) {
            int place = !strcmp(field[1], "hd") ? HD_CARD : !strcmp(field[1], "patch") ? PATCH_CARD : CARD_COUNT;
            if (place < CARD_COUNT) extra.answers[place] = field[2];
        } else if (!strcmp(name, "with") && count == 4 && !strcmp(field[1], "patch")) {
            extra.with = field[2];
            extra.only = field[3];
        } else if (!strcmp(name, "movies") && count == 4) {
            extra.movies_warning = *field[1] == '1';
            extra.movies = field[2];
            extra.movies_tight = *field[3] == '1'; // Another choice can bring the warning.
        } else if (!strcmp(name, "movie") && count == 5 && extra.movie_count < MOVIE_LIMIT) {
            int i = extra.movie_count++;
            extra.movie[i].command = field[1];
            extra.movie[i].title = field[2];
            extra.movie[i].size = field[3];
            extra.movie[i].chosen = *field[4] == '1';
        } else if (!strcmp(name, "list") && count == 7) {
            extra.list.refresh = field[1];
            extra.list.zip = field[2];
            extra.list.cancel = field[3];
            extra.list.note = field[4];
            extra.list.warning = *field[5] == '1';
            extra.list.busy = *field[6] == '1';
        } else if (!strcmp(name, "pack") && count == 6 && extra.pack_count < PACK_LIMIT) {
            int i = extra.pack_count++;
            extra.pack[i].command = field[1];
            extra.pack[i].id = field[2];
            extra.pack[i].version = field[3];
            extra.pack[i].update = field[4];
            extra.pack[i].remove = field[5];
        } else if (!strcmp(name, "zip") && count == 5 && extra.zip_count < PACK_LIMIT) {
            int i = extra.zip_count++;
            extra.zip[i].command = field[1];
            extra.zip[i].name = field[2];
            extra.zip[i].state = field[3];
            extra.zip[i].fits = *field[4] == '1';
        }
        line = next;
    }
}

/* ---- What is on the board ---- */
enum View { NEWS_VIEW, IMPROVEMENTS_VIEW, FEEDBACK_VIEW, LANGUAGES_VIEW };
static bool has_improvements(void) { return extra.improvements != NULL; }
static enum View view(void)
{
    return packs_tab ? LANGUAGES_VIEW : feedback_tab ? FEEDBACK_VIEW : extra.improvements_open && has_improvements() ? IMPROVEMENTS_VIEW : NEWS_VIEW;
}

/* In the order of the Tab key. */
enum Item {
    NOTHING = -1, PLAY, LANGUAGE, AGAIN, NEWS, IMPROVEMENTS, FEEDBACKS, RELEASES,
    MESSAGE, EMAIL, SEND, PRIVACY, STAR,
    PACK, PACK_END = PACK + 5,
    MOVIE = PACK_END, MOVIE_END = MOVIE + MOVIE_LIMIT,
    INSTALL = MOVIE_END, INSTALL_END = INSTALL + CARD_COUNT,
    PATCH_ONLY = INSTALL_END, AUTO_START, SIGN, SIGN_END = SIGN + 3, ITEM_COUNT = SIGN_END
};
enum { SHOWN = 1, ENABLED = 2 };
static struct { SDL_FRect r; int is; } items[ITEM_COUNT];
static int focus_item = PLAY;
static bool ring_shown;             // Since the keyboard was used to move.
static float mouse_x = -1, mouse_y = -1;
static bool mouse_down;
static struct {
    SDL_Gamepad* device;
    SDL_JoystickID id;
    bool shown;                  // Its buttons are drawn, from the first use until it is gone.
    bool swapped;                // A is on the right.
    bool waits;                  // The ring had to leave Play, and comes back.
    bool answered;               // It was on Install or Try again, which has been pressed.
    Uint32 x_does;
    Uint64 ready, pressed, moved, again, x_since;
    int way_x, way_y, held_x, held_y;
    float stick_x, stick_y, scroll, rest;
} pad;

static Flow news, card_text[CARD_COUNT], list_note, privacy;
enum { NEWS_FLOW, PRIVACY_FLOW = 1 + CARD_COUNT, FLOW_COUNT };
static Flow* flows[FLOW_COUNT] = {&news, &card_text[HD_CARD], &card_text[PATCH_CARD], &privacy};
static SDL_FRect flow_wells[FLOW_COUNT];
static size_t news_body; // Where the published text begins in `news`.

static const float TEXT = 15.2f, CARD_TEXT = 14.6f;
enum { INK = 0xecd8b1, NEWS_INK = 0xdfcdb5, GOLD = 0xc9ac78, BRIGHT = 0xfff0ce, KEY_INK = 0xffe6b4, MUTED = 0xa3916f,
    WARNING = 0xf0a45c, RED = 0xf03728, DONE = 0xd9c07f };
static struct {
    float left, right, top, bottom, line; // `line` is the top of the last line.
    SDL_FRect state, groove, content, title, hint, label, cards[CARD_COUNT], list;
    float big, tabs_end; // The letters of Play; the right end of the tabs.
} at;

static char feedback_text[8001], feedback_email[1025];

static float rounded(float v) { return SDL_floorf(v + .5f); }
static bool question(void) { return offer && !extra.data; } // Asked by an older launcher.
static const char* first_line(void) { return extra.first ? extra.first : status_text ? status_text : ""; }
// During a question an older window offers the movie sizes in this place.
static bool can_choose_language(void) { return extra.name ? extra.can_choose : picker_enabled; }

static const char* improvements_label(void) { return extra.improvements ? extra.improvements : ""; }
static const char* languages_label(void)
{
    static const char* const words[] = {"Manage languages", "Gérer les langues", "Gestionar idiomas"};
    return extra.languages ? extra.languages : default_label(words);
}

static void append(char** text, unsigned char** styles, size_t* size, const char* more, const unsigned char* more_styles, int style)
{
    size_t n = strlen(more);
    char* longer = SDL_realloc(*text, *size + n + 1);
    if (longer) *text = longer;
    unsigned char* marks = SDL_realloc(*styles, *size + n + 1);
    if (marks) *styles = marks;
    if (!longer || !marks) return;
    memcpy(longer + *size, more, n + 1);
    if (more_styles) memcpy(marks + *size, more_styles, n);
    else memset(marks + *size, style, n);
    marks[*size + n] = 0;
    *size += n;
}

/* Try again takes some of the line. */
static float status_width(void) { return at.state.w - (extra.again ? items[AGAIN].r.w + 10 : 0); }
static bool is_long(const char* status) { return text_width(BOOK, TEXT, status) > status_width(); }

/* A status that does not fit on its line, such as an error with a long address,
 * is also shown in full above the news, where it wraps and scrolls. */
static void compose_news(void)
{
    if (!state) return;
    const char *body = NULL, *ranges = NULL;
    if (packs_tab) body = state_notes;
    else if (extra.news) {
        body = extra.news;
        ranges = extra.news_styles;
    } else if (!feedback_tab && !picker_tab) {
        body = state_notes;
        ranges = strstr(state, "|md1:");
        if (ranges && ranges > state + strcspn(state, "\t\n")) ranges = NULL;
    } else if (news.text) return; // What was there stays under the list.
    if (!body) body = "";
    unsigned char* body_styles = read_note_styles(ranges, body);
    char* text = NULL;
    unsigned char* styles = NULL;
    size_t size = 0;
    if (*picker_status && !picker_tab && is_long(picker_status)) {
        append(&text, &styles, &size, picker_status, NULL, 0);
        append(&text, &styles, &size, "\n\n", NULL, 0);
    }
    bool dated = body_styles && (body_styles[0] & NOTE_VERSION);
    const char* title = extra.data ? extra.notes_title : heading;
    if (!dated && !packs_tab && title && *title) {
        append(&text, &styles, &size, title, NULL, NOTE_HEADING | NOTE_STRONG);
        append(&text, &styles, &size, "\n", NULL, 0);
    }
    if (dated) {
        static const char* const words[] = {"Release notes", "Notes de version", "Notas de la versión"};
        append(&text, &styles, &size, extra.release_notes ? extra.release_notes : default_label(words), NULL, NOTE_VERSION);
        append(&text, &styles, &size, " · ", NULL, NOTE_VERSION);
    }
    news_body = size;
    append(&text, &styles, &size, body, body_styles, 0);
    SDL_free(body_styles);
    flow_set(&news, text, styles);
}

static void put_item(enum Item item, SDL_FRect r, bool enabled)
{
    items[item].r = r;
    items[item].is = SHOWN | (enabled ? ENABLED : 0);
}

/* Smaller letters first, and only then a text that scrolls. */
static void fit_card(int card, SDL_FRect box)
{
    static const float sizes[] = {14.6f, 14.25f, 13.95f};
    Flow* f = &card_text[card];
    const char* text = extra.cards[card].text;
    flow_set(f, text ? SDL_strdup(text) : NULL, NULL);
    f->tight = card == HD_CARD && extra.movie_count;
    for (size_t i = 0; i < SDL_arraysize(sizes); ++i) {
        flow_fit(f, box, sizes[i], i ? sizes[i] * 1.27f : 18.6f);
        if (!f->last_top) break;
    }
    flow_wells[1 + card] = (SDL_FRect){box.x - 12, box.y - 6, box.w + 24, box.h + 12};
}

/* The line above the keys of the list. What went wrong takes up to six lines. */
static void fit_note(void)
{
    static const float sizes[] = {15.2f, 14.6f, 13.95f, 14.6f};
    const char* text = extra.list.note;
    flow_set(&list_note, text && *text ? SDL_strdup(text) : NULL, NULL);
    for (size_t i = 0; i < SDL_arraysize(sizes); ++i) {
        flow_fit(&list_note, (SDL_FRect){at.list.x + 8.5f, at.list.y, at.list.w - 17, 18.f * 6}, sizes[i], 18);
        if (list_note.count <= 1) break;
    }
}

/* The two cards beside each other. True when the whole of both texts is in view. */
static bool fit_cards(float share, bool warned)
{
    const SDL_FRect c = at.content;
    float w = rounded((c.w - 10) * share);
    at.cards[HD_CARD] = (SDL_FRect){c.x, c.y, w, c.h};
    at.cards[PATCH_CARD] = (SDL_FRect){c.x + w + 10, c.y, c.w - w - 10, c.h};
    for (int i = 0; i < CARD_COUNT; ++i) {
        const Card* card = &extra.cards[i];
        SDL_FRect r = at.cards[i];
        float end = r.y + r.h - 8;
        // A note of one line, such as "Installed", needs less than a key.
        if (card->button && (*card->button || *card->note))
            end = r.y + r.h - (*card->button || strchr(card->note, '\n') ? 46 : 31);
        if (i == HD_CARD && extra.movie_count) {
            float label_h = warned ? 34.f : 16.f;
            at.label = (SDL_FRect){r.x + 12, r.y + r.h - 87 - label_h, r.w - 24, label_h};
            end = at.label.y - 1;
        }
        fit_card(i, (SDL_FRect){r.x + 12, r.y + 28, r.w - 24, end - r.y - 28});
        // A text that scrolls needs the whole foot for its arrows.
        float foot = r.y + r.h - 46;
        if (card_text[i].last_top && end > foot && card->button && (*card->button || *card->note))
            fit_card(i, (SDL_FRect){r.x + 12, r.y + 28, r.w - 24, foot - r.y - 28});
    }
    return !card_text[HD_CARD].last_top && !card_text[PATCH_CARD].last_top;
}

/* Everything follows from the size of the window and from what the launcher says. */
/* The name of a language makes the words of this key longer. */
static float install_size(const char* label)
{
    size_t letters = SDL_utf8strlen(label);
    return letters > 20 ? 14.5f : letters > 16 ? 15.5f : 17;
}

static void arrange(void)
{
    SDL_zero(items);
    float between = SDL_clamp((canvas_w - 900) / 270.f, 0.f, 1.f), middle = canvas_w / 2.f;
    at.left = rounded(10 + 83 * stage.board + 15);
    at.right = rounded(canvas_w - 10 - 83 * stage.board - 15);
    at.top = rounded(stage.top + 79 * stage.board + 10);
    at.bottom = rounded(stage.top + (BOARD_H - 64) * stage.board - 8);
    at.line = at.bottom - 38;
    at.big = 28 + 2 * between;
    const float w = at.right - at.left;
    SDL_FRect key = {0, at.top, rounded(304 + 26 * between), rounded(56 + 6 * between)};
    key.x = middle - key.w / 2;
    put_item(PLAY, key, playable);
    // In a wide window the field would reach the ornament in the corner.
    float x = rounded(key.x + key.w + 16), y = at.top, list_w = 405, field_w = SDL_min(at.right - x, list_w);
    put_item(LANGUAGE, (SDL_FRect){x, y, field_w, key.h}, picker_pending || can_choose_language());
    at.list = (SDL_FRect){x + field_w - list_w, y + key.h + 2, list_w, 0};
    fit_note();
    y += key.h + 6;
    at.state = (SDL_FRect){at.left, y, w, 40};
    if (extra.again) {
        float again_w = SDL_max(160.f, pad.shown ? SDL_ceilf(text_width(BOOK, TEXT, extra.again)) + 52 : 0);
        put_item(AGAIN, (SDL_FRect){at.right - again_w, y + 5, again_w, 30}, true);
    }
    y += 42;
    at.groove = (SDL_FRect){middle - key.w / 2 - 40, y, key.w + 80, 7};
    y += 11;

    // The signs of the two shoulder buttons stand at both ends of the tabs.
    const float sign = pad.shown ? 34 : 0, close = pad.shown ? 12 : 0;
    x = at.left + sign;
    const struct { enum Item item; const char* label; float least, more; } tabs[] = {
        {NEWS, chrome_label(LABEL_NEWS), pad.shown ? 130 : 140, 28 - close}, {IMPROVEMENTS, improvements_label(), pad.shown ? 168 : 186, 53 - close},
        {FEEDBACKS, chrome_label(LABEL_FEEDBACKS), 140, 28 - close},
    };
    for (size_t i = 0; i < SDL_arraysize(tabs); ++i) {
        if (tabs[i].item == IMPROVEMENTS && !has_improvements()) continue;
        float tab_w = SDL_max(tabs[i].least, SDL_ceilf(text_width(BOOK, TEXT, tabs[i].label)) + tabs[i].more);
        put_item(tabs[i].item, (SDL_FRect){x, y, tab_w, 30}, true);
        x += tab_w;
    }
    at.tabs_end = x;
    x += sign;
    at.title = (SDL_FRect){x + 10, y, at.right - x - 10, 30};
    if (view() == NEWS_VIEW) put_item(RELEASES, at.title, true);
    y += 34;
    at.content = (SDL_FRect){at.left, y, w, at.line - 7 - y};
    const SDL_FRect c = at.content;

    compose_news();
    SDL_FRect well = c;
    if (view() == LANGUAGES_VIEW) well.h -= 38;
    flow_wells[NEWS_FLOW] = well;
    flow_fit(&news, (SDL_FRect){well.x + 14, well.y + 7, well.w - 48, well.h - 14}, TEXT, TEXT * LINE_HEIGHT);

    // A long text about HD takes the room that the other card can spare. The warning may come
    // and go with the choice, and the sizes stay where they are.
    static const float shares[] = {.485f, .54f, .6f};
    size_t share = 0;
    while (share < SDL_arraysize(shares) && !fit_cards(shares[share], extra.movies_tight)) ++share;
    fit_cards(shares[share % SDL_arraysize(shares)], extra.movies_warning);
    for (int i = 0; i < CARD_COUNT && view() == IMPROVEMENTS_VIEW; ++i) {
        const Card* card = &extra.cards[i];
        SDL_FRect r = at.cards[i];
        if (card->button && *card->button) {
            float size = install_size(card->button), button_w = text_width(HEADING, size, card->button) > 182 || size < 15 ? 220.f : 210.f;
            put_item(INSTALL + i, (SDL_FRect){r.x + r.w - 12 - button_w, r.y + r.h - 45, button_w, 42}, true);
            if (i == PATCH_CARD && extra.with) put_item(PATCH_ONLY, (SDL_FRect){r.x + 12, r.y + r.h - 45, 122, 42}, true);
        }
        for (int n = 0; i == HD_CARD && n < extra.movie_count; ++n) {
            float each = (r.w - 24) / extra.movie_count;
            put_item(MOVIE + n, (SDL_FRect){r.x + 12 + each * n, r.y + r.h - 85, each, 36}, true);
        }
    }
    if (view() != FEEDBACK_VIEW) flow_set(&privacy, NULL, NULL);
    else {
        float low = c.y + c.h - 88;
        bool can_send = community_available && !community_busy;
        bool reads = privacy.text != NULL;
        if (!reads) put_item(MESSAGE, (SDL_FRect){c.x, c.y, w, c.h - 92}, true);
        const char* label = strchr(state_notes, '\n');
        float label_w = 8 + SDL_clamp(SDL_ceilf(text_width(BOOK, TEXT, label ? label + 1 : "")), 272.f, 302.f);
        if (!reads) put_item(EMAIL, (SDL_FRect){c.x + label_w, low, w - label_w, 28}, true);
        at.hint = (SDL_FRect){c.x, low + 29, w, 24};
        put_item(SEND, (SDL_FRect){c.x + w - 210, low + 54, 210, 34}, can_send);
        put_item(PRIVACY, (SDL_FRect){c.x, low + 56, 192, 30}, true);
        put_item(STAR, (SDL_FRect){c.x + 202, low + 56, 342, 30}, true);
        flow_wells[PRIVACY_FLOW] = (SDL_FRect){c.x, c.y, w, c.h - 42};
        flow_fit(&privacy, (SDL_FRect){c.x + 14, c.y + 7, w - 48, c.h - 56}, TEXT, TEXT * LINE_HEIGHT);
    }
    if (view() == LANGUAGES_VIEW) {
        static const float widths[] = {64, 64, 222, 164, 222};
        float scale = (w - 28) / (764 - 28);
        x = c.x;
        for (int i = 0; i < 5; ++i) {
            put_item(PACK + i, (SDL_FRect){x, c.y + c.h - 30, widths[i] * scale, 30}, closable);
            x += widths[i] * scale + 7;
        }
    }
    put_item(AUTO_START, question() ? (SDL_FRect){at.left, at.line - 1, 210, 42}
        : (SDL_FRect){at.left, at.line, SDL_min(400.f, w - 360), 40}, true);
    for (int i = 0; i < 3 && signs.rgba; ++i)
        put_item(SIGN + i, (SDL_FRect){at.right + 2 - 44 - 48 * (2 - i), at.line - 2, 44, 44}, true);

    if (focus_item != NOTHING && !items[focus_item].is) {
        // A letter typed for a field that is gone must not press anything, nor a second press of Install.
        bool nothing = focus_item == AGAIN || focus_item == MESSAGE || focus_item == EMAIL || (focus_item >= MOVIE && focus_item <= PATCH_ONLY);
        // With a controller the ring finds its place in place_ring().
        pad.answered = focus_item == AGAIN || (focus_item >= INSTALL && focus_item <= PATCH_ONLY);
        pad.waits |= pad.answered;
        focus_item = nothing || pad.shown ? NOTHING : PLAY;
        ring_shown &= pad.shown;
    }
}

static int open_questions(void)
{
    if (extra.questions) return atoi(extra.questions);
    int asked = 0;
    for (int i = 0; i < CARD_COUNT; ++i) asked += extra.cards[i].button && *extra.cards[i].button;
    return asked;
}

static Uint32 checksum(const char* data)
{
    Uint32 hash = 2166136261u;
    for (; *data; ++data) hash = (hash ^ (unsigned char)*data) * 16777619u;
    return hash;
}

/* The two files are written one after the other. Each `state.txt.window` names the state that it
 * completes; if it is another one, the rest is still on its way. */
static bool belongs(const char* more, const char* data)
{
    return !strncmp(more, "for\t", 4) && strtoul(more + 4, NULL, 16) == checksum(data);
}

static bool same_text(const char* a, const char* b) { return a && b ? !strcmp(a, b) : a == b; }

static int picker_count(void);
static void picker_move(int offset);

static void read_state(const char* path)
{
    enum { PATIENCE = 1000 };
    static Uint64 waiting;
    static char *parsed, *seen, *seen_more;
    bool changed = read_picker(path);
    char* more = load_beside(path, ".window", 4 * 1024 * 1024);
    char* data = load_beside(path, "", 4 * 1024 * 1024);
    if (data && more && !belongs(more, data)) {
        if (!waiting) waiting = SDL_GetTicks() + 1;
        if (SDL_GetTicks() + 1 - waiting < PATIENCE) {
            SDL_free(data);
            data = NULL;
        } else {
            // Better the plain state than an old one.
            SDL_free(more);
            more = NULL;
        }
    } else if (data) waiting = 0;
    if (!data || (same_text(seen, data) && same_text(seen_more, more))) {
        SDL_free(data);
        SDL_free(more);
        if (changed && state) arrange();
        return;
    }
    /* Keep an untouched copy for change detection; publish only a complete
     * state and keep its strings alive as one generation. */
    char *next = SDL_strdup(data), *next_more = more ? SDL_strdup(more) : NULL;
    char* fields[7] = {0};
    char* cursor = next;
    for (int i = 0; cursor && i < 7; ++i) {
        fields[i] = cursor;
        cursor = i < 6 ? strchr(cursor, '\n') : NULL;
        if (cursor) *cursor++ = 0;
    }
    char a[8], p[8], c[8];
    int next_percent, next_offer = 0, next_tab = 0, next_available = 0, next_busy = 0, next_language = 0;
    if (!fields[6] || (more && !next_more) || sscanf(fields[0], "%d %7s %7s %7s %d %d %d %d %d", &next_percent, a, p, c,
        &next_offer, &next_tab, &next_available, &next_busy, &next_language) < 4) {
        SDL_free(next);
        SDL_free(next_more);
        SDL_free(data);
        SDL_free(more);
        if (changed && state) arrange();
        return;
    }
    int files = extra.zip_count;
    read_extra(next_more);
    static bool introduced;
    if (extra.questions && !introduced) {
        introduced = true;
        // A launcher knows the levels up to its own.
        action("window:1");
        action("window:2");
        action("window:3");
    }
    SDL_free(parsed);
    SDL_free(seen);
    SDL_free(seen_more);
    parsed = state = next;
    seen = data;
    seen_more = more;
    if (picker_tab != (next_tab == 3)) {
        picker_scroll = picker_index = picker_cell = 0;
        *removal = 0;
        focus_item = LANGUAGE;
    }
    // The question of an older launcher turns this box into its Install key.
    if (next_offer && !offer && !extra.data && focus_item == AUTO_START) {
        focus_item = PLAY;
        pad.moved = SDL_GetTicks();
    }
    percent = next_percent;
    offer = next_offer;
    packs_tab = next_tab == 2;
    picker_tab = next_tab == 3;
    feedback_tab = next_tab == 1;
    community_available = next_available;
    community_busy = next_busy;
    language = next_language;
    automatic = strcmp(a, "true") == 0;
    playable = strcmp(p, "true") == 0;
    closable = strcmp(c, "true") == 0;
    read_chrome_labels(fields[0]);
    status_text = fields[1];
    version_text = fields[2];
    heading = fields[3];
    play_text = fields[4];
    auto_text = fields[5];
    state_notes = fields[6];
    arrange();
    // A file that has just been put into the folder comes into view.
    if (picker_tab && extra.zip_count > files) picker_move(picker_count() - 1 - picker_index);
}

/* ---- The open list of languages ---- */
enum { PICKER_VISIBLE = 11, PICKER_ROW = 27, PICKER_STATE_WIDTH = 170, PICKER_ICON = 44, PICKER_KEY = 26 };
static SDL_FRect picker_row(int row)
{
    return (SDL_FRect){at.list.x, at.list.y + 4 + PICKER_ROW * row, at.list.w, PICKER_ROW};
}

static const char* picker_line(int index)
{
    const char* line = state_notes;
    while (line && *line && index-- > 0) {
        line = strchr(line, '\n');
        if (line) ++line;
    }
    return line && *line ? line : NULL;
}

static int picker_lines(void)
{
    int n = 0;
    while (picker_line(n)) ++n;
    return n;
}
static int picker_count(void) { return picker_lines() + extra.zip_count; }

/* The keys below the rows. An older launcher has a page for them. */
static bool picker_foot(void) { return extra.list.refresh && picker_count() > 0; }
enum { NOTE_LINES = 6 };
static float picker_note_height(void) { return list_note.count > 0 ? 25 + list_note.pitch * (SDL_min(list_note.count, NOTE_LINES) - 1) : 0; }

/* How many rows are in view. */
static int picker_rows(void)
{
    int most = PICKER_VISIBLE;
    if (picker_foot()) most = (int)((at.bottom - 40 - at.list.y - 36 - SDL_max(picker_note_height() - 3, 0)) / PICKER_ROW);
    return SDL_clamp(picker_count(), 1, most);
}

static void picker_field(char* out, size_t capacity, const char* start, const char* end)
{
    size_t length = SDL_min((size_t)(end - start), capacity - 1);
    while (length && ((unsigned char)start[length] & 0xc0) == 0x80) --length;
    memcpy(out, start, length);
    out[length] = 0;
}

typedef struct Row {
    char command[48], name[256], state[128];
    const char *id, *version, *update, *remove, *file; // Of a pack, and of a file that can become one.
    bool fits;
} Row;
static bool read_row(int index, Row* row)
{
    *row = (Row){.id = "", .version = "", .update = "", .remove = ""};
    const char* line = picker_line(index);
    if (!line) {
        int i = index - picker_lines();
        if (i < 0 || i >= extra.zip_count) return false;
        row->file = extra.zip[i].command;
        row->fits = extra.zip[i].fits;
        SDL_utf8strlcpy(row->name, extra.zip[i].name, sizeof(row->name));
        SDL_utf8strlcpy(row->state, extra.zip[i].state, sizeof(row->state));
        return true;
    }
    const char *end = line + strcspn(line, "\n"), *tab = memchr(line, '\t', (size_t)(end - line));
    if (!tab || tab - line >= (int)sizeof(row->command)) return false;
    picker_field(row->command, sizeof(row->command), line, tab++);
    const char* separator = memchr(tab, '\t', (size_t)(end - tab));
    picker_field(row->name, sizeof(row->name), tab, separator ? separator : end);
    picker_field(row->state, sizeof(row->state), separator ? separator + 1 : end, end);
    for (int i = 0; i < extra.pack_count; ++i)
        if (!strcmp(extra.pack[i].command, row->command)) {
            row->id = extra.pack[i].id;
            row->version = extra.pack[i].version;
            row->update = extra.pack[i].update;
            row->remove = extra.pack[i].remove;
        }
    return true;
}

/* What can be pressed: a row, its Update and its bin; instead of them the two answers about a
 * removal; and below the rows Refresh and the ZIP. */
enum { ROW_CELL, UPDATE_CELL, BIN_CELL, CELL_COUNT, REMOVE_CELL = 0, KEEP_CELL = 1, REFRESH_CELL = 0, ZIP_CELL = 1 };
static bool row_chosen(const Row* row)
{
    return extra.data ? extra.selected && *extra.selected && !strcmp(row->command, extra.selected) : !SDL_strncmp(row->name, "* ", 2);
}
static bool removal_asked(const Row* row) { return *removal && *row->remove && !strcmp(row->id, removal); }
static SDL_FRect picker_area(int index, int cell)
{
    SDL_FRect none = {0}, r = picker_row(index - picker_scroll);
    float x = r.x + 1.5f, end = r.x + r.w - 1.5f;
    if (index == picker_count()) {
        if (!picker_foot() || cell > ZIP_CELL) return none;
        float y = picker_row(picker_rows()).y + 7 + picker_note_height();
        return cell == REFRESH_CELL ? (SDL_FRect){x + 7, y, 218, PICKER_KEY} : (SDL_FRect){x + 233, y, end - 7 - x - 233, PICKER_KEY};
    }
    Row row;
    if (index < picker_scroll || index >= picker_scroll + picker_rows() || !read_row(index, &row)) return none;
    if (removal_asked(&row)) {
        if (cell == REMOVE_CELL) return (SDL_FRect){x + 13, r.y + .5f, 230, PICKER_KEY};
        return cell == KEEP_CELL ? (SDL_FRect){x + 251, r.y + .5f, end - 8 - x - 251, PICKER_KEY} : none;
    }
    if (cell == ROW_CELL) return r;
    if (cell == UPDATE_CELL && *row.update) {
        float w = row_chosen(&row) ? 168 : 202; // The mark needs its room too.
        return (SDL_FRect){end - PICKER_ICON - 8 - w, r.y + .5f, w, PICKER_KEY};
    }
    if (cell == BIN_CELL && *row.remove) return (SDL_FRect){end - PICKER_ICON, r.y, PICKER_ICON, r.h};
    return none;
}

static int picker_cell_at(int index, float x, float y)
{
    for (int cell = CELL_COUNT - 1; cell >= 0; --cell) {
        SDL_FRect r = picker_area(index, cell);
        if (r.w > 0 && inside(r, x, y)) return cell;
    }
    return -1;
}

static void picker_move(int offset)
{
    int n = picker_count(), last = picker_foot() ? n : n - 1, before = picker_index;
    picker_index = SDL_clamp(picker_index + offset, 0, SDL_max(last, 0));
    int shown = SDL_min(picker_index, n - 1), rows = picker_rows();
    if (shown < picker_scroll) picker_scroll = shown;
    if (shown >= picker_scroll + rows) picker_scroll = shown - rows + 1;
    picker_scroll = SDL_clamp(picker_scroll, 0, SDL_max(n - rows, 0));
    if (picker_index != before) {
        picker_cell = 0;
        *removal = 0;
    }
    if (picker_area(picker_index, picker_cell).w <= 0) picker_cell = 0;
}

static void picker_wheel(int offset)
{
    int rows = picker_rows();
    picker_scroll = SDL_clamp(picker_scroll + offset, 0, SDL_max(picker_count() - rows, 0));
    picker_move(SDL_clamp(picker_index, picker_scroll, picker_scroll + rows - 1) - picker_index);
}

static void picker_turn(int step)
{
    for (int cell = picker_cell + step; cell >= 0 && cell < CELL_COUNT; cell += step)
        if (picker_area(picker_index, cell).w > 0) {
            picker_cell = cell;
            return;
        }
}

static void picker_choose(int index, int cell)
{
    Row row;
    char answer[64];
    if (picker_foot() && extra.list.busy) return;
    if (index == picker_count()) {
        if (picker_foot()) action(cell == ZIP_CELL ? "zip-folder" : "pack:refresh");
        return;
    }
    if (!read_row(index, &row)) return;
    if (removal_asked(&row)) {
        snprintf(answer, sizeof(answer), "pack:remove:%s", row.id);
        if (cell == REMOVE_CELL) action(answer);
        *removal = 0;
        picker_cell = ROW_CELL;
        return;
    }
    *removal = 0;
    if (cell == BIN_CELL) {
        // The frame stands on the answer that changes nothing.
        SDL_strlcpy(removal, row.id, sizeof(removal));
        picker_index = index;
        picker_cell = KEEP_CELL;
    } else if (cell == UPDATE_CELL) {
        snprintf(answer, sizeof(answer), "pack:update:%s", row.id);
        action(answer);
    } else if (row.file) {
        if (row.fits) action(row.file);
    }
    else if (strcmp(row.command, "language") == 0 || SDL_strncmp(row.command, "pick:local:", 11) == 0
        || SDL_strncmp(row.command, "pick:download:", 14) == 0
        || SDL_strncmp(row.command, "pick:install:", 13) == 0
        || SDL_strncmp(row.command, "pick:info:", 10) == 0
        || SDL_strncmp(row.command, "pick:patch:", 11) == 0) action(row.command);
}

static SDL_FRect picker_state_area(SDL_FRect row)
{
    return (SDL_FRect){row.x + row.w - PICKER_ICON - PICKER_STATE_WIDTH - 1.5f, row.y, PICKER_STATE_WIDTH, row.h};
}

static SDL_FRect picker_box(void)
{
    float h = picker_rows() * PICKER_ROW + 8.f;
    if (picker_foot()) h += 7 + picker_note_height() + PICKER_KEY + 2;
    return (SDL_FRect){at.list.x, at.list.y, at.list.w, h};
}

static void draw_key(SDL_FRect r, const char* label, int ink, bool on, bool pointed)
{
    if (on) fill(r, (SDL_Color){122, 81, 31, 102});
    frame(r, 1, color(on || pointed ? 0xd2a45a : 0x6a4d2a));
    text_in((SDL_FRect){r.x + 6, r.y, r.w - 12, r.h}, BOOK, TEXT, label, color((Uint32)ink), CENTER);
}

static void draw_picker_key(int index, int cell, const char* label, int ink)
{
    SDL_FRect r = picker_area(index, cell);
    bool pointed = !extra.list.busy && inside(r, mouse_x, mouse_y);
    draw_key(r, label, extra.list.busy ? MUTED : pointed ? BRIGHT : ink, false, pointed);
}

/* The name, and the installed version behind it. */
static void draw_row_name(SDL_FRect r, char* title, size_t capacity, const char* version, SDL_Color ink)
{
    shorten(title, capacity, TEXT, r.w);
    clip_to(r);
    text_in(r, BOOK, TEXT, title, ink, LEFT);
    float used = text_width(BOOK, TEXT, title) + 8, room = r.w - used;
    if (*version && room > 0) text_in((SDL_FRect){r.x + used, r.y, room, r.h}, BOOK, TEXT, version, color(MUTED), LEFT);
    SDL_SetRenderClipRect(renderer, NULL);
}

static void draw_picker_row(int index)
{
    Row row;
    if (!read_row(index, &row)) return;
    SDL_FRect r = picker_row(index - picker_scroll), inner = {r.x + 1.5f, r.y, r.w - 3, r.h};
    bool manage = !*row.state && !row.file && !*row.update, can_load = row.fits || !SDL_strncmp(row.command, "pick:download:", 14) || !SDL_strncmp(row.command, "pick:install:", 13);
    bool away = (row.file && !row.fits) || !SDL_strncmp(row.command, "pick:info:", 10) || !SDL_strncmp(row.command, "pick:patch:", 11);
    bool old_mark = !SDL_strncmp(row.name, "* ", 2), asked = removal_asked(&row);
    bool chosen = row_chosen(&row);
    int cell = picker_cell_at(index, mouse_x, mouse_y);
    bool pointed = (ring_shown && index == picker_index) || cell >= 0;
    if (manage) fill((SDL_FRect){r.x + 8, r.y, r.w - 16, 1}, color(0x5d4122));
    if (chosen || pointed || asked) fill(inner, (SDL_Color){122, 81, 31, chosen || asked ? 140 : 92});
    if (asked) {
        draw_picker_key(index, REMOVE_CELL, row.remove, 0xffd99a);
        draw_picker_key(index, KEEP_CELL, extra.list.cancel, 0xffd99a);
        return;
    }
    SDL_Color ink = color(chosen || pointed ? BRIGHT : INK);
    if (manage) {
        text_in((SDL_FRect){r.x + 14, r.y, r.w - 28, r.h}, BOOK, TEXT, row.name, color(pointed ? BRIGHT : 0xffd99a), CENTER);
        return;
    }
    SDL_FRect state_area = picker_state_area(r), bin = picker_area(index, BIN_CELL), update = picker_area(index, UPDATE_CELL);
    if (bin.w > 0) state_area.x -= 8;
    float end = update.w > 0 ? update.x : state_area.x;
    char* title = row.name + (old_mark ? 2 : 0);
    float mark = chosen && update.w > 0 ? 17 : 0;
    if (mark) draw_piece(ICON_CHOSEN, (SDL_FRect){inner.x + 8, r.y + 6, 15, 15});
    draw_row_name((SDL_FRect){inner.x + 13 + mark, r.y, end - inner.x - 21 - mark, r.h}, title, sizeof(row.name) - 2, row.version, ink);
    if (update.w > 0) draw_picker_key(index, UPDATE_CELL, row.update, 0xffd99a);
    else {
        clip_to(state_area);
        text_in(state_area, BOOK, TEXT, row.state, color(away ? MUTED : 0xc9b28a), RIGHT);
        SDL_SetRenderClipRect(renderer, NULL);
    }
    if (bin.w > 0) {
        fill((SDL_FRect){bin.x, bin.y, 1, bin.h}, color(0x5d4122));
        draw_piece(cell == BIN_CELL && !extra.list.busy ? ICON_BIN_LIT : ICON_BIN, (SDL_FRect){bin.x + 14, r.y + 5, 17, 17});
    } else if (chosen || can_load)
        draw_piece(chosen ? ICON_CHOSEN : ICON_DOWNLOAD, (SDL_FRect){inner.x + inner.w - 27, r.y + 5, 17, 17});
}

static void draw_picker(void)
{
    if (!picker_tab) return;
    picker_move(0);
    int count = picker_count(), rows = picker_rows();
    SDL_FRect box = picker_box();
    if (!draw_piece(PANEL, (SDL_FRect){box.x - PANEL_MARGIN, box.y - PANEL_MARGIN, box.w + 2 * PANEL_MARGIN, box.h + 2 * PANEL_MARGIN})) {
        fill(box, color(0x1c100a));
        frame(box, 1.5f, color(0x8a642f));
    }
    if (!count) {
        SDL_FRect r = picker_row(0);
        text_in((SDL_FRect){r.x + 14, r.y, r.w - 28, r.h}, BOOK, TEXT, *heading ? heading : "Checking languages...", color(MUTED), LEFT);
        return;
    }
    for (int i = 0; i < rows; ++i) draw_picker_row(i + picker_scroll);
    if (picker_foot()) {
        float y = picker_row(rows).y;
        fill((SDL_FRect){box.x + 8.5f, y + 2, box.w - 17, 1}, color(0x5d4122));
        if (list_note.count > 0) {
            list_note.box.y = y + 7 + (22 - list_note.pitch) / 2;
            draw_flow(&list_note, color(extra.list.warning ? WARNING : MUTED));
        }
        draw_picker_key(count, REFRESH_CELL, extra.list.refresh, GOLD);
        draw_picker_key(count, ZIP_CELL, extra.list.zip, GOLD);
    }
    if (ring_shown) {
        SDL_FRect r = picker_area(picker_index, picker_cell);
        if (r.w == at.list.w) r = (SDL_FRect){r.x + 1.5f, r.y, r.w - 3, r.h};
        frame(r, 1, color(0xffe3a6));
    }
    if (count > rows) {
        float length = rows * PICKER_ROW, from = length * picker_scroll / count;
        fill((SDL_FRect){box.x + box.w - 5, box.y + 4 + from, 3, length * rows / count}, color(0xa87a3a));
    }
}

/* ---- Drawing ---- */
static bool pointed_at(enum Item item)
{
    return !picker_tab && (items[item].is & ENABLED) && inside(items[item].r, mouse_x, mouse_y);
}

static void draw_play(void)
{
    SDL_FRect r = items[PLAY].r;
    const char* label = extra.play ? extra.play : play_text;
    bool lit = playable && !extra.slow;
    float size = text_width(HEADING, at.big, label) * 1.04f > r.w - 56 ? fitted(HEADING, 20, label, (r.w - 36) / 1.04f) : at.big;
    int ink = !playable ? MUTED : lit ? BRIGHT : pointed_at(PLAY) ? RED : INK;
    draw_plaque(r, lit ? KEY_LIT : KEY_DARK, size, label, color((Uint32)ink));
}

static void draw_lines(SDL_FRect r, float size, float pitch, const char* text, SDL_Color c)
{
    int lines = 1;
    for (const char* p = text; *p; ++p) lines += *p == '\n';
    float y = r.y + (r.h - lines * pitch) / 2;
    for (const char* p = text; p; y += pitch) {
        text_in((SDL_FRect){r.x, y, r.w, pitch}, BOOK, size, p, c, LEFT);
        p = strchr(p, '\n');
        if (p) ++p;
    }
}

/* Without its caption. */
static SDL_FRect language_field(void)
{
    SDL_FRect r = items[LANGUAGE].r;
    return (SDL_FRect){r.x, r.y + 19, r.w, r.h - 19};
}

static void draw_language(void)
{
    SDL_FRect r = items[LANGUAGE].r, field = language_field();
    char caption[256] = "", name[256];
    if (extra.name) {
        snprintf(caption, sizeof(caption), "%s:", extra.caption);
        SDL_utf8strlcpy(name, extra.name, sizeof(name));
    } else {
        // An older launcher writes "Game language: English", or one word.
        const char* colon = strchr(picker_caption, ':');
        if (colon) SDL_utf8strlcpy(caption, picker_caption, (size_t)(colon - picker_caption) + 2);
        SDL_utf8strlcpy(name, colon ? colon + 1 + strspn(colon + 1, " ") : picker_caption, sizeof(name));
    }
    text_in((SDL_FRect){r.x + 1, r.y - 2, r.w - 2, 19}, BOOK, TEXT, caption, color(GOLD), LEFT);
    bool enabled = (items[LANGUAGE].is & ENABLED) || picker_tab;
    draw_well(field, picker_tab || pointed_at(LANGUAGE));
    float room = field.w - 9 - 10;
    if (enabled) {
        enum Piece icon = picker_pending ? ICON_CROSS : picker_tab ? ICON_UP : ICON_DOWN;
        draw_piece(icon, (SDL_FRect){field.x + field.w - 22, field.y + field.h / 2 - 6, 12, 12});
        room -= 20;
        if (pad.shown && !picker_pending) {
            draw_button(field.x + 9 + room - 24, field.y + field.h / 2 - 12, "Y");
            room -= 33;
        }
    }
    if (picker_pending) {
        float w = SDL_min(text_width(BOOK, TEXT, picker_cancel), field.w * .6f);
        text_in((SDL_FRect){field.x + 9 + room - w, field.y, w, field.h}, BOOK, TEXT, picker_cancel, color(0xffd99a), RIGHT);
        room -= w + 8;
        if (pad.shown) {
            draw_button(field.x + 9 + room - 24, field.y + field.h / 2 - 12, "X");
            room -= 32;
        }
    }
    float size = fitted(BOOK, TEXT, name, room);
    if (size < 13.95f) {
        // "Spanish (existing installation)" has two lines.
        char* more = strstr(name, " (");
        size = CARD_TEXT;
        if (more) *more = '\n';
        else shorten(name, sizeof(name), size, room);
    }
    draw_lines((SDL_FRect){field.x + 9, field.y, room, field.h}, size, 17, name, color(enabled ? INK : MUTED));
}

/* Two sentences on one line. */
static void join(char* line, size_t size, const char* a, const char* b)
{
    size_t length = strlen(a);
    const char* between = "";
    if (*b) between = length > 2 && !strcmp(a + length - 3, "。") ? "" : length && a[length - 1] == '.' ? " " : " · ";
    snprintf(line, size, "%s%s%s", a, between, b);
}

/* What the launcher does, and what follows from it. */
static void draw_status(void)
{
    const char *state_line = first_line(), *more = extra.second ? extra.second : "";
    char first[2 * sizeof(picker_status)], second[sizeof(picker_status)];
    SDL_utf8strlcpy(second, *picker_status ? picker_status : more, sizeof(second));
    if (!*picker_status) more = "";
    // A message about the language takes the second line: the whole state stands on the first.
    join(first, sizeof(first), state_line, more);
    // The advice takes the room that is left, and never the place of another line.
    if (extra.advice && !*second) SDL_utf8strlcpy(second, extra.advice, sizeof(second));
    else if (extra.advice) {
        char beside[sizeof(first)], above[sizeof(first)];
        join(beside, sizeof(beside), first, extra.advice);
        join(above, sizeof(above), first, second);
        if (!extra.warning && !is_long(beside)) SDL_utf8strlcpy(first, beside, sizeof(first));
        else if (!*picker_status && !is_long(above)) {
            SDL_utf8strlcpy(first, above, sizeof(first));
            SDL_utf8strlcpy(second, extra.advice, sizeof(second));
        }
    }
    SDL_FRect r = at.state;
    bool two = *second != 0;
    if (extra.again) {
        SDL_FRect key = items[AGAIN].r;
        SDL_Color ink = color(pointed_at(AGAIN) ? BRIGHT : 0xffd99a);
        draw_key(key, "", 0, false, pointed_at(AGAIN));
        if (pad.shown && !picker_pending) {
            float x = key.x + (key.w - 24 - text_width(BOOK, TEXT, extra.again)) / 2;
            draw_button(x - 8, key.y + 3, "X");
            text_in((SDL_FRect){x + 24, key.y, key.x + key.w - x - 24, key.h}, BOOK, TEXT, extra.again, ink, LEFT);
        } else text_in((SDL_FRect){key.x + 6, key.y, key.w - 12, key.h}, BOOK, TEXT, extra.again, ink, CENTER);
        // In the middle of the window, if there is room beside the key.
        float widest = SDL_max(text_width(BOOK, TEXT, first), two ? text_width(BOOK, TEXT, second) : 0), side = r.w - status_width();
        r.w -= side;
        if (widest <= r.w - side) {
            r.x += side;
            r.w -= side;
        }
    }
    if (two) {
        r.h = 20;
        if (*picker_status) shorten(second, sizeof(second), TEXT, r.w);
        text_in((SDL_FRect){r.x, r.y + 20, r.w, 20}, BOOK, TEXT, second, color(INK), CENTER);
    }
    text_in(r, BOOK, TEXT, first, color(extra.warning ? WARNING : INK), CENTER);
    if (percent > 0 && percent < 100) draw_groove(at.groove, 0, percent / 100.f, false);
}

static void draw_tab(SDL_FRect r, const char* label, bool open, bool pointed, int number)
{
    float w = text_width(BOOK, TEXT, label), x = r.x + (r.w - w - (number ? 25 : 0)) / 2;
    text_in((SDL_FRect){x, r.y, w + 1, r.h}, BOOK, TEXT, label, color(open ? BRIGHT : pointed ? RED : GOLD), LEFT);
    if (number) {
        SDL_FRect badge = {x + w + 7, r.y + 7, 18, 18};
        char digits[12];
        snprintf(digits, sizeof(digits), "%d", number);
        draw_piece(BADGE, (SDL_FRect){badge.x - 1, badge.y - 1, 20, 21});
        text_in(badge, BOOK, 13, digits, color(0xffe9c4), CENTER);
    }
    if (open) {
        static const Stop gold[] = {{0, 0x97724100}, {.18f, 0xd2b269ff}, {.5f, 0xf1d694ff}, {.82f, 0xd2b269ff}, {1, 0x97724100}};
        ramp((SDL_FRect){r.x + 8, r.y + r.h - 2, r.w - 16, 2}, false, gold, SDL_arraysize(gold));
    }
}

static void draw_small_key(enum Item item, const char* label, bool on)
{
    SDL_FRect r = items[item].r;
    bool enabled = (items[item].is & ENABLED) != 0;
    draw_key(r, label, !enabled ? MUTED : on || pointed_at(item) ? BRIGHT : GOLD, on, pointed_at(item));
}

/* The link of the news at this point, or NOTHING. */
static int link_at(float x, float y)
{
    if (view() != NEWS_VIEW || picker_tab) return NOTHING;
    size_t at = flow_at(&news, x, y);
    for (int i = 0; i < extra.link_count && at != NO_LETTER && at >= news_body; ++i)
        if (at - news_body >= extra.link[i].start && at - news_body < extra.link[i].end) return i;
    return NOTHING;
}

static void draw_news(void)
{
    SDL_FRect well = flow_wells[NEWS_FLOW];
    int lit = link_at(mouse_x, mouse_y);
    news.lit = lit == NOTHING ? 0 : news_body + extra.link[lit].start;
    news.lit_end = lit == NOTHING ? 0 : news_body + extra.link[lit].end;
    draw_well(well, false);
    draw_flow(&news, color(NEWS_INK));
    draw_rod(&news, well);
}

static void draw_card(int i)
{
    const Card* card = &extra.cards[i];
    SDL_FRect r = at.cards[i];
    if (!card->kind) return;
    bool quiet = !strcmp(card->kind, "quiet"), done = !strcmp(card->kind, "done");
    draw_well(r, false);
    SDL_FRect title = {r.x + 12, r.y + 5, r.w - 24, 21};
    float size_w = *card->size ? text_width(BOOK, TEXT, card->size) + 8 : 0;
    text_in(title, BOOK, TEXT, card->size, color(GOLD), RIGHT);
    title.w -= size_w;
    text_in(title, HEADING, TEXT * 1.12f, card->title, color(0xf1d08c), LEFT);
    draw_flow(&card_text[i], color(quiet ? MUTED : NEWS_INK));
    draw_rod(&card_text[i], flow_wells[1 + i]);
    float room = r.w - 24;
    if (items[INSTALL + i].is) {
        draw_plaque(items[INSTALL + i].r, PLAQUE, install_size(card->button), card->button, color(pointed_at(INSTALL + i) ? RED : KEY_INK));
        room -= items[INSTALL + i].r.w + 4;
    }
    if (i == PATCH_CARD && items[PATCH_ONLY].is)
        draw_plaque(items[PATCH_ONLY].r, PLAQUE, 14.5f, extra.only, color(pointed_at(PATCH_ONLY) ? RED : GOLD));
    SDL_FRect last = {r.x + 12, r.y + r.h - 45, room, 42};
    if (done) {
        text_in(last, BOOK, TEXT, card->note, color(DONE), RIGHT);
        draw_piece(ICON_DONE, (SDL_FRect){last.x + room - text_width(BOOK, TEXT, card->note) - 23, last.y + 13, 16, 16});
    } else draw_lines(last, CARD_TEXT, 18, card->note, color(MUTED));
    if (i != HD_CARD || !extra.movie_count) return;
    draw_lines(at.label, CARD_TEXT, 17, extra.movies ? extra.movies : "", color(extra.movies_warning ? WARNING : GOLD));
    for (int n = 0; n < extra.movie_count; ++n) {
        bool on = extra.movie[n].chosen;
        SDL_FRect key = items[MOVIE + n].r;
        draw_small_key(MOVIE + n, "", on);
        text_in((SDL_FRect){key.x + 3, key.y + 1, key.w - 6, 17}, BOOK, TEXT, extra.movie[n].title, color(INK), CENTER);
        text_in((SDL_FRect){key.x + 3, key.y + 18, key.w - 6, 17}, BOOK, 14, extra.movie[n].size, color(on ? BRIGHT : 0xb9a47c), CENTER);
    }
}

/* What is typed wraps anywhere, and its end is always shown. */
static void draw_message(SDL_FRect r, bool focused)
{
    enum { PITCH = 21 };
    const float left = r.x + 10, right = r.x + r.w - 10;
    int visible = (int)((r.h - 12) / PITCH), first = 0;
    draw_well(r, focused);
    clip_to((SDL_FRect){r.x + 2, r.y + 2, r.w - 4, r.h - 4});
    for (int paint = 0; paint < 2; ++paint) {
        Pen pen = {.face = BOOK, .size = TEXT, .color = color(INK)};
        float x = left;
        int line = 0;
        for (const char* p = feedback_text; *p;) {
            unsigned c = codepoint(&p);
            if (c == '\n') {
                ++line;
                x = left;
                pen.last = 0;
                continue;
            }
            Pen next = pen;
            if (x + put_letter(&next, c, x, NULL) > right) {
                ++line;
                x = left;
                pen.last = 0;
            }
            float baseline = baseline_in((SDL_FRect){0, r.y + 6 + (line - first) * PITCH, 0, PITCH}, TEXT);
            x += put_letter(&pen, c, x, paint && line >= first ? &baseline : NULL);
        }
        if (!paint) first = SDL_max(0, line + 1 - visible);
        else if (focused) fill((SDL_FRect){x, r.y + 8 + (line - first) * PITCH, 1.5f, 17}, color(0xf1ce9f));
    }
    SDL_SetRenderClipRect(renderer, NULL);
}

static void draw_email(void)
{
    SDL_FRect r = items[EMAIL].r;
    const char* label = state_notes ? strchr(state_notes, '\n') : NULL;
    text_in((SDL_FRect){at.left, r.y, r.x - at.left - 8, r.h}, BOOK, TEXT, label ? label + 1 : "", color(INK), LEFT);
    draw_well(r, focus_item == EMAIL);
    float room = r.w - 20, length = text_width(BOOK, TEXT, feedback_email);
    float x = r.x + 10 - SDL_max(0.f, length - room), baseline = baseline_in(r, TEXT);
    clip_to((SDL_FRect){r.x + 8, r.y, r.w - 16, r.h});
    put_text((Pen){.face = BOOK, .size = TEXT, .color = color(INK)}, feedback_email, x, &baseline);
    if (focus_item == EMAIL) fill((SDL_FRect){x + length, r.y + 6, 1.5f, 17}, color(0xf1ce9f));
    SDL_SetRenderClipRect(renderer, NULL);
    text_in(at.hint, BOOK, TEXT, state_notes ? state_notes : "", color(MUTED), LEFT);
}

static void draw_feedback(void)
{
    if (privacy.text) {
        draw_well(flow_wells[PRIVACY_FLOW], false);
        draw_flow(&privacy, color(NEWS_INK));
        draw_rod(&privacy, flow_wells[PRIVACY_FLOW]);
    } else {
        draw_message(items[MESSAGE].r, focus_item == MESSAGE);
        draw_email();
    }
    bool can_send = (items[SEND].is & ENABLED) != 0;
    draw_plaque(items[SEND].r, PLAQUE, 17, chrome_label(LABEL_SEND), color(!can_send ? MUTED : pointed_at(SEND) ? RED : KEY_INK));
    draw_small_key(PRIVACY, chrome_label(LABEL_PRIVACY), privacy.text != NULL);
    draw_small_key(STAR, chrome_label(LABEL_GITHUB), false);
}

static void draw_last_line(void)
{
    SDL_FRect r = items[AUTO_START].r;
    const char* label = extra.auto_start ? extra.auto_start : auto_text ? auto_text : "";
    if (question()) {
        draw_plaque(r, PLAQUE, 17, label, color(pointed_at(AUTO_START) ? RED : KEY_INK));
    } else {
        SDL_FRect box = {r.x, r.y + 11, 18, 18};
        fill(box, color(0x322918));
        frame(box, 1, color(pointed_at(AUTO_START) ? 0xffe3a6 : 0xc19961));
        if (automatic) draw_piece(ICON_TICK, box);
        text_in((SDL_FRect){r.x + 27, r.y, r.w - 27, r.h}, BOOK, TEXT, label, color(pointed_at(AUTO_START) ? BRIGHT : INK), LEFT);
    }
    float end = at.right + 2;
    for (int i = 0; i < 3; ++i) {
        if (!items[SIGN + i].is) continue;
        bool over = pointed_at(SIGN + i), down = over && mouse_down;
        SDL_FRect sign = items[SIGN + i].r;
        sign.y += down;
        shade = down ? 217 : 255;
        draw_piece((over && !down ? SIGN_WEBSITE_LIT : SIGN_WEBSITE) + i, sign);
        shade = 255;
        end = SDL_min(end, sign.x);
    }
    text_in((SDL_FRect){r.x + r.w + 8, r.y, end - 10 - r.x - r.w - 8, 40}, BOOK, TEXT, version_text ? version_text : "", color(MUTED), RIGHT);
}

/* Play refuses the cards that were on the screen for a second, and no others: a press that was
 * meant for Play alone is no answer. */
static struct { char name[16]; Uint64 since; bool seen; } looked_at[CARD_COUNT];
static void watch_cards(SDL_Window* window)
{
    bool open = view() == IMPROVEMENTS_VIEW && !picker_tab && !(SDL_GetWindowFlags(window) & SDL_WINDOW_MINIMIZED);
    for (int i = 0; i < CARD_COUNT; ++i) {
        const char* name = extra.answers[i] ? extra.answers[i] : "";
        if (strcmp(name, looked_at[i].name)) {
            SDL_zero(looked_at[i]);
            SDL_strlcpy(looked_at[i].name, name, sizeof(looked_at[i].name));
        }
        if (!open || !*name) looked_at[i].since = 0;
        else if (!looked_at[i].since) looked_at[i].since = SDL_GetTicks() + 1;
        else if (SDL_GetTicks() + 1 - looked_at[i].since >= 1000) looked_at[i].seen = true;
    }
}

static void keep_draft(bool now);
static void press_play(void)
{
    keep_draft(true);
    if (!extra.questions) {
        action("play");
        return;
    }
    bool hd = looked_at[HD_CARD].seen, patch = looked_at[PATCH_CARD].seen;
    char answer[64];
    snprintf(answer, sizeof(answer), "play:%s%s%s", hd ? looked_at[HD_CARD].name : "", hd && patch ? "," : "",
        patch ? looked_at[PATCH_CARD].name : "");
    action(answer);
}

/* `alone`: the small key of the patch card. */
static void press_install(int card, bool alone)
{
    char answer[64] = "install";
    const char* name = card == PATCH_CARD && extra.with && !alone ? extra.with : extra.answers[card];
    if (extra.questions && name) snprintf(answer, sizeof(answer), "install:%s", name);
    action(answer);
}

static void draw(void)
{
    draw_stage(SDL_GetTicks() / 1000.);
    draw_play();
    if (pad.shown && ring_shown && focus_item == PLAY && playable && !picker_tab)
        draw_button(items[PLAY].r.x - 36, items[PLAY].r.y + items[PLAY].r.h / 2 - 12, "A");
    draw_language();
    draw_status();
    int asked = open_questions();
    enum View shown = view();
    if (pad.shown) {
        draw_button(at.left, items[NEWS].r.y + 3, "LB");
        draw_button(at.tabs_end, items[NEWS].r.y + 3, "RB");
    }
    draw_tab(items[NEWS].r, chrome_label(LABEL_NEWS), shown == NEWS_VIEW, pointed_at(NEWS), 0);
    if (has_improvements())
        draw_tab(items[IMPROVEMENTS].r, improvements_label(), shown == IMPROVEMENTS_VIEW, pointed_at(IMPROVEMENTS), asked);
    draw_tab(items[FEEDBACKS].r, chrome_label(LABEL_FEEDBACKS), shown == FEEDBACK_VIEW, pointed_at(FEEDBACKS), 0);
    if (shown == NEWS_VIEW) {
        char older[LABEL_LIMIT + 8];
        snprintf(older, sizeof(older), "%s ›", chrome_label(LABEL_RELEASES));
        SDL_FRect r = items[RELEASES].r, box = picker_box();
        r.w -= 2;
        // No rest of it beside the list of languages.
        if (!picker_tab || box.y + box.h < r.y + 8 || box.x + box.w < r.x + r.w - text_width(BOOK, TEXT, older))
            text_in(r, BOOK, TEXT, older, color(pointed_at(RELEASES) ? RED : GOLD), RIGHT);
        draw_news();
    } else if (shown == IMPROVEMENTS_VIEW) {
        for (int i = 0; i < CARD_COUNT; ++i) draw_card(i);
    } else if (shown == FEEDBACK_VIEW) {
        draw_feedback();
    } else {
        SDL_FRect tab = at.title;
        tab.w = SDL_min(tab.w, SDL_max(140.f, text_width(BOOK, TEXT, languages_label()) + 28));
        tab.x = at.right - tab.w;
        draw_tab(tab, languages_label(), true, false, 0);
        draw_news();
        const char* const labels[] = {"<", ">", heading, chrome_label(LABEL_REMOVE), chrome_label(LABEL_REFRESH)};
        for (int i = 0; i < 5; ++i) draw_small_key(PACK + i, labels[i], false);
    }
    draw_last_line();
    draw_picker();
    // A frame around a key that cannot be pressed would mislead.
    if (ring_shown && !picker_tab && focus_item != NOTHING && (pad.shown || (focus_item != MESSAGE && focus_item != EMAIL))
        && (items[focus_item].is & ENABLED))
        draw_ring(focus_item == LANGUAGE ? language_field() : items[focus_item].r, focus_item == LANGUAGE ? -1 : 2);
}

/* ---- The mouse and the keyboard ---- */
static void activate_language(void)
{
    if (picker_pending) action("cancel-picker");
    else if (can_choose_language()) action("game-language");
}

static void write_hex(const char* field)
{
    for (const unsigned char* p = (const unsigned char*)field; *p; ++p) printf("%02x", *p);
}

/* The launcher keeps the text for the next time, if it says so. `now`: before something ends the window. */
static void keep_draft(bool now)
{
    static char kept[sizeof(feedback_text)], last[sizeof(feedback_text)];
    static Uint64 changed;
    static bool begun;
    if (!extra.draft) return;
    if (!begun) {
        begun = true;
        if (!*feedback_text) SDL_utf8strlcpy(feedback_text, extra.draft, sizeof(feedback_text));
        SDL_strlcpy(kept, feedback_text, sizeof(kept));
        SDL_strlcpy(last, kept, sizeof(last));
    }
    if (strcmp(last, feedback_text)) {
        SDL_strlcpy(last, feedback_text, sizeof(last));
        changed = SDL_GetTicks();
    }
    if (!strcmp(kept, feedback_text) || (!now && SDL_GetTicks() - changed < 500)) return;
    SDL_strlcpy(kept, feedback_text, sizeof(kept));
    fputs("draft:", stdout);
    write_hex(feedback_text);
    puts("");
    fflush(stdout);
}

static void send_feedback(void)
{
    keep_draft(true);
    fputs("feedback:", stdout);
    write_hex(feedback_text);
    if (*feedback_email) {
        putchar(':');
        write_hex(feedback_email);
    }
    puts("");
    fflush(stdout);
}

/* In the place of the message, and away with the next press. A box of the system could not be
 * closed with a controller. */
static void show_privacy(const char* path)
{
    char* notice = privacy.text ? NULL : load_beside(path, ".privacy", 65535);
    if (notice) {
        char* to = notice;
        for (const char* from = notice; *from; ++from)
            if (*from != '\r') *to++ = *from;
        *to = 0;
    }
    flow_set(&privacy, notice, NULL);
    arrange();
}

static void press(int item, const char* path)
{
    static const char* const pack_actions[] = {"previous", "next", "apply", "remove", "refresh"};
    if (item < 0 || !(items[item].is & ENABLED)) return;
    focus_item = item;
    switch (item) {
    case PLAY: press_play(); break;
    case LANGUAGE: activate_language(); break;
    case AGAIN:
        if (!strcmp(extra.again_command, "play")) press_play();
        else action(extra.again_command);
        break;
    case NEWS: action("news"); break;
    case IMPROVEMENTS: action("improvements"); break;
    case FEEDBACKS: action("feedback"); break;
    case RELEASES: action("releases"); break;
    case MESSAGE: case EMAIL: break;
    case SEND:
        // What becomes of it is told where the privacy text is.
        if (privacy.text) show_privacy(path);
        send_feedback();
        break;
    case PRIVACY: show_privacy(path); break;
    case STAR: action("github"); break;
    case AUTO_START: action(extra.data ? "auto-start" : "auto"); break;
    default:
        if (item >= PACK && item < PACK_END) action(pack_actions[item - PACK]);
        else if (item >= MOVIE && item < MOVIE_END) action(extra.movie[item - MOVIE].command);
        else if (item >= INSTALL && item < INSTALL_END) press_install(item - INSTALL, false);
        else if (item == PATCH_ONLY) press_install(PATCH_CARD, true);
        else if (item >= SIGN) action(sign_actions[item - SIGN]);
    }
}

static int item_at(float x, float y)
{
    for (int i = 0; i < ITEM_COUNT; ++i)
        if (items[i].is && inside(items[i].r, x, y)) return i;
    return NOTHING;
}

static void move_focus(int step)
{
    for (int i = 0; i < ITEM_COUNT; ++i) {
        focus_item = focus_item == NOTHING ? (step > 0 ? PLAY : ITEM_COUNT - 1) : (focus_item + step + ITEM_COUNT) % ITEM_COUNT;
        if (items[focus_item].is & ENABLED) break;
    }
    ring_shown = true;
}

static bool picker_event(const SDL_Event* event)
{
    if (!picker_tab) return false;
    switch (event->type) {
    case SDL_EVENT_MOUSE_WHEEL:
        picker_wheel(event->wheel.y > 0 ? -3 : 3);
        return true;
    case SDL_EVENT_MOUSE_BUTTON_UP:
        if (event->button.button == SDL_BUTTON_LEFT) {
            for (int i = picker_scroll; i <= picker_count(); ++i) {
                int cell = picker_cell_at(i, event->button.x, event->button.y);
                if (cell >= 0) {
                    picker_choose(i, cell);
                    return true;
                }
            }
            if (!picker_foot() || !inside(picker_box(), event->button.x, event->button.y)) action("close-picker");
        }
        return true;
    case SDL_EVENT_KEY_DOWN:
        ring_shown = true;
        switch (event->key.key) {
        case SDLK_ESCAPE:
            if (*removal) {
                *removal = 0;
                picker_cell = ROW_CELL;
            } else action("close-picker");
            break;
        case SDLK_UP: picker_move(-1); break;
        case SDLK_DOWN: picker_move(1); break;
        case SDLK_LEFT: picker_turn(-1); break;
        case SDLK_RIGHT: picker_turn(1); break;
        case SDLK_PAGEUP: picker_move(-picker_rows()); break;
        case SDLK_PAGEDOWN: picker_move(picker_rows()); break;
        case SDLK_TAB: picker_move(event->key.mod & SDL_KMOD_SHIFT ? -1 : 1); break;
        case SDLK_RETURN: case SDLK_SPACE: picker_choose(picker_index, picker_cell); break;
        }
        return true;
    default: return false;
    }
}

static bool language_event(const SDL_Event* event)
{
    if (event->type == SDL_EVENT_KEY_DOWN && event->key.repeat) {
        SDL_Keycode key = event->key.key;
        /* A rendered state change does not turn a held key into a new
         * activation or dismissal. Keep navigation autorepeat. */
        if (key == SDLK_ESCAPE || ((picker_tab || focus_item == LANGUAGE) &&
            (key == SDLK_RETURN || key == SDLK_SPACE))) return true;
    }
    if (picker_event(event)) return true;
    if (event->type == SDL_EVENT_KEY_DOWN && focus_item == LANGUAGE &&
        (event->key.key == SDLK_RETURN || event->key.key == SDLK_SPACE)) {
        activate_language();
        return true;
    }
    return false;
}

static void append_feedback(const char* input)
{
    char* field = focus_item == EMAIL ? feedback_email : feedback_text;
    size_t capacity = focus_item == EMAIL ? sizeof(feedback_email) : sizeof(feedback_text);
    size_t n = strlen(field), add = strlen(input);
    if (focus_item == EMAIL && strpbrk(input, "\r\n")) return;
    if (add >= capacity - n) return;
    // Windows pastes two characters for the end of a line.
    for (; *input; ++input)
        if (*input != '\r') field[n++] = *input;
    field[n] = 0;
}

static bool feedback_event(const SDL_Event* event)
{
    if (!feedback_tab || (focus_item != MESSAGE && focus_item != EMAIL)) return false;
    if (event->type == SDL_EVENT_TEXT_INPUT) {
        append_feedback(event->text.text);
        return true;
    }
    if (event->type != SDL_EVENT_KEY_DOWN) return false;
    switch (event->key.key) {
    case SDLK_V:
        if (!(event->key.mod & (SDL_KMOD_CTRL | SDL_KMOD_GUI))) return false;
        if (!event->key.repeat) {
            char* pasted = SDL_GetClipboardText();
            if (pasted) append_feedback(pasted);
            SDL_free(pasted);
        }
        return true;
    case SDLK_BACKSPACE: {
        char* field = focus_item == EMAIL ? feedback_email : feedback_text;
        size_t n = strlen(field);
        if (n) {
            do { --n; } while (n && ((unsigned char)field[n] & 0xc0) == 0x80);
            field[n] = 0;
        }
        return true;
    }
    case SDLK_RETURN:
        if (focus_item == MESSAGE) append_feedback("\n");
        return true;
    case SDLK_SPACE:
        return true;
    default:
        return false;
    }
}

/* The text that the wheel and the arrows move: the one below the mouse, or the only one. */
static Flow* scrolled_flow(bool pointed)
{
    if (view() == NEWS_VIEW || view() == LANGUAGES_VIEW) return &news;
    if (view() == FEEDBACK_VIEW) return privacy.text ? &privacy : NULL;
    Flow* found = NULL;
    for (int i = 0; i < CARD_COUNT; ++i) {
        if (pointed && inside(at.cards[i], mouse_x, mouse_y)) return &card_text[i];
        if (!found && card_text[i].last_top) found = &card_text[i];
    }
    return found;
}

static bool scroll_event(const SDL_Event* event)
{
    if (picker_tab) return false;
    for (int i = 0; i < FLOW_COUNT; ++i) {
        bool shown = i == NEWS_FLOW ? view() == NEWS_VIEW || view() == LANGUAGES_VIEW : view() == (i == PRIVACY_FLOW ? FEEDBACK_VIEW : IMPROVEMENTS_VIEW);
        if ((shown || event->type == SDL_EVENT_MOUSE_BUTTON_UP) && flow_event(flows[i], flow_wells[i], event)) return true;
    }
    Flow* f = scrolled_flow(event->type == SDL_EVENT_MOUSE_WHEEL);
    if (!f) return false;
    if (event->type == SDL_EVENT_MOUSE_WHEEL) {
        flow_scroll(f, f->top - (int)(event->wheel.y * 3));
        return true;
    }
    if (event->type != SDL_EVENT_KEY_DOWN) return false;
    switch (event->key.key) {
    case SDLK_DOWN: flow_scroll(f, f->top + 1); return true;
    case SDLK_UP: flow_scroll(f, f->top - 1); return true;
    case SDLK_PAGEDOWN: flow_scroll(f, f->top + flow_rows(f, f->top)); return true;
    case SDLK_PAGEUP: flow_scroll(f, f->top - flow_rows(f, f->top)); return true;
    default: return false;
    }
}

/* A link opens when it is pressed and let go at one place, so neither scrolling nor pulling
 * across it opens anything. */
static struct { Uint32 url; float x, y; int top; } held_link;
static bool link_event(const SDL_Event* event)
{
    enum { STILL = 8 };
    bool down = event->type == SDL_EVENT_MOUSE_BUTTON_DOWN, up = event->type == SDL_EVENT_MOUSE_BUTTON_UP;
    if (event->type == SDL_EVENT_WINDOW_FOCUS_LOST) held_link.url = 0;
    if (held_link.url && held_link.top != news.top) held_link.top = -1;
    if (held_link.url && (SDL_fabsf(mouse_x - held_link.x) > STILL || SDL_fabsf(mouse_y - held_link.y) > STILL)) held_link.top = -1;
    if ((!down && !up) || event->button.button != SDL_BUTTON_LEFT) return false;
    int link = link_at(event->button.x, event->button.y);
    Uint32 url = link == NOTHING ? 0 : checksum(extra.link[link].url), held = held_link.url;
    bool still = held_link.top == news.top;
    held_link.url = 0;
    if (down) {
        held_link.url = url;
        held_link.x = event->button.x;
        held_link.y = event->button.y;
        held_link.top = news.top;
        return false;
    }
    if (!held) return false;
    if (held == url && still) {
        printf("link:");
        for (const char* p = extra.link[link].url; *p; ++p) printf("%02x", (unsigned char)*p);
        action("");
    }
    return true;
}

static bool hand; // The mouse is a hand.
static void watch_mouse(void)
{
    static SDL_Cursor* pointer;
    if (hand == (link_at(mouse_x, mouse_y) != NOTHING)) return;
    hand = !hand;
    if (!pointer) pointer = SDL_CreateSystemCursor(SDL_SYSTEM_CURSOR_POINTER);
    if (pointer) SDL_SetCursor(hand ? pointer : SDL_GetDefaultCursor());
}

// False when the window closes.
static bool window_event(const SDL_Event* event, const char* path)
{
    switch (event->type) {
    case SDL_EVENT_MOUSE_MOTION:
        mouse_x = event->motion.x;
        mouse_y = event->motion.y;
        break;
    case SDL_EVENT_WINDOW_MOUSE_LEAVE:
        mouse_x = mouse_y = -1;
        break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN: case SDL_EVENT_MOUSE_BUTTON_UP:
        mouse_x = event->button.x;
        mouse_y = event->button.y;
        mouse_down = event->type == SDL_EVENT_MOUSE_BUTTON_DOWN;
        ring_shown = false;
        break;
    default: break;
    }
    if (link_event(event) || scroll_event(event) || language_event(event) || feedback_event(event)) return true;
    if (privacy.text && event->type == SDL_EVENT_KEY_DOWN && event->key.key == SDLK_ESCAPE) {
        show_privacy(path);
        return true;
    }
    if (event->type == SDL_EVENT_QUIT || (event->type == SDL_EVENT_KEY_DOWN && event->key.key == SDLK_ESCAPE)) {
        if (!closable) return true;
        keep_draft(true);
        action("quit");
        return false;
    }
    if (event->type == SDL_EVENT_MOUSE_BUTTON_UP && event->button.button == SDL_BUTTON_LEFT) {
        press(item_at(event->button.x, event->button.y), path);
    } else if (event->type == SDL_EVENT_KEY_DOWN) {
        if (event->key.key == SDLK_TAB) move_focus(event->key.mod & SDL_KMOD_SHIFT ? -1 : 1);
        // A held key never presses again.
        else if ((event->key.key == SDLK_RETURN || event->key.key == SDLK_SPACE) && !event->key.repeat)
            press(focus_item, path);
    }
    return true;
}

#include "pad.h"

/* ---- The window ---- */
static bool stage_ready;
static Uint64 stage_due; // When the table and the board are painted for a new size.

enum { COMFORTABLE = 26, SMALL = 20, SMALLEST = 14 }; // Times 45 by 31.

/* SDL sizes a window in points on macOS and Wayland, and in pixels on Windows and X11, where the
 * desktop scale (150%, 200%) is left to the application. Window units for each unit of the
 * launcher: 1 wherever the system already scales. */
static float forced_scale; // A check chooses it.
static float window_scale(SDL_Window* window)
{
    if (forced_scale > 0) return forced_scale;
    float points = SDL_GetWindowPixelDensity(window);
    float scale = points > 0 ? SDL_GetWindowDisplayScale(window) / points : 1;
    return SDL_max(scale, 1);
}

// Launcher units keep the text at a stable size across Retina, scaled and
// standard displays. Only scale down when the original layout cannot fit.
static bool update_layout(SDL_Window* window)
{
    int w, h;
    if (!SDL_GetWindowSize(window, &w, &h)) return false;
    float scale = window_scale(window);
    w = (int)(w / scale + .5f);
    h = (int)(h / scale + .5f);
    int width = SDL_max(900, SDL_min(w, (h * 45 + 15) / 31));
    int height = (width * 31 + 22) / 45;
    if (!SDL_SetRenderLogicalPresentation(renderer, width, height, SDL_LOGICAL_PRESENTATION_LETTERBOX)) return false;
    SDL_FRect place;
    if (!SDL_GetRenderLogicalPresentationRect(renderer, &place) || place.w <= 0) return false;
    float pixels = place.w / width;
    bool bars = place.x >= 1;
    grid = (SDL_FPoint){(SDL_ceilf(place.x) - place.x) / pixels, (SDL_ceilf(place.y) - place.y) / pixels};
    if (canvas_w == width && canvas_h == height && density == pixels && apart == bars) return true;
    if (density != pixels) {
        forget_glyphs();
        forget_pieces();
    }
    stage_due = front || back ? SDL_GetTicks() + 150 : 0;
    stage_ready = false;
    canvas_w = width;
    canvas_h = height;
    apart = bars;
    density = pixels;
    set_stage();
    arrange();
    return true;
}

static SDL_Rect window_area(SDL_Window* window)
{
    SDL_DisplayID display = SDL_GetDisplayForWindow(window);
    SDL_Rect work;
    if (!SDL_GetDisplayUsableBounds(display, &work) && !SDL_GetDisplayBounds(display, &work))
        work = (SDL_Rect){0, 0, 1000, 760};
    int top, left, bottom, right;
    SDL_GetWindowBordersSize(window, &top, &left, &bottom, &right);
    return launcher_client_area(work, top, left, bottom, right);
}

/* The size that was asked for is remembered only while there is no room for it. A size that the
 * player chooses on the smaller display replaces it with the next move. */
static float layout_scale = 1;
static SDL_Point shrunk;
static SDL_FPoint preferred;
static void follow_display_scale(SDL_Window* window, SDL_Rect area)
{
    float scale = window_scale(window);
    SDL_Rect current = {0};
    if (!SDL_GetWindowSize(window, &current.w, &current.h)) return;
    if (current.w != shrunk.x || current.h != shrunk.y) {
        if (scale == layout_scale && current.w <= area.w && current.h <= area.h) return;
        preferred = (SDL_FPoint){current.w / layout_scale, current.h / layout_scale};
    }
    bool placed = SDL_GetWindowPosition(window, &current.x, &current.y);
    SDL_Point wanted = {(int)(preferred.x * scale + .5f), (int)(preferred.y * scale + .5f)};
    SDL_Rect next = launcher_fit_window(current, wanted, area);
    int minimum = SDL_min(next.w / 45, (int)(SMALLEST * scale));
    if (!SDL_SetWindowMinimumSize(window, 45 * minimum, 31 * minimum) || !SDL_SetWindowSize(window, next.w, next.h)) {
        SDL_Log("Window scale: %s", SDL_GetError());
        return;
    }
    shrunk = next.w != wanted.x || next.h != wanted.y ? (SDL_Point){next.w, next.h} : (SDL_Point){0};
    layout_scale = scale;
    if (placed) SDL_SetWindowPosition(window, next.x, next.y);
}

/* While the window changes its size, the last picture of the board is stretched. */
static void update_stage(bool now)
{
    if (stage_ready || (!now && stage_due > SDL_GetTicks())) return;
    build_stage();
    stage_ready = true;
}

/* The pictures of the game's menu lie beside its font. */
static const char* beside(const char* font, const char* name)
{
    static char path[4096];
    const char *slash = strrchr(font, '/'), *other = strrchr(font, '\\');
    if (!slash || (other && other > slash)) slash = other;
    int length = slash ? (int)(slash + 1 - font) : 0;
    return snprintf(path, sizeof(path), "%.*s%s", length, font, name) < (int)sizeof(path) ? path : "";
}

static Picture load_picture(const char* font, const char* name)
{
    Picture p = {0};
    size_t size;
    unsigned char* png = SDL_LoadFile(beside(font, name), &size); // SDL opens UTF-8 paths on Windows.
    if (png) p = read_picture(png, size);
    SDL_free(png);
    if (!p.rgba) SDL_Log("Launcher picture unavailable: %s", name);
    return p;
}

/* Each of them can be missing: the window still opens, only plainer. */
static void load_pictures(const char* font)
{
    scene = load_picture(font, "menu-scene.png");
    lamp = load_picture(font, "menu-lamp.png");
    orb = load_picture(font, "menu-orb.png");
    board = load_picture(font, "menu-board-wide.png");
    logo = load_picture(font, "menu-logo.png");
    plaques = load_picture(font, "menu-plaques.png");
    signs = read_picture(modern_signs_png, modern_signs_png_size);
    measure(&scene, SCENE_WHOLE_W, SCENE_WHOLE_H);
    measure(&lamp, SCENE_WHOLE_W, SCENE_WHOLE_H);
    measure(&orb, SCENE_WHOLE_W, SCENE_WHOLE_H);
    measure(&board, BOARD_W, BOARD_H);
    measure(&plaques, PLAQUE_W, PLAQUE_WHOLE_H);
}

/* The whole screen belongs to the launcher on a Steam Deck in game mode. */
static bool game_mode(void)
{
    const char* desktop = SDL_getenv("XDG_CURRENT_DESKTOP");
    return (desktop && !SDL_strcasecmp(desktop, "gamescope")) || SDL_getenv("GAMESCOPE_WAYLAND_DISPLAY") || SDL_getenv("SteamGamepadUI");
}

static int first_size(SDL_Rect area, float scale)
{
    int units = SDL_min(area.w / 45, area.h / 31), comfortable = (int)(COMFORTABLE * scale);
    return units >= comfortable && !game_mode() ? comfortable : SDL_min(units, (int)(SMALL * scale));
}

// False when the window closes, or cannot be drawn any more.
static bool handle_events(const char* path, SDL_Window* window)
{
    SDL_Event event;
    while (SDL_PollEvent(&event)) {
        bool moved = event.type == SDL_EVENT_WINDOW_DISPLAY_SCALE_CHANGED || event.type == SDL_EVENT_WINDOW_DISPLAY_CHANGED;
        if (moved && !forced_scale) follow_display_scale(window, window_area(window));
        if (moved || event.type == SDL_EVENT_WINDOW_RESIZED || event.type == SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED) {
            if (!update_layout(window)) return false;
            continue;
        }
        if (event.type == SDL_EVENT_RENDER_DEVICE_RESET) {
            // The video driver forgot every picture.
            SDL_DestroyTexture(atlas);
            atlas = NULL;
            forget_glyphs();
            forget_pieces();
            forget_stage();
            stage_ready = false;
            continue;
        }
        SDL_ConvertEventToRenderCoordinates(renderer, &event);
        if (!pad_event(&event, path, window) && !window_event(&event, path)) return false;
    }
    return true;
}

#include "check.h"

int main(int argc, char** argv)
{
    bool check = argc > 5 && !strcmp(argv[4], "--check");
    // Without a window: the game or another launcher is open.
    if (argc == 3 && !strcmp(argv[1], "--message"))
        return SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_INFORMATION, "Arcanum Renaissance", argv[2], NULL) ? 0 : 1;
    if (argc != 4 && !check) return 2;
    if (!SDL_Init(SDL_INIT_VIDEO)) {
        fprintf(stderr, "%s\n", SDL_GetError());
        return 1;
    }
    // The desktop scale is known once the window exists: it gets its size before it is shown.
    SDL_Window* window = SDL_CreateWindow("Arcanum Renaissance", 45 * SMALL, 31 * SMALL,
        SDL_WINDOW_HIGH_PIXEL_DENSITY | SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIDDEN);
    if (!window) return 1;
    if (check) forced_scale = 1;
    layout_scale = window_scale(window);
    SDL_Rect area = window_area(window);
    // Whole multiples of 45:31, from 900 by 620 logical units.
    int units = check ? SMALL : first_size(area, layout_scale);
    if (units < (int)(SMALL * layout_scale)) {
        shrunk = (SDL_Point){45 * units, 31 * units};
        preferred = (SDL_FPoint){45 * SMALL, 31 * SMALL};
    }
    if (units != SMALL) {
        if (!SDL_SetWindowSize(window, 45 * units, 31 * units)) SDL_Log("Window size: %s", SDL_GetError());
        SDL_SetWindowPosition(window, area.x + (area.w - 45 * units) / 2, area.y + (area.h - 31 * units) / 2);
    }
    const float ratio = 45.f / 31.f;
    if (!SDL_SetWindowAspectRatio(window, ratio, ratio)) SDL_Log("Window aspect: %s", SDL_GetError());
    int minimum = SDL_min(units, (int)(SMALLEST * layout_scale));
    SDL_SetWindowMinimumSize(window, 45 * minimum, 31 * minimum);
    renderer = SDL_CreateRenderer(window, NULL);
    if (!renderer) return 1;
    SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_BLEND);
    const char* driver = SDL_GetRendererName(renderer);
    still = check || (driver && !strcmp(driver, SDL_SOFTWARE_RENDERER));
    load_face(BOOK, argv[3]);
    if (!faces[BOOK].bytes) return 1;
    load_face(HEADING, beside(argv[3], "Heading.ttf"));
    load_pictures(argv[3]);
    if (check && !signs.rgba) return 1;
    if (!update_layout(window)) return 1;
    if (!check) SDL_ShowWindow(window);
    /* The launcher suggests a movie size for this screen. */
    const SDL_DisplayMode* mode = check ? NULL : SDL_GetDesktopDisplayMode(SDL_GetDisplayForWindow(window));
    if (mode) {
        printf("display:%d:%d\n", (int)(mode->w * mode->pixel_density), (int)(mode->h * mode->pixel_density));
        fflush(stdout);
    }
    SDL_StartTextInput(window);
    if (check) return run_check(argc, argv, window);

    do {
        read_state(argv[1]);
        if (state) {
            keep_draft(false);
            pad_tick();
            update_stage(false);
            draw();
            SDL_RenderPresent(renderer);
            watch_cards(window);
            watch_mouse();
            // The first picture does not wait for it, and without it the launcher works as well.
            static bool asked;
            if (!asked) {
                asked = true;
                pad_start();
            }
        }
        SDL_Delay(33);
    } while (handle_events(argv[1], window));
    SDL_DestroyRenderer(renderer);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return 0;
}
