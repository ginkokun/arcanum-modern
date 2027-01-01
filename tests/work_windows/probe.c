/* Draws the spells, skills, schematics, sleep, fate, amounts, what one reads and the maps with the game's own
 * code and writes down where everything goes. The screen that remembers is that of tests/menu_windows; here is the
 * world these windows show. check.py builds and reads it.
 *
 * F x y w h kind   P a button, A an arrow, or the name of another piece of the painted window
 * E x y w h rows text   an explanation that ends in dots, and how many rows of it are hidden
 * M action way to  where the direction pad leads from a control
 * N x y w h text   the slip with the whole text of an explanation
 * Z piece times    a piece that is drawn out more than the eye forgives
 * V x y w h map    what lies here from now on hides what was drawn before, and how much of the map
 * Y                 what follows is read from the first page to the last
 * Q turns text      the end of that: how often one had to turn, and all there is to read
 */
#include <SDL3/SDL.h>
static void probe_piece(int piece, SDL_FRect rect);
static void probe_fitting(int fitting, SDL_FRect rect);
static void probe_paper(int paper, SDL_FRect rect);
static void probe_leather(SDL_FRect rect, float wide);
static void probe_cut(SDL_Texture* texture, float across, float down);
static void probe_dots(SDL_FRect rect, int rows, const char* text);
static void probe_lamp(SDL_FRect rect, bool lit);
static void probe_sign(SDL_FRect rect);
static void probe_hours(int hours);
static void probe_cover(SDL_FRect rect);
static void probe_help(SDL_FRect rect);
static bool probe_map(void);
static bool probe_map_ready(void);
#define PROBE_WORLD
#define main menu_main
#include "../menu_windows/probe.c"
#undef main
/* The way of the direction pad through the controls is the game's own. */
#define modern_pad_detect_swap_confirm pad_detect_swap_confirm
#include "ui/modern_gamepad.c"
#undef modern_pad_detect_swap_confirm

enum { HERO = 1, WANDS = 100, PARTS = 200, PART_ART = 1000, SIGN_ART = 5000 };

typedef enum { PAD = 1, TURN = 2, BUSY = 4, TIRED = 8, SCROLLED = 16, MESSAGE = 32, SECOND = 64, ALONE = 128, BAG = 256,
    HARD = 512, LESSON = 1024,
    /* Of a map: the ways out of town are known, its HD map is ready, one is on the way, the list of the
     * two kinds of notes is open, a note is being written, and the next press on the map places one. */
    EXITS = SCROLLED, READY = TIRED, MOVING = BUSY, LIST = SECOND, NOTE = ALONE, PLACING = HARD } Traits;

enum { NOWHERE = -1, SLOT = -2, PLACE = -3 };
enum { WORLD, CONTINENT, TOWN };
enum { SPELLS = 1, SKILLS, MAP, AMOUNT, SLEEP = 6, SCHEMATICS, FATE, READING };

/* What is open. known: spells, schematics of the discipline, rows, or the amount. more: maintained
 * spells, what a schematic lacks, the most one can take, or the kind of what one reads, which has
 * known paragraphs and is open after wands turns. A map has known notes and wands places on the way,
 * and more says which map it is. on: the control under the pointer or in the controller's focus. */
static const struct {
    const char* name;
    int panel, known, wands, more, traits, on;
} opened[] = {
    { "spells", 1, 7, 0, 0, 0, 1402 },
    { "spells-crowd", 1, 12, 3, 10, PAD, 1403 },
    { "spells-wands", 1, 12, 3, 2, SECOND | PAD, 1542 },
    { "spells-last", 1, 12, 3, 7, SECOND | PAD, 1504 },
    { "spells-kept", 1, 9, 0, 10, 0, 1509 },
    { "spells-turn", 1, 10, 0, 1, TURN | PAD, 1500 },
    { "spells-busy", 1, 10, 0, 4, TURN | BUSY, NOWHERE },
    { "spells-tired", 1, 10, 0, 0, TIRED | PAD, 840 },
    { "spells-none", 1, 0, 0, 0, 0, NOWHERE },
    { "spells-slot", 1, 4, 0, 0, 0, SLOT },
    { "spells-slot-pad", 1, 12, 0, 4, PAD, SLOT },
    { "spells-slot-long", 1, 12, 0, 4, PAD | ALONE, SLOT },
    { "skills", 2, 0, 0, 0, 0, 882 },
    { "skills-pad", 2, 0, 0, 0, PAD, 880 },
    { "skills-slot", 2, 0, 0, 0, 0, SLOT },
    { "sleep", SLEEP, 8, 0, 0, 0, 903 },
    { "sleep-pad", SLEEP, 8, 0, 0, PAD, 907 },
    { "sleep-wait-pad", SLEEP, 7, 0, 0, PAD, 908 },
    { "fate", FATE, 12, 0, 0, 0, 974 },
    { "fate-pad", FATE, 12, 0, 0, PAD, 972 },
    { "amount", AMOUNT, 23, 0, 100, 0, 761 },
    { "amount-pad", AMOUNT, 23344, 0, 23345, PAD, 760 },
    { "amount-none-pad", AMOUNT, 0, 0, 9, PAD, 762 },
    { "letter", READING, 3, 0, WRITTEN_TYPE_NOTE, 0, 990 },
    { "letter-bag", READING, 9, 2, WRITTEN_TYPE_NOTE, BAG, 992 },
    { "letter-last-pad", READING, 9, 99, WRITTEN_TYPE_NOTE, PAD, 991 },
    { "book", READING, 3, 0, WRITTEN_TYPE_BOOK, 0, 990 },
    { "book-pad", READING, 10, 1, WRITTEN_TYPE_BOOK, PAD, 990 },
    { "news", READING, 5, 0, WRITTEN_TYPE_NEWSPAPER, 0, 992 },
    { "news-pad", READING, 14, 1, WRITTEN_TYPE_NEWSPAPER, PAD | BAG, 990 },
    { "telegram", READING, 1, 0, WRITTEN_TYPE_TELEGRAM, 0, 990 },
    { "telegram-pad", READING, 9, 0, WRITTEN_TYPE_TELEGRAM, PAD, 990 },
    { "plaque", READING, 5, 0, WRITTEN_TYPE_PLAQUE, 0, 991 },
    { "plaque-pad", READING, 10, 99, WRITTEN_TYPE_PLAQUE, PAD, 990 },
    { "plaque-full", READING, 1, 0, WRITTEN_TYPE_PLAQUE, ALONE, 990 },
    { "letter-hard", READING, 7, 0, WRITTEN_TYPE_NOTE, HARD, 990 },
    { "book-hard", READING, 10, 0, WRITTEN_TYPE_BOOK, HARD | PAD, 990 },
    { "news-hard", READING, 16, 0, WRITTEN_TYPE_NEWSPAPER, HARD, 990 },
    { "telegram-hard", READING, 7, 0, WRITTEN_TYPE_TELEGRAM, HARD, 990 },
    { "plaque-hard", READING, 5, 0, WRITTEN_TYPE_PLAQUE, HARD, 990 },
    { "letter-lesson", READING, 9, 0, WRITTEN_TYPE_NOTE, LESSON, 990 },
    { "letter-lesson-pad", READING, 9, 99, WRITTEN_TYPE_NOTE, LESSON | PAD, 990 },
    { "book-lesson", READING, 10, 0, WRITTEN_TYPE_BOOK, LESSON, 992 },
    { "news-lesson-pad", READING, 14, 1, WRITTEN_TYPE_NEWSPAPER, LESSON | PAD, 990 },
    { "telegram-lesson", READING, 9, 0, WRITTEN_TYPE_TELEGRAM, LESSON, 990 },
    { "plaque-lesson-pad", READING, 10, 0, WRITTEN_TYPE_PLAQUE, LESSON | PAD, 990 },
    { "map-town", MAP, 3, 3, TOWN, EXITS, 2201 },
    { "map-town-place", MAP, 3, 0, TOWN, MOVING, PLACE },
    { "map-town-pad", MAP, 3, 2, TOWN, EXITS | READY | PAD, 743 },
    { "map-list", MAP, 1, 0, TOWN, LIST | READY, 2195 },
    { "map-list-pad", MAP, 1, 0, TOWN, LIST | EXITS | PAD, 2190 },
    { "map-world-list-pad", MAP, 1, 0, WORLD, LIST | PAD, 2190 },
    { "map-world", MAP, 2, 0, WORLD, MESSAGE, 743 },
    { "map-world-pad", MAP, 2, 0, WORLD, MOVING | MESSAGE | PAD, 749 },
    { "map-continent", MAP, 1, 0, CONTINENT, 0, 743 },
    { "map-continent-pad", MAP, 1, 0, CONTINENT, PAD, 741 },
    { "map-placing", MAP, 2, 0, WORLD, PLACING, 740 },
    { "map-full", MAP, 64, 0, CONTINENT, 0, 2191 },
    { "map-lesson", MAP, 2, 2, TOWN, EXITS | LESSON, 748 },
    { "map-lesson-pad", MAP, 1, 0, WORLD, MESSAGE | LESSON | PAD, 743 },
    { "note", MAP, 3, 0, TOWN, NOTE, 2196 },
    { "note-unsaved", MAP, 2, 0, TOWN, NOTE | TIRED, 2192 },
    { "note-pad", MAP, 3, 0, WORLD, NOTE | PAD, 2193 },
    { "note-new", MAP, 0, 0, WORLD, NOTE, 2198 },
    { "schematics", 7, 9, 0, 0, 0, 922 },
    { "schematics-pad", 7, 9, 0, 1, PAD | SECOND, 541 },
    { "schematics-found", 7, 9, 0, 1, PAD | SECOND, 923 },
    { "schematics-kind", 7, 9, 0, 1, SECOND, 924 },
    { "schematics-scrolled", 7, 9, 0, 2, SCROLLED | ALONE, 935 },
    { "schematics-message", 7, 1, 0, 0, MESSAGE | PAD, 922 },
    { "schematics-both", 7, 1, 0, 1, MESSAGE | PAD, 922 },
    { "schematics-none", 7, 0, 0, 0, PAD, 924 },
    { "schematics-said", 7, 0, 0, 0, MESSAGE | ALONE | PAD, 923 },
};

