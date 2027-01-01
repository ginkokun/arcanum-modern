/* Draws the inventory, trade and container windows with the game's own code and writes
 * down where everything goes. The screen that remembers is that of tests/menu_windows;
 * here is the world these windows show. check.py builds and reads it.
 *
 * One line more than there, a place that the engine answers for:
 *   H x y w h place         cells, one worn thing, one row of a list, or a cast plate
 * F x y w h kind   P a button, A an arrow, T a frame of brass, R a strip of filters, G any other
 *                  piece of the painted window; and in both looks M a mark of an item, V the
 *                  mark of a merchant short of gold, H a portrait, O the lens, I a sign of
 *                  money or ammunition, W one of attack or defence, S a thing in a merchant's list
 */
#include <SDL3/SDL.h>
static void probe_piece(int piece, SDL_FRect rect);
enum { LAID_AURA, LAID_LIGHT, LAID_THING, LAID_CARD, LAID_GROUND, LAID_SIGN };
static void probe_lay(int kind, long long item, SDL_FRect rect, SDL_Color color);
static void probe_aura(SDL_FRect from, SDL_FRect to, SDL_FRect place);
#define PROBE_WORLD
#define main menu_main
#include "../menu_windows/probe.c"
#undef main

/* ---- People, and what they carry ------------------------------------------ */

enum { HERO = 1, SELLER, CHEST, FRIEND, CROWD, /* and those after them */
    THINGS = 100,
    PROTOTYPES = 5000, /* the coin and the cartridges beside the figures */
    ITEM_ART = 1000,
    SIGN_ART = 5000,
    FIELD_QUANTITY = 9999 };

typedef struct Thing {
    int type, w, h, col, row, worn, count, trouble;
    int64_t owner;
    int complexity, flags; /* above 0 magical, below 0 technical */
} Thing;

enum { SMALL_SIZE = 1, HEAVY_WEAPON };

typedef enum { MERCHANT = 1, DRESSED = 2, PAD = 4, HOVER = 8, DRAG = 16, MENU = 32, QUANTITY = 64, MESSAGE = 128,
    ALONE = 256, SHOP = 512, POOR = 1024, LESSON = 2048, LONG = 4096, SLOT = 8192 } Traits;

/* What is open. thing: what the pointer or the controller stands on. */
static const struct {
    const char* name;
    int mode, traits, party, thing;
} opened[] = {
    { "inventory", INVEN_UI_MODE_INVENTORY, 0, 0, -1 },
    { "inventory-compare", INVEN_UI_MODE_INVENTORY, HOVER, 2, 0 },
    { "inventory-alone", INVEN_UI_MODE_INVENTORY, ALONE, 2, 0 },
    { "inventory-crowd", INVEN_UI_MODE_INVENTORY, PAD, 9, 1 },
    { "inventory-size", INVEN_UI_MODE_INVENTORY, PAD, 2, 2 },
    { "inventory-weak", INVEN_UI_MODE_INVENTORY, 0, 2, 3 },
    { "inventory-drag", INVEN_UI_MODE_INVENTORY, DRAG, 2, 0 },
    { "inventory-menu", INVEN_UI_MODE_INVENTORY, MENU, 9, 0 },
    { "inventory-menu-pad", INVEN_UI_MODE_INVENTORY, MENU | PAD, 2, 0 },
    { "inventory-menu-worn-pad", INVEN_UI_MODE_INVENTORY, MENU | PAD, 6, 10 },
    { "inventory-message-pad", INVEN_UI_MODE_INVENTORY, LONG | PAD, 5, 0 },
    { "inventory-lesson", INVEN_UI_MODE_INVENTORY, LESSON | HOVER | ALONE, 2, 0 },
    { "inventory-lesson-pad", INVEN_UI_MODE_INVENTORY, LESSON | PAD, 2, 0 },
    { "inventory-slot-pad", INVEN_UI_MODE_INVENTORY, SLOT | PAD, 2, 0 },
    { "trade", INVEN_UI_MODE_BARTER, MERCHANT | HOVER, 0, 20 },
    { "trade-pad", INVEN_UI_MODE_BARTER, MERCHANT | PAD | POOR, 2, 0 },
    { "trade-message", INVEN_UI_MODE_BARTER, MERCHANT | MESSAGE, 0, 1 },
    { "trade-message-pad", INVEN_UI_MODE_BARTER, MERCHANT | MESSAGE | PAD, 0, 21 },
    { "trade-lesson-pad", INVEN_UI_MODE_BARTER, MERCHANT | LESSON | PAD, 0, 21 },
    { "trade-dressed", INVEN_UI_MODE_BARTER, MERCHANT | DRESSED, 0, -1 },
    { "trade-quantity", INVEN_UI_MODE_BARTER, MERCHANT | QUANTITY, 0, -1 },
    { "exchange", INVEN_UI_MODE_BARTER, 0, 2, 0 },
    { "exchange-pad", INVEN_UI_MODE_BARTER, PAD, 2, 40 },
    { "exchange-dressed", INVEN_UI_MODE_BARTER, DRESSED, 2, -1 },
    { "chest", INVEN_UI_MODE_LOOT, HOVER, 2, 40 },
    { "chest-pad", INVEN_UI_MODE_LOOT, PAD, 0, 41 },
    { "chest-lesson-pad", INVEN_UI_MODE_LOOT, LESSON | PAD, 0, 41 },
    { "pocket", INVEN_UI_MODE_STEAL, 0, 0, 40 },
    { "service", INVEN_UI_MODE_NPC_IDENTIFY, MESSAGE, 0, 0 },
    { "repair", INVEN_UI_MODE_NPC_REPAIR, PAD | MESSAGE, 0, 1 },
    { "shop", INVEN_UI_MODE_BARTER, MERCHANT | SHOP, 0, 20 },
};

static int scene;
static Thing things[60];
static int chest_scroll; /* rows above the field of a chest */

static bool has(Traits trait) { return opened[scene].traits & trait; }
static int64_t target_get(void)
{
    if (opened[scene].mode == INVEN_UI_MODE_INVENTORY || opened[scene].mode >= INVEN_UI_MODE_NPC_IDENTIFY) return 0;
    return has(MERCHANT) ? SELLER : opened[scene].mode == INVEN_UI_MODE_LOOT ? CHEST : FRIEND;
}

static Thing* thing(int64_t object)
{
    return object >= THINGS && object < THINGS + SDL_arraysize(things) && things[object - THINGS].w ? &things[object - THINGS] : NULL;
}

