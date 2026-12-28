/* One read-only snapshot per open town map. Unknown sectors never count as exits.
 * Bound memory and disk reads even for oversized custom town maps. */
typedef struct MapExitSector {
    int64_t id;
    bool used;
    ModernMapZone zone;
    uint32_t walkable[128];
} MapExitSector;

struct ModernMapExits {
    MapExitSector sectors[512];
    int count;
};

ModernMapExits* modern_map_exits_create(void)
{
    if (!wmap_ui_created || wmap_ui_mode != WMAP_UI_MODE_TOWN
        || map_current_map() != dword_66D87C || wmap_ui_tmi.scale <= 0
        || wmap_ui_townmap == TOWNMAP_NONE) return NULL;
    return calloc(1, sizeof(ModernMapExits));
}

static MapExitSector* map_exit_sector(ModernMapExits* exits, int64_t id)
{
    unsigned int at = (SECTOR_X(id) + SECTOR_Y(id) * 37) % SDL_arraysize(exits->sectors);
    MapExitSector* cell = &exits->sectors[at];
    while (cell->used && cell->id != id) {
        at = (at + 1) % SDL_arraysize(exits->sectors);
        cell = &exits->sectors[at];
    }
    return cell;
}

static ModernMapZone map_exit_location(ModernMapExits* exits, int64_t loc)
{
    if (!exits || !loc) return MAP_UNKNOWN;
    int64_t id = sector_id_from_loc(loc);
    MapExitSector* cell = map_exit_sector(exits, id);
    if (!cell->used) {
        if (exits->count >= 384) return MAP_UNKNOWN;
        exits->count++;
        cell->used = true;
        cell->id = id;
        int town;
        if (sector_travel_tiles(id, &town, cell->walkable))
            cell->zone = town == TOWNMAP_NONE ? MAP_EXIT : MAP_TOWN;
    }
    if (cell->zone != MAP_EXIT) return cell->zone;
    int tile = tile_id_from_loc(loc);
    return cell->walkable[tile / 32] & (1u << (tile % 32)) ? MAP_EXIT : MAP_UNKNOWN;
}

ModernMapZone modern_map_zone(ModernMapExits* exits, int x, int y)
{
    int64_t loc;
    if (!exits || x < 0 || y < 0 || x >= wmap_ui_mode_info[WMAP_UI_MODE_TOWN].map_width
        || y >= wmap_ui_mode_info[WMAP_UI_MODE_TOWN].map_height) return MAP_UNKNOWN;
    int64_t cx, cy;
    location_xy(wmap_ui_tmi.loc, &cx, &cy);
    if (!location_at(cx + (int64_t)(x / wmap_ui_tmi.scale) - wmap_ui_tmi.width / 2,
                     cy + (int64_t)(y / wmap_ui_tmi.scale) - wmap_ui_tmi.height / 2, &loc))
        return MAP_UNKNOWN;
    return map_exit_location(exits, loc);
}

bool modern_map_route_exits(ModernMapExits* exits)
{
    WmapRoute* route = &wmap_ui_routes[WMAP_ROUTE_TYPE_TOWN];
    /* Use the actual pathfinder endpoint, not its rounded map coordinates. */
    return route->length > 0 && map_exit_location(exits, route->waypoints[route->length-1].loc) == MAP_EXIT;
}

/* Project the shared edge of two sectors, rather than enlarging a raster line
 * at high zoom. location_xy returns the left of the 80px tile, not its pole. */
bool modern_map_exit_edge(ModernMapExits* exits, int* cursor, ModernMapEdge* edge)
{
    while (*cursor < (int)SDL_arraysize(exits->sectors) * 4) {
        int i = (*cursor)++;
        MapExitSector* cell = &exits->sectors[i / 4];
        if (cell->zone != MAP_EXIT) continue;
        int64_t x = SECTOR_X(cell->id), y = SECTOR_Y(cell->id);
        int dx = i % 4 == 0 ? -1 : i % 4 == 1 ? 1 : 0;
        int dy = i % 4 == 2 ? -1 : i % 4 == 3 ? 1 : 0;
        if (x + dx < 0 || y + dy < 0
            || map_exit_sector(exits, SECTOR_MAKE(x+dx, y+dy))->zone != MAP_TOWN) continue;
        int64_t cx, cy, sx, sy;
        location_xy(wmap_ui_tmi.loc, &cx, &cy);
        location_xy(LOCATION_MAKE((x + (dx > 0))*64, (y + (dy > 0))*64), &sx, &sy);
        float scale = wmap_ui_tmi.scale;
        edge->x = (sx + 40 - cx + wmap_ui_tmi.width / 2) * scale;
        edge->y = (sy - cy + wmap_ui_tmi.height / 2) * scale;
        edge->dx = (dx ? 40 : -40) * 64 * scale;
        edge->dy = 20 * 64 * scale;
        /* A bit per tile on the outside of the town boundary. */
        edge->open = 0;
        for (int n = 0; n < 64; n++) {
            int tile = dx ? TILE_MAKE(dx > 0 ? 63 : 0, n) : TILE_MAKE(n, dy > 0 ? 63 : 0);
            if (cell->walkable[tile / 32] & (1u << (tile % 32))) edge->open |= (uint64_t)1 << n;
        }
        if (edge->open) return true;
    }
    return false;
}