static int scene;
static bool other_kind; /* the schematics of the kind the scene does not show */

static bool has(Traits trait) { return opened[scene].traits & trait; }

/* Longer than words() can make them. */
static const char* sentence(int number, int length)
{
    static char texts[4][512];
    static unsigned next;
    char* text = texts[next++ % 4];
    int first = SDL_min(length, 110);
    snprintf(text, 512, "%s", words(number, first));
    if (length > first) snprintf(text + first, (size_t)(512 - first), " %s.", words(number + 3, length - first - 2));
    return text;
}

/* ---- What the windows ask the engine ---------------------------------------- */

float SDL_fabsf(float x) { return x < 0 ? -x : x; }

/* The texts here are whole, so only their letters are read. */
Uint32 SDL_StepUTF8(const char** text, size_t* left)
{
    const unsigned char* s = (const unsigned char*)*text;
    const int more = *s < 0x80 ? 0 : *s < 0xE0 ? 1 : *s < 0xF0 ? 2 : 3;
    Uint32 c = more ? *s & (0x3F >> more) : *s;
    (void)left;
    for (int i = 1; i <= more; i++) c = c << 6 | (s[i] & 0x3F);
    *text += more + 1;
    return c;
}

char* SDL_UCS4ToUTF8(Uint32 c, char* to)
{
    const int more = c < 0x80 ? 0 : c < 0x800 ? 1 : c < 0x10000 ? 2 : 3;
    static const int first[] = { 0, 0xC0, 0xE0, 0xF0 };
    *to++ = (char)(first[more] | c >> 6 * more);
    for (int i = more - 1; i >= 0; i--) *to++ = (char)(0x80 | (c >> 6 * i & 0x3F));
    return to;
}

bool mainmenu_ui_is_active(void) { return false; }
MainMenuWindowType mainmenu_ui_window_type_get(void) { return MM_WINDOW_MAINMENU; }
IntgameMode intgame_mode_get(void) { return opened[scene].panel == AMOUNT ? INTGAME_MODE_QUANTITY : INTGAME_MODE_MAIN; }
int inven_ui_is_created(void) { return opened[scene].panel == AMOUNT || has(BAG); }
int64_t inven_ui_drag_item_obj_get(void) { return 0; }
bool SDL_HasRectIntersectionFloat(const SDL_FRect* a, const SDL_FRect* b)
{
    return a->x < b->x + b->w && b->x < a->x + a->w && a->y < b->y + b->h && b->y < a->y + a->h;
}
int wmap_ui_is_created(void) { return opened[scene].panel == MAP; }
bool charedit_is_created(void) { return false; }
const struct DialogState* modern_dialog_state(void) { return NULL; }

int modern_sleep_count(void) { return opened[scene].panel == SLEEP ? opened[scene].known : 0; }
const char* modern_sleep_text(int option) { return words(600 + option, 6 + option * 13 % 25); }
int modern_sleep_hours(int option) { return option < 7 ? 1 + 3 * option : 0; }
int datetime_current_hour(void) { return 22; }
int datetime_current_minute(void) { return 5; }
int modern_fate_count(void) { return opened[scene].panel == FATE ? opened[scene].known : 0; }
const char* modern_fate_text(int option) { return words(620 + option, 8 + option * 17 % 33); }
bool modern_fate_active(int option) { return option % 3 == 0; }
int stat_level_get(int64_t object, int stat) { return object == HERO && stat == STAT_FATE_POINTS ? 12 : 0; }
void modern_quantity_state(int* value, int* maximum)
{
    *value = opened[scene].known;
    *maximum = opened[scene].more;
}

