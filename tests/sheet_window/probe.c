/* Draws the character sheet with the game's own code and writes down where everything goes. The
 * screen that remembers is that of tests/menu_windows; here are the hero and what the sheet says
 * of them. check.py builds and reads it.
 *
 * F x y w h name   a piece of the painted window. STRETCHED: one that is drawn out of its shape
 * H x y w h name   "hovered", the control under the pointer, or "lesson", the note of a lesson; for "hidden",
 *                  w is how many rows of the description one has to scroll to; "help N", where the table is
 *                  described by the text N, and "described N", which of them is under the pointer;
 *                  "read N", if it is read to its last row
 * M action way to  where the direction pad leads from a control
 */
#include <SDL3/SDL.h>
static void probe_hero(int piece, SDL_FRect rect);
static void probe_fitting(int piece, SDL_FRect rect);
static void probe_ink(const char* label, SDL_FRect rect, bool center, SDL_Color color);
static void probe_hand(double angle, SDL_FRect hand, SDL_FPoint pivot);
static Uint64 sheet_ticks(void);
static void probe_help(SDL_FRect row, int category, int index);
#define PROBE_WORLD
#define main menu_main
#include "../menu_windows/probe.c"
#undef main
/* The way of the direction pad through the controls is the game's own. */
#define modern_pad_detect_swap_confirm pad_detect_swap_confirm
#include "ui/modern_gamepad.c"
#undef modern_pad_detect_swap_confirm

enum { HERO = 1, FRIEND, ACTOR_ART = 900, SIGN_ART = 5000 };

typedef enum {
    PAD = 1,
    CREATE = 2, /* a new hero, in the menu */
    COMPANION = 4, /* who spends their points themselves */
    PARTY = 8,
    SPENT = 16, /* no points are left */
    FAR = 32, /* level 51, all magick and all evil */
    MESSAGE = 64,
    LONG = 1024, /* a message of more than one line */
    LESSON = 128,
    CURSOR = 2048, /* the controller moves a pointer */
} Traits;

enum { NOWHERE = -1, DIAL = -2 };
enum { SKILLS = 1, TECH, MAGICK, SCHEMES };

/* part: the group of skills, the discipline or the college. on: the control under the pointer or in the
 * controller's focus. From 117 to 131 it is a line or a title of the table under the gauges, by the number
 * of its description in charedit.mes. */
static const struct {
    const char* name;
    int category, part, traits, on;
} opened[] = {
    { "skills", SKILLS, 0, 0, 661 },
    { "skills-group", SKILLS, 1, PARTY, 685 },
    { "skills-group-last", SKILLS, 3, FAR, 687 },
    { "skills-pad", SKILLS, 2, PARTY | PAD, 692 },
    { "skills-row-pad", SKILLS, 3, PAD | SPENT, 663 },
    { "skills-vital", SKILLS, 0, SPENT, 691 },
    { "skills-face", SKILLS, 0, 0, 3000 },
    { "skills-next", SKILLS, 0, PARTY, 2420 },
    { "skills-dial", SKILLS, 0, FAR, DIAL },
    { "tech", TECH, 0, 0, 676 },
    { "tech-upper", TECH, 5, FAR, 662 },
    { "tech-lower", TECH, 7, SPENT, 663 },
    { "tech-pad", TECH, 3, PARTY | PAD, 641 },
    { "tech-row-pad", TECH, 4, PAD, 682 },
    { "magick", MAGICK, 0, 0, 678 },
    { "magick-upper", MAGICK, 15, FAR, 667 },
    { "magick-lower", MAGICK, 4, SPENT, 668 },
    { "magick-pad", MAGICK, 9, PARTY | PAD, 669 },
    { "schemes", SCHEMES, 0, 0, 665 },
    { "skills-table", SKILLS, 0, PARTY, 122 },
    { "skills-table-title", SKILLS, 1, 0, 117 },
    { "magick-table", MAGICK, 3, FAR, 129 },
    { "schemes-table", SCHEMES, 0, 0, 126 },
    { "skills-table-pad", SKILLS, 0, PAD, 119 },
    { "schemes-table-cursor", SCHEMES, 0, PAD | CURSOR, 124 },
    { "create-table", SKILLS, 0, CREATE, 131 },
    { "schemes-tab", SCHEMES, 0, PARTY, 654 },
    { "schemes-pad", SCHEMES, 0, PAD, 656 },
    { "schemes-companion", SCHEMES, 0, COMPANION | PARTY, 653 },
    { "companion", SKILLS, 0, COMPANION | PARTY, 651 },
    { "companion-pad", MAGICK, 2, COMPANION | PARTY | PAD, 676 },
    { "create", SKILLS, 0, CREATE, 652 },
    { "create-pad", TECH, 0, CREATE | PAD, 500 },
    { "create-message", MAGICK, 0, CREATE | MESSAGE, NOWHERE },
    { "message", SKILLS, 0, MESSAGE, NOWHERE },
    { "message-pad", SKILLS, 1, MESSAGE | PAD, 720 },
    { "lesson", SKILLS, 0, LESSON, NOWHERE },
    { "lesson-pad", SKILLS, 0, LESSON | PAD, 695 },
    { "lesson-message", SKILLS, 0, LESSON | MESSAGE, NOWHERE },
    { "lesson-message-skill-pad", SKILLS, 0, LESSON | MESSAGE | PAD, 660 },
    { "lesson-message-long", SKILLS, 0, LESSON | MESSAGE | LONG, NOWHERE },
    { "lesson-message-long-pad", SKILLS, 0, LESSON | MESSAGE | LONG | PAD, 660 },
    { "lesson-message-pad", SCHEMES, 0, LESSON | MESSAGE | PAD, NOWHERE },
};