static void put(int number, int64_t owner, int type, int w, int h, int col, int row)
{
    things[number] = (Thing) { type, w, h, col, row, -1, 0, 0, owner };
}

static void wear(int number, int64_t owner, int type, int slot)
{
    put(number, owner, type, 2, 3, 0, 0);
    things[number].worn = slot;
}

static void enchant(int number, int complexity, int flags)
{
    things[number].complexity = complexity;
    things[number].flags = flags;
}

static void world(void)
{
    int64_t other = target_get();
    memset(things, 0, sizeof(things));
    put(0, HERO, OBJ_TYPE_WEAPON, 1, 4, 0, 2);
    put(1, HERO, OBJ_TYPE_WRITTEN, 2, 1, 7, 1);
    put(2, HERO, OBJ_TYPE_ARMOR, 2, 2, 1, 3);
    put(3, HERO, OBJ_TYPE_WEAPON, 2, 6, 3, 2);
    put(4, HERO, OBJ_TYPE_GOLD, 2, 1, 0, 0);
    put(5, HERO, OBJ_TYPE_FOOD, 1, 1, 9, 11);
    things[2].trouble = SMALL_SIZE;
    things[3].trouble = HEAVY_WEAPON;
    things[4].count = 23345;
    enchant(0, 40, 0);
    enchant(2, 40, OIF_HEXED | OIF_IDENTIFIED);
    enchant(3, 40, OIF_HEXED);
    enchant(5, -40, 0);
    if (!has(ALONE)) {
        wear(10, HERO, OBJ_TYPE_WEAPON, 4);
        wear(11, HERO, OBJ_TYPE_ARMOR, 6);
        wear(12, HERO, OBJ_TYPE_GENERIC, 1);
        enchant(10, 40, OIF_IDENTIFIED);
        enchant(11, 40, OIF_HEXED | OIF_IDENTIFIED);
    }
    if (has(MERCHANT)) {
        for (int i = 0; i < 11; i++) put(20 + i, SELLER, i == 2 ? OBJ_TYPE_WEAPON : OBJ_TYPE_GENERIC, i == 3 ? 3 : 1, i == 2 ? 4 : i == 1 || i == 3 ? 2 : 1, i % 10, i / 10);
        things[21].count = 12;
        enchant(20, 40, 0);
    } else if (other) {
        put(40, other, OBJ_TYPE_WEAPON, 1, 4, 0, 0);
        put(41, other, OBJ_TYPE_ARMOR, 2, 2, 5, 1);
        put(42, other, OBJ_TYPE_GOLD, 2, 1, 7, 0);
        things[42].count = 40;
        if (other == FRIEND) wear(43, FRIEND, OBJ_TYPE_ARMOR, 6);
        enchant(40, 40, 0);
        enchant(41, 40, OIF_HEXED | OIF_IDENTIFIED);
        if (other == FRIEND) enchant(43, 40, OIF_HEXED);
    }
}

/* ---- What the windows ask the engine ---------------------------------------- */

bool mainmenu_ui_is_active(void) { return has(SHOP); }
MainMenuWindowType mainmenu_ui_window_type_get(void) { return has(SHOP) ? MM_WINDOW_SHOP : MM_WINDOW_MAINMENU; }
IntgameMode intgame_mode_get(void) { return has(QUANTITY) ? INTGAME_MODE_QUANTITY : INTGAME_MODE_INVEN; }
int inven_ui_is_created(void) { return 1; }
int wmap_ui_is_created(void) { return 0; }
bool charedit_is_created(void) { return false; }
const char* modern_written_text(void) { return NULL; }
const struct DialogState* modern_dialog_state(void) { return NULL; }
int modern_sleep_count(void) { return 0; }
int modern_fate_count(void) { return 0; }
bool modern_schematic_state(ModernSchematic* state)
{
    (void)state;
    return false;
}

float SDL_fabsf(float x) { return x < 0 ? -x : x; }
bool combat_tactical_enabled(void) { return false; }
int modern_firearms_minimum(int64_t weapon) { return 0; }
int tech_skill_level_for_weapon(int64_t actor, int skill, int64_t weapon) { return 0; }
bool combat_turn_based_is_active(void) { return false; }
bool combat_realtime_active(void) { return false; }
bool combat_critter_is_combat_mode_active(int64_t critter)
{
    (void)critter;
    return false;
}

int64_t combat_input_actor(void) { return HERO; }
bool combat_input_ready(int64_t critter)
{
    (void)critter;
    return true;
}

/* A large screen shows more of the world than the window of 2001 was made for. */
int hrp_iso_window_width_get(void) { return screen_w; }
int hrp_iso_window_height_get(void) { return screen_h; }

/* Lengths as the labels have them in the published languages. */
const char* modern_inventory_text(int number)
{
    /* Words of their own: check.py looks for them. */
    return number == 9 ? "Gesamtgewichte" : number == 10 ? "Traglastgrad" : words(200 + number, 12);
}

const char* critter_encumbrance_level_name(int level) { return words(230 + level, 12); }
const char* stat_short_name(int stat)
{
    (void)stat;
    return "SP";
}

char* item_error_str(int reason) { return words(240 + reason, 58); }

void object_examine_display(int64_t object, int64_t pc, char* text, size_t size)
{
    (void)pc;
    /* Names of 8 to 29 letters. */
    snprintf(text, size, "%s", words(300 + (int)object, object == HERO ? 11 : object == SELLER ? 24 : object == CHEST ? 8 : 9 + (int)(object * 5 % 21)));
}

void object_examine(int64_t object, int64_t pc, char* text) { object_examine_display(object, pc, text, 1000); }

bool modern_inventory_state(ModernInventory* inv)
{
    int mode = opened[scene].mode;
    memset(inv, 0, sizeof(*inv));
    inv->mode = mode;
    inv->pc = inv->owner = HERO;
    inv->target = target_get();
    inv->merchant = has(MERCHANT);
    inv->paperdoll = inv->target_paperdoll = has(DRESSED);
    inv->drop = inv->use = !has(SHOP);
    inv->gamble = mode == INVEN_UI_MODE_BARTER && !has(SHOP);
    inv->transfer_all = mode == INVEN_UI_MODE_LOOT;
    inv->sellable = has(POOR);
    inv->rows = has(MERCHANT) ? 12 : mode == INVEN_UI_MODE_LOOT ? 8 : 7;
    inv->scroll_limit = has(MERCHANT) ? 0 : 4;
    inv->scroll = chest_scroll;
    inv->drop_x = 700;
    inv->use_x = 720;
    inv->gamble_x = 740;
    inv->drop_y = inv->use_y = inv->gamble_y = 500;
    inv->feedback = has(MESSAGE) ? "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor."
        : has(LONG) ? "Lorem ipsum: 5. Dolor sit amet 7. Consectetur adipiscing elit sed 5 do eiusmod tempor. Incididunt ut labore et dolore." : NULL;
    return true;
}