/* The inventory behind an amount is empty. */
bool modern_inventory_state(ModernInventory* inv)
{
    *inv = (ModernInventory) { .pc = HERO, .mode = INVEN_UI_MODE_INVENTORY };
    return opened[scene].panel == AMOUNT;
}

/* A large screen shows more of the world than the window of 2001 was made for. */
int hrp_iso_window_width_get(void) { return screen_w; }
int hrp_iso_window_height_get(void) { return screen_h; }

int64_t combat_input_actor(void) { return HERO; }
bool combat_input_ready(int64_t critter) { return critter && !has(BUSY); }
bool combat_turn_based_is_active(void) { return has(TURN); }
bool combat_realtime_active(void) { return false; }
bool combat_tactical_enabled(void) { return false; }
int combat_action_points_get(void) { return 10; }
bool player_is_local_pc_obj(int64_t object) { return object == HERO; }

/* Names of 6 to 30 letters, as the spells have them in the published languages. */
char* spell_name(int spell) { return words(400 + spell, 6 + spell * 11 % 25); }
int spell_icon(int spell) { return spell; }
bool spell_is_known(int64_t critter, int spell) { return critter == HERO && spell < opened[scene].known; }
bool modern_spell_resources(int64_t critter, int spell, int* fatigue)
{
    (void)critter;
    *fatigue = 5 + 5 * (spell % 9);
    return !has(TIRED) || spell % 3 == 0;
}

int modern_maintained_spells(int64_t critter, int* ids, int* spells, int capacity)
{
    int count = SDL_min(opened[scene].more, capacity);
    (void)critter;
    for (int i = 0; i < count; i++) {
        ids[i] = 50 + i;
        spells[i] = 3 * i;
    }
    return count;
}

int item_list_get(int64_t owner, int64_t** items)
{
    static int64_t wands[8];
    for (int i = 0; i < opened[scene].wands; i++) wands[i] = WANDS + i;
    *items = wands;
    return owner == HERO ? opened[scene].wands : 0;
}

void item_list_free(int64_t* items) { (void)items; }
bool item_parent(int64_t item, int64_t* owner)
{
    *owner = HERO;
    return item != 0;
}

bool item_is_identified(int64_t item) { return item != 0; }
int item_magic_tech_complexity(int64_t item) { return item ? 50 : 0; }
int item_inventory_location_get(int64_t item) { return item ? 0 : -1; }
int mt_item_spell(int64_t item, int slot) { return slot ? 10000 : (int)(item % 40); }
bool magictech_is_tech(int spell) { return spell < 0; }
bool sub_45A030(int spell) { return spell < 0; }

void object_examine_display(int64_t object, int64_t pc, char* text, size_t size)
{
    (void)pc;
    snprintf(text, size, "%s", words(300 + (int)object, object == HERO ? 11 : 9 + (int)(object * 5 % 21)));
}

void object_examine(int64_t object, int64_t pc, char* text) { object_examine_display(object, pc, text, 1000); }

int sub_579F50(int skill) { return skill == 3 ? -1 : 278 + skill; }

Hotkey* modern_hotkey_get(int index)
{
    static Hotkey slots[10];
    if (index < 0 || index > 9 || index % 3) return NULL;
    slots[index] = (Hotkey) { .slot = index, .type = index % 2 ? HOTKEY_SKILL : HOTKEY_SPELL, .data = 1 + index / 3, .count = -1, .art_id = PART_ART };
    /* The longest name: that of a thing and of the spell it holds. */
    if (!index && opened[scene].panel == 1 && has(ALONE)) {
        slots[index].type = HOTKEY_ITEM_SPELL;
        slots[index].data = 9;
        slots[index].item_obj.obj = WANDS + 9;
    }
    return &slots[index];
}

bool modern_schematic_state(ModernSchematic* state)
{
    int count = opened[scene].known;
    if (opened[scene].panel != 7) return false;
    *state = (ModernSchematic) { .tech = 4, .count = count, .page = has(SECOND) ? count - 1 : 0, .id = count ? 7 : -1, .art = 90,
        .view = has(SECOND) != other_kind, .readiness = opened[scene].more, .name = words(500, 28), .description = has(MESSAGE) ? sentence(510, 90) : story };
    if (!count) return true;
    state->component1 = PARTS + 4;
    state->component2 = has(ALONE) ? 0 : PARTS + 8;
    state->requirements = (ModernRequirements) { has(ALONE) ? 1 : 2, { { 0, 3, 1 }, { 1, 2, 4 } } };
    if (has(SCROLLED)) snprintf(state->firearms, sizeof(state->firearms), "%s: 12", words(501, 20));
    return true;
}

/* Two reasons, then the help of the wheels and what the two kinds of schematics are. */
const char* modern_schematic_text(int number) { return sentence(520 + number, number < 3 ? 46 : number == 3 ? 125 : 190); }

/* Every picture of the game that is asked for exists, without its pixels. */
static tig_art_id_t art_made(tig_art_id_t id, int w, int h)
{
    for (int i = 0; i < art_count; i++)
        if (arts[i].id == id) return id;
    art_store(id, picture("/menu-art", w, h), w, h, false, 0);
    return id;
}

int obj_field_int32_get(int64_t object, int field)
{
    return field == OBJ_F_ITEM_INV_AID ? (int)art_made(PART_ART + (tig_art_id_t)object, 32, 64) : field == OBJ_F_ITEM_SPELL_MANA_STORE ? 20 : 0;
}

int tig_art_interface_id_create(unsigned int number, unsigned int frame, unsigned char a3, unsigned int a4, tig_art_id_t* id)
{
    (void)frame;
    (void)a3;
    (void)a4;
    *id = art_made(SIGN_ART + number, 64, 64);
    return TIG_OK;
}

int tig_art_type(tig_art_id_t id) { return id >= SIGN_ART ? TIG_ART_TYPE_INTERFACE : TIG_ART_TYPE_ITEM; }
unsigned int tig_art_num_get(tig_art_id_t id) { return id >= SIGN_ART ? id - SIGN_ART : id; }
tig_art_id_t tig_art_id_frame_set(tig_art_id_t id, int frame)
{
    (void)frame;
    return id;
}

/* ---- What one reads --------------------------------------------------------- */

/* Rows are hardest to find in other scripts, between empty rows, in words longer than a row, and
 * where one is like the next. */