static int scene;
static bool has(Traits trait) { return opened[scene].traits & trait; }

/* ---- What the sheet asks the engine ----------------------------------------- */

float SDL_fabsf(float x) { return x < 0 ? -x : x; }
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

bool mainmenu_ui_is_active(void) { return has(CREATE); }
MainMenuWindowType mainmenu_ui_window_type_get(void) { return has(CREATE) ? MM_WINDOW_CHAREDIT : MM_WINDOW_MAINMENU; }
IntgameMode intgame_mode_get(void) { return INTGAME_MODE_MAIN; }
bool charedit_is_created(void) { return !has(CREATE); }
int64_t modern_charedit_object(void) { return has(COMPANION) ? FRIEND : HERO; }
bool modern_charedit_editable(void) { return !has(COMPANION); }
bool modern_charedit_scheme_editable(void) { return !has(COMPANION); }
int modern_charedit_scheme_count(void) { return 19; }
int modern_charedit_scheme_id(int index) { return index; }
int auto_level_scheme_get(int64_t object) { return object == FRIEND ? 11 : 3; }
const char* auto_level_scheme_name(int scheme) { return words(700 + scheme, 10 + scheme * 7 % 17); }

const char* modern_written_text(void) { return NULL; }
int inven_ui_is_created(void) { return 0; }
int wmap_ui_is_created(void) { return 0; }
int64_t inven_ui_drag_item_obj_get(void) { return 0; }
#undef tig_net_is_active
bool tig_net_is_active(void) { return false; }
bool dialog_ui_is_local_pc_in_dialog(void) { return false; }
bool combat_turn_based_is_active(void) { return false; }
bool combat_tactical_enabled(void) { return false; }
bool combat_realtime_active(void) { return false; }
int64_t combat_input_actor(void) { return HERO; }
int hrp_iso_window_width_get(void) { return screen_w; }
int hrp_iso_window_height_get(void) { return screen_h; }

int modern_followers_get(int64_t* objects, int capacity)
{
    if (!has(PARTY) || capacity < 1) return 0;
    objects[0] = FRIEND;
    return 1;
}
bool critter_is_dead(int64_t object) { return !object; }
bool critter_is_active(int64_t object) { return object != 0; }
bool critter_can_command_familiar(int64_t object) { return !object; }

