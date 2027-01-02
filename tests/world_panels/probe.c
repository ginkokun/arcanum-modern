/* Draws the panels over the world with the game's own code and writes down where
 * everything goes. The screen that remembers is that of tests/menu_windows; here is the
 * party, its fight and what it carries. check.py builds and reads it.
 *
 * F x y w h kind   P a face that can be pressed, B a board on which other things lie,
 *                  G any other piece, N the slip of a hint, C the control it speaks of,
 *                  Q the slip with the price of an order
 *
 * The points of action, the round controls and the description of a fight by turns still
 * have the same look with and without the picture.
 */
#include <SDL3/SDL.h>
static void probe_world(int piece, SDL_FRect rect, float across, float high);
static void probe_length(int piece, SDL_FRect rect);
static void probe_strip(SDL_FRect rect, float stretch);
static void probe_icon(int number, SDL_FRect rect);
static void probe_talk(int piece, SDL_FRect rect);
static void probe_piece(int piece, SDL_FRect rect);
static void probe_slip(SDL_FRect rect);
static void probe_light(SDL_FRect rect);
static void probe_tip(const char* text, const int* signs, int count, SDL_FRect rect, float words_at);
static void probe_shade(SDL_FRect rect);
static void probe_speech(SDL_FRect rect, float tail, int side);
static void probe_portrait(SDL_Texture* texture, SDL_FRect src, SDL_FRect dst, SDL_FRect frame, bool sign);
static void probe_sky(float middle, float midnight, float hour, int moon);
/* What stands in front of the hero, and whether the controller holds a target. */
static int64_t probe_near;
static bool probe_aimed;
#define PROBE_WORLD
#define main menu_main
#include "../menu_windows/probe.c"
#undef main

enum { HERO = 1, FRIENDS, WOLVES = 40, GUN = 100, POTION, ITEM_ART = 1000, SIGN_ART = 5000 };

typedef enum { FIGHT = 1, WAIT = 2, AMMO = 4, POINTS = 8, POISON = 16, LIT = 32, WORLD_MAP = 64, DIALOG = 128, REAL_TIME = 256,
    LARGE = 512, HURT = 1024, MESSAGE = 2048, BANK = 4096, HINT = 8192, LOG = 16384, QUOTE = 32768, LOOK = 65536 } Traits;
enum { CLOCK = -1, CUT = -2 };

static const struct {
    const char* name;
    int friends, spells, traits, pointed; /* the control under the pointer, the clock, or a label that was cut */
} opened[] = {
    { "street", 1, 1, 0 },
    { "alone", 0, 0, DIALOG },
    { "crowd", 9, 5, AMMO | POINTS | POISON | LIT | WORLD_MAP },
    { "large", 2, 3, AMMO | LARGE },
    { "hurt", 3, 4, HURT | BANK },
    { "message", 2, 3, MESSAGE | LIT },
    { "real-time", 4, 2, REAL_TIME | AMMO },
    { "fight", 2, 1, FIGHT | AMMO },
    { "fight-wait", 1, 7, FIGHT | WAIT | LIT },
    { "fight-crowd", 9, 5, FIGHT | AMMO | POINTS | POISON | LARGE },
    { "fight-hurt", 1, 0, FIGHT | HURT },
    { "fight-log", 2, 2, FIGHT | LOG },
    { "fight-quote", 1, 2, FIGHT | QUOTE },
    { "fight-quote-dear", 3, 1, FIGHT | QUOTE | LARGE },
    { "log", 1, 1, LOG | REAL_TIME },
    { "look", 1, 1, LOOK },
    { "look-large", 1, 1, LOOK | LARGE | POISON },
    { "fight-look", 2, 1, FIGHT | LOOK },
    { "hint-hero", 1, 1, LARGE | HINT, 2730 },
    { "hint-clock", 1, 1, HINT, CLOCK },
    { "hint-plate", 2, 1, POINTS | HINT, 1800 },
    { "hint-spell", 1, 3, HINT, 2500 },
    { "hint-slot", 1, 1, HINT, 301 },
    { "hint-key", 1, 1, HINT, 9 },
    { "hint-cut", 1, 1, HINT, CUT },
    { "hint-seat", 1, 3, FIGHT | HINT | QUOTE, 1203 }, /* the hero: a name over an enemy is that of the bottom panel */
    { "hint-seat-last", 7, 1, FIGHT | HINT | QUOTE | LARGE, 1209 },
};

static int scene;
static bool has(Traits trait) { return opened[scene].traits & trait; }

/* ---- What the panels ask the engine ----------------------------------------- */

static enum { SHOWN_NONE, SHOWN_SHEET, SHOWN_MAP, SHOWN_SLOTS, SHOWN_OPTIONS, SHOWN_COUNT } shown_window;
bool mainmenu_ui_is_active(void) { return shown_window == SHOWN_OPTIONS; }
MainMenuWindowType mainmenu_ui_window_type_get(void) { return shown_window == SHOWN_OPTIONS ? MM_WINDOW_OPTIONS : MM_WINDOW_MAINMENU; }
IntgameMode intgame_mode_get(void) { return has(DIALOG) ? INTGAME_MODE_DIALOG : INTGAME_MODE_MAIN; }
int inven_ui_is_created(void) { return 0; }
int wmap_ui_is_created(void) { return shown_window == SHOWN_MAP; }
bool charedit_is_created(void) { return shown_window == SHOWN_SHEET; }
const char* modern_written_text(void) { return NULL; }
static DialogState talk;
static bool talking;
static int talk_x, talk_y;
const struct DialogState* modern_dialog_state(void) { return talking ? &talk : NULL; }
const char* dialog_ui_full_text(const DialogState* state, int field)
{
    (void)state;
    (void)field;
    return NULL;
}

bool modern_dialog_anchor(int* x, int* y)
{
    *x = talk_x;
    *y = talk_y;
    return true;
}

static ModernBubble spoken[8];
static int spoken_count;
int modern_bubbles(ModernBubble* bubbles, int capacity)
{
    assert(spoken_count <= capacity);
    memcpy(bubbles, spoken, sizeof(*spoken) * spoken_count);
    return spoken_count;
}

bool dialog_ui_is_local_pc_in_dialog(void) { return false; }
int modern_sleep_count(void) { return 0; }
int modern_fate_count(void) { return 0; }
bool modern_schematic_state(ModernSchematic* state)
{
    (void)state;
    return false;
}

float SDL_fabsf(float x) { return x < 0 ? -x : x; }
int hrp_iso_window_width_get(void) { return screen_w; }
int hrp_iso_window_height_get(void) { return screen_h; }
/* Who lies under the pointer: a name, a level and two gauges with their figures. */
const ModernDetails* modern_hover_details(void)
{
    static ModernDetails who = { .count = 4, .icon = -1, .portrait = 1, .bar_count = 2, .bar_values = { 55, 20 }, .bar_lines = { 2, 3 },
        .title = "Magnus", .lines = { "Magnus", "Level: 9", "34 / 61", "9 / 44" } };
    who.bar_kinds[0] = has(POISON) ? 2 : 0;
    who.bar_kinds[1] = 1;
    /* In a fight the target with its chance, two signs and the four aims. */
    who.hit = (struct ModernHit) { .shown = has(FIGHT), .aims = has(FIGHT), .actor = HERO, .chance = 45, .count = 2,
        .penalties = { { .icon = 583 }, { .icon = 584, .kind = 1 } } };
    return has(LOOK) ? &who : NULL;
}

/* The clock of the game. */
static int minute;
DateTime sub_45A7C0(void)
{
    int64_t now = 55000000 + (int64_t)minute * 60000 + 3000, day = 86400000;
    return (DateTime) { .days = 3 + now / day, .milliseconds = now % day };
}

int datetime_current_hour(void) { return 15; }
int datetime_current_minute(void) { return minute; }
int datetime_seconds_since_reference_date(DateTime* time) { return time->days * 86400 + time->milliseconds / 1000; }

void datetime_format_datetime(DateTime* time, char* text, size_t size)
{
    (void)time;
    snprintf(text, size, "14 septembre 1885, 15:42");
}

bool combat_tactical_enabled(void) { return true; }
bool combat_turn_based_is_active(void) { return has(FIGHT); }
bool combat_realtime_active(void) { return has(REAL_TIME); }
bool combat_input_ready(int64_t critter)
{
    (void)critter;
    return !has(WAIT);
}

int64_t combat_input_actor(void) { return HERO; }
int64_t combat_turn_based_whos_turn_get(void) { return HERO; }
int combat_turn_based_turn_get(void) { return 12; }
int combat_action_points_get(void) { return 9; }
bool combat_companion_ai_get(void) { return false; }
bool combat_companion_ai_pending(void) { return false; }
bool combat_player_controls(int64_t critter) { return critter && critter < WOLVES; }
bool combat_shared_turn_available(int64_t critter) { return critter == FRIENDS; }
static bool armed; /* a fight in real time, with the quest and the top panel */
bool combat_critter_is_combat_mode_active(int64_t critter)
{
    (void)critter;
    return has(FIGHT) || armed;
}

void object_examine_display(int64_t object, int64_t pc, char* text, size_t size)
{
    (void)pc;
    snprintf(text, size, "%s", words((int)object, 5 + (int)object * 3 % 16));
}

void object_examine(int64_t object, int64_t pc, char* text) { object_examine_display(object, pc, text, 1000); }

static TigRect stands; /* on the screen, whom the controller is at */
void object_get_rect(int64_t object, unsigned int flags, TigRect* rect)
{
    (void)flags;
    *rect = (probe_near && object == probe_near) || (probe_aimed && !object) ? stands : (TigRect) { 0, 0, 0, 0 };
}

int object_hp_max(int64_t critter) { return has(LARGE) ? 1240 : 40 + (int)critter * 7; }
int object_hp_current(int64_t critter) { return has(HURT) ? -3 : has(LARGE) ? 1118 : critter % 2 ? object_hp_max(critter) : 21; }
int critter_fatigue_max(int64_t critter) { return has(LARGE) ? 1012 : 36 + (int)critter; }
int critter_fatigue_current(int64_t critter) { return has(HURT) ? -10 : critter % 2 ? critter_fatigue_max(critter) : 9; }
bool critter_is_active(int64_t critter) { return critter != 0; }
bool critter_is_dead(int64_t critter) { return !critter; }
char* SDL_strdup(const char* text) { return strdup(text); }
size_t SDL_utf8strlcpy(char* to, const char* from, size_t size)
{
    size_t length = strlen(from);
    if (length >= size) {
        length = size - 1;
        while (length && ((unsigned char)from[length] & 0xC0) == 0x80) length--;
    }
    memcpy(to, from, length);
    to[length] = 0;
    return length;
}