static const char* const hard[] = {
    "Ночной сторож пришёл в семь.\n\n\nОн принёс фонарь, чай и две новости: ґудзик знайшовся, а мост всё ещё стоит, хотя за него никто "
    "не ручался.\n\nСтало тихо.",
    "Loremipsumdolorsitametconsecteturadipiscingelitseddoeiusmodtemporincididuntutlaboreetdoloremagnaaliquautenimadminimveniamquisnostrud"
    "exercitationullamcolaborisnisiutaliquip ex ea commodo consequat.",
    "夕方にぜんまいを二度巻けば、小さな歯車が朝まで芯を送り続けます。火薬や紙には近づけないでください。"
    "光が揺れたら、大きな歯車の歯を乾いたブラシで掃除しましょう。最初の一台は、夜警のために作られました。",
    "Nulla pariatur excepteur.\nNulla pariatur excepteur.\nNulla pariatur excepteur.\n\nNulla pariatur excepteur.",
    "Zażółć gęślą jaźń.\r\nÜbergrößenträger.\r\n\r\nDéjà vu, naïve façade: sint occaecat cupidatat non proident, sunt in culpa qui.",
};

static const char* passage(int number, int length)
{
    static char texts[4][1024];
    static unsigned next;
    char* text = texts[next++ % 4];
    if (has(HARD)) return hard[number % SDL_arraysize(hard)];
    for (int size = 0; size < length;) size += snprintf(text + size, (size_t)(1024 - size), "%s%s.", size ? " " : "", words(number++, 90));
    return text;
}

/* As many rows as a plate has room for in its middle letters. */
static const char* rows_full(void)
{
    static char text[1024];
    int size = 0;
    for (int i = 0; i < 21; i++) size += snprintf(text + size, sizeof(text) - (size_t)size, "%s%s", i ? "\n" : "", words(960 + i, 14));
    return text;
}

int modern_written_kind(void) { return opened[scene].panel == READING ? opened[scene].more : -1; }
bool modern_written_is_book(void) { return modern_written_kind() == WRITTEN_TYPE_BOOK; }

/* The longer letters and telegrams come in pieces, as they do in a translation. */
bool modern_written_has_long_text(void) { return opened[scene].known > 6; }
const char* modern_written_body_fragment(int index)
{
    if (index / 2 >= opened[scene].known) return NULL;
    return index % 2 ? modern_written_kind() == WRITTEN_TYPE_NOTE ? "\n" : " STOP " : passage(700 + 9 * (index / 2), 500);
}

const char* modern_written_text(void)
{
    static char text[8192];
    static int made = -1;
    const char* part;
    if (opened[scene].panel != READING) return NULL;
    if (made == scene) return text;
    made = scene;
    text[0] = '\0';
    for (int i = 0; (part = modern_written_body_fragment(i)) != NULL; i++) assert(SDL_strlcat(text, part, sizeof(text)) < sizeof(text));
    return text;
}

int modern_written_paragraph_count(void) { return modern_written_kind() == WRITTEN_TYPE_TELEGRAM ? MODERN_WRITTEN_TELEGRAM_BODY + 2 : opened[scene].known; }

/* Chapters and articles with their titles, a picture, the lines of a form, or a few words on a plaque. */
const char* modern_written_book_paragraph(int index, bool* centered, int* font)
{
    const int kind = modern_written_kind();
    const bool crowd = opened[scene].known > 6;
    *centered = false;
    *font = 0;
    if (index < 0 || index >= modern_written_paragraph_count()) return NULL;
    if (kind == WRITTEN_TYPE_BOOK && index == 2) {
        *font = 744;
        return " ";
    }
    if (kind == WRITTEN_TYPE_NEWSPAPER && index == 7) return NULL;
    if (kind == WRITTEN_TYPE_TELEGRAM) {
        if (index == MODERN_WRITTEN_TELEGRAM_BODY) return modern_written_text();
        *centered = index % 3 == 0;
        return index % 3 == 2 ? NULL : words(800 + index, 10 + index * 7 % 30);
    }
    *centered = kind == WRITTEN_TYPE_BOOK ? index % 4 == 0 : kind == WRITTEN_TYPE_NEWSPAPER ? index % 2 == 0 : !crowd;
    if (has(ALONE)) return rows_full();
    return *centered && !has(HARD) ? words(820 + index, 12 + index * 11 % 31) : passage(840 + 9 * index, crowd ? 700 : 260);
}

const char* modern_written_heading(int index)
{
    static const int lengths[] = { 24, 96, 18, 17 };
    return modern_written_kind() == WRITTEN_TYPE_NEWSPAPER && index >= 0 && index < 4 ? words(950 + index, lengths[index]) : "";
}

/* ---- The maps ------------------------------------------------------------- */

/* The town, the world and the continent are of one size here, and one looks at the middle. */
enum { MAP_W = 800, MAP_H = 400, ALL_W = 2000, ALL_H = 1000 };
static const SDL_Point map_places_known[] = { { -250, 100 }, { 100, 10 }, { -20, -130 } }, map_notes_known[] = { { -150, -60 }, { 110, -60 }, { -90, 60 } };

static int map_kind(void) { return opened[scene].panel == MAP ? opened[scene].more : -1; }
static SDL_Point map_middle(void) { return map_kind() == CONTINENT ? (SDL_Point) { MAP_W / 2, MAP_H / 2 } : (SDL_Point) { ALL_W / 2, ALL_H / 2 }; }

bool modern_map_state(ModernMap* map)
{
    const int kind = map_kind();
    if (kind < 0) return false;
    *map = (ModernMap) { .mode = kind, .width = MAP_W, .height = MAP_H, .offset_x = (ALL_W - MAP_W) / 2, .offset_y = (ALL_H - MAP_H) / 2, .map = 7,
        .townmap = kind == TOWN ? 101 : 0, .moving = has(MOVING) };
    return true;
}

bool modern_map_local_state(ModernLocalMap* map)
{
    *map = (ModernLocalMap) { ALL_W, ALL_H, 4, 2, opened[scene].wands };
    return map_kind() == TOWN;
}

bool modern_map_travel_state(ModernTravelMap* map)
{
    *map = (ModernTravelMap) { ALL_W, ALL_H, ALL_W / 2, ALL_H / 2 };
    return map_kind() == WORLD;
}

bool modern_map_local_point(int index, int* x, int* y)
{
    *x = ALL_W / 2 - 40 * index;
    *y = ALL_H / 2 + 20 * index;
    return index <= opened[scene].wands;
}

/* As long as in the longest language: the names of the maps, and the button that goes there. */
const char* modern_map_text(int number) { return words(540 + number, number == 501 ? 18 : number == 502 ? 20 : 24); }
void modern_map_hd_enable(bool enabled) { (void)enabled; }
bool modern_map_position_coords(int* west, int* south)
{
    *west = 1032;
    *south = 1025;
    return map_kind() != CONTINENT;
}