int stat_level_get(int64_t object, int stat)
{
    (void)object;
    switch (stat) {
    case STAT_UNSPENT_POINTS: return has(SPENT) ? 0 : 5;
    case STAT_LEVEL: return has(FAR) ? 51 : 24;
    case STAT_ALIGNMENT: return has(FAR) ? -1000 : has(SPENT) ? 0 : 1000;
    case STAT_MAGICK_TECH_APTITUDE: return has(FAR) ? 100 : has(SPENT) ? 0 : -100;
    case STAT_CARRY_WEIGHT: return 10000;
    case STAT_AGE: return 104;
    case STAT_GENDER:
    case STAT_RACE: return 0;
    }
    return 8 + stat % 13;
}
/* One attribute is as it was, one under a blessing and one under a curse. */
int effect_adjust_stat_level_no_innate(int64_t object, int stat, int value)
{
    (void)object;
    return value + stat % 3 - 1;
}
int level_experience_points_to_next_level(int64_t object)
{
    (void)object;
    return has(FAR) ? 0 : 148500;
}
int object_hp_max(int64_t object) { return object ? 204 : 0; }
int critter_fatigue_max(int64_t object) { return object ? 187 : 0; }
int object_get_resistance(int64_t object, int type, bool all)
{
    (void)object;
    (void)all;
    return 5 + type * 19;
}
bool sub_57CD60(int64_t source, int64_t target, char* name)
{
    (void)source;
    strcpy(name, words(200 + (int)target, 23));
    return true;
}
const char* race_name(int race) { return words(210 + race, 9); }
const char* gender_name(int gender) { return words(220 + gender, 9); }
const char* stat_short_name(int stat) { return words(40 + stat, 3); }

/* Skills of no point to all five, the last of which ask for nothing more. */
SkillProgress skill_progress(int64_t object, int skill)
{
    const int points = skill % 6;
    (void)object;
    return (SkillProgress) { .points = points, .rank = points * 4, .modifier = skill % 3 - 1, .stat = STAT_STRENGTH + skill % 8,
        .required = points < 5 ? 6 + 3 * points : 0, .gain = points < 5 ? 4 : 0 };
}
int basic_skill_points_get(int64_t object, int skill) { return object ? skill % 6 : 0; }
int tech_skill_points_get(int64_t object, int skill) { return object ? (BASIC_SKILL_COUNT + skill) % 6 : 0; }
int basic_skill_training_get(int64_t object, int skill) { return object ? skill % 4 : 0; }
int tech_skill_training_get(int64_t object, int skill) { return object ? skill % 4 : 0; }
char* training_name(int training) { return words(230 + training, 7); }
char* basic_skill_description(int skill) { return skill % 2 ? words(240 + skill, 110) : (char*)story; }
char* tech_skill_description(int skill) { return skill % 2 ? words(260 + skill, 110) : (char*)story; }

int tech_degree_get(int64_t object, int tech) { return object ? tech : 0; }
int tech_degree_min_intelligence_get(int degree) { return 5 + 2 * degree; }
char* tech_degree_description_get(int degree, int tech) { return words(280 + 8 * tech + degree, 110); }
char* tech_discipline_description_get(int tech) { return words(350 + tech, 110); }
char* schematic_ui_learned_schematic_product_name(int tech, int degree) { return words(360 + 8 * tech + degree, 10 + degree * 2); }
void schematic_ui_learned_schematic_component_names(int tech, int degree, char* first, char* second)
{
    strcpy(first, words(430 + 8 * tech + degree, 12));
    strcpy(second, words(500 + 8 * tech + degree, 12));
}

char* spell_college_name(int college) { return words(570 + college, 11); }
char* spell_college_description(int college) { return words(590 + college, 110); }
int spell_college_level_get(int64_t object, int college) { return object ? college % 6 : 0; }
int spell_college_small_icon(int college) { return 400 + college; }
char* spell_name(int spell) { return words(610 + spell, 8 + spell * 11 % 17); }
char* spell_description(int spell) { return spell % 2 ? words(780 + spell, 110) : (char*)story; }
int spell_icon(int spell) { return 420 + spell; }
int spell_min_willpower(int spell) { return 6 + spell % 5 * 3; }
int spell_min_intelligence(int spell) { return spell % 3 ? 0 : 6 + spell % 5 * 3; }
int spell_min_level(int spell) { return spell % 5 * 5; }