bool critter_is_concealed(int64_t critter) { return !critter; }
bool combat_attacks_party(int64_t critter, int64_t actor)
{
    (void)actor;
    return critter >= WOLVES;
}

bool ai_surrendered(int64_t critter, int64_t* source)
{
    (void)source;
    return !critter;
}

int64_t obj_field_int64_get(int64_t object, int field)
{
    (void)object;
    (void)field;
    return 0;
}

bool roof_is_covered_loc(int64_t location, bool faded)
{
    (void)faded;
    return location != 0;
}

void location_xy(int64_t location, int64_t* x, int64_t* y)
{
    *x = screen_w / 2 + location;
    *y = screen_h / 2;
}

static bool commands_familiar = true;
bool critter_can_command_familiar(int64_t critter) { return critter && commands_familiar; }
const char* modern_follower_text(int command) { return words(40 + command, 12); }
bool modern_follower_command_available(int64_t critter, int command) { return critter && command != 3; }
void modern_follower_log_menu(int64_t critter) { assert(critter); }
bool critter_is_bound_familiar(int64_t critter)
{
    (void)critter;
    return false;
}

int64_t critter_pc_leader_get(int64_t critter) { return critter >= FRIENDS && critter < WOLVES ? HERO : 0; }
bool player_is_local_pc_obj(int64_t object) { return object == HERO; }
static int shown_portrait = -1; /* the number of a portrait, or the sign of a creature */
bool intgame_examine_portrait(int64_t pc, int64_t object, int* number)
{
    (void)pc;
    (void)object;
    *number = shown_portrait < 0 ? 432 : shown_portrait;
    return shown_portrait >= 0;
}

int stat_level_get(int64_t object, int stat)
{
    return stat == STAT_POISON_LEVEL ? (has(POISON) && object % 2 ? 40 : 0) : stat == STAT_UNSPENT_POINTS ? has(POINTS)
        : stat == STAT_INTELLIGENCE ? 20 : stat == STAT_SPEED ? 16 : stat == STAT_FATE_POINTS ? 3 : 8;
}

bool modern_charedit_manual_follower(int64_t object) { return object % 2 == 0; }
bool modern_party_detached(int64_t object) { return object % 3 == 0; }
int64_t modern_party_selected(void) { return 0; }
int modern_progression_limit(void) { return 50; }
int level_progress_towards_next_level(int64_t object)
{
    (void)object;
    return has(HURT) ? 0 : has(LARGE) ? 1000 : 215;
}

int level_experience_points_to_next_level(int64_t object)
{
    (void)object;
    return 5850;
}

int64_t item_wield_get(int64_t object, int location) { return object == HERO && location == ITEM_INV_LOC_WEAPON && has(AMMO) ? GUN : 0; }
int item_weapon_ammo_type(int64_t item) { return item == GUN ? 0 : 10000; }
int item_ammo_quantity_get(int64_t object, int kind)
{
    (void)object;
    (void)kind;
    return has(LARGE) ? 99999 : 48;
}

int item_gold_get(int64_t object)
{
    (void)object;
    return has(LARGE) ? 12345678 : 23345;
}

int item_inventory_location_get(int64_t item) { return item == GUN ? ITEM_INV_LOC_WEAPON : 0; }
/* Every picture of the game that is asked for exists, without its pixels. */
static tig_art_id_t art_made(tig_art_id_t id, int w, int h)
{
    for (int i = 0; i < art_count; i++)
        if (arts[i].id == id) return id;
    art_store(id, picture("", w, h), w, h, false, 0);
    return id;
}

/* One that was not made is a gap of this test. */
int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* data)
{
    (void)data;
    /* The pixels of a sign are asked for after its picture was made: then it is drawn whole. */
    for (int i = 0; i < art_count; i++)
        if (arts[i].id == id) return TIG_ERR_GENERIC;
    printf("X\tthe picture %u\n", id);
    return TIG_ERR_GENERIC;
}

int modern_intgame_icon(int slot)
{
    static const int icons[2][4] = { { 169, 186, 187, 193 }, { 561, 559, 560, 558 } };
    return slot < 0 || slot > 3 ? 137 : slot == 3 && has(WORLD_MAP) ? (has(LIT) ? 195 : 194) : icons[has(LIT)][slot];
}

int modern_maintained_spells(int64_t actor, int* ids, int* spells, int capacity)
{
    (void)actor;
    (void)capacity;
    for (int i = 0; i < opened[scene].spells; i++) ids[i] = spells[i] = i;
    return opened[scene].spells;
}

int spell_icon(int spell) { return 600 + spell; }
char* spell_name(int spell) { return words(100 + spell, 18); }
Hotkey* modern_hotkey_get(int index)
{
    static Hotkey slots[20];
    if (index < 0 || index > 19 || index % 10 == 6) return NULL;
    slots[index] = (Hotkey) { .slot = index, .type = index % 3 ? HOTKEY_SPELL : HOTKEY_ITEM, .count = index ? 2 : -1, .data = index, .art_id = art_made(ITEM_ART + 11, 32, 32) };
    if (!(index % 3)) slots[index].item_obj.obj = index ? POTION : GUN;
    return &slots[index];
}

int quest_get_logbook_data(int64_t pc, QuestLogbookEntry* entries)
{
    (void)pc;
    entries[0] = (QuestLogbookEntry) { .num = 7, .state = QUEST_STATE_ACCEPTED };
    return 1;
}

void quest_copy_description(int64_t pc, int quest, char* text, size_t size)
{
    (void)pc;
    (void)quest;
    snprintf(text, size, "%s", words(3, has(LARGE) ? 90 : 40));
}