bool modern_map_point_coords(int x, int y, int* west, int* south)
{
    *west = 8000 - x;
    *south = 8000 + y;
    return true;
}

/* Every place of a town has a note of its own. */
const char* modern_map_local_note(int x, int y)
{
    return x < 0 || y < 0 ? NULL : sentence(550, 170);
}

ModernMapExits* modern_map_exits_create(void) { return has(EXITS) ? calloc(1, 8) : NULL; }
ModernMapZone modern_map_zone(ModernMapExits* exits, int x, int y) { return exits && x >= 0 && y >= 0 ? MAP_EXIT : MAP_TOWN; }
bool modern_map_route_exits(ModernMapExits* exits) { return exits != NULL; }
bool modern_map_exit_edge(ModernMapExits* exits, int* cursor, ModernMapEdge* edge)
{
    (void)exits;
    (void)cursor;
    (void)edge;
    return false;
}

int modern_map_travel_labels(ModernMapLabel* labels, int capacity)
{
    /* The list lies over some of them. */
    const int count = has(LIST) ? 0 : (int)SDL_arraysize(map_places_known);
    assert(count <= capacity);
    for (int i = 0; i < count; i++)
        labels[i] = (ModernMapLabel) { .x = map_middle().x + map_places_known[i].x, .y = map_middle().y + map_places_known[i].y, .text = words(560 + i, 14 + 3 * i) };
    return count;
}

int modern_map_travel_markers(ModernMapMarker* markers, int capacity)
{
    const int count = SDL_arraysize(map_places_known);
    assert(count <= capacity);
    for (int i = 0; i < count; i++)
        markers[i] = (ModernMapMarker) { .x = map_middle().x + map_places_known[i].x, .y = map_middle().y + map_places_known[i].y, .art_id = PART_ART, .selectable = true };
    return count;
}

int modern_map_local_markers(ModernMapMarker* markers, int capacity) { return modern_map_travel_markers(markers, capacity); }

/* The pictures of the maps themselves are not here. */
void* modern_map_travel_buffer(int x, int y, int width, int height)
{
    assert(x >= 0 && y >= 0 && width > 0 && height > 0);
    return NULL;
}

void* modern_map_continent_buffer(int* width, int* height)
{
    *width = *height = 0;
    return NULL;
}

void* modern_map_local_tile(int index)
{
    assert(index >= 0 && index < 8);
    return NULL;
}

bool townmap_is_waitable(int town) { return town == 101; }
void modern_world_map_log(const char* line) { (void)line; }
Uint64 SDL_GetTicksNS(void) { return SDL_GetTicks() * 1000000; }
bool SDL_StartTextInput(SDL_Window* w)
{
    (void)w;
    return true;
}

/* What the player wrote on this map, and what is open of it. */
static void notes_write(void)
{
    const int kind = map_kind();
    notebook_sync(); /* the player has no file of notes, which is looked for once */
    map_exits_clear();
    if (has(EXITS)) map_exit_layer = picture("", 64, 64);
    map_camera_id = -1;
    map_memo_count = kind < 0 ? 0 : opened[scene].known;
    /* A book that is full has most of its notes elsewhere. */
    for (int i = SDL_arraysize(map_notes_known); i < map_memo_count; i++) map_memos[i] = (MapMemo) { .mode = kind, .map = 99, .townmap = 99 };
    for (int i = 0; i < SDL_min(map_memo_count, (int)SDL_arraysize(map_notes_known)); i++) {
        map_memos[i] = (MapMemo) { .mode = kind, .map = 7, .townmap = kind == TOWN ? 101 : 0, .x = map_middle().x + map_notes_known[i].x, .y = map_middle().y + map_notes_known[i].y };
        SDL_strlcpy(map_memos[i].text, sentence(570 + i, 170), sizeof(map_memos[i].text));
    }
    memo_menu_open = kind >= 0 && has(LIST);
    memo_placing = kind >= 0 && has(PLACING);
    memo_edit = -1;
    if (kind < 0 || !has(NOTE)) return;
    /* A new one has no words yet, and its place is not on this map. */
    memo_draft = map_memo_count ? map_memos[0] : (MapMemo) { .mode = kind, .map = 7 };
    memo_focus(map_memo_count ? 0 : 64);
    SDL_strlcpy(memo_west, "1032", sizeof(memo_west));
    SDL_strlcpy(memo_south, "1025", sizeof(memo_south));
    memo_field = map_memo_count ? 0 : 2;
    memo_select_all = !has(PAD);
    memo_error = has(TIRED) ? 2 : !map_memo_count;
}

/* ---- What check.py hooks into the drawing code ------------------------------ */

/* Wood, paper and brass have a drawing, which blurs when it is drawn out. A shade, a thin
 * line, plain wool and black lacquer have none. */
static void probe_stretch(const char* sheet, int number, const GamePiece* p, float scale, SDL_FRect rect)
{
    const float size[2] = { rect.w * scale, rect.h * scale }, own[2] = { p->w, p->h };
    for (int i = 0; i < 2; i++) {
        float ends = p->ends[i] + p->ends[i + 2], times = p->ends[0] || p->ends[1] ? (size[i] - ends) / (own[i] - ends) : size[i] / own[i];
        if (times > 1.5f) printf("Z\t%s %d\t%.2f\n", sheet, number, times);
    }
}

static SDL_FRect map_slip;
static bool probe_map(void) { return opened[scene].panel == MAP; }
static bool probe_map_ready(void) { return probe_map() && has(READY); }

/* A slip, a list or an explanation over the map. */
static void probe_cover(SDL_FRect rect)
{
    if (!probe_map()) return;
    map_slip = rect;
    probe_line('V', rect);
    printf("0\n");
}

/* The explanation of the route lies beside the map. */
static void probe_help(SDL_FRect rect)
{
    map_slip = rect;
    probe_line('V', rect);
    printf("%.1f\n", fmaxf(0, fminf(rect.y + rect.h, map_destination.y + map_destination.h) - fmaxf(rect.y, map_destination.y)));
}

static SDL_FRect lit_buttons[32];
static int lit_button_count;
static bool button_lit(SDL_FRect rect)
{
    for (int i = 0; i < lit_button_count; i++)
        if (fabsf(lit_buttons[i].x - rect.x) < 2 && fabsf(lit_buttons[i].w - rect.w) < 4) return true;
    return false;
}