void object_get_rect(int64_t object, unsigned int flags, TigRect* rect)
{
    (void)object;
    (void)flags;
    *rect = (TigRect) { 0, 0, 0, 0 };
}
TigVideoBuffer* intgame_pc_lens_source(void) { return NULL; }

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
    (void)object;
    return field == OBJ_F_CURRENT_AID ? (int)art_made(ACTOR_ART, 61, 78) : 0;
}
int tig_art_interface_id_create(unsigned int number, unsigned int frame, unsigned char a3, unsigned int a4, tig_art_id_t* id)
{
    (void)frame;
    (void)a3;
    (void)a4;
    *id = number == 623 ? art_made(SIGN_ART + number, 120, 21) : art_made(SIGN_ART + number, 32, 32);
    return TIG_OK;
}
int tig_art_type(tig_art_id_t id) { return id >= SIGN_ART ? TIG_ART_TYPE_INTERFACE : TIG_ART_TYPE_CRITTER; }
unsigned int tig_art_num_get(tig_art_id_t id) { return id >= SIGN_ART ? id - SIGN_ART : id; }
/* The needle of the former sheet has no words. */
int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* data)
{
    (void)id;
    (void)data;
    return TIG_OK + 1;
}
tig_art_id_t tig_art_id_frame_inc(tig_art_id_t id) { return id; }
tig_art_id_t tig_art_id_frame_set(tig_art_id_t id, int frame)
{
    (void)frame;
    return id;
}
tig_art_id_t tig_art_id_rotation_set(tig_art_id_t id, int rotation)
{
    (void)rotation;
    return id;
}

/* ---- What check.py hooks into the drawing code ------------------------------ */

/* Nearly every piece is drawn whole, in its own shape and never much larger. Only the field for the
 * words has a middle that is drawn out. */
static void probe_hero(int piece, SDL_FRect rect)
{
    static const char* const names[HERO_COUNT] = { [HERO_WORDS] = "WORDS", [HERO_NAMES] = "NAMES", [HERO_TABLE] = "TABLE", [HERO_PANEL] = "PANEL",
        [HERO_PLATE] = "PLATE", [HERO_OVAL] = "OVAL", [HERO_SEAT] = "KEY", [HERO_SMALL_SEAT] = "KEY", [HERO_LESS] = "KEY", [HERO_MORE] = "KEY",
        [HERO_LARGE_LESS] = "KEY", [HERO_LARGE_MORE] = "KEY", [HERO_SKILLS] = "KEY", [HERO_TECH] = "KEY", [HERO_MAGICK] = "KEY", [HERO_SCHEMES] = "KEY",
        [HERO_COMBAT] = "KEY", [HERO_THIEF] = "KEY", [HERO_SOCIAL] = "KEY", [HERO_CRAFT] = "KEY", [HERO_DIAL] = "DIAL", [HERO_SCALE] = "SCALE",
        [HERO_WORKS0] = "WORKS", [HERO_WORKS1] = "WORKS", [HERO_WORKS2] = "WORKS", [HERO_WORKS3] = "WORKS", [HERO_SCREW] = "SCREW" };
    const GamePiece* p = &game_hero[piece];
    float times[2];
    for (int i = 0; i < 2; i++) {
        const float ends = p->ends[i] + p->ends[i + 2], size = (i ? rect.h : rect.w) * GAME_PIECE_SCALE;
        times[i] = (size - ends) / ((i ? p->h : p->w) - ends);
    }
    probe_line('F', rect);
    printf("%s\n", names[piece] ? names[piece] : "-");
    if (times[0] > 1.5f || times[1] > 1.5f || (!p->ends[0] && fabsf(times[0] / times[1] - 1) > .05f)) {
        probe_line('F', rect);
        printf("STRETCHED %d %.2f %.2f\n", piece, times[0], times[1]);
    }
}

