/* A map preview must not load gameplay sectors, run scripts or evict dirty data.
 * Read just the SEC prefix through the blocking mask. See sector_load_game_source
 * and mapgen_sector_from_bytes for the on-disk layout. */
static bool travel_read_sector(TigFile* file, int* town, SectorTileList* tiles, SectorBlockList* blocks)
{
    uint32_t lights, roof, version, scripts;
    if (tig_file_fread(&lights, 4, 1, file) != 1 || lights > INT32_MAX / 48
        || (lights && tig_file_fseek(file, (int)lights * 48, SEEK_CUR) != 0)
        || !sector_tile_list_load(tiles, file)
        || tig_file_fread(&roof, 4, 1, file) != 1
        || (!roof && tig_file_fseek(file, 256 * 4, SEEK_CUR) != 0)
        || tig_file_fread(&version, 4, 1, file) != 1
        || version < 0xAA0000 || version > 0xAA0004) return false;

    *town = TOWNMAP_NONE;
    if (version < 0xAA0003) return true;
    if (tig_file_fread(&scripts, 4, 1, file) != 1 || scripts > (INT32_MAX - 12) / 24
        || tig_file_fseek(file, (int)scripts * 24 + 12, SEEK_CUR) != 0
        || tig_file_fread(town, 4, 1, file) != 1) return false;
    return *town != TOWNMAP_NONE || version < 0xAA0004
        || (tig_file_fseek(file, 8 + sizeof(SectorSoundList), SEEK_CUR) == 0
            && sector_block_list_load(blocks, file));
}

static bool travel_read_base(int64_t id, int* town, SectorTileList* tiles, SectorBlockList* blocks)
{
    char path[TIG_MAX_PATH];
    /* Do not present an unverified base tile as an exit when the save overrides it. */
    if (snprintf(path, sizeof(path), "%s\\%llu.dif", sector_save_path, (unsigned long long)id) >= TIG_MAX_PATH) return false;
    if (tig_file_exists(path, NULL)) {
        TigFile* dif = tig_file_fopen(path, "rb");
        if (!dif) return false;
        DifferenceFileFlags flags;
        bool ok = tig_file_fread(&flags, sizeof(flags), 1, dif) == 1
            && !(flags & (DIF_HAVE_TOWNMAP | DIF_HAVE_TILE_LIST | DIF_HAVE_BLOCK_LIST));
        tig_file_fclose(dif);
        if (!ok) return false;
    }
    if (snprintf(path, sizeof(path), "%s\\%llu.sec", sector_base_path, (unsigned long long)id) >= TIG_MAX_PATH) return false;
    if (!tig_file_exists(path, NULL)) terrain_sector_path(id, path);
    TigFile* file = tig_file_fopen(path, "rb");
    if (!file) return false;
    bool ok = travel_read_sector(file, town, tiles, blocks);
    tig_file_fclose(file);
    return ok;
}

bool sector_travel_tiles(int64_t id, int* town, uint32_t walkable[128])
{
    if (SECTOR_X(id) >= sector_limit_x || SECTOR_Y(id) >= sector_limit_y
        || !sector_check_demo_limits(id) || sector_is_blocked(id)) return false;

    int index;
    SectorTileList base_tiles;
    SectorBlockList base_blocks = { 0 };
    const SectorTileList* tiles = &base_tiles;
    const SectorBlockList* blocks = &base_blocks;
    if (sector_cache_find_by_id(id, &index)) {
        const Sector* live = &sector_cache_entries[sector_cache_indexes[index]].sector;
        if (live->flags & SECTOR_IS_NEW) return false;
        *town = live->townmap_info;
        tiles = &live->tiles;
        blocks = &live->blocks;
    } else if (!travel_read_base(id, town, &base_tiles, &base_blocks)) {
        return false;
    }

    memset(walkable, 0, 128 * sizeof(*walkable));
    if (*town != TOWNMAP_NONE) return true;
    for (int i = 0; i < 4096; ++i) {
        uint32_t bit = 1u << (i % 32);
        tig_art_id_t art = tiles->art_ids[i];
        if ((blocks->mask[i / 32] & bit) || art == TIG_ART_ID_INVALID) continue;
        if (tig_art_type(art) == TIG_ART_TYPE_FACADE
                ? tig_art_facade_id_walkable_get(art)
                : tig_art_type(art) == TIG_ART_TYPE_TILE && !a_name_tile_is_blocking(art)
                    && !a_name_tile_is_sinkable(art) && a_name_tile_sound(art) != TILE_SOUND_WATER) {
            walkable[i / 32] |= bit;
        }
    }
    return true;
}