static void probe_piece(int piece, SDL_FRect rect)
{
    static const char* const names[PIECE_COUNT] = { [PIECE_TRAY] = "TRAY", [PIECE_WELL] = "WELL", [PIECE_STRIP] = "STRIP", [PIECE_SLOT] = "SLOT",
        [PIECE_BUTTON] = "P", [PIECE_BUTTON_ON] = "P", [PIECE_UP] = "A", [PIECE_DOWN] = "A", [PIECE_SMALL_BOARD] = "BOX", [PIECE_COUNTER] = "SEARCH" };
    probe_line('F', rect);
    printf("%s\n", names[piece] ? names[piece] : "-");
    if (piece == PIECE_BUTTON_ON && lit_button_count < (int)SDL_arraysize(lit_buttons)) lit_buttons[lit_button_count++] = rect;
    if (piece != PIECE_HALO && piece != PIECE_SEAM && piece != PIECE_TRAY && piece != PIECE_WELL) probe_stretch("game-pieces", piece, &game_pieces[piece], GAME_PIECE_SCALE, rect);
}

static void probe_fitting(int fitting, SDL_FRect rect)
{
    static const char* const names[FITTING_COUNT] = { [FITTING_PAPER] = "PAPER", [FITTING_TITLE] = "TITLE", [FITTING_SIGN] = "SIGN",
        [FITTING_SKILL] = "SKILL", [FITTING_SLATE] = "SLATE", [FITTING_PREVIOUS] = "TURN", [FITTING_NEXT] = "TURN",
        [FITTING_FIELD] = "FIELD", [FITTING_PLATE] = "P", [FITTING_KEY] = "P", [FITTING_CLOCK] = "CLOCK",
        [FITTING_LESS] = "MARK", [FITTING_MORE] = "MARK", [FITTING_MOST] = "MARK", [FITTING_LAMP] = "LAMP", [FITTING_BOX] = "BOX", [FITTING_TABS] = "TABS" };
    probe_line('F', rect);
    printf("%s\n", names[fitting] ? names[fitting] : "-");
    probe_stretch("game-fittings", fitting, &game_fittings[fitting], GAME_PIECE_SCALE, rect);
}

static void probe_paper(int paper, SDL_FRect rect)
{
    static const char* const names[PAPER_COUNT] = { [PAPER_PAD] = "PAD", [PAPER_PLAQUE] = "PLAQUE", [PAPER_BOOK] = "BOOK", [PAPER_HOLDER_LEFT] = "HOLDER",
        [PAPER_HOLDER_RIGHT] = "HOLDER", [PAPER_HOLDER_LOW_LEFT] = "HOLDER", [PAPER_HOLDER_LOW_RIGHT] = "HOLDER", [PAPER_SLIP] = "PAPER" };
    probe_line('F', rect);
    printf("%s\n", names[paper] ? names[paper] : "-");
    probe_stretch("game-papers", paper, &game_papers[paper], GAME_BOARD_SCALE, rect);
}

/* Where the middle of a page was cut out, its stains break off. The slips of the map are too small for that. */
static void probe_cut(SDL_Texture* texture, float across, float down)
{
    if (!probe_map() && texture && strstr(((Picture*)texture)->name, "game-papers")) assert(across < .01f && down < .01f);
}

/* The middle of the leather is laid several times. wide: the piece with one of them. */
static void probe_leather(SDL_FRect rect, float wide)
{
    probe_line('F', rect);
    printf("PAD\n");
    probe_stretch("game-papers", PAPER_PAD, &game_papers[PAPER_PAD], GAME_BOARD_SCALE, (SDL_FRect) { rect.x, rect.y, wide, rect.h });
}

static void probe_dots(SDL_FRect rect, int rows, const char* text)
{
    probe_line('E', rect);
    printf("%d\t", rows);
    probe_words(text);
}

static struct {
    SDL_FRect rect;
    bool lit;
} lamps[16];
static int lamp_count, hours_shown;

static void probe_lamp(SDL_FRect rect, bool lit)
{
    assert(lamp_count < (int)SDL_arraysize(lamps));
    lamps[lamp_count].rect = rect;
    lamps[lamp_count++].lit = lit;
}

/* The sign of a control that is no picture. */
static void probe_sign(SDL_FRect rect)
{
    probe_line('F', rect);
    printf("MARK\n");
}

static void probe_hours(int hours) { hours_shown = hours; }

/* ---- The windows ------------------------------------------------------------ */

/* Everything of a frame that belongs to the open window, in the game's order. */
static void window_draw(void)
{
    printf("R\n");
    button_count = lamp_count = hours_shown = lit_button_count = 0;
    button_overflow_hint[0] = work_slip_text[0] = '\0';
    /* The inventory was open a moment ago, with small letters in its tips and a thing under the pointer. */
    inventory_hover_rect = (SDL_FRect) { 0, 0, canvas_w, canvas_h };
    game_tips_letters[0] = game_tips_letters[1] = .7f;
    drawing_play_panel = true;
    if (opened[scene].panel == AMOUNT) draw_quantity(); /* the inventory under it has a test of its own */
    else draw_play_panels();
    draw_binding_bar();
    drawing_play_panel = false;
    draw_quickslot_hint();
    pad_draw();
    if (work_window_shown() || work_quantity_shown()) assert(inventory_hover_rect.w == 0 && (!has(PAD) || game_tips_letters[0] == 1));
}

static void steps_write(void)
{
    static const char* const ways[] = { "left", "right", "up", "down" };
    static const int across[] = { -1, 1, 0, 0 }, along[] = { 0, 0, -1, 1 };
    pad_collect_focus();
    for (int i = 0; i < pad_focus_count; i++) {
        for (int way = 0; way < 4; way++) {
            pad_focus_index = i;
            pad_move_focus(across[way], along[way]);
            assert(pad_focus_index >= 0 && pad_focus_index < pad_focus_count);
            printf("M\t%d\t%s\t%d\n", pad_focus_nodes[i].action, ways[way], pad_focus_nodes[pad_focus_index].action);
        }
    }
}

/* The slip with the whole text of an explanation has room beside the part it explains, and
 * hides neither that nor what one looks at to combine: the drawing, its description, the
 * skills and the parts. */
static void slip_check(void)
{
    if (!*work_slip_text) return;
    SchematicPlaces p = schematic_places();
    SDL_FRect slip = work_slip_place();
    const SDL_FRect seen[] = { work_slip_part, p.slate, p.paper, p.need, p.part[0], p.part[1], p.combine };
    int rows = text_paragraph(1, 1, work_slip_text, (SDL_FRect) { 0, 0, slip.w - 36, 0 }, 0, GAME_TEXT, false);
    assert(slip.y >= 8 && slip.y + slip.h <= canvas_h - 8 && rows * text_line_height() + 24 <= slip.h + .01f);
    /* An explanation of what the two kinds are belongs to a choice before that. */
    for (int i = 0; i < (opened[scene].on == 922 ? (int)SDL_arraysize(seen) : 1); i++) assert(!SDL_HasRectIntersectionFloat(&slip, &seen[i]));
    probe_line('N', slip);
    probe_words(work_slip_text);
}

/* The name of a quick slot has the letters the player chose: on the wood, or on a slip that
 * does not touch the case. */