/* The dark windows let into the steel, and how light the parts of a schematic are written. */
static void probe_fitting(int piece, SDL_FRect rect)
{
    if (piece != PIECE_WELL) return;
    probe_line('F', rect);
    printf("WELL\n");
}

static void probe_ink(const char* label, SDL_FRect rect, bool center, SDL_Color color)
{
    (void)center;
    if (!strstr(label, " + ")) return;
    probe_line('F', rect);
    printf("INK %d %d %d\n", color.r, color.g, color.b);
}

/* Where the hand of the dial points, and the point it turns about. The last one drawn is the hand, not its shade. */
static double hand_angle;
static SDL_FPoint hand_axis;

static void probe_hand(double angle, SDL_FRect hand, SDL_FPoint pivot)
{
    hand_angle = angle;
    hand_axis = (SDL_FPoint) { hand.x + pivot.x, hand.y + pivot.y };
}

/* A second between two drawings: what moves is then in its lasting state. */
static int sheets_drawn;
static Uint64 sheet_ticks(void) { return 100000 + (Uint64)sheets_drawn * 1000; }

/* ---- The sheet -------------------------------------------------------------- */

static void sheet_draw(void)
{
    printf("R\n");
    sheets_drawn++;
    button_count = 0;
    button_overflow_hint[0] = '\0';
    /* The inventory was open a moment ago, with small letters in its tips and a thing under the pointer. */
    inventory_hover_rect = (SDL_FRect) { 0, 0, canvas_w, canvas_h };
    game_tips_letters[0] = game_tips_letters[1] = .7f;
    if (has(CREATE)) draw_menu();
    else {
        drawing_play_panel = true;
        draw_play_panels();
        drawing_play_panel = false;
    }
    pad_draw();
    if (game_hero_sheet) assert(inventory_hover_rect.w == 0 && drawing_game_window && (!has(PAD) || (game_tips_letters[0] == 1 && work_tips.w > 0)));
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

/* At rest everything stands: the hand, and the wheels of every skill that is not under the pointer or in the focus. */
static void rest_check(void)
{
    const SDL_FRect box = sheet_box();
    const float s = box.w / 818;
    assert(fabs(hand_angle - stat_level_get(HERO, STAT_ALIGNMENT) * .094) < .01);
    assert(fabsf(hand_axis.x - box.x - 66 * s) < .1f && fabsf(hand_axis.y - box.y - 188 * s) < .1f);
    assert(description_step() >= 1 && description_step() <= sheet_rows_seen);
    for (int i = 0; i < button_count; i++) {
        const int row = buttons[i].action - 660;
        if (sheet_category != SKILLS || row < 0 || row > 3) continue;
        const bool on = has(PAD) ? pad_focus_index >= 0 && pad_focus_nodes[pad_focus_index].action == 660 + row : inside(buttons[i].rect, mouse_x, mouse_y);
        assert((sheet_works[row].speed != 0) == on);
    }
}

static bool in_table(int on) { return on >= 117 && on <= 131; }

/* Where a line or a title of the table was described on the former sheet, by the places of two tabs. */
static SDL_FRect table_place(int id)
{
    SDL_FPoint tab[2] = { { 0 } };
    for (int i = 0; i < button_count; i++) {
        const SDL_FRect r = buttons[i].rect;
        if (buttons[i].action == 651 || buttons[i].action == 653) tab[buttons[i].action == 653] = (SDL_FPoint) { r.x + r.w / 2, r.y + r.h / 2 };
    }
    const float s = (tab[1].x - tab[0].x) / 136.5f;
    const SDL_FRect board = { tab[0].x - 547.4f * s, tab[0].y - 30.6f * s, 800 * s, 400 * s };
    const int i = id - 118;
    assert(s > 0);
    if (id == 117) return sheet_rect(board, 42, 283, 259, 18);
    if (id == 126) return sheet_rect(board, 317, 283, 136, 18);
    if (id > 126) return sheet_rect(board, 320, 302 + (id - 127) * 16, 131, 15);
    return sheet_rect(board, i < 4 ? 42 : 168, 306 + i % 4 * 19, i < 4 ? 115 : 135, 17);
}

static SDL_FRect helps[15];

static void probe_help(SDL_FRect row, int category, int index)
{
    if (category == SHEET_DERIVED_HELP && in_table(index)) helps[index - 117] = row;
}

/* Presses the arrow under the description until there is no more to read. */
static void read_on(void)
{
    for (;;) {
        bool more = false;
        for (int i = 0; i < button_count; i++) more |= buttons[i].action == 541 && buttons[i].enabled;
        assert(more == (description_scroll < description_max));
        if (!more) return;
        const SheetDetail shown = sheet_footer_detail();
        const int row = description_scroll;
        assert(creation_menu_action(541));
        sheet_draw();
        assert(sheet_footer_detail().category == shown.category && sheet_footer_detail().index == shown.index);
        assert(description_scroll > row);
    }
}

/* The pointer finds every description where it found it on the former sheet: in the middle of the line and at
 * both its ends, the controller's pointer as well. For the focus of a controller the field keeps what is chosen. */
static void table_check(void)
{
    const bool pointer = !has(PAD) || has(CURSOR);
    const SheetDetail chosen = sheet_footer_detail();
    for (int id = 117; id <= 131; id++) {
        for (int part = 0; part < 3; part++) {
            const SDL_FRect place = table_place(id);
            mouse_x = place.x + 3 + (place.w - 6) * part / 2;
            mouse_y = place.y + place.h / 2;
            description_scroll = 1;
            sheet_draw();
            const SheetDetail shown = sheet_footer_detail();
            if (!pointer) assert(shown.category == sheet_category && shown.index == sheet_selected);
            else assert(shown.category == SHEET_DERIVED_HELP && shown.index == id && shown.degree == -1);
            /* A long one starts with its first row, and goes on with the arrow. */
            if (pointer) assert(description_max > 0 && (part > 0 || description_scroll == 0));
        }
    }
    if (!pointer) return;
    /* It stays on the way to the arrow, and while it is read to its last row. */
    SDL_FRect arrow = { 0 };
    for (int i = 0; i < button_count; i++)
        if (buttons[i].action == 541 && buttons[i].enabled) arrow = buttons[i].rect;
    assert(arrow.w > 0);
    mouse_x = arrow.x + arrow.w / 2;
    mouse_y = arrow.y + arrow.h / 2;
    sheet_draw();
    assert(sheet_footer_detail().category == SHEET_DERIVED_HELP && sheet_footer_detail().index == 131 && description_scroll == 1);
    read_on();
    if (has(CURSOR)) {
        pad_cursor_mode = false;
        sheet_draw();
        assert(sheet_footer_detail().category == chosen.category && sheet_footer_detail().index == chosen.index);
        pad_cursor_mode = true;
    }
    description_scroll = 0;
}

static void sheet_show(void)
{
    static int controller;
    const int on = opened[scene].on, category = opened[scene].category, part = opened[scene].part;
    SDL_FRect place = { 0 };
    reset();
    memset(&gamepad, 0, sizeof(gamepad));
    memset(helps, 0, sizeof(helps));
    pad_cursor_mode = has(CURSOR);
    sheet_category = category;
    sheet_page = category == SKILLS ? part : 0;
    sheet_selected = category == SKILLS ? part * 4 : part;
    sheet_scheme_object = 0;
    sheet_select_detail(category, sheet_selected);
    memset(sheet_works, 0, sizeof(sheet_works));
    pad_focus_count = 0;
    pad_focus_index = -1;
    message_text[0] = '\0';
    if (has(MESSAGE)) {
        SDL_strlcpy(message_text, words(530, has(LONG) ? 140 : 60), sizeof(message_text));
        message_time = sheet_ticks();
    }
    if (has(PAD)) {
        gamepad.active = gamepad.enabled = true;
        gamepad.device = (SDL_Gamepad*)&controller;
    }
    tutorial_note_height = has(LESSON) ? 3 * text_line_height() + 16 : 0;
    sheet_draw();
    assert(native_panel() == (has(CREATE) ? 0 : 1));
    for (int i = 0; i < button_count; i++)
        if (buttons[i].action == on) place = buttons[i].rect;
    if (on == DIAL && game_hero_sheet) {
        const SDL_FRect box = sheet_box();
        place = (SDL_FRect) { box.x + 17.4f * box.w / 818, box.y + 140.9f * box.w / 818, 97.2f * box.w / 818, 97.2f * box.w / 818 };
    }
    if (in_table(on)) {
        table_check();
        place = table_place(on);
    }
    if (on >= 0) assert(place.w > 0);
    if (place.w > 0) {
        mouse_x = place.x + place.w / 2;
        mouse_y = place.y + place.h / 2;
        for (int i = 0; i < pad_focus_count; i++)
            if (pad_focus_nodes[i].action == on) pad_focus_index = i;
        sheet_draw();
        probe_line('H', place);
        printf("hovered\n");
        if (in_table(on) && (!has(PAD) || has(CURSOR))) {
            if (has(CURSOR)) read_on();
            probe_line('H', place);
            printf("%s %d\n", has(CURSOR) ? "read" : "described", on);
        }
        for (int i = 0; in_table(on) && i < 15; i++) {
            probe_line('H', helps[i]);
            printf("help %d\n", 117 + i);
        }
    }
    if (game_hero_sheet) rest_check();
    if (has(LESSON)) {
        /* As in tutorial_draw_lesson(): for a controller the note stands higher over a former window. */
        const float footer = game_hero_sheet || !has(PAD) ? work_lesson_footer(tutorial_note_height) : 128;
        /* Nothing of the new sheet may count on the room beside the note. */
        const float wide = game_hero_sheet ? canvas_w : fminf(1050, canvas_w - 32);
        probe_line('H', (SDL_FRect) { (canvas_w - wide) / 2, canvas_h - footer - tutorial_note_height, wide, tutorial_note_height });
        printf("lesson\n");
    }
    probe_line('H', (SDL_FRect) { 0, 0, description_max, 0 });
    printf("hidden\n");
    for (int i = 0; i < button_count; i++) probe_control(buttons[i].rect, buttons[i].enabled, "", buttons[i].action);
    if (has(PAD)) steps_write();
}

/* The world shows behind the sheet only where it covers the window of 2001. */
static void backdrop_check(void)
{
    const int wide = screen_w, high = screen_h;
    scene = 0;
    assert(work_window_shown());
    portrait_editor.active = true; /* it has the former look, tips and place for a lesson */
    assert(!work_window_shown());
    portrait_editor.active = false;
    screen_w = 800;
    screen_h = 600;
    update_geometry();
    assert(!work_window_over_world());
    screen_w = 1920;
    screen_h = 1080;
    update_geometry();
    assert(work_window_over_world());
    screen_w = wide;
    screen_h = high;
    update_geometry();
}

int main(int argc, char** argv)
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
    menu_background = picture("", 1672, 941);
    play_panel_texture = picture("", 1536, 1024);
    pad_marks = picture("", 2016, 384);
    control_icons_texture = picture("", 1774, 887);
    skill_icons_texture = picture("", 1254, 1254);
    sheet_texture = picture("", 1774, 887);
    sheet_panels = picture("", 1847, 851);
    game_windows_load();
    work_windows_load();
    slip_load();
    for (int i = 0; i < KB_COUNT; i++) key_binding[i] = key_defaults[i];
    for (int i = 1; i < argc; i++) {
        if (sscanf(argv[i], "%dx%d:%d:%d", &screen_w, &screen_h, &text_scale, &button_scale) != 4) return 2;
        update_geometry();
        assert(fabsf(canvas_h - 900) < 1);
        for (scene = 0; scene < (int)SDL_arraysize(opened); scene++) {
            printf("W\t%s\t%s\t%.2f\t%.2f\n", opened[scene].name, argv[i], canvas_w, canvas_h);
            sheet_show();
            assert(!clip_on && zoom_x == 1 && zoom_y == 1);
        }
        if (game_hero_sheet) backdrop_check();
    }
    work_windows_release();
    game_windows_release();
    assert(!game_hero_sheet && !game_sheet && !drawing_game_window);
    return 0;
}
