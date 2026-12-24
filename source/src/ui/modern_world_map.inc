/* Optional sharper terrain for the travel map and the continent view. The game
 * still draws routes and marks; without a usable picture it draws everything. */
static SDL_Texture* world_map_texture;
static char world_map_path[TIG_MAX_PATH];
static float world_map_scale;

static void world_map_clear(void)
{
    SDL_DestroyTexture(world_map_texture);
    world_map_texture = NULL;
    world_map_path[0] = 0;
}

static bool world_map_ready(void)
{
    ModernTravelMap map;
    char name[TIG_MAX_PATH], path[TIG_MAX_PATH];
    const char* file = modern_map_world_name(&map);
    if (!file || map.width <= 0 || map.height <= 0) return false;
    int length = snprintf(name, sizeof(name), "%s-%s.bmp", gamelib_current_module_name_get(), file);
    if (length < 0 || length >= (int)sizeof(name)
        || !modern_media_path(MODERN_MEDIA_WORLD_MAP, name, 0, path, sizeof(path))) return false;
    if (!strcmp(path, world_map_path)) return world_map_texture != NULL;
    world_map_clear();
    SDL_strlcpy(world_map_path, path, sizeof(world_map_path)); /* One attempt for a bad file. */
    int width, height;
    unsigned char* pixels = portrait_image_load_bounded(path, &width, &height, 4096);
    /* Another shape would move every town away from its marker. */
    if (pixels && width >= map.width && (Sint64)width * map.height == (Sint64)height * map.width) {
        SDL_Surface* surface = SDL_CreateSurfaceFrom(width, height, SDL_PIXELFORMAT_RGBA32, pixels, width * 4);
        if (surface) world_map_texture = SDL_CreateTextureFromSurface(renderer, surface);
        SDL_DestroySurface(surface);
        world_map_scale = (float)width / map.width;
    }
    stbi_image_free(pixels);
    if (world_map_texture)
        SDL_SetTextureScaleMode(world_map_texture, SDL_SCALEMODE_LINEAR);
    else
        SDL_Log("HD world map: %s is not usable; showing the original", path);
    return world_map_texture != NULL;
}

/* `view` is in the original map's pixels. */
static void world_map_draw(SDL_FRect view, SDL_FRect dest)
{
    SDL_FRect source = { view.x * world_map_scale, view.y * world_map_scale,
        view.w * world_map_scale, view.h * world_map_scale };
    SDL_RenderTexture(renderer, world_map_texture, &source, &dest);
}
