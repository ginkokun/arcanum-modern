#include "game/modern_house.h"

/* WorldEd creates a disposable game tree, with no saves or external save
 * preference. The per-copy marker is independent of the legacy Slot mode. */
static struct {
    char module[100];
    int map, x, y, character, hour;
    bool active;
    int listing;
    bool automatic;
} worlded_request;

static bool worlded_read_preview(void)
{
    FILE* override = fopen("modern-ui/save-directory.txt", "rb");
    if (override) {
        fclose(override);
        return false;
    }
    FILE* marker = fopen(".worlded-playtest", "rb");
    if (!marker) return false;
    char data[192];
    size_t n = fread(data, 1, sizeof(data), marker);
    bool ok = feof(marker) && !ferror(marker);
    fclose(marker);
    if (!ok || n < 4 || n == sizeof(data) || memchr(data, 0, n)
        || data[0] != '2' || data[1] != '\n') return false;
    data[n] = 0;
    char* line = strchr(data + 2, '\n');
    if (!line || line == data + 2) return false;
    *line++ = 0;
    const char* name = data + 2;
    if (*name == '.' || strpbrk(name, "/\\:\r") || strlen(name) >= sizeof(worlded_request.module)) return false;
    strcpy(worlded_request.module, name);
    int* fields[] = { &worlded_request.map, &worlded_request.x, &worlded_request.y,
        &worlded_request.character, &worlded_request.hour };
    for (int i = 0; i < 5; i++) {
        size_t digits = strspn(line, "0123456789");
        if (!digits || digits > 6 || line[digits] != (i == 4 ? '\n' : ' ')) return false;
        *fields[i] = atoi(line);
        line += digits + 1;
    }
    return !*line && worlded_request.map > 0 && worlded_request.map <= 200
        && worlded_request.character >= 1 && worlded_request.character <= 8 && worlded_request.hour <= 23;
}

static bool worlded_enter_preview(void)
{
    script_preview_begin();
    FILE* refresh = fopen(".worlded-mobiles", "rb");
    if (refresh) {
        fclose(refresh);
        char* name;
        if (!map_get_name(worlded_request.map, &name) || !map_build_mobiles(name, true)) return false;
    }
    if (!map_open_in_game(worlded_request.map, false, false)) return false;
    int64_t width, height;
    location_limits_get(&width, &height);
    if (worlded_request.x >= width || worlded_request.y >= height) return false;

    PlayerCreateInfo pc;
    player_create_info_init(&pc);
    pc.loc = location_make(worlded_request.x, worlded_request.y);
    pc.basic_prototype = BP_GENERIC_PC + worlded_request.character;
    if (!player_obj_create_player(&pc)) return false;
    gamelib_begin_new_campaign();
    datetime_set_start_hour(worlded_request.hour);
    item_wield_best_all(pc.obj, OBJ_HANDLE_NULL);
    sub_5412D0();
    intgame_mode_set(INTGAME_MODE_MAIN);
    object_flags_unset(pc.obj, OF_OFF);
    location_origin_set(pc.loc);
    intgame_refresh_cursor();
    tig_mouse_show();
    worlded_request.listing = -1;
    FILE* purchase = fopen(".worlded-purchase", "rb");
    if (purchase) {
        int slot, mode;
        int fields = fscanf(purchase, "%2d %1d", &slot, &mode);
        fclose(purchase);
        if (fields != 2 || slot < 0 || slot >= 100 || mode < 0 || mode > 1) return false;
        worlded_request.listing = slot;
        worlded_request.automatic = mode != 0;
    }
    worlded_request.active = true;
    return true;
}

/* Return only the last position, including map transitions. Do not retain
 * a trail or write every frame. The editor ignores incomplete samples. */
static bool worlded_preview_tick(void)
{
    static Uint64 next;
    static int last_map;
    static int64_t last_loc;
    Uint64 now = SDL_GetTicks();
    if (now < next) return true;
    next = now + 200;
    script_preview_tick();
    int64_t pc = player_get_local_pc_obj();
    if (pc != OBJ_HANDLE_NULL) {
        if (worlded_request.listing >= 0) {
            static int waits;
            const char* result = modern_house_preview_trade(worlded_request.listing, worlded_request.automatic);
            if (!result && ++waits > 75) result = "seller did not appear";
            if (result && strcmp(result, "pending")) {
                FILE* receipt = fopen(".worlded-receipt", "wb");
                if (receipt) {
                    fprintf(receipt, "%s\n", result);
                    if (!fclose(receipt)) worlded_request.listing = -1;
                }
            }
        }
        int map = map_current_map();
        int64_t loc = obj_field_int64_get(pc, OBJ_F_LOCATION);
        if (map > 0 && (map != last_map || loc != last_loc)) {
            FILE* state = fopen(".worlded-position", "wb");
            if (state) {
                fprintf(state, "%d %d %d\n", map, (int)LOCATION_GET_X(loc), (int)LOCATION_GET_Y(loc));
                if (!fclose(state)) {
                    last_map = map;
                    last_loc = loc;
                }
            }
        }
    }
    FILE* stop = fopen(".worlded-stop", "rb");
    if (!stop) return true;
    fclose(stop);
    return false;
}