static int64_t thing_worn(int64_t owner, int slot)
{
    for (int i = 0; i < SDL_arraysize(things); i++)
        if (things[i].w && things[i].owner == owner && things[i].worn == slot) return THINGS + i;
    return 0;
}

static int64_t thing_in(int64_t owner, int col, int row)
{
    for (int i = 0; i < SDL_arraysize(things); i++) {
        const Thing* it = &things[i];
        if (it->w && it->owner == owner && it->worn < 0 && col >= it->col && col < it->col + it->w && row >= it->row && row < it->row + it->h) return THINGS + i;
    }
    return 0;
}

int64_t modern_inventory_at(int x, int y)
{
    /* As in the window of 2001: the nine places of the right and of the left figure. */
    static const int own[9][2] = { { 183, 180 }, { 263, 164 }, { 295, 164 }, { 279, 196 }, { 71, 275 }, { 295, 276 }, { 183, 292 }, { 87, 180 }, { 182, 404 } };
    static const int other[9][2] = { { 178, 244 }, { 230, 233 }, { 251, 233 }, { 241, 254 }, { 104, 306 }, { 251, 307 }, { 178, 318 }, { 115, 244 }, { 177, 392 } };
    ModernInventory inv;
    modern_inventory_state(&inv);
    bool single = !inv.target;
    if (y == -1) return thing_in(inv.target, x % 10, x / 10);
    for (int i = 0; i < 9; i++) {
        int ox = own[i][0] + (single ? 0 : 345);
        if ((single || inv.paperdoll) && abs(x - ox) < 2 && abs(y - own[i][1]) < 2) return thing_worn(HERO, i);
        if (!single && inv.target_paperdoll && abs(x - other[i][0]) < 2 && abs(y - other[i][1]) < 2) return thing_worn(inv.target, i);
    }
    if (x >= 368 && x < 688 && y >= 49) return thing_in(HERO, (x - 368) / 32, (y - 49) / 32);
    int top = inv.mode == INVEN_UI_MODE_BARTER || inv.rows == 12 ? 209 : 177;
    return !single && x >= 8 && x < 328 && y >= top ? thing_in(inv.target, (x - 8) / 32, (y - top) / 32 + inv.scroll) : 0;
}

int64_t inven_ui_drag_item_obj_get(void) { return has(DRAG) ? THINGS + opened[scene].thing : 0; }
int modern_inventory_silhouette(int slot) { return 241 + slot; }
ModernSaleStatus modern_inventory_sale_status(int64_t item)
{
    return has(POOR) && thing(item)->owner == HERO ? SALE_SHORT_ON_GOLD : SALE_UNFILTERED;
}

int modern_inventory_give_blocked(int64_t item)
{
    (void)item;
    return 0;
}

int modern_inventory_drop_reason(int64_t item)
{
    (void)item;
    return 0;
}

int modern_inventory_give_reason(int64_t item, int64_t to, int quantity)
{
    (void)item;
    (void)quantity;
    return to == CROWD ? ITEM_CANNOT_WRONG_WEARABLE_SIZE : 0;
}

ModernItemAction modern_inventory_item_action(int64_t item)
{
    (void)item;
    return ITEM_ACTION_EQUIP;
}

void modern_inventory_details(int64_t pc, int64_t object, int kind, ModernDetails* details)
{
    static const char* const weapon[] = { "%s: 10", "D:1-8(+3)  FT:1-4  MC:10  %s:5/7", "%s: 50%%", "%s: 80 stone", "80/80" };
    static const char* const armor[] = { "AC:15(+3)  DR:10(+2)  FR:5  ER:-10", "%s:15  Lorem ipsum: 12%%", "%s: 300 stone", "120/200" };
    static const char* const text[] = { "%s", "%s: 1 stone" };
    const Thing* it = kind ? NULL : thing(object);
    (void)pc;
    memset(details, 0, sizeof(*details));
    details->icon = 676;
    if (it) object_examine_display(object, HERO, details->lines[0], sizeof(details->lines[0]));
    else snprintf(details->lines[0], sizeof(details->lines[0]), "%s: 17", words(63, 14));
    SDL_strlcpy(details->title, details->lines[0], sizeof(details->title));
    bool armed = !it || it->type == OBJ_TYPE_WEAPON, dressed = it && it->type == OBJ_TYPE_ARMOR;
    const char* const* lines = armed ? weapon : dressed ? armor : text;
    int count = armed ? SDL_arraysize(weapon) : dressed ? SDL_arraysize(armor) : SDL_arraysize(text);
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wformat-nonliteral"
#pragma GCC diagnostic ignored "-Wformat-security"
    for (int i = 0; i < count; i++)
        snprintf(details->lines[1 + i], sizeof(details->lines[1 + i]), lines[i], armed || dressed || i ? words(250 + i, 10 + 11 * i % 26) : story);
#pragma GCC diagnostic pop
    details->count = 1 + count;
}

ModernRequirements modern_written_requirements(int64_t actor, int64_t object)
{
    const Thing* it = thing(object);
    (void)actor;
    if (!it || it->type != OBJ_TYPE_WRITTEN) return (ModernRequirements) { 0 };
    return (ModernRequirements) { 2, { { 0, 3, 1 }, { 1, 2, 4 } } };
}

void modern_quantity_state(int* value, int* maximum)
{
    *value = 5;
    *maximum = 12;
}

int modern_followers_get(int64_t* objects, int capacity)
{
    int count = SDL_min(opened[scene].party, capacity);
    for (int i = 0; i < count; i++) objects[i] = FRIEND + i;
    return count;
}

int64_t modern_party_selected(void) { return 0; }
Hotkey* modern_hotkey_get(int index)
{
    static Hotkey slots[10];
    if (index < 0 || index > 9 || index == 6) return NULL;
    slots[index] = (Hotkey) { .slot = index, .type = index % 3 ? HOTKEY_NONE : HOTKEY_ITEM, .count = index ? 2 : -1, .art_id = ITEM_ART + 11 };
    if (!(index % 3)) slots[index].item_obj.obj = THINGS;
    return &slots[index];
}