int obj_field_int32_get(int64_t object, int field)
{
    if (field == OBJ_F_TYPE) return object == GUN ? OBJ_TYPE_WEAPON : object == POTION ? OBJ_TYPE_FOOD : object == HERO ? OBJ_TYPE_PC : OBJ_TYPE_NPC;
    if (field == OBJ_F_ITEM_INV_AID) return art_made(ITEM_ART + 12, 32, 96);
    return 0;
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

tig_art_id_t tig_art_id_frame_inc(tig_art_id_t id) { return id; }
tig_art_id_t tig_art_id_rotation_set(tig_art_id_t id, int rotation)
{
    (void)rotation;
    return id;
}

/* ---- What check.py hooks into the drawing code ------------------------------ */

/* What the last frame laid on the panels, and how much of it. */
static struct Laid {
    int piece;
    SDL_FRect rect;
    float across, high;
} laid[512];
static int laid_count;

/* Wood, paper and brass keep their grain: nothing is drawn out by more than half, and nothing has
 * fewer pixels than the case of the game windows, 1.2 to a unit. What is only light or a liquid has
 * no grain, and may have any length. */
static const float MOST_STRETCH = 1.5f, FEWEST_PIXELS = 1.2f;
static bool has_grain(int piece)
{
    return !(piece >= PANEL_LIQUID_HEALTH && piece <= PANEL_BAR_POISON) && !(piece >= PANEL_SKY && piece <= PANEL_MOON_7)
        && piece != PANEL_TUBE_ALLY && piece != PANEL_TUBE_FOE && !(piece >= PANEL_TUBE_HEALTH && piece <= PANEL_TUBE_POISON) && !(piece >= PANEL_SCALE_RUBBED && piece <= PANEL_SCALE_MISSING)
        && piece != PANEL_THREAD_STATE && piece != PANEL_SPEECH_SHADE && piece != PANEL_SPEECH_TAIL_SHADE;
}

static int drawn_out;
static void stretch_check(int piece, SDL_FRect rect, float scale)
{
    const GamePiece* p = &world_pieces[piece];
    float w = rect.w * scale, h = rect.h * scale, sides = p->ends[0] + p->ends[2], caps = p->ends[1] + p->ends[3];
    /* Of a piece with ends only the middle grows. Any other grows as a whole and must keep its shape. */
    float across = sides + caps ? (w - sides) / (p->w - sides) : w * p->h / (h * p->w);
    float down = sides + caps ? (h - caps) / (p->h - caps) : 1 / across;
    bool sharp = sides + caps || (p->w >= rect.w * FEWEST_PIXELS * 0.99f && p->h >= rect.h * FEWEST_PIXELS * 0.99f);
    if (!has_grain(piece) || (across <= MOST_STRETCH && down <= MOST_STRETCH && sharp)) return;
    fprintf(stderr, "piece %d at %.1f x %.1f is drawn out %.2f times across and %.2f down%s\n", piece, rect.w, rect.h, across, down, sharp ? "" : " and has too few pixels");
    drawn_out++;
}

static void probe_world(int piece, SDL_FRect rect, float across, float high)
{
    stretch_check(piece, rect, WORLD_SCALE);
    assert(laid_count < SDL_arraysize(laid));
    laid[laid_count++] = (struct Laid) { piece, rect, across, high };
    bool face = (piece >= PANEL_KEY_GEAR && piece <= PANEL_FACE_SCHEMATICS) || (piece >= PANEL_PLATE && piece <= PANEL_PLATE_ON)
        || (piece >= PANEL_KEY && piece <= PANEL_TINY_ON) || (piece >= PANEL_SEAT && piece <= PANEL_SEAT_WIDE_ON)
        || (piece >= PANEL_SLAT_0 && piece <= PANEL_SLAT_ON_4);
    probe_face(rect, face ? 'P' : piece <= PANEL_TOP || piece == PANEL_ORDER || piece == PANEL_LOG ? 'B' : 'G');
}

/* The board of the points, and how far the wood in its middle is drawn out. */
static void probe_strip(SDL_FRect rect, float stretch)
{
    assert(stretch <= MOST_STRETCH);
    probe_face(rect, 'B');
}

/* This one is cut to its length. */
static void probe_length(int piece, SDL_FRect rect)
{
    stretch_check(piece, rect, world_pieces[piece].h / rect.h);
    assert(!has_grain(piece) || rect.h * FEWEST_PIXELS <= world_pieces[piece].h);
    assert(laid_count < SDL_arraysize(laid));
    laid[laid_count++] = (struct Laid) { piece, rect, 1, 1 };
    probe_face(rect, 'G');
}

/* The boards of a conversation are as fine as those of the windows. */
static void probe_talk(int piece, SDL_FRect rect)
{
    stretch_check(piece, rect, GAME_BOARD_SCALE);
    assert(laid_count < SDL_arraysize(laid));
    laid[laid_count++] = (struct Laid) { piece, rect, 1, 1 };
}

/* The icons of the game come after the pieces. */
static void probe_icon(int number, SDL_FRect rect)
{
    assert(laid_count < SDL_arraysize(laid));
    laid[laid_count++] = (struct Laid) { PANEL_COUNT + number, rect, 1, 1 };
}

static void probe_piece(int piece, SDL_FRect rect)
{
    (void)piece;
    probe_face(rect, 'G');
}

/* The quest is a board of its own, and so are the maintained spells of a fight and the log. What an order
 * costs is drawn before all panels. A hint comes and goes over the others. */
static int hints;
static SDL_FRect last_slip, last_hint;
static void probe_slip(SDL_FRect rect)
{
    last_slip = rect;
    SDL_FRect quest = quest_tracker_rect();
    SDL_FRect log = tactical_log_open ? fight_log_rect() : (SDL_FRect) { 0 };
    bool quote = has(QUOTE) && !button_count, hint = !quote && memcmp(&rect, &quest, sizeof(quest)) && memcmp(&rect, &maintained_rect, sizeof(rect)) && memcmp(&rect, &log, sizeof(rect));
    hints += hint;
    if (hint) last_hint = rect;
    assert(!quote || world_sheet); /* the former price has a box */
    if (hint || slip_sheet) probe_face(rect, hint ? 'N' : quote ? 'Q' : 'B');
}

/* A face fills its frame. Of the sign of a creature no more than an eighth stays outside. Nothing is drawn beside the frame. */
static int portraits;
static void probe_portrait(SDL_Texture* texture, SDL_FRect src, SDL_FRect dst, SDL_FRect frame, bool sign)
{
    assert(sign ? src.w > texture->w * 0.874f && src.h > texture->h * 0.874f : dst.w > frame.w - 0.01f && dst.h > frame.h - 0.01f);
    assert(fabsf(dst.w / src.w - dst.h / src.h) < 0.001f);
    assert(dst.x > frame.x - 0.01f && dst.y > frame.y - 0.01f && dst.x + dst.w < frame.x + frame.w + 0.01f && dst.y + dst.h < frame.y + frame.h + 0.01f);
    portraits++;
}

/* What stands in the middle of the window is as far from the moon at midnight as the clock is from twelve. */
static int skies, moons;
static void probe_sky(float middle, float midnight, float hour, int moon)
{
    float painted = fmodf((middle - midnight) / hour + 48, 24), clock = sub_45A7C0().milliseconds / 3600000.0f, apart = fabsf(painted - clock);
    assert(fminf(apart, 24 - apart) < 0.01f);
    moons |= 1 << moon;
    skies++;
}

/* ---- The panels ------------------------------------------------------------- */

static void panels_draw(void)
{
    printf("R\n");
    button_count = laid_count = 0;
    button_overflow_hint[0] = '\0';
    if (!game_window_over_world()) aptitude_update(); /* as render_overlay does */
    drawing_hud = true;
    draw_gameplay_hud();
    drawing_hud = false;
    if (!has(HINT)) return;
    draw_key_hint();
    draw_quickslot_hint();
    if (opened[scene].pointed == CUT && mouse_x >= 0) SDL_strlcpy(button_overflow_hint, words(11, 70), sizeof(button_overflow_hint));
    draw_overflow_hint();
}

/* A piece within a place, NULL when it is not there. */
static const struct Laid* find(int piece, SDL_FRect place)
{
    for (int i = 0; i < laid_count; i++) {
        SDL_FRect r = laid[i].rect;
        if (laid[i].piece == piece && r.x > place.x - 1 && r.y > place.y - 1 && r.x + r.w < place.x + place.w + 1 && r.y + r.h < place.y + place.h + 1)
            return &laid[i];
    }
    return NULL;
}

static int laid_times(int piece)
{
    int times = 0;
    for (int i = 0; i < laid_count; i++) times += laid[i].piece == piece;
    return times;
}

static float share(int value, int maximum) { return fmaxf(0, fminf(1, (float)value / maximum)); }

/* A gauge says as much as before and is no smaller than given. */
static void gauge_check(const struct Laid* gauge, float across, float high, float w, float h)
{
    assert(gauge && fabsf(gauge->across - across) < 0.001f && fabsf(gauge->high - high) < 0.001f);
    assert(gauge->rect.w >= w && gauge->rect.h >= h);
}

/* Gauges, signs and icons have no words that check.py could miss. The sizes are those of the former
 * look, but for two lengths: the gauges of a plate had 82 units, and the thread of experience was 1.5 %
 * longer. Both have become thicker. A sign fills only a part of its piece. */
static void signs_check(void)
{
    if (!world_sheet) return;
    SDL_FRect all = { 0, 0, canvas_w, canvas_h }, tube = bottom_bar_rect(47, 90, 72, 238);
    float health = share(object_hp_current(HERO), object_hp_max(HERO)), fatigue = share(critter_fatigue_current(HERO), critter_fatigue_max(HERO));
    if (health > 0) gauge_check(find(PANEL_LIQUID_HEALTH, all), 1, health, tube.w, tube.h);
    if (fatigue > 0) gauge_check(find(PANEL_LIQUID_FATIGUE, all), 1, fatigue, tube.w, tube.h);
    assert(find(PANEL_GLASS, all));
    gauge_check(find(PANEL_THREAD, all), level_progress_towards_next_level(HERO) / 1000.f, 1, bottom_bar_rect(0, 0, 980, 1).w, bottom_bar_rect(0, 0, 1, 15).h);
    gauge_check(find(PANEL_COINS, all), 1, 1, bottom_bar_rect(0, 0, 76, 1).w, bottom_bar_rect(0, 0, 1, 44).h);
    assert(!find(PANEL_COUNT + 250, all) == !has(AMMO));
    if (has(LOOK) && !has(FIGHT)) { /* a frame and two gauges */
        assert(laid_times(PANEL_EYE) == 1 && laid_times(PANEL_TROUGH) == 2);
        assert(laid_times(has(POISON) ? PANEL_TUBE_POISON : PANEL_TUBE_HEALTH) == 1 && laid_times(PANEL_TUBE_FATIGUE) == 1);
    }
    if (!has(FIGHT)) assert(find(has(LIT) ? PANEL_LIT_GEAR : PANEL_KEY_GEAR, all) && find(has(LIT) ? PANEL_LIT_BOOK : PANEL_KEY_BOOK, all));
    for (int i = 0; i < button_count; i++) {
        SDL_FRect r = buttons[i].rect;
        int action = buttons[i].action;
        if (action == 2730 || (action >= 1800 && action < 1928)) {
            int64_t critter = action == 2730 ? HERO : party_members[action - 1800];
            bool poisoned = stat_level_get(critter, STAT_POISON_LEVEL) >= 20;
            gauge_check(find(poisoned ? PANEL_BAR_POISON : PANEL_BAR_HEALTH, r), share(object_hp_current(critter), object_hp_max(critter)), 1, 78, 4);
            gauge_check(find(PANEL_BAR_FATIGUE, r), share(critter_fatigue_current(critter), critter_fatigue_max(critter)), 1, 78, 3);
        } else if (action >= 2600 && action < 2728) {
            const struct Laid* sign = find(modern_party_detached(party_members[action - 2600]) ? PANEL_SIGN_APART : PANEL_SIGN_TOGETHER, r);
            assert(sign && sign->rect.w * 13 / 18 > 9.8f);
        } else if (action >= 2800 && action < 2928) {
            const struct Laid* sign = find(PANEL_SIGN_PLUS, r);
            assert(sign && sign->rect.w * 14.4f / 18 > 10.9f);
        } else if (action == 1930 || action == 1931 || action == 2505 || action == 2506) {
            const struct Laid* sign = find(action == 1930 || action == 2505 ? PANEL_SIGN_LEFT : PANEL_SIGN_RIGHT, r);
            /* Without its slip the board of the spells is the former one. */
            if (action < 2000 || slip_sheet) assert(sign && sign->rect.h * 20 / 24 > fminf(r.w, r.h) * 0.61f);
        } else if (action == 1101 || action == 1102 || action == 1107 || action == 1108) {
            /* These keys had 31 x 25 and 32 x 27 units. */
            const struct Laid* sign = find(action == 1101 || action == 1107 ? PANEL_SIGN_LEFT : PANEL_SIGN_RIGHT, r);
            assert(sign && sign->rect.h * 20 / 24 > (action < 1105 ? 25 : 27) * 0.61f);
        } else if (action >= 1200 && action < 1328) {
            int64_t critter = tactical_order[action - 1200];
            float left = share(object_hp_current(critter), object_hp_max(critter));
            const struct Laid* tube = find(critter < WOLVES ? PANEL_TUBE_ALLY : PANEL_TUBE_FOE, r);
            assert(!tube == (left <= 0) && (!tube || (tube->rect.w >= left * 30 && tube->rect.h >= 4)));
            SDL_FRect around = { r.x - 5, r.y - 5, r.w + 10, r.h + 10 };
            bool lit = find(PANEL_SEAT_CAN, around) || find(PANEL_SEAT_CAN_WIDE, around);
            assert(lit == combat_shared_turn_available(critter));
            assert(find(critter == HERO ? r.w > 100 ? PANEL_SEAT_WIDE_ON : PANEL_SEAT_ON : r.w > 100 ? PANEL_SEAT_WIDE : PANEL_SEAT, r));
        }
    }
}

/* Under the pointer nothing moves, comes or goes that can be pressed. */
static void pointer_check(void)
{
    static Button still[MAX_BUTTONS];
    int count = button_count;
    memcpy(still, buttons, sizeof(still));
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    for (int i = 0; i < count; i++) {
        mouse_x = still[i].rect.x + still[i].rect.w / 2;
        mouse_y = still[i].rect.y + still[i].rect.h / 2;
        for (int held = 0; held < 2; held++) {
            pressed_action = held ? still[i].action : -1;
            panels_draw();
            assert(button_count == count);
            for (int k = 0; k < count; k++)
                assert(!memcmp(&buttons[k].rect, &still[k].rect, sizeof(SDL_FRect)) && buttons[k].action == still[k].action && buttons[k].enabled == still[k].enabled);
        }
    }
    fclose(stdout);
    stdout = lines;
    pressed_action = -1;
    mouse_x = mouse_y = -100;
}

static void panels_show(void)
{
    reset();
    memset(&gamepad, 0, sizeof(gamepad));
    party_count = opened[scene].friends;
    for (int i = 0; i < party_count; i++) party_members[i] = FRIENDS + i;
    party_page = maintained_page = 0;
    party_menu_obj = 0;
    tactical_actor = tactical_vitals = has(FIGHT) ? HERO : 0;
    tactical_count = 0;
    if (has(FIGHT))
        for (int i = 0; i < party_count + 4; i++) tactical_order[tactical_count++] = i < 3 ? WOLVES + i : HERO + i - 3;
    hover_hold.object = has(FIGHT) && has(LOOK) ? WOLVES + 1 : 0; /* whoever is looked at stays on the way to the panel */
    hotbar_mods = has(BANK) ? SDL_KMOD_SHIFT : 0;
    message_text[0] = '\0';
    if (has(MESSAGE)) {
        SDL_strlcpy(message_text, words(9, 44), sizeof(message_text));
        message_time = SDL_GetTicks();
    }
    modern_combat_log_reset();
    tactical_log_open = has(LOG);
    for (int i = 0; i < 6 && has(LOG); i++) log_append(LOG_ENTRY_COMBAT, "", words(20 + i, 30 + i * 20));
    tactical_has_preview = has(QUOTE);
    tactical_preview = (ModernCombatPreview) { .actor = HERO, .target = WOLVES + 1, .kind = 1, .cost = 8, .step_cost = 2, .chance = 45, .count = 3,
        .range = 1, .reachable = true, .affordable = !has(LARGE), .fatigue = has(LARGE), .in_range = true, .resources = true };
    tracked_quest = 7;
    tracked_refresh = 0;
    minute = scene * 6 % 60;
    panels_draw();
    pointer_check();
    if (has(QUOTE) && !has(HINT)) {
        mouse_x = canvas_w / 2;
        mouse_y = canvas_h / 2;
    }
    panels_draw();
    signs_check();
    assert(!drawn_out);
    if (has(HINT)) {
        SDL_FRect pointed = opened[scene].pointed == CLOCK ? top_bar_rect(1076, 17, 250, 57) : (SDL_FRect) { canvas_w / 2 - 60, canvas_h / 2 - 20, 120, 40 };
        for (int i = 0; i < button_count; i++)
            if (buttons[i].action == opened[scene].pointed) pointed = buttons[i].rect;
        mouse_x = pointed.x + pointed.w / 2;
        mouse_y = pointed.y + pointed.h / 2;
        hints = 0;
        panels_draw();
        assert(hints == 1);
        probe_face(tactical_name_meets_spells() ? maintained_rect : pointed, 'C');
    }
    mouse_x = mouse_y = -100;
    for (int i = 0; i < button_count; i++) probe_control(buttons[i].rect, buttons[i].enabled, "", buttons[i].action);
}

/* Every face that the game remembers is also drawn, and there are enough for 32 in two sizes. */
static void portraits_check(void)
{
    int count = SDL_arraysize(tactical_portraits);
    assert(count >= 64);
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    tactical_portraits_clear();
    for (int i = 0; i < count; i++) {
        tactical_portraits[i].number = i * 2 + 1;
        tactical_portraits[i].width = 53 + i % 3 * 20;
        tactical_portraits[i].height = 64;
        tactical_portraits[i].texture = picture("", 53 + i % 3 * 20, 64);
    }
    tactical_portrait_count = count;
    portraits = 0;
    for (shown_portrait = 0; shown_portrait < count; shown_portrait++) tactical_portrait_framed(HERO, (SDL_FRect) { 10, 10, 29, 40.67f });
    assert(portraits == count);
    shown_portrait = -1;
    tactical_portraits_clear();
    fclose(stdout);
    stdout = lines;
}

/* The name of a fighter never covers the party or the board of the spells, and stays on the screen:
 * every seat of a short and of a long order, no board and boards of every width, mouse and controller. */
static void names_check(void)
{
    if (!world_sheet || !slip_sheet) return;
    FILE* lines = stdout;
    int count = tactical_count;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    while (!has(FIGHT)) scene++;
    assert(tactical_active() && !quest_tracker_shown());
    for (int i = 0; i < 2 * 7 * 6 * 15; i++) {
        int board = i / 2 % 7, length = 4 + i / 14 % 6 * 16, seat = i / 84;
        float w = board ? 190 + fminf(board, 5) * 46 + (board > 5 ? 62 : 0) : 0;
        gamepad.active = i % 2;
        /* With a controller two rows of its tips stand below, and the price of an order right below those. */
        pad_tips_over = i % 2 ? (SDL_FRect) { 100, 154.2f, canvas_w - 200, 79.5f } : (SDL_FRect) { 0 };
        tactical_count = seat < 5 ? 5 : 10;
        tactical_named_seat = tactical_order_rect(seat < 5 ? seat : seat - 5);
        maintained_rect = (SDL_FRect) { (canvas_w - w) / 2, 82, w, w ? 64 : 0 };
        SDL_strlcpy(tactical_named, words(30, length), sizeof(tactical_named));
        draw_tactical_name();
        SDL_FRect name = last_slip, party = party_player_rect();
        assert(name.x > party.x + party.w && name.x + name.w < canvas_w - 7.9f);
        assert(name.y > tactical_named_seat.y + tactical_named_seat.h - 2);
        assert(i % 2 == 0 || name.y + name.h < 154.3f);
        assert(!w || name.x + name.w < maintained_rect.x || name.x > maintained_rect.x + w || name.y > maintained_rect.y + 64);
    }
    tactical_count = count;
    gamepad.active = false;
    pad_tips_over = (SDL_FRect) { 0 };
    tactical_named[0] = '\0';
    maintained_rect = (SDL_FRect) { 0 };
    scene = 0;
    fclose(stdout);
    stdout = lines;
}

/* The list of spells has the buttons of its own window, and so have the orders of a companion without the slip. */
static void buttons_check(void)
{
    static const int actions[] = { 840, 1110, 1111, 1940, 1948 };
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    for (int i = 0; i < SDL_arraysize(actions); i++) {
        laid_count = button_count = 0;
        tactical_button((SDL_FRect) { 400, 400, 205, 34 }, actions[i], i == 1 ? "<" : "OK", false, true);
        assert(!laid_count && button_count == 1);
    }
    button_count = 0;
    fclose(stdout);
    stdout = lines;
}

/* Whoever is looked at: the gauge says as much as the former bar, on the same length and no lower,
 * its brass stays clear of the figure beside it, and the frame leaves the face more room than before. */
static void look_check(void)
{
    if (!world_sheet) return;
    static const int liquids[] = { PANEL_TUBE_HEALTH, PANEL_TUBE_FATIGUE, PANEL_TUBE_POISON };
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    for (int w = 4; w < 440; w += 3)
        for (int i = 0; i < 9; i++) {
            SDL_FRect bar = { 500, 800, w, 9 };
            float fraction = i % 3 / 2.0f;
            laid_count = 0;
            bottom_hover_gauge(bar, i / 3, fraction, GOLD);
            assert(!laid_count == (w < 13));
            if (!laid_count) continue;
            SDL_FRect groove = laid[0].rect, liquid = laid[laid_count - 1].rect;
            assert(laid[0].piece == PANEL_TROUGH && groove.x >= bar.x - 2 && groove.x + groove.w <= bar.x + bar.w + 2);
            assert(laid_count == (fraction > 0 ? 2 : 1));
            if (laid_count == 2) assert(laid[1].piece == liquids[i / 3] && fabsf(liquid.w - (w - 2) * fraction) < 0.01f && liquid.h > 7);
        }
    laid_count = 0;
    int faces = portraits;
    SDL_DestroyTexture(portrait_texture);
    portrait_number = 1;
    portrait_width = portrait_height = 64;
    portrait_texture = picture("", 64, 64);
    bottom_hover_portrait(1, (SDL_FRect) { 500, 780, 437, 62 });
    assert(portraits == faces + 1); /* the face fills its frame, which probe_portrait looks after */
    portrait_number = -1;
    SDL_DestroyTexture(portrait_texture);
    portrait_texture = NULL;
    assert(laid_count == 1 && laid[0].piece == PANEL_EYE && laid[0].rect.x > 499.9f && laid[0].rect.x + laid[0].rect.w < 548);
    fclose(stdout);
    stdout = lines;
}

/* The target of a fight with up to eight signs: every sign lies in the window, answers on no less than before
 * and never for its neighbour, and the four aims lie side by side between the target and the edge. */
static void target_check(void)
{
    if (!world_sheet) return;
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    while (!has(FIGHT)) scene++;
    static ModernDetails who = { .count = 4, .icon = -1, .portrait = -1, .bar_count = 2, .bar_values = { 100, 20 }, .bar_lines = { 2, 3 }, .bar_kinds = { 0, 1 },
        .title = "Timber Wolf", .lines = { "Timber Wolf", "Level: 9", "1234 / 1234", "9 / 44" }, .hit = { .shown = true, .aims = true, .actor = HERO, .chance = 100 } };
    SDL_FRect window = bottom_bar_message_rect(), info = { window.x, window.y + 2, window.w, window.h - 4 };
    float scale = text_scale;
    for (int large = 100; large <= 150; large += 25) for (int count = 0; count <= 8; count++) {
        text_scale = large;
        who.hit.count = count;
        who.hit.location = count % 4;
        for (int i = 0; i < count; i++) who.hit.penalties[i].icon = 583 + i, who.hit.penalties[i].kind = i;
        mouse_x = mouse_y = -100;
        laid_count = button_count = 0;
        draw_combat_painted(&who, NULL, info);
        SDL_FRect seats[8], target = { 0 };
        int found = 0;
        for (int i = 0; i < laid_count; i++) {
            SDL_FRect r = laid[i].rect;
            if (laid[i].piece == PANEL_TARGET) target = r;
            if (laid[i].piece == PANEL_TARGET_SEAT) seats[found++] = r;
            assert(r.x > window.x - 8 && r.x + r.w < window.x + window.w + 8 && r.y > window.y - 4 && r.y + r.h < window.y + window.h + 4);
        }
        assert(found == count && target.w == 96 && button_count == 4);
        for (int i = 0; i < count; i++) {
            float x = seats[i].x + seats[i].w / 2, y = seats[i].y + seats[i].h / 2;
            for (int j = 0; j < i; j++) assert(hypotf(x - seats[j].x - 13, y - seats[j].y - 13) > 23);
            /* Its own place as far as the edge of the seat, and with no neighbour all of the former 32 by 20. */
            for (int k = 0; k < 9; k++) {
                mouse_x = x + (k % 3 - 1) * (count < 3 ? 15.5f : 7.5f);
                mouse_y = y + (k / 3 - 1) * (count < 3 ? 9.5f : 7.5f);
                laid_count = 0;
                assert(draw_combat_target(&who.hit, target.x, target.y) == i);
            }
        }
        mouse_x = target.x + 48;
        mouse_y = target.y + 48;
        assert(draw_combat_target(&who.hit, target.x, target.y) == -1);
        for (int i = 0; i < 4; i++) {
            SDL_FRect r = buttons[i].rect;
            assert(buttons[i].action == COMBAT_AIM_ACTION + i && r.h == 30 && r.x >= target.x + target.w && r.x + r.w < window.x + window.w + 0.1f);
            assert(!i || fabsf(r.x - buttons[i - 1].rect.x - buttons[i - 1].rect.w - 3) < 0.01f);
        }
    }
    text_scale = scale;
    mouse_x = mouse_y = -100;
    button_count = 0;
    scene = 0;
    fclose(stdout);
    stdout = lines;
}

/* The orders of a companion: as many as before, each at least as large, one right below the other
 * so that no place between them is without an answer, and the whole menu on the screen. */
static void orders_check(void)
{
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    while (has(FIGHT) || !opened[scene].friends) scene++;
    party_count = opened[scene].friends;
    for (int i = 0; i < party_count; i++) party_members[i] = FRIENDS + i;
    for (int i = 0; i < 2 * 10; i++) {
        bool familiar = i % 2;
        commands_familiar = familiar;
        party_open_commands(FRIENDS, canvas_h * (i / 2) / 9);
        SDL_FRect menu = party_menu_rect();
        int row = 0, count = familiar ? 9 : 8;
        button_count = 0;
        draw_party();
        assert(!slip_sheet || !memcmp(&last_slip, &menu, sizeof(menu)));
        assert(menu.y >= 88 && menu.y + menu.h <= canvas_h - 129.9f);
        for (int k = 0; k < button_count; k++) {
            SDL_FRect r = buttons[k].rect;
            if (buttons[k].action < 1940 || buttons[k].action > 1948) continue;
            assert(buttons[k].action == 1940 + row && r.w > 248.9f && r.h > 30.9f);
            assert(r.x > menu.x + 5 && r.x + r.w < menu.x + menu.w - 5 && r.y > menu.y + 5 && r.y + r.h < menu.y + menu.h - 5);
            if (slip_sheet && row) assert(fabsf(r.y - buttons[k - 1].rect.y - buttons[k - 1].rect.h) < 0.01f);
            row++;
        }
        assert(row == count);
    }
    commands_familiar = true;
    party_menu_obj = 0;
    button_count = scene = 0;
    fclose(stdout);
    stdout = lines;
}

/* The question over the world is on the screen with both answers, the harmless one first, and
 * nothing below it can be pressed. */
static void question_check(void)
{
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    static char title[40];
    SDL_strlcpy(title, words(3, 22), sizeof(title));
    question.title = title;
    question.keep = tr("Garder", "Keep");
    question.act = tr("Renvoyer", "Dismiss");
    asking_world = true;
    for (int i = 0; i < 2 * 4; i++) {
        static char text[200]; /* the question is asked again below */
        SDL_strlcpy(text, words(5, 30 + i / 2 * 50), sizeof(text));
        question.text = text;
        question.focus = i % 4 ? 451 : 450;
        gamepad.active = gamepad.enabled = i % 2;
        gamepad.device = i % 2 ? (SDL_Gamepad*)&gamepad : NULL;
        panels_draw();
        drawing_play_panel = true;
        draw_world_question();
        drawing_play_panel = false;
        assert(button_count == 2 && buttons[0].action == 451 && buttons[1].action == 450 && !drawing_game_window);
        SDL_FRect keep = buttons[0].rect, act = buttons[1].rect;
        assert(keep.w == act.w && keep.w > 200 && keep.h == 50 && act.y == keep.y && act.x > keep.x + keep.w + 12);
        assert(keep.x > 36.9f && act.x + act.w < canvas_w - 36.9f && keep.y > 60 && keep.y + keep.h < canvas_h - 36);
        assert(pad_modal() && pad_screen() == 313);
    }
    /* A controller gives the lit answer, also after the mouse or the keyboard took over for a while. */
    for (int i = 0; i < 3; i++) {
        question.focus = 451;
        pad_draw_context = -1;
        for (int step = 0; step < 4; step++) {
            gamepad.active = gamepad.enabled = step != 2;
            gamepad.device = (SDL_Gamepad*)&gamepad;
            if (step == 1 && i) pad_focus_index = 1;
            if (step == 2 && i == 2) question.focus = 451;
            drawing_play_panel = true;
            draw_world_question();
            drawing_play_panel = false;
            pad_collect_focus();
            assert(pad_focus_count == 2 && pad_focus_nodes[pad_focus_index].action == question.focus);
        }
        assert(question.focus == (i == 1 ? 450 : 451));
        pending_action = -1;
        pad_activate_focus(false);
        assert(pending_action == question.focus);
    }
    pending_action = -1;
    asking_world = false;
    memset(&gamepad, 0, sizeof(gamepad));
    button_count = 0;
    fclose(stdout);
    stdout = lines;
}

static bool rect_within(SDL_FRect a, SDL_FRect b, float by)
{
    return a.x >= b.x + by && a.y >= b.y + by && a.x + a.w <= b.x + b.w - by && a.y + a.h <= b.y + b.h - by;
}

static bool rect_meets(SDL_FRect a, SDL_FRect b) { return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h; }

static int lights;
static SDL_FRect light;
static void probe_light(SDL_FRect rect)
{
    light = rect;
    lights++;
}

static void talk_say(char* text, size_t size, int number, int parts)
{
    text[0] = '\0';
    for (int i = 0; i < parts; i++) {
        if (i) SDL_strlcat(text, " ", size);
        SDL_strlcat(text, words(number + i, parts > 1 ? 90 : 14), size);
    }
}

/* A conversation: one to five answers, short and long, the speaker at nine places of the screen,
 * mouse and controller. Every answer is where it was before the boards, an arrow answers there and on its
 * plate, the boards lie where the former boxes lay, and the straps to the bottom panel cover nothing that
 * can be pressed there. */
static void talk_check(void)
{
    if (!world_sheet) return;
    static Button before[MAX_BUTTONS], below[MAX_BUTTONS];
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    SDL_Texture* sheet = world_sheet;
    while (!has(DIALOG)) scene++;
    panels_draw();
    int below_count = button_count;
    memcpy(below, buttons, sizeof(below));
    talking = true;
    portrait_number = 1; /* that of everybody here, square like all of them */
    portrait_texture = picture("", 64, 64);
    portrait_width = portrait_height = 64;
    talk.npc_obj = FRIENDS;
    talk.pc_obj = HERO;
    for (int i = 0; i < 5 * 4 * 9; i++) {
        bool wordy = i / 5 % 2, tail = i / 5 % 4 > 1;
        talk.num_options = i % 5 + 1;
        talk_say(talk.reply, sizeof(talk.reply), 60 + i, wordy ? 10 : 1);
        for (int k = 0; k < talk.num_options; k++) talk_say(talk.options[k], sizeof(talk.options[k]), 300 + i * 5 + k, wordy ? 1 + k : 1);
        talk_x = screen_w * (i / 20 % 3) / 2;
        talk_y = screen_h * (i / 60) / 2;
        gamepad.active = gamepad.enabled = i % 2;
        gamepad.device = i % 2 ? (SDL_Gamepad*)&gamepad : NULL;
        mouse_x = mouse_y = -100;
        world_sheet = NULL;
        button_count = laid_count = 0;
        draw_dialogue();
        if (tail) {
            dialogue_scroll = dialogue_max;
            dialogue_reply_scroll = dialogue_reply_max;
            button_count = 0;
            draw_dialogue();
        }
        int count = button_count, scroll = dialogue_scroll, reply = dialogue_reply_scroll;
        SDL_FRect view = dialogue_view, lines_view = dialogue_reply_view;
        memcpy(before, buttons, sizeof(before));
        assert(!laid_count && count);
        dialogue_transparent = true;
        world_sheet = sheet;
        button_count = 0;
        draw_dialogue();
        assert(!laid_count && button_count == count); /* "Transparent" has no boards */
        dialogue_transparent = false;
        button_count = lights = 0;
        int faces = portraits, chosen = 0;
        if (!(i % 2)) { /* the last answer that is seen lies under the pointer */
            for (int k = 0; k < count; k++)
                if (before[k].action < 820) chosen = k;
            mouse_x = before[chosen].rect.x + 9;
            mouse_y = before[chosen].rect.y + before[chosen].rect.h / 2;
        }
        draw_dialogue();
        assert(button_count == count && dialogue_scroll == scroll && dialogue_reply_scroll == reply && portraits == faces + 1);
        assert(!memcmp(&view, &dialogue_view, sizeof(view)) && !memcmp(&lines_view, &dialogue_reply_view, sizeof(view)));
        for (int k = 0; k < count; k++) {
            SDL_FRect was = before[k].rect, now = buttons[k].rect;
            assert(before[k].action == buttons[k].action && before[k].enabled == buttons[k].enabled);
            if (was.y == now.y && was.h == now.h && was.x == now.x && was.w == now.w) continue;
            assert(before[k].action >= 820 && rect_within(was, now, -.01f) && now.w < was.w + 5 && now.h < was.h + 17);
        }
        /* One answer is lit: the first one with a controller, else that under the pointer. */
        assert(lights == 1 && rect_within(before[chosen].rect, light, -.01f));
        assert(laid_times(PANEL_TALK_ANSWERS) == 1 && laid_times(PANEL_TALK_WORDS) == 1 && laid_times(PANEL_TALK_GLASS) == 2 && laid_times(PANEL_TALK_STRAP) == 2 && laid_times(PANEL_EYE) == 1);
        int plates = (view.h >= 110) + (dialogue_reply_max > 0); /* dim ones are there too */
        assert(laid_times(PANEL_TALK_UP) == plates && laid_times(PANEL_TALK_DOWN) == plates);
        SDL_FRect answers = { 0 }, said = { 0 }, glass[2], face = { 0 };
        float strap_from[2] = { 0, 1 };
        for (int k = 0, n = 0; k < laid_count; k++) {
            SDL_FRect r = laid[k].rect;
            if (laid[k].piece == PANEL_TALK_ANSWERS) answers = r;
            if (laid[k].piece == PANEL_TALK_WORDS) said = r;
            if (laid[k].piece == PANEL_TALK_GLASS) glass[n++] = r;
            if (laid[k].piece == PANEL_EYE) face = r;
            if (laid[k].piece == PANEL_TALK_UP || laid[k].piece == PANEL_TALK_DOWN) {
                /* The plate lies on the wood, clear of the corners, and its sign is no smaller than the former one. */
                bool list = r.w > 29;
                SDL_FRect board = list ? answers : said;
                assert(rect_within(r, board, 9) && !rect_meets(r, glass[!list]) && r.w * 19.6f / 30 > (list ? 19.1f : 17.5f));
                assert(r.y > board.y + 23 && r.y + r.h < board.y + board.h - 23);
            }
            if (laid[k].piece != PANEL_TALK_STRAP) continue;
            /* From the wood of one board to that of the other. */
            assert(r.y < answers.y + answers.h && r.y > glass[0].y + glass[0].h && r.y + r.h > bottom_bar_rect(0, 0, 1, 1).y);
            for (int b = 0; b < below_count; b++) assert(!rect_meets(r, below[b].rect));
            /* Each is as far from the middle as the other, its bend lies on the rounded edge, and it is 3 units clear of
             * the nearest collar and of the brass before the gears. The places are those of bottomPanel() in panels.js. */
            SDL_FRect panel = bottom_bar_rect(0, 0, BOTTOM_BAR_SOURCE_WIDTH, BOTTOM_BAR_SOURCE_HEIGHT);
            static const float collars[][2] = { { 146.5f, 53.5f }, { 923.5f, 53.5f } };
            const float drawn = panel.w / 1040;
            bool left = r.x < canvas_w / 2;
            strap_from[left] = fabsf(r.x + r.w / 2 - panel.x - panel.w / 2);
            assert(r.y + r.h * 35.5f / 54 < panel.y + 3 * drawn && r.y + r.h * 47 / 54 > panel.y + 9 * drawn);
            for (int c = 0; c < 2; c++) {
                float x = panel.x + collars[c][0] * drawn, y = panel.y + collars[c][1] * drawn;
                assert(hypotf(x - fmaxf(r.x, fminf(r.x + r.w, x)), y - fmaxf(r.y, fminf(r.y + r.h, y))) >= 31.8f * drawn + 3);
            }
            assert(left ? r.x + r.w + 3 <= panel.x + 199.8f * drawn : r.x - 3 >= panel.x + 844.7f * drawn);
        }
        assert(fabsf(strap_from[0] - strap_from[1]) < .01f);
        assert(answers.x == view.x - 18 && answers.y == view.y - 16 && answers.w == view.w + 76 && answers.h == view.h + 32);
        assert(said.x == lines_view.x - 16 && said.y == lines_view.y - 74 && said.w == 444 && said.h == lines_view.h + 94);
        /* The glass leaves the rails free and holds all lines; the face touches neither it nor a rail. */
        assert(rect_within(glass[0], answers, 9) && rect_within(glass[1], said, 9) && rect_within(view, glass[0], .9f) && rect_within(lines_view, glass[1], 4.9f));
        assert(rect_within(face, said, 9) && !rect_meets(face, glass[1]) && face.w >= 40 && face.h >= 48);
        /* The dark edge of the steel corner on the sheet, from the corner of the board, and 2 units of wood to the face. */
        static const float steel[][2] = { { 20, 3.4f }, { 19.2f, 5.9f }, { 18.3f, 8.4f }, { 17.5f, 12.5f }, { 15.8f, 13.4f }, { 13.3f, 15.9f }, { 7.5f, 18.4f } };
        for (int k = 0; k < (int)SDL_arraysize(steel); k++) {
            float across = fmaxf(face.x - said.x - steel[k][0], 0), down = fmaxf(face.y - said.y - steel[k][1], 0);
            assert(across * across + down * down >= 4);
        }
        assert(face.x + face.w < lines_view.x + 48); /* the name begins at 54 */
        for (int k = 0; k < count; k++) {
            SDL_FRect r = buttons[k].rect;
            bool arrow = buttons[k].action >= 820;
            assert(rect_within(r, buttons[k].action < 822 ? answers : said, 4));
            if (arrow) {
                /* The light of a controller goes round the plate that is seen. */
                SDL_FRect plate = talk_plate(r, buttons[k].action);
                int seen = 0;
                for (int l = 0; l < laid_count; l++) {
                    SDL_FRect p = laid[l].rect;
                    seen += laid[l].piece == (buttons[k].action % 2 ? PANEL_TALK_DOWN : PANEL_TALK_UP) && p.x == plate.x && p.y == plate.y && p.w == plate.w && p.h == plate.h;
                }
                assert(seen == 1 && !rect_meets(r, glass[buttons[k].action >= 822]));
            } else assert(rect_within(r, glass[0], .9f));
        }
        dialogue_scroll = dialogue_reply_scroll = 0;
    }
    assert(!drawn_out && !clip_on);
    talking = false;
    memset(&gamepad, 0, sizeof(gamepad));
    mouse_x = mouse_y = -100;
    portrait_number = -1;
    SDL_DestroyTexture(portrait_texture);
    portrait_texture = NULL;
    button_count = laid_count = scene = 0;
    fclose(stdout);
    stdout = lines;
}

/* A month of the clock in steps of 47 minutes, that end on every part of the painted strip. */
static void clock_check(void)
{
    if (!world_sheet) return;
    int former = minute;
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    skies = moons = 0;
    for (minute = 0; minute < 28 * 24 * 60; minute += 47) top_bar_clock(top_bar_rect(1076, 17, 250, 57), sub_45A7C0());
    assert(skies == (28 * 24 * 60 + 46) / 47 && moons == 0xFF);
    minute = former;
    fclose(stdout);
    stdout = lines;
}

/* The sand glass has a picture for every four minutes of the hour, and only that one is drawn. */
static void sand_check(void)
{
    if (!world_sheet) return;
    int former = minute;
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    for (minute = 0; minute < 60; minute++) {
        laid_count = 0;
        top_bar_sand(sub_45A7C0());
        assert(laid_count == 1 && laid[0].piece == PANEL_SAND_0 + minute / 4);
    }
    minute = former;
    fclose(stdout);
    stdout = lines;
}

/* The row that says what the buttons of a controller do. */
static struct {
    char text[256];
    int signs[2], count;
    SDL_FRect rect;
    float words_at;
} told[24];
static int told_count, shades;
static SDL_FRect shade;

static void probe_tip(const char* text, const int* signs, int count, SDL_FRect rect, float words_at)
{
    assert(told_count < (int)SDL_arraysize(told));
    SDL_strlcpy(told[told_count].text, text, sizeof(told[0].text));
    told[told_count].signs[0] = count ? signs[0] : -1;
    told[told_count].signs[1] = count > 1 ? signs[1] : -1;
    told[told_count].count = count;
    told[told_count].rect = rect;
    told[told_count++].words_at = words_at;
}

static void probe_shade(SDL_FRect rect)
{
    shade = rect;
    shades++;
}

/* All faults of the row are told, not only the first one. */
static int tip_faults;
static void tip_fault(const char* what, int line)
{
    if (tip_faults++ < 24) fprintf(stderr, "%d: %s, %dx%d:%d, window %d: %s\n", line, opened[scene < (int)SDL_arraysize(opened) ? scene : 0].name, screen_w, screen_h, text_scale, shown_window, what);
}
#define tip_check(what) ((what) ? (void)0 : tip_fault(#what, __LINE__))

/* A published prompt becomes signs and words: nothing joins them, no bracket is left alone, and a word
 * after its sign begins with a capital. */
static void tips_read_check(void)
{
    static const struct {
        const char* prompt;
        int sign, count;
        struct { int first, second; const char* text; } tips[6];
    } read[] = {
        { "LB: quick slots \u00b7 RB: menus \u00b7 LT / RT: zoom \u00b7 L3: switch member \u00b7 Start: pause", -1, 5,
            { { PAD_LB, -1, "Quick slots" }, { PAD_RB, -1, "Menus" }, { PAD_LT, PAD_RT, "Zoom" }, { PAD_L3, -1, "Switch member" }, { PAD_MENU, -1, "Pause" } } },
        { "LB : raccourcis \u00b7 LT / RT : zoom", -1, 2, { { PAD_LB, -1, "Raccourcis" }, { PAD_LT, PAD_RT, "Zoom" } } },
        { "LT + left (-) / right (+) \u00b7 LB/RB (member) \u00b7 RT (section)", -1, 3,
            { { PAD_LT, -1, "+ left (-) / right (+)" }, { PAD_LB, PAD_RB, "Member" }, { PAD_RT, -1, "Section" } } },
        { "LT\uff0b\u5de6\uff08\uff0d\uff09/ \u53f3\uff08\uff0b\uff09 \u00b7 LB/RB\u3067\u9805\u76ee\u5207\u66ff", -1, 2,
            { { PAD_LT, -1, "\uff0b\u5de6\uff08\uff0d\uff09/ \u53f3\uff08\uff0b\uff09" }, { PAD_LB, PAD_RB, "\u9805\u76ee\u5207\u66ff" } } },
        { "Oben/unten: Zeile \u00b7 Links/rechts: \u00e4ndern \u00b7 LB/RB: \u00f6ffnen", -1, 3,
            { { -1, -1, "Oben/unten: Zeile" }, { -1, -1, "Links/rechts: \u00e4ndern" }, { PAD_LB, PAD_RB, "\u00d6ffnen" } } },
        { "[LS]: \u043f\u0435\u0440\u0435\u043c\u0456\u0441\u0442\u0438\u0442\u0438 \u00b7 LT / RT: \u0456\u043d\u0448\u0435", -1, 2,
            { { PAD_LS, -1, "\u041f\u0435\u0440\u0435\u043c\u0456\u0441\u0442\u0438\u0442\u0438" }, { PAD_LT, PAD_RT, "\u0406\u043d\u0448\u0435" } } },
        { "Assign quick slot \u00b7 LB/RB: \u015bci\u0105ga", PAD_WEST, 2, { { PAD_WEST, -1, "Assign quick slot" }, { PAD_LB, PAD_RB, "\u015aci\u0105ga" } } },
        { "Start: first \u00b7 second", -1, 2, { { PAD_MENU, -1, "First" }, { -1, -1, "second" } } },
    };
    for (size_t i = 0; i < SDL_arraysize(read); i++) {
        pad_tip_count = 0;
        pad_tips_read(read[i].prompt, read[i].sign);
        tip_check(pad_tip_count == read[i].count);
        for (int k = 0; k < pad_tip_count; k++) {
            int first = read[i].tips[k].first, second = read[i].tips[k].second;
            tip_check(!strcmp(pad_tips[k].text, read[i].tips[k].text));
            tip_check(pad_tips[k].count == (first >= 0) + (second >= 0) && !pad_tips[k].frame);
            tip_check((first < 0 || pad_tips[k].signs[0] == first) && (second < 0 || pad_tips[k].signs[1] == second));
        }
    }
    /* A list that is too long stays within its room. */
    pad_tip_count = 0;
    for (int i = 0; i < 9; i++) pad_tips_read("LB: a \u00b7 RB: b", -1);
    tip_check(pad_tip_count == SDL_arraysize(pad_tips));
    pad_tip_count = 0;
}

/* Each sign stands before its word, in the order of the list, on the shade and on the screen. */
static int tips_rows(bool whole)
{
    int rows = 1;
    tip_check(told_count && shades);
    tip_check(shade.y > 0 && shade.y + shade.h < canvas_h);
    for (int i = 0; i < told_count; i++) {
        SDL_FRect r = told[i].rect;
        tip_check(*told[i].text && (!whole || !strstr(told[i].text, "...")) && !strstr(told[i].text, "\u00b7"));
        for (const char* c = told[i].text; *c;) {
            int letter = codepoint(&c);
            tip_check(letter < PAD_MARK_FIRST || letter >= PAD_MARK_FIRST + PAD_MARK_COUNT); /* no sign among the words */
        }
        tip_check(r.h >= 28 && rect_within(r, shade, 1) && r.x > 11 && r.x + r.w < canvas_w - 11);
        /* Only the soft ends of the shade are free of signs and words. */
        tip_check(r.x > shade.x + 11 && r.x + r.w < shade.x + shade.w - 11);
        /* The word is whole. */
        tip_check(button_text_bounds(0, told[i].text).w < r.x + r.w - told[i].words_at + 0.1f);
        float line = text_scale * 0.2f;
        if (!i) continue;
        SDL_FRect before = told[i - 1].rect;
        if (fabsf(before.y - r.y) < 1) tip_check(r.x >= before.x + before.w + 7.9f);
        else {
            rows++;
            tip_check(r.y >= before.y + before.h && r.y + r.h / 2 - before.y - before.h / 2 > line);
        }
    }
    return rows;
}

/* The hints of the top panel and of the party keep clear of the row that was last drawn. */
static void tips_hint_check(void)
{
    static Button top[MAX_BUTTONS + 1];
    SDL_FRect row = pad_tips_over, bar = top_bar_rect(0, 0, 0, TOP_BAR_SOURCE_HEIGHT);
    int count = 0;
    tip_check(row.w > 0 && !memcmp(&row, &shade, sizeof(row)));
    pad_cursor_mode = true; /* else the pointer is out of use and names nobody */
    for (int i = 0; i < button_count; i++) {
        int action = buttons[i].action;
        if (buttons[i].rect.y + buttons[i].rect.h < (has(FIGHT) ? row.y : bar.h + 2) || action == 2730 || (action >= 1800 && action < 1928)) top[count++] = buttons[i];
    }
    int told_all = 0;
    if (!has(FIGHT)) top[count++].rect = top_bar_rect(1076, 17, 250, 57);
    const SDL_FRect within = { row.x + 1, row.y + 1, row.w - 2, row.h - 2 };
    for (int i = 0; i < count; i++) {
        mouse_x = top[i].rect.x + top[i].rect.w / 2;
        mouse_y = top[i].rect.y + top[i].rect.h / 2;
        hints = 0;
        panels_draw();
        if (!has(HINT)) draw_key_hint();
        tip_check(hints || i < count - 1 || has(FIGHT)); /* the clock always tells the date */
        if (!hints) continue;
        told_all++;
        tip_check(!rect_meets(last_hint, within) && last_hint.x > 7 && last_hint.x + last_hint.w < canvas_w - 7);
        if (opened[scene].pointed == CUT) continue; /* the whole of a cut word goes with the pointer */
        SDL_FRect quest = quest_tracker_rect();
        tip_check(!quest_tracker_shown() || last_hint.y < quest.y || last_hint.y >= quest.y + quest.h || last_hint.x + last_hint.w < quest.x);
    }
    tip_check(told_all > 0);
    pad_cursor_mode = false;
    mouse_x = mouse_y = -100;
}

static void tips_draw(void)
{
    told_count = shades = 0;
    pad_draw();
}

/* The name over what stands in front of the hero keeps clear of the row. */
static void tips_plate_check(void)
{
    const SDL_FRect row = pad_tips_over, within = { row.x + 1, row.y + 1, row.w - 2, row.h - 2 };
    for (int i = 0; i < 12; i++) {
        probe_near = 77;
        stands = (TigRect) { screen_w / 2 - 30, (int)((i * 25 + 5) * screen_h / canvas_h), 60, 80 };
        last_slip = (SDL_FRect) { 0 };
        tips_draw();
        tip_check(last_slip.w > 40 && !rect_meets(last_slip, within));
        tip_check(!memcmp(&row, &pad_tips_over, sizeof(row)));
    }
    probe_near = 0;
}

/* The row goes below the target it would lie on, unless the open log is there. */
static void tips_aim_check(void)
{
    const SDL_FRect before = shade;
    float from = shade.y - 20, to = shade.y + shade.h + 20;
    bool log = fight_log_covers((SDL_FRect) { before.x, to + 6, before.w, before.h });
    probe_aimed = true;
    stands = (TigRect) { screen_w / 2 - 30, (int)(from * screen_h / canvas_h), 60, (int)((to - from) * screen_h / canvas_h) };
    tips_draw();
    probe_aimed = false;
    if (log) tip_check(!memcmp(&shade, &before, sizeof(shade)));
    else tip_check(shade.y > to && shade.y < to + 9 && shade.y + shade.h < canvas_h * 2 / 3 && !memcmp(&shade, &pad_tips_over, sizeof(shade)));
    tips_draw();
}

/* Over the world the row meets neither the top panel nor the party nor the tracked quest; over a window it
 * is one row, clear of the frame that begins at 45 units and of the brass of a menu's board. */
static void tips_check(void)
{
    if (!world_sheet) return;
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    tips_read_check();
    bool published = strcmp(getenv("ARCANUM_UI_LANGUAGE"), "long"); /* else "Start" is no name of a button */
    for (int i = 0; i < 2 * (int)SDL_arraysize(opened); i++) {
        scene = i / 2;
        armed = i % 2;
        if (has(DIALOG) || (armed && has(FIGHT))) continue;
        panels_show();
        gamepad.active = gamepad.enabled = true;
        gamepad.device = (SDL_Gamepad*)&gamepad;
        tips_draw();
        int rows = tips_rows(true), fight = has(FIGHT) || armed, world = party_count > 0 && !fight && !tactical_active();
        tip_check(shades == 1 && told_count == (fight ? 8 : 6 + world));
        tip_check(told[0].signs[0] == PAD_SOUTH && told[1].signs[0] == PAD_EAST && (!published || told[told_count - 1].signs[0] == PAD_MENU));
        tip_check(rows <= (has(FIGHT) ? 2 : 4));
        SDL_FRect top = top_bar_rect(0, 0, 0, TOP_BAR_SOURCE_HEIGHT);
        tip_check(shade.y > top.y + top.h + 8 && (!has(FIGHT) || (shade.y > 146 && shade.y + shade.h < 238)));
        if (slip_sheet && !has(QUOTE)) tips_hint_check();
        if (slip_sheet && !fight && !tactical_active()) tips_plate_check();
        if (fight) tips_aim_check();
        /* The soft ends may reach under a neighbour, the signs and words may not. */
        for (int i = 0; i < told_count; i++) {
            SDL_FRect r = told[i].rect;
            if (party_visible()) tip_check(r.x > party_player_rect().x + party_player_rect().w + 4 && shade.x >= party_player_rect().x + party_player_rect().w);
            if (quest_tracker_shown()) tip_check(r.x + r.w < quest_tracker_rect().x - 4);
            tip_check(r.x + r.w < canvas_w - 11);
        }
    }
    armed = false;
    scene = 0;
    panels_show();
    gamepad.active = gamepad.enabled = true;
    gamepad.device = (SDL_Gamepad*)&gamepad;
    for (shown_window = SHOWN_SHEET; shown_window < SHOWN_COUNT; shown_window++) {
        button_count = 0;
        selector = shown_window == SHOWN_SLOTS;
        tips_draw();
        /* Words longer than those of any published language may be cut there. */
        tip_check(tips_rows(published || canvas_w > 1300 || text_scale < 150) == 1 && shades == 1 && told_count >= 3);
        tip_check(told[0].signs[0] == PAD_SOUTH && told[1].signs[0] == PAD_EAST);
        if (shown_window == SHOWN_OPTIONS) tip_check(shade.y >= canvas_h - 33 && shade.y + shade.h < canvas_h);
        else tip_check(shade.y >= 4 && shade.y + shade.h <= 41);
    }
    shown_window = SHOWN_NONE;
    selector = false;
    talking = true;
    tips_draw();
    tip_check(tips_rows(true) == 1 && told_count == 2 && shade.y + shade.h < top_bar_rect(0, 0, 0, TOP_BAR_SOURCE_HEIGHT).h);
    talking = false;
    /* Nothing is said while nobody holds the controller. */
    gamepad.active = false;
    tips_draw();
    tip_check(!told_count && !shades);
    memset(&gamepad, 0, sizeof(gamepad));
    fclose(stdout);
    stdout = lines;
}

/* A lesson over the world leaves free the top panel, the tips of the controller and the tracked quest,
 * which it may not touch either. */
static void lesson_check(void)
{
    if (!world_sheet) return;
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    int beside = 0;
    for (int i = 0; i < 2 * (int)SDL_arraysize(opened); i++) {
        scene = i / 2;
        if (has(DIALOG)) continue;
        panels_show();
        gamepad.active = gamepad.enabled = i % 2;
        gamepad.device = i % 2 ? (SDL_Gamepad*)&gamepad : NULL;
        tips_draw();
        for (int k = 0; k < 4; k++) {
            float width = fminf(300 + 250 * k, canvas_w - 32);
            tutorial_gamepad = i % 2;
            SDL_FRect note = { (canvas_w - width) / 2, tutorial_note_top(width), width, 60 }, quest = quest_tracker_rect();
            tip_check(note.y >= 112 && note.y > top_bar_rect(0, 0, 0, TOP_BAR_SOURCE_HEIGHT).h + 3 && note.y + 200 < canvas_h - 164);
            tip_check(pad_tips_over.w == 0 || note.y >= pad_tips_over.y + pad_tips_over.h + 3);
            if (!quest_tracker_shown()) continue;
            beside++;
            tip_check(note.x + note.w <= quest.x || note.y >= quest.y + quest.h + 3);
        }
    }
    assert(beside);
    tutorial_gamepad = false;
    memset(&gamepad, 0, sizeof(gamepad));
    tips_draw();
    fclose(stdout);
    stdout = lines;
}

/* ---- What people say -------------------------------------------------------- */

static struct { SDL_FRect rect; float tail; int side; } plates[8];
static int plate_count;
static void probe_speech(SDL_FRect rect, float tail, int side)
{
    assert(plate_count < SDL_arraysize(plates));
    plates[plate_count].rect = rect;
    plates[plate_count].tail = tail;
    plates[plate_count++].side = side;
}

static void speaks(float x, float y, const char* text)
{
    static char said[8][1000];
    SDL_strlcpy(said[spoken_count], text, sizeof(said[0]));
    spoken[spoken_count] = (ModernBubble) { .text = said[spoken_count], .type = spoken_count % 4, .speaker = 500 + spoken_count, .width = 200, .height = 40,
        .head_x = (int)(x * screen_w), .head_y = (int)(y * screen_h) };
    spoken_count++;
}

/* Who says what stands on this plate: the longest is drawn first. */
static const ModernBubble* plate_speaker(int plate) { return &spoken[speech_plates[spoken_count - 1 - plate].speaker - 500]; }
static float tail_off(int plate) { return fabsf(plates[plate].tail - plate_speaker(plate)->head_x * canvas_w / screen_w); }

/* Draws so many frames of 16 ms. No plate leaves the screen or its own tail in any of them. */
static void speech_frames(int frames)
{
    for (int i = 0; i < frames; i++) {
        probe_ticks += 16;
        plate_count = laid_count = 0;
        draw_world_bubbles();
        tip_check(plate_count == spoken_count);
        for (int k = 0; k < plate_count; k++) {
            SDL_FRect r = plates[k].rect;
            tip_check(r.x > 19 && r.x + r.w < canvas_w - 19 && r.y > 89 && r.y + r.h < canvas_h - 149);
            tip_check(plates[k].tail > r.x + 14 && plates[k].tail < r.x + r.w - 14);
        }
        if (gamepad.active) tips_draw();
    }
}

static bool speech_free(void)
{
    SDL_FRect taken[24];
    int count = speech_taken(taken);
    for (int i = 0; i < plate_count; i++) taken[count++] = plates[i].rect;
    for (int i = 0; i < plate_count; i++)
        for (int k = 0; k < count - plate_count + i; k++)
            if (rect_meets(plates[i].rect, taken[k])) return false;
    return true;
}

static void speech_check(void)
{
    if (!world_sheet) return;
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    for (scene = 0; scene < SDL_arraysize(opened); scene++) {
        if (has(DIALOG) || has(HINT)) continue;
        bool open = !has(LOG); /* the log leaves little of the world, but the other rules hold beside it too */
        panels_show();
        spoken_count = 0;
        speech_frames(1);
        assert(!speech_count);
        /* Several speak at once: every line can be read, and a plate that has its place stays there. */
        speaks(.25f, .48f, words(3, 30));
        speaks(.55f, .50f, words(4, 110));
        speaks(.66f, .47f, words(5, 12));
        speech_frames(1);
        tip_check(!open || speech_free()); /* at once, when they appear */
        SDL_FRect at[3] = { plates[0].rect, plates[1].rect, plates[2].rect };
        speech_frames(40);
        for (int i = 0; i < 3 && open; i++) tip_check(!memcmp(&at[i], &plates[i].rect, sizeof(*at)) && plates[i].side && tail_off(i) < 1);
        /* The view moves: the plates go with the speakers, and not otherwise. */
        float dx = 12 * canvas_w / screen_w, dy = 6 * canvas_h / screen_h;
        for (int i = 0; i < 3; i++) spoken[i].head_x += 12, spoken[i].head_y += 6;
        speech_frames(1);
        for (int i = 0; i < 3 && open; i++) {
            SDL_FRect r = plates[i].rect;
            if (at[i].x < 21 || r.x + r.w > canvas_w - 21) continue;
            tip_check(fabsf(r.x - at[i].x - dx) < 1.7f && fabsf(r.y - at[i].y - dy) < 1.7f);
        }
        /* One walks past the others: a plate glides out of the way and never jumps. */
        for (int step = 0; step < 200; step++) {
            SDL_FRect before[3];
            for (int i = 0; i < 3; i++) before[i] = plates[i].rect;
            spoken[2].head_x -= screen_w / 400;
            speech_frames(1);
            for (int i = 0; i < 3; i++) {
                const SpeechPlate* p = &speech_plates[2 - i];
                const ModernBubble* b = plate_speaker(i);
                float x = fmaxf(20, fminf(canvas_w - 20 - p->w, b->head_x * canvas_w / screen_w + p->dx));
                float y = fmaxf(90, fminf(canvas_h - 150 - p->h, b->head_y * canvas_h / screen_h + p->dy)), step_x = canvas_w / 400 + 2;
                tip_check(fabsf(plates[i].rect.x - before[i].x) < .3f * fabsf(x - before[i].x) + step_x);
                tip_check(fabsf(plates[i].rect.y - before[i].y) < .3f * fabsf(y - before[i].y) + 2);
            }
        }
        speech_frames(60);
        tip_check(!open || speech_free());
        /* One line ends, the others stay where they are. */
        SDL_FRect longest = plates[0].rect;
        spoken_count = 2;
        speech_frames(1);
        tip_check(!open || !memcmp(&longest, &plates[0].rect, sizeof(longest)));
        /* A speaker at the edge of the screen or just beyond it, or behind a panel. */
        for (int place = 0; place < 49; place++) {
            static const float across[] = { -.03f, 0, .04f, .5f, .93f, 1, 1.03f }, down[] = { -.04f, 0, .08f, .2f, .6f, .99f, 1.04f };
            spoken_count = 0;
            speech_frames(1);
            speaks(across[place % 7], down[place / 7], words(4, place % 2 ? 24 : 110));
            speech_frames(1);
            tip_check(!open || (speech_free() && plates[0].side));
        }
        /* One walks out from behind the party: the tail follows him. */
        spoken_count = 0;
        speech_frames(1);
        speaks(.02f, .4f, words(3, 30));
        for (int step = 0; step < 200; step++) {
            speech_frames(1);
            spoken[0].head_x += screen_w / 400;
        }
        speech_frames(60);
        tip_check(tail_off(0) < 1);
        /* All eight at once, more than there may be room for: no tail strays to somebody else. */
        spoken_count = 0;
        speech_frames(1);
        for (int i = 0; i < 8; i++) speaks(.34f + .045f * i, .42f + .03f * (i % 3), words(i, i % 3 ? 20 : 90));
        speech_frames(60);
        for (int i = 0; i < 8 && open && !has(FIGHT); i++) tip_check(tail_off(i) < 32); /* in a fight a panel is above them */
        /* The longest line of a script is not cut. */
        spoken_count = 0;
        char script[1000] = "";
        while (strlen(script) < 850) SDL_strlcat(script, words(6, 90), sizeof(script)), SDL_strlcat(script, " ", sizeof(script));
        speaks(.5f, .5f, script);
        speech_frames(1);
        tip_check(plates[0].rect.h > 5 * SPEECH_ROW * text_scale / 100);
    }
    /* A conversation opens while somebody speaks. It stops the world, and yet his plate makes way for its boards. */
    scene = 0;
    panels_show();
    spoken_count = 0;
    speech_frames(1);
    speaks(.5f, .42f, words(3, 30));
    speech_frames(1);
    SDL_FRect before = plates[0].rect;
    talking = true;
    assert(native_panel() == 4);
    dialogue_reply_view = (SDL_FRect) { canvas_w / 2 - 206, 330, 380, 60 };
    dialogue_view = (SDL_FRect) { canvas_w / 2 - 400, 640, 760, 100 };
    tip_check(!speech_free());
    speech_frames(90);
    tip_check(speech_free() && memcmp(&before, &plates[0].rect, sizeof(before)));
    talking = false;
    dialogue_reply_view = dialogue_view = (SDL_FRect) { 0 };
    /* The controller is at the speaker: his line leaves his name free. */
    scene = 0;
    panels_show();
    gamepad.active = gamepad.enabled = true;
    gamepad.device = (SDL_Gamepad*)&gamepad;
    probe_near = 77;
    stands = (TigRect) { screen_w / 2 - 30, screen_h / 2, 60, 80 };
    spoken_count = 0;
    speech_frames(1);
    speaks(.5f, .5f, words(3, 30));
    speech_frames(60);
    tip_check(pad_prompt_over.w > 0 && speech_free());
    probe_near = 0;
    spoken_count = 0;
    memset(&gamepad, 0, sizeof(gamepad));
    tips_draw();
    tip_check(pad_prompt_over.w == 0);
    fclose(stdout);
    stdout = lines;
}

/* A lit sign is never dim and waits while a window is open. */
static void motion_check(void)
{
    if (!world_sheet) return;
    static const int signs[] = { 169, 561, 187, 560, 193, 558, 194, 195, 186, 559 };
    static const int pieces[] = { PANEL_KEY_GEAR, PANEL_LIT_GEAR, PANEL_KEY_BOOK, PANEL_LIT_BOOK, PANEL_KEY_MAP, PANEL_LIT_MAP, PANEL_KEY_GLOBE,
        PANEL_LIT_GLOBE, PANEL_KEY_BAG, PANEL_LIT_BAG };
    for (int i = 0; i < SDL_arraysize(signs); i++) assert(top_bar_sign(signs[i]) == pieces[i]);
    int dim = 255, bright = 0;
    for (int i = 0; i < 100; i++, probe_ticks += 100) {
        dim = SDL_min(dim, world_breath());
        bright = SDL_max(bright, world_breath());
    }
    assert(dim >= 219 && bright > dim + 30);
    journal = true;
    Uint8 held = world_breath();
    for (int i = 0; i < 100; i++, probe_ticks += 100) assert(world_breath() == held);
    journal = false;
}

int main(int argc, char** argv)
{
    size_t size;
    enabled = in_game = hud = true;
    book_font_data = SDL_LoadFile("modern-ui/Book.ttf", &size);
    assert(book_font_data);
    glow_texture = picture("", GLOW_SIZE, GLOW_SIZE);
    hud_atlas = picture("", 1536, 1024);
    hud_atlas_width = 1536;
    hud_atlas_height = 1024;
    play_panel_texture = picture("", 1536, 1024);
    top_bar_texture = picture("", 1370, 92);
    bottom_bar_texture = picture("", 2080, 436);
    pad_marks = picture("", 2016, 384);
    game_windows_load();
    world_panels_load();
    slip_load();
    strcpy(notebook_identity, "none");
    for (int i = 0; i < KB_COUNT; i++) key_binding[i] = key_defaults[i];
    for (int i = 1; i < argc; i++) {
        if (sscanf(argv[i], "%dx%d:%d:%d", &screen_w, &screen_h, &text_scale, &button_scale) != 4) return 2;
        update_geometry();
        for (scene = 0; scene < SDL_arraysize(opened); scene++) {
            printf("W\t%s\t%s\t%.2f\t%.2f\n", opened[scene].name, argv[i], canvas_w, canvas_h);
            panels_show();
            assert(!clip_on && zoom_x == 1 && zoom_y == 1);
        }
        scene = 0;
        portraits_check();
        names_check();
        buttons_check();
        look_check();
        target_check();
        orders_check();
        question_check();
        talk_check();
        motion_check();
        tips_check();
        lesson_check();
        speech_check();
        clock_check();
        sand_check();
    }
    assert(!tip_faults);
    slip_release();
    world_panels_release();
    game_windows_release();
    assert(!slip_sheet && !world_sheet && !game_sheet);
    return 0;
}