static void slot_check(void)
{
    char name[4096];
    ButtonTextLayout layout;
    if (opened[scene].on != SLOT || !game_fittings_sheet) return;
    quickslot_hint(0, name, sizeof(name), !gamepad.active);
    assert(*name);
    if (work_slot_wood.w > 0 && button_label_scale(1, name, work_slot_wood.w, work_slot_wood.h, &layout) == 1 && !layout.shortened) return;
    SDL_FRect slip = work_slot_slip(name, binding_slots[0]);
    assert(slip.y >= work_slot_case.y + work_slot_case.h + 2 && slip.y + slip.h <= canvas_h - 2);
    assert(slip.x >= 8 && slip.x + slip.w <= canvas_w - 8);
}

static SDL_FRect control_place(int action)
{
    for (int i = 0; i < button_count; i++)
        if (buttons[i].action == action) return buttons[i].rect;
    assert(!"this control is not there");
    return (SDL_FRect) { 0 };
}

/* One lamp in every row, and the lit ones in the rows of the points that are spent. */
static void lamp_check(void)
{
    if (opened[scene].panel != FATE || !game_fittings_sheet) return;
    assert(lamp_count == opened[scene].known);
    for (int i = 0; i < lamp_count; i++) {
        SDL_FRect row = control_place(970 + i), lamp = lamps[i].rect;
        assert(lamp.x >= row.x && lamp.x + lamp.w <= row.x + row.w && lamp.y >= row.y && lamp.y + lamp.h <= row.y + row.h);
        assert(lamps[i].lit == modern_fate_active(i));
    }
}

static int hours_at(float x, float y)
{
    mouse_x = x;
    mouse_y = y;
    window_draw();
    return hours_shown;
}

/* The clock shows the hour of the row under the pointer. Between two rows, where a press does
 * nothing, it keeps the last one, and outside the tray there is none. */
static void hours_check(void)
{
    if (opened[scene].panel != SLEEP || !game_fittings_sheet || has(PAD)) return;
    const SDL_FRect tray = sleep_places().tray;
    const int rows = opened[scene].known;
    assert(hours_at(1, 1) == 0);
    for (int i = 0; i < rows; i++) {
        SDL_FRect row = control_place(900 + i);
        float next = i + 1 < rows ? control_place(901 + i).y : tray.y + tray.h;
        assert(hours_at(row.x + row.w / 2, row.y + row.h / 2) == modern_sleep_hours(i));
        assert(hours_at(row.x + row.w / 2, (row.y + row.h + next) / 2) == modern_sleep_hours(i));
        for (int k = 0; k < button_count; k++) assert(!inside(buttons[k].rect, mouse_x, mouse_y));
    }
    assert(hours_at(tray.x - 9, tray.y + tray.h / 2) == 0);
}

/* What lies over a map hides neither the thing it belongs to nor the controller's signs, and
 * the lower buttons are where they were. */
static void map_check(SDL_FRect place)
{
    if (!probe_map() || !work_window_shown()) return;
    const SDL_FRect box = work_map_box();
    assert(fabsf(box.y - (canvas_h - 826) / 2) < .1f);
    for (int i = 0; i < button_count; i++) {
        const SDL_FRect r = buttons[i].rect;
        const int action = buttons[i].action;
        if (action == 743 && !has(LESSON)) assert(button_scale > 125 || fabsf(r.y - box.y - 744.7f) < .1f);
        /* What is on is lit. The button under the pointer is lit as well. */
        if (action == opened[scene].on) continue;
        if (action == 752) assert(button_lit(r) == map_exits_visible);
        if (action == 2191) assert(button_lit(r) == memos_visible);
        if (action == 2199) assert(button_lit(r) == (memo_menu_open || memo_placing) && buttons[i].enabled == (map_memo_count < 64 && !has(MOVING)));
    }
    if (has(NOTE) || map_slip.w <= 0) return;
    /* It may lie on the frame of the map, which ends where the buttons do. */
    assert(map_slip.x >= map_viewport.x - 4.1f && map_slip.x + map_slip.w <= map_viewport.x + map_viewport.w + 4.1f && map_slip.y >= 8 && map_slip.y + map_slip.h <= canvas_h - 8);
    if (!has(LIST)) assert(!SDL_HasRectIntersectionFloat(&map_slip, &place));
    if (has(PAD)) assert(work_tips.w > 0 && !SDL_HasRectIntersectionFloat(&map_slip, &work_tips));
}

/* Everything written on it, on one line. */
static const char* all_there_is(void)
{
    static char all[16384];
    bool centered;
    int font;
    if (modern_written_kind() == WRITTEN_TYPE_NOTE) return modern_written_text();
    all[0] = '\0';
    for (int i = 0; i < modern_written_paragraph_count(); i++) {
        const char* text = modern_written_book_paragraph(i, &centered, &font);
        if (text) assert(SDL_strlcat(all, text, sizeof(all)) < sizeof(all));
    }
    return all;
}

/* From the first page to the last with the game's own buttons. */
static void read_through(void)
{
    int turns = 0;
    printf("Y\n");
    for (written_scroll = 0;; turns++) {
        window_draw();
        if (written_scroll >= written_max) break;
        const int before = written_scroll;
        panels_action(992);
        assert(written_scroll > before && turns < 200);
    }
    printf("Q\t%d\t", turns);
    probe_words(all_there_is());
    written_scroll = 0;
    for (int i = 0; i < opened[scene].wands; i++) panels_action(992);
}