bool intgame_examine_portrait(int64_t pc, int64_t object, int* number)
{
    (void)pc;
    /* A chest, a safe, and a kind that nobody knows. */
    *number = object != CHEST ? 432 : has(LESSON) ? 900 : has(PAD) ? 834 : 435;
    return false;
}

TigVideoBuffer* intgame_pc_lens_source(void) { return NULL; }
void object_get_rect(int64_t object, unsigned int flags, TigRect* rect)
{
    (void)object;
    (void)flags;
    *rect = (TigRect) { 0, 0, 0, 0 };
}

bool critter_is_active(int64_t critter) { return critter != 0; }
bool critter_is_dead(int64_t critter) { return !critter; }
bool critter_can_command_familiar(int64_t critter) { return critter != 0; }
int64_t critter_pc_leader_get(int64_t critter) { return critter >= FRIEND && critter < THINGS ? HERO : 0; }
bool player_is_local_pc_obj(int64_t object) { return object == HERO; }
int critter_encumbrance_level_get(int64_t critter) { return critter == HERO ? 1 : ENCUMBRANCE_LEVEL_SIGNIFICANT; }

int stat_level_get(int64_t object, int stat)
{
    (void)object;
    return stat == STAT_CARRY_WEIGHT ? 9000 : stat == STAT_SPEED ? 16 : 8;
}

int item_total_weight(int64_t object) { return object == HERO ? 1123 : 8700; }
int item_total_attack(int64_t object) { return object == HERO ? 17 : 105; }
int item_total_defence(int64_t object) { return object == HERO ? 44 : 9; }
int item_gold_get(int64_t object) { return object == HERO ? 23345 : 1053; }
int item_ammo_quantity_get(int64_t object, int kind) { return object == HERO ? 10 * kind : 0; }
int item_weight(int64_t item, int64_t owner) { return (int)(item * 7 % 90) + (owner == HERO); }
int item_weapon_magic_speed(int64_t item, int64_t owner) { return (int)(item * 3 % 20) + (owner == HERO); }

int item_cost(int64_t item, int64_t seller, int64_t buyer, bool half)
{
    (void)seller;
    (void)buyer;
    (void)half;
    return item == THINGS + 20 ? 12520 : 17;
}

void item_inv_icon_size(int64_t item, int* width, int* height)
{
    *width = thing(item)->w;
    *height = thing(item)->h;
}

int item_inventory_location_get(int64_t item)
{
    const Thing* it = thing(item);
    return it->worn >= 0 ? FIRST_WEAR_INV_LOC + it->worn : it->row * 10 + it->col;
}

int item_location_get(int64_t item)
{
    const Thing* it = thing(item);
    return it->type == OBJ_TYPE_WEAPON ? FIRST_WEAR_INV_LOC + 4 : it->type == OBJ_TYPE_ARMOR ? FIRST_WEAR_INV_LOC + 6 : -1;
}

int64_t item_wield_get(int64_t object, int location) { return thing_worn(object, location - FIRST_WEAR_INV_LOC); }

bool item_parent(int64_t item, int64_t* owner)
{
    const Thing* it = thing(item);
    *owner = it ? it->owner : 0;
    return it != NULL;
}

int item_unsuited(int64_t item, int64_t critter)
{
    (void)critter;
    return thing(item) && thing(item)->trouble == SMALL_SIZE ? ITEM_CANNOT_WRONG_WEARABLE_SIZE : 0;
}

int item_weapon_known_min_strength(int64_t item, int64_t critter)
{
    (void)critter;
    return thing(item)->trouble == HEAVY_WEAPON ? 10 : 0;
}

bool modern_weapon_usable(int64_t actor, int64_t weapon)
{
    (void)actor;
    (void)weapon;
    return true;
}

unsigned int item_armor_size(int race)
{
    (void)race;
    return OARF_SIZE_LARGE;
}

/* As in item.c. */
bool item_is_identified(int64_t item)
{
    const Thing* it = thing(item);
    return !it || it->complexity <= 0 || (it->flags & OIF_IDENTIFIED) != 0;
}

int sub_462410(int64_t item, int* field)
{
    const Thing* it = thing(item);
    if (!it || !it->count) return -1;
    *field = FIELD_QUANTITY;
    return 1;
}

/* Every picture of the game that is asked for exists, without its pixels. */
static tig_art_id_t art_made(tig_art_id_t id, int w, int h)
{
    for (int i = 0; i < art_count; i++)
        if (arts[i].id == id) return id;
    art_store(id, picture("", w, h), w, h, false, 0);
    return id;
}

/* A thing that was painted anew, with twice the pixels. */
static tig_art_id_t art_painted(int w, int h)
{
    tig_art_id_t id = ITEM_ART + 500 + w * 10 + h;
    for (int i = 0; i < art_count; i++)
        if (arts[i].id == id) return id;
    w *= 64;
    h *= 64;
    art_png_bytes += (size_t)w * h * 4;
    art_store(id, picture("", w, h), w, h, true, 0);
    return id;
}