static void window_show(void)
{
    static int controller;
    int on = opened[scene].on;
    SDL_FRect place = { 0 };
    reset();
    memset(&gamepad, 0, sizeof(gamepad));
    selector = opened[scene].panel <= SKILLS ? opened[scene].panel : 0;
    notes_write();
    map_slip = (SDL_FRect) { 0 };
    tactical_spell_page = has(SECOND);
    /* The character sheet may have left its own scrolled. */
    description_scroll = has(SCROLLED) ? 2 : opened[scene].known ? 0 : 3;
    pad_focus_count = 0;
    pad_focus_index = -1;
    message_text[0] = '\0';
    if (has(MESSAGE)) {
        SDL_strlcpy(message_text, sentence(530, has(ALONE) ? 200 : 60), sizeof(message_text));
        message_time = SDL_GetTicks();
    }
    if (has(PAD)) {
        gamepad.active = gamepad.enabled = true;
        gamepad.device = (SDL_Gamepad*)&controller;
    }
    tutorial_note_height = has(LESSON) ? 3 * text_line_height() + 16 : 0;
    if (opened[scene].panel == READING) read_through();
    window_draw();
    assert(native_panel() == (opened[scene].panel <= SKILLS ? 5 : opened[scene].panel == AMOUNT ? 2 : opened[scene].panel));
    for (int i = 0; i < button_count; i++)
        if (buttons[i].action == on) place = buttons[i].rect;
    if (on == SLOT) place = binding_slots[0];
    hours_check();
    if (on == PLACE) place = map_marker_rects[0];
    /* A slot is no stop of the direction pad: the controller's pointer reaches it. */
    pad_cursor_mode = on == SLOT && has(PAD);
    if (on != NOWHERE) {
        assert(place.w > 0);
        mouse_x = place.x + place.w / 2;
        mouse_y = place.y + place.h / 2;
        for (int i = 0; i < pad_focus_count; i++)
            if (pad_focus_nodes[i].action == on) pad_focus_index = i;
        window_draw();
        /* A press on a kind shows its schematic at once, and no slip over it. Its words are
         * there again when the pointer comes back. */
        if (!strcmp(opened[scene].name, "schematics-kind")) {
            const bool cut = *work_slip_text;
            other_kind = true;
            window_draw();
            assert(!!*work_slip_text == cut);
            other_kind = false;
            window_draw();
            assert(!*work_slip_text);
            mouse_x = mouse_y = -100;
            window_draw();
            mouse_x = place.x + place.w / 2;
            mouse_y = place.y + place.h / 2;
            window_draw();
            assert(!!*work_slip_text == cut);
        }
    }
    slip_check();
    slot_check();
    lamp_check();
    if (opened[scene].panel == SLEEP && game_fittings_sheet) assert(hours_shown == (on < 908 ? modern_sleep_hours(on - 900) : 0));
    map_check(place);
    for (int i = 0; i < button_count; i++) probe_control(buttons[i].rect, buttons[i].enabled, "", buttons[i].action);
    steps_write();
    pad_cursor_mode = false;
}

/* The world shows behind the schematics only where they cover the window of 2001. */
static void backdrop_check(void)
{
    int wide = screen_w;
    scene = SDL_arraysize(opened) - 1;
    assert(opened[scene].panel == SCHEMATICS);
    screen_w = 800;
    assert(!work_window_over_world());
    screen_w = 1920;
    assert(work_window_over_world());
    screen_w = 800;
    selector = 0;
    /* Nor behind what is read out of the inventory, or a map. */
    for (scene = 0; scene < SDL_arraysize(opened); scene++) {
        if (opened[scene].panel == READING) assert(work_window_over_world() == !has(BAG));
        if (opened[scene].panel == MAP) assert(!work_window_over_world());
    }
    scene = 0;
    selector = 1;
    assert(work_window_over_world());
    screen_w = wide;
}

/* No button lies under the note of a lesson, whose place tutorial_draw_lesson() takes from here. */
static void lesson_clear(const SDL_FRect* controls, int count)
{
    const float below = canvas_h - work_lesson_footer(tutorial_note_height), above = below - tutorial_note_height;
    assert(below <= canvas_h - 5 && above >= 8);
    for (int i = 0; i < count; i++) assert(controls[i].y + controls[i].h <= above || controls[i].y >= below);
}

/* The case makes room for that note. The schematics are so high that a longer one lies over
 * the row of their buttons instead. */
static void lesson_check(void)
{
    const float middle = (canvas_h - 760) / 2;
    assert(work_box(868, 760).y == middle);
    for (int rows = 1; rows <= 3; rows++) {
        scene = 0;
        tutorial_note_height = fmaxf(60, rows * text_line_height() + 16);
        SDL_FRect box = work_box(868, 760);
        assert(box.y >= 6 && box.y <= middle && (box.y == 6 || box.y + box.h < canvas_h - 5 - tutorial_note_height));
        assert(text_scale > 100 || box.y > 8);
        assert(skill_places().box.y >= 8 && skill_places().box.y <= (canvas_h - 610) / 2);
        scene = 0;
        selector = 1;
        SpellPlaces spells = spell_places();
        lesson_clear((SDL_FRect[]) { spells.kept, spells.previous, spells.next, spells.cancel }, 4);
        SkillPlaces skills = skill_places();
        lesson_clear((SDL_FRect[]) { skills.tray, skills.cancel }, 2);
        scene = SDL_arraysize(opened) - 1;
        SchematicPlaces p = schematic_places();
        assert(p.box.y >= 6 && p.box.y + p.box.h <= canvas_h);
        lesson_clear((SDL_FRect[]) { p.view[0], p.view[1], p.up, p.down, p.previous, p.next, p.combine, p.close, p.help }, 9);
        for (scene = 0; scene < SDL_arraysize(opened); scene++) {
            if (opened[scene].panel == READING || opened[scene].panel == MAP) {
                box = opened[scene].panel == MAP ? work_map_box() : work_written_box();
                lesson_clear(&box, 1);
            }
            if (opened[scene].panel != SLEEP && opened[scene].panel != FATE) continue;
            box = opened[scene].panel == SLEEP ? sleep_places().box : fate_places().box;
            assert(box.y > 8 && box.y + box.h < canvas_h - 5 - tutorial_note_height);
        }
    }
    tutorial_note_height = 0;
}

static void probe_start(void)
{
    size_t size;
    enabled = in_game = hud = true;
    game_encoding = GAME_TEXT_UTF8;
    book_font_data = SDL_LoadFile("modern-ui/Book.ttf", &size);
    assert(book_font_data);
    glow_texture = picture("", GLOW_SIZE, GLOW_SIZE);
    hud_atlas = picture("", 1536, 1024);
    hud_atlas_width = 1536;
    hud_atlas_height = 1024;
    play_panel_texture = picture("", 1536, 1024);
    pad_marks = picture("", 2016, 384);
    control_icons_texture = picture("/menu-signs", 1774, 887);
    skill_icons_texture = picture("/menu-skills", 1254, 1254);
    art_made(PART_ART, 64, 64); /* what lies in the quick slots */
    game_windows_load();
    work_windows_load();
    slip_load();
    for (int i = 0; i < KB_COUNT; i++) key_binding[i] = key_defaults[i];
}

/* tests/book_window opens the log book in the same world. */
#ifndef PROBE_BOOK
int main(int argc, char** argv)
{
    probe_start();
    for (int i = 1; i < argc; i++) {
        if (sscanf(argv[i], "%dx%d:%d:%d", &screen_w, &screen_h, &text_scale, &button_scale) != 4) return 2;
        update_geometry();
        assert(fabsf(canvas_h - 900) < 1);
        for (scene = 0; scene < SDL_arraysize(opened); scene++) {
            printf("W\t%s\t%s\t%.2f\t%.2f\n", opened[scene].name, argv[i], canvas_w, canvas_h);
            window_show();
            assert(!clip_on && zoom_x == 1 && zoom_y == 1);
        }
        backdrop_check();
        lesson_check();
    }
    work_windows_release();
    game_windows_release();
    assert(!game_fittings_sheet && !game_papers_sheet && !game_sheet && !drawing_game_window);
    return 0;
}
#endif