int obj_field_int32_get(int64_t object, int field)
{
    const Thing* it = thing(object);
    if (object >= PROTOTYPES) return art_made(ITEM_ART + 11, 32, 32);
    if (field == OBJ_F_TYPE) return it ? it->type : object == CHEST ? OBJ_TYPE_CONTAINER : object == HERO ? OBJ_TYPE_PC : OBJ_TYPE_NPC;
    if (field == FIELD_QUANTITY) return it->count;
    if (field == OBJ_F_ARMOR_FLAGS) return OARF_SIZE_SMALL;
    if (field == OBJ_F_ITEM_FLAGS) return it ? it->flags : 0;
    if (field == OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY) return it ? it->complexity : 0;
    if (field == OBJ_F_ITEM_INV_AID || field == OBJ_F_WEAPON_PAPER_DOLL_AID || field == OBJ_F_ARMOR_PAPER_DOLL_AID)
        return (object == THINGS + 20 || object == THINGS + 21) && has(MERCHANT) ? art_painted(it->w, it->h) : art_made(ITEM_ART + it->w * 10 + it->h, 32 * it->w, 32 * it->h);
    if (field == OBJ_F_CURRENT_AID) return art_made(ITEM_ART, 40, 90);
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

tig_art_id_t tig_art_id_rotation_set(tig_art_id_t id, int rotation)
{
    (void)rotation;
    return id;
}

/* ---- What check.py hooks into the drawing code ------------------------------ */

static void probe_piece(int piece, SDL_FRect rect)
{
    char kind = 'G';
    switch (piece) {
    case PIECE_BUTTON: case PIECE_BUTTON_ON: case PIECE_SORT: kind = 'P'; break;
    case PIECE_UP: case PIECE_DOWN: kind = 'A'; break;
    case PIECE_TRAY: case PIECE_CARD: case PIECE_WELL: case PIECE_COUNTER: case PIECE_SLOT: kind = 'T'; break;
    case PIECE_STRIP: kind = 'R'; break;
    case PIECE_LENS: kind = 'O'; break;
    case PIECE_MARK_GOLD: kind = 'V'; break;
    /* A case and its shadow, a board and the plate of a name hold controls, and draw none of them. */
    case PIECE_HALO: case PIECE_SMALL_BOARD: case PIECE_STEEL: case PIECE_NAME: kind = '-'; break;
    /* The corners for attack and defence are painted on the doll. */
    case PIECE_DOLL: kind = 'C'; break;
    }
    probe_face(rect, kind);
    if (piece == PIECE_TRAY) probe_lay(LAID_GROUND, 0, rect, (SDL_Color) { 0 });
}

/* Everything of a frame that lies in a field or on a figure, in the order in which it is drawn. */
static struct {
    int kind;
    int64_t item;
    SDL_FRect rect;
    SDL_Color color;
    bool cut;
    SDL_Rect clip;
} laid[400];
static int laid_count;

static void probe_lay(int kind, long long item, SDL_FRect rect, SDL_Color color)
{
    assert(laid_count < (int)SDL_arraysize(laid));
    laid[laid_count].kind = kind;
    laid[laid_count].item = item;
    laid[laid_count].rect = rect;
    laid[laid_count].cut = clip_on;
    laid[laid_count].clip = clip_rect;
    laid[laid_count++].color = color;
}

/* What is taken of the picture of a light lies where it was made for: its margin begins outside the cells. */
static void probe_aura(SDL_FRect from, SDL_FRect to, SDL_FRect place)
{
    assert(fabsf(from.x * AURA_STEP - AURA_MARGIN - to.x + place.x) < .01f && fabsf(from.y * AURA_STEP - AURA_MARGIN - to.y + place.y) < .01f);
    assert(fabsf(from.w * AURA_STEP - to.w) < .01f && fabsf(from.h * AURA_STEP - to.h) < .01f);
}

/* ---- The windows ------------------------------------------------------------ */

/* A lesson's box of two lines over the quick slots, where tutorial_draw_lesson() has it. */
static void lesson_draw(void)
{
    float width = game_sheet ? game_lesson_width(story, 24) : fminf(1050, canvas_w - 32), height = fmaxf(60, 2 * text_line_height() + 16);
    tutorial_note = (SDL_FRect) { (canvas_w - width) / 2, binding_dock.y - (game_sheet ? 4 : 8) - height, width, height };
    probe_face(tutorial_note, 'N');
    hud_panel(tutorial_note);
    menu_paragraph(story, (SDL_FRect) { tutorial_note.x + 12, tutorial_note.y + 8, width - 24, 2 * text_line_height() }, 0, GOLD);
}

/* The controller's tips are not under what lies over the window. */
static void tips_check(void)
{
    if (!game_sheet || !has(PAD)) return;
    bool above = game_tips_over || game_tips.y < inventory_rect.y;
    if (has(LESSON)) assert(above && game_tips.y + game_tips.h < tutorial_note.y);
    if (!item_menu_valid() || game_tips.w <= 0 || above) return;
    SDL_FRect box = item_menu_layout().box;
    assert(box.y + box.h <= game_tips.y || box.y < 8.5f);
}

/* Everything of a frame that belongs to the open window, in the game's order. */
static void window_draw(void)
{
    printf("R\n");
    laid_count = 0;
    button_count = 0;
    button_overflow_hint[0] = '\0';
    drawing_play_panel = true;
    draw_play_panels();
    draw_binding_bar();
    drawing_play_panel = false;
    if (has(LESSON)) lesson_draw();
    if (item_menu_valid()) draw_item_menu();
    else draw_quickslot_hint();
    pad_draw();
}

/* The middle of what the engine calls this thing: its cells, its place on the figure or its row. */
static bool window_point(int64_t object)
{
    const Thing* it = thing(object);
    for (int i = 0; it && i < panel_region_count; i++) {
        const PanelRegion* r = &panel_regions[i];
        float cell = r->rect.w / 10;
        if (r->w) {
            if ((r->x == 368) != (it->owner == HERO) || it->worn >= 0) continue;
            mouse_x = r->rect.x + (it->col + .5f) * cell;
            mouse_y = r->rect.y + (it->row + .5f) * cell;
            return true;
        }
        if (modern_inventory_at(r->x, r->y) != object) continue;
        mouse_x = r->rect.x + r->rect.w / 2;
        mouse_y = r->rect.y + r->rect.h / 2;
        return true;
    }
    return false;
}

static void window_show(void)
{
    static int controller;
    int64_t object = opened[scene].thing < 0 ? 0 : THINGS + opened[scene].thing;
    reset();
    world();
    memset(&gamepad, 0, sizeof(gamepad));
    memset(&inventory_details, 0, sizeof(inventory_details));
    inventory_detail_object = 0;
    inventory_detail_kind = inventory_detail_scroll = inventory_compare_scroll = 0;
    item_menu_close();
    tutorial_note = (SDL_FRect) { 0 };
    pad_focus_count = 0;
    pad_focus_index = -1;
    party_count = opened[scene].party;
    stock_first = 0;
    if (has(PAD)) {
        gamepad.active = gamepad.enabled = true;
        gamepad.device = (SDL_Gamepad*)&controller;
    }
    window_draw();
    if (object && !has(DRAG)) {
        assert(window_point(object));
        window_draw();
        assert(inventory_detail_object == object);
        for (int i = 0; i < pad_focus_count; i++)
            if (inside(pad_focus_nodes[i].rect, mouse_x, mouse_y)) pad_focus_index = i;
    } else if (has(DRAG)) {
        /* Over the picture of the first companion. */
        mouse_x = inventory_party.tiles[1].x + 20;
        mouse_y = inventory_party.tiles[1].y + 20;
    }
    if (has(MENU)) assert(has(PAD) ? item_menu_open_pad(object, true) : item_menu_open(object));
    if (has(SLOT)) {
        mouse_x = binding_slots[3].x + 10;
        mouse_y = binding_slots[3].y + 10;
    }
    if (!has(PAD | HOVER | DRAG | MENU)) mouse_x = mouse_y = -100;
    window_draw();
    tips_check();
    for (int i = 0; i < button_count; i++) probe_control(buttons[i].rect, buttons[i].enabled, "", buttons[i].action);
    for (int i = 0; i < panel_region_count; i++) {
        const PanelRegion* r = &panel_regions[i];
        probe_line('H', r->rect);
        printf("%d,%d,%d,%d\n", r->x, r->y, r->w, r->h);
    }
    item_menu_close();
}

static bool aura_is(SDL_Color color, int r, int g, int b, int a) { return color.r == r && color.g == g && color.b == b && color.a == a; }

/* B blue, R red, '-' none. There is one blue: another shade would give a curse away. */
static char aura_of_kind(int64_t object, int kind)
{
    char found = '-';
    for (int i = 0; i < laid_count; i++) {
        if (laid[i].kind != kind || laid[i].item != object) continue;
        found = found != '-' ? '?' : aura_is(laid[i].color, 38, 66, 112, 148) ? 'B' : aura_is(laid[i].color, 112, 20, 14, 153) ? 'R' : '?';
    }
    return found;
}

static char aura_of(int64_t object) { return aura_of_kind(object, LAID_AURA); }

/* What the light of this thing is, where it has one. */
static char aura_due(const Thing* it)
{
    /* Only magic can hide a curse. */
    bool known = it->complexity <= 0 || (it->flags & OIF_IDENTIFIED) != 0;
    return (it->flags & OIF_HEXED) != 0 && known ? 'R' : it->complexity > 0 ? 'B' : '-';
}

static bool laid_at(int number, int kind, float x, float y, float w, float h)
{
    const SDL_FRect r = number < laid_count ? laid[number].rect : (SDL_FRect) { 0 };
    return number < laid_count && laid[number].kind == kind && fabsf(r.x - x) < .1f && fabsf(r.y - y) < .1f && fabsf(r.w - w) < .1f && fabsf(r.h - h) < .1f;
}

/* Every card of a thing has, one upon the other, the brown ground of the fields in a frame of 80 by 94, the light
 * if one is due, which ends at the brass, the thing, and the sign of the game in the corner. Without the pictures
 * the light ends 3 units inside a frame of 77 by 92, and tests/test_inventory_item_fit.py looks at the rest. */
static void auras_cards_check(void)
{
    int64_t shown[2] = { inventory_detail_kind == 0 ? inventory_detail_object : 0, 0 };
    if (inventory_compare_rect.w > 0) shown[1] = item_wield_get(HERO, item_location_get(shown[0]));
    int lit = 0;
    for (int i = 0; i < 2; i++) {
        if (!shown[i]) continue;
        const SDL_FRect card = i ? inventory_compare_rect : inventory_detail_rect;
        const float x = card.x + (game_sheet ? 13.5f : 18), y = card.y + (game_sheet ? 11 : 15);
        assert(thing(shown[i]) && aura_of_kind(shown[i], LAID_CARD) == aura_due(thing(shown[i])));
        int k = 0;
        bool light = aura_due(thing(shown[i])) != '-';
        if (game_sheet) {
            while (k < laid_count && !laid_at(k, LAID_GROUND, x - 4, y - 4, 80, 94)) k++;
            assert(k < laid_count);
            k++;
        } else while (light && k < laid_count && (laid[k].kind != LAID_CARD || laid[k].item != shown[i])) k++;
        if (light) assert(laid_at(k, LAID_CARD, x, y, game_sheet ? 72 : 71, 86) && laid[k].item == shown[i]);
        lit += light;
        if (game_sheet) assert(laid_at(k + light, LAID_THING, x + 1, y + 1, 70, 84) && laid_at(k + light + 1, LAID_SIGN, x + 40, y + 54, 34, 34));
    }
    for (int i = 0; i < laid_count; i++) lit -= laid[i].kind == LAID_CARD;
    assert(!lit);
}

static bool aura_meets(int number, SDL_FRect rect)
{
    const SDL_FRect light = laid[number].rect;
    const SDL_Rect clip = laid[number].cut ? laid[number].clip : (SDL_Rect) { 0, 0, 0, 0 };
    if (clip.w && (rect.x >= clip.x + clip.w || rect.x + rect.w <= clip.x || rect.y >= clip.y + clip.h || rect.y + rect.h <= clip.y)) return false;
    return light.x - AURA_MARGIN < rect.x + rect.w && rect.x < light.x + light.w + AURA_MARGIN
        && light.y - AURA_MARGIN < rect.y + rect.h && rect.y < light.y + light.h + AURA_MARGIN;
}

/* A light lies under every thing that it reaches and under the light of the pointer, and every thing in a field
 * or on a figure has the one that it should have. Those in the list of a merchant have none. */
static void auras_check(void)
{
    ModernInventory inv;
    modern_inventory_state(&inv);
    for (int i = 0; i < laid_count; i++)
        for (int k = 0; laid[i].kind == LAID_AURA && k < i; k++) assert(laid[k].kind == LAID_AURA || laid[k].kind == LAID_GROUND || !aura_meets(i, laid[k].rect));
    for (int i = 0; i < SDL_arraysize(things); i++) {
        const Thing* it = &things[i];
        if (!it->w) continue;
        bool figure = it->owner == HERO ? !inv.target || inv.paperdoll : inv.target_paperdoll && !inv.merchant;
        bool field = it->owner == HERO ? !inv.target || !inv.paperdoll : !inv.merchant && !inv.target_paperdoll && it->row < inv.scroll + inv.rows && it->row + it->h > inv.scroll;
        bool seen = (it->worn >= 0 ? figure : field) && THINGS + i != inven_ui_drag_item_obj_get();
        char should = seen ? aura_due(it) : '-';
        if (aura_of(THINGS + i) != should) {
            fprintf(stderr, "%s: thing %d has the light %c instead of %c\n", opened[scene].name, i, aura_of(THINGS + i), should);
            abort();
        }
    }
    auras_cards_check();
}

/* Two cards at once. The card tells no more of a curse than the field does, and a light is made once. */
static void auras_cards_live_check(void)
{
    for (scene = 0; strcmp(opened[scene].name, "inventory-compare"); scene++) assert(scene + 1 < SDL_arraysize(opened));
    window_show();
    assert(inventory_detail_object == THINGS && inventory_compare_rect.w > 0 && aura_of_kind(THINGS, LAID_CARD) == 'B' && aura_of_kind(THINGS + 10, LAID_CARD) == 'B');
    int made = aura_count;
    static const struct { int complexity, flags; char light; } kinds[] = {
        { 40, OIF_HEXED, 'B' }, { 40, OIF_HEXED | OIF_IDENTIFIED, 'R' }, { 40, OIF_IDENTIFIED, 'B' }, { 0, OIF_IDENTIFIED, '-' }, { -40, OIF_IDENTIFIED, '-' },
        { 0, OIF_HEXED, 'R' }, { -40, OIF_HEXED, 'R' } };
    for (int i = 0; i < SDL_arraysize(kinds); i++) {
        enchant(0, kinds[i].complexity, kinds[i].flags);
        window_draw();
        auras_check();
        assert(aura_of_kind(THINGS, LAID_CARD) == kinds[i].light && aura_of(THINGS) == kinds[i].light && aura_of_kind(THINGS + 10, LAID_CARD) == 'B');
        assert(aura_count == made);
    }
}

/* What changes the lights of an open inventory, and what it costs. */
static void auras_live_check(void)
{
    scene = 0;
    item_auras_release();
    window_show();
    assert(aura_of(THINGS + 3) == 'B');
    /* The next frame after a curse is known shows it. Nothing is made again. */
    int made = aura_count;
    things[3].flags |= OIF_IDENTIFIED;
    window_draw();
    auras_check();
    assert(aura_of(THINGS + 3) == 'R' && made > 0 && aura_count == made);
    /* The pointer, or what it drags, over a blue and over a red one. */
    for (int number = 0; number < 3; number += 2) {
        assert(window_point(THINGS + number));
        window_draw();
        auras_check();
        int lit = 0;
        for (int i = 0; i < laid_count; i++) lit += laid[i].kind == LAID_LIGHT && inside(laid[i].rect, mouse_x, mouse_y);
        assert(lit == 1);
    }
    mouse_x = mouse_y = -100;
    /* A full bag of cursed and enchanted things. */
    memset(things, 0, sizeof(things));
    for (int i = 0; i < 60; i++) {
        put(i, HERO, OBJ_TYPE_GENERIC, 2, 1, i % 5 * 2, i / 5);
        enchant(i, 40, i % 2 ? OIF_HEXED | OIF_IDENTIFIED : 0);
    }
    made = aura_count;
    window_draw();
    auras_check();
    /* All have one picture: a light in the field, and one on the card of the thing that was last looked at. */
    assert(inventory_detail_object == THINGS + 2 && aura_count == made + 2);
}

/* A thing that is scrolled half out of sight has no light on the frame or on the words above, and all others have. */
static void auras_scrolled_check(void)
{
    for (scene = 0; strcmp(opened[scene].name, "chest-pad"); scene++) assert(scene + 1 < SDL_arraysize(opened));
    window_show();
    chest_scroll = 2;
    put(44, CHEST, OBJ_TYPE_GENERIC, 2, 2, 8, 3);
    put(45, CHEST, OBJ_TYPE_WEAPON, 1, 4, 3, 8);
    enchant(44, 40, 0);
    enchant(45, 40, 0);
    window_draw();
    auras_check();
    const PanelRegion* field = NULL;
    for (int i = 0; i < panel_region_count; i++)
        if (panel_regions[i].x == 8 && panel_regions[i].w == 320) field = &panel_regions[i];
    assert(field);
    int whole = 0, cut = 0;
    for (int i = 0; i < laid_count; i++) {
        if (laid[i].kind != LAID_AURA || laid[i].item < THINGS + 40) continue;
        const Thing* it = thing(laid[i].item);
        bool out = it->row < chest_scroll || it->row + it->h > chest_scroll + 8;
        assert(laid[i].cut == out);
        const SDL_Rect clip = laid[i].clip;
        assert(!out || (clip.x == (int)field->rect.x && clip.y == (int)field->rect.y && clip.w == (int)field->rect.w && clip.h == (int)field->rect.h));
        if (out) cut++;
        else whole++;
    }
    assert(whole == 1 && cut == 3 && !clip_on);
    chest_scroll = 0;
}

static bool aura_kept(int w)
{
    for (int i = 0; i < aura_count; i++)
        if (auras[i].w == w) return true;
    return false;
}

/* HD pictures switched on or off bring another outline, and the store drops what was not seen for longest. */
static void auras_store_check(void)
{
    scene = 0;
    item_auras_release();
    window_show();
    const tig_art_id_t id = obj_field_int32_get(THINGS + 3, OBJ_F_ITEM_INV_AID);
    int made = aura_count;
    bool former = art_get(id)->replacement;
    art_get(id)->replacement = !former;
    window_draw();
    assert(aura_count == made + 1);
    art_get(id)->replacement = former;
    window_draw();
    assert(aura_count == made + 1);
    item_auras_release();
    const int room = SDL_arraysize(auras);
    laid_count = 0;
    for (int i = 0; i < room; i++) item_aura(THINGS + 3, id, (SDL_FRect) { 0, 0, 40 + i, 90 }, 0);
    item_aura(THINGS + 3, id, (SDL_FRect) { 0, 0, 40, 90 }, 0);
    assert(aura_count == room && aura_kept(40) && aura_kept(41));
    item_aura(THINGS + 3, id, (SDL_FRect) { 0, 0, 40 + room, 90 }, 0);
    assert(aura_count == room && aura_kept(40) && !aura_kept(41) && aura_kept(40 + room));
}

static int aura_at(const Uint32* pixels, int w, float x, float y)
{
    return pixels[(int)((y + AURA_MARGIN) / AURA_STEP) * w + (int)((x + AURA_MARGIN) / AURA_STEP)] >> 24;
}

/* The picture of a light: wide around a blade, and to be seen around a thing that fills its cells. */
static void aura_picture_check(void)
{
    enum { ACROSS = 48, ALONG = 192, W = (ACROSS + 2 * AURA_MARGIN) / AURA_STEP, H = (ALONG + 2 * AURA_MARGIN) / AURA_STEP };
    static Uint8 art[ART_SHAPE * ART_SHAPE * 4], shape[ART_SHAPE * ART_SHAPE];
    static float cover[W * H], other[W * H];
    static Uint32 pixels[W * H];
    for (int full = 0; full < 2; full++) {
        for (int i = 0; i < ART_SHAPE * ART_SHAPE; i++) art[i * 4 + 3] = full || abs(2 * (i % ART_SHAPE) - ART_SHAPE + 1) < 10 ? 255 : 0;
        art_shape(shape, art, ART_SHAPE, ART_SHAPE);
        assert(shape[24 * ART_SHAPE + 24] == 255 && shape[0] == (full ? 255 : 0));
        aura_pixels(shape, ACROSS, ALONG, ACROSS, ALONG, W, H, cover, other, pixels);
        int middle = aura_at(pixels, W, 24, 96), beside = aura_at(pixels, W, 24 + 14, 96), side = aura_at(pixels, W, ACROSS + 2, 96);
        int neighbour = aura_at(pixels, W, ACROSS + 11, 96), below = aura_at(pixels, W, 24, ALONG + 2), end = aura_at(pixels, W, ACROSS + 14, ALONG + 14);
        assert(middle > 245 && beside > 200 && neighbour < 20 && end < 3 && below > 90);
        assert(full ? side > 90 : side < 110);
        for (int y = 0; y < H; y++)
            for (int x = 0; x < W; x++) assert(abs((int)(pixels[y * W + x] >> 24) - (int)(pixels[y * W + W - 1 - x] >> 24)) < 2);
    }
}

/* The lines of a card, as the game writes them. */
static void cards_check(void)
{
    card.used = card.pairs = 0;
    assert(card_figures("D:1-8(+3)  FT:1-4  MC:10  Minimum ST (free/occupied):5/7") && card.pairs == 4);
    assert(!strcmp(card.label[0], "D") && !strcmp(card.value[0], "1-8(+3)"));
    assert(!strcmp(card.label[3], "Minimum ST (free/occupied)") && !strcmp(card.value[3], "5/7"));
    assert(card_figures("Weight: 80 stone") && !strcmp(card.label[4], "Weight") && !strcmp(card.value[4], "80 stone"));
    assert(card_figures("Speed: 10") && card_figures("Magic power available: 50%") && card.pairs == 7 && !strcmp(card.value[6], "50%"));
    assert(card_figures("ER:-10\nTC:+5") && card.pairs == 9 && !strcmp(card.value[7], "-10") && !strcmp(card.label[8], "TC"));
    /* Anything else stays one sentence. */
    static const char* const sentences[] = { "", "A lamp: it needs a spring.", "Speed", ": 5", "[Alt]: 5", "Weight:", "80/80", "Use: 3 times a day, not more" };
    for (int i = 0; i < SDL_arraysize(sentences); i++) assert(!card_figures(sentences[i]) && card.pairs == 9);
    assert(card_percent("50%") == 50 && card_percent("0%") == 0);
    assert(card_percent("50") < 0 && card_percent("-5%") < 0 && card_percent("50% more") < 0 && card_percent("") < 0);
    assert(card_wear("80/80") == 100 && card_wear("0/40") == 0 && card_wear("120/200") == 60 && card_wear("50/40") == 100);
    assert(card_wear("5/0") < 0 && card_wear("5/7 ST") < 0 && card_wear("5") < 0);
    /* A card with more text than room keeps what fits, and its ends. */
    char* copy = NULL;
    for (int i = 0; i < (int)(sizeof(card.text) / sizeof(story)) + 3; i++) copy = card_copy(story);
    assert(card.used < sizeof(card.text) && copy >= card.text && copy < card.text + sizeof(card.text) && strlen(copy) < sizeof(story));
    card.used = card.pairs = card.count = card.lines = 0;
    for (int i = 0; i < CARD_ROWS + 5; i++) card_row(CARD_TEXT, 1);
    assert(card.count == CARD_ROWS);
    card.count = card.lines = 0;

    char tips[] = "Assign quick slot · LB/RB: scroll · LT/RT: filter";
    const char* parts[4];
    assert(pad_tip_parts(tips, parts, 4) == 3 && !strcmp(parts[0], "Assign quick slot") && !strcmp(parts[2], "LT/RT: filter"));
}

/* The world shows behind the window only where it covers the window of 2001. */
static void backdrop_check(void)
{
    int wide = screen_w;
    screen_w = 800;
    assert(!game_window_over_world());
    screen_w = 1920;
    assert(game_window_over_world() == (game_sheet != NULL));
    screen_w = wide;
}

/* Every sign stands for the kind that intgame_examine_portrait() means by its number, and no other number
 * has one. A kind may be missing: it has the sign of the game. */
static void signs_check(void)
{
    static const int kinds[SIGN_COUNT] = {
        [SIGN_CHEST] = 435, /* containericon.art */
        [SIGN_JUNK] = 832, /* cont_junk.art */
        [SIGN_BODY] = 833, /* cont_body.art */
        [SIGN_SAFE] = 834, /* cont_safe.art */
        [SIGN_BIN] = 835, /* cont_trash.art */
        [SIGN_PLANT] = 836,
        [SIGN_ALTAR_GOOD] = 837, /* cont_altar_good.art */
        [SIGN_ALTAR_NEUTRAL] = 838, /* cont_altar_neutral.art */
        [SIGN_ALTAR_EVIL] = 839, /* cont_altar_evil.art */
    };
    const SDL_FRect nowhere = { 0 };
    bool known[1000] = { 0 };
    for (int i = 0; i < SDL_arraysize(container_signs); i++) {
        const int number = container_signs[i].number;
        assert(number == kinds[container_signs[i].sign] && !known[number]);
        known[number] = true;
    }
    for (int number = 0; number < SDL_arraysize(known); number++)
        assert(container_sign(number, nowhere) == (game_signs_sheet && known[number]));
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
    inventory_rack = picture("", 1254, 1254);
    inventory_actions_texture = picture("", 2172, 724);
    pad_marks = picture("", 2016, 384);
    game_windows_load();
    for (int i = 0; i < KB_COUNT; i++) key_binding[i] = key_defaults[i];
    for (int i = 1; i < argc; i++) {
        if (sscanf(argv[i], "%dx%d:%d:%d", &screen_w, &screen_h, &text_scale, &button_scale) != 4) return 2;
        update_geometry();
        assert(fabsf(canvas_h - 900) < 1);
        if (i == 1) {
            cards_check();
            signs_check();
            aura_picture_check();
        }
        for (scene = 0; scene < SDL_arraysize(opened); scene++) {
            printf("W\t%s\t%s\t%.2f\t%.2f\n", opened[scene].name, argv[i], canvas_w, canvas_h);
            window_show();
            assert(!clip_on && zoom_x == 1 && zoom_y == 1);
            auras_check();
        }
        scene = 0;
        backdrop_check();
    }
    /* These frames are nobody else's business. */
    if (!freopen("/dev/null", "w", stdout)) return 3;
    auras_scrolled_check();
    auras_store_check();
    auras_cards_live_check();
    auras_live_check();
    item_auras_release();
    game_windows_release();
    assert(!aura_count && !game_sheet && !game_board && !game_signs_sheet && !drawing_game_window);
    return 0;
}
