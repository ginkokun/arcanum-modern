#include "ui/modern_map_dialog_frame.h"
#include "ui/modern_ui_images.h"
#include <stdio.h>

static bool check(const char* path, int w, int h, const unsigned char* png, size_t size)
{
    size_t length = 0;
    void* original = SDL_LoadFile(path, &length);
    bool matches = original && length == size && SDL_memcmp(original, png, size) == 0;
    SDL_free(original);
    SDL_Surface* built_in = modern_ui_image("missing-ui-image.png", w, h, png, size);
    SDL_Surface* custom = modern_ui_image(path, w, h, NULL, 0);
    bool ok = matches && built_in && custom && built_in->w == w && built_in->h == h;
    SDL_DestroySurface(built_in);
    SDL_DestroySurface(custom);
    return ok;
}

// The production map dialog draws on the window target with logical letterboxing.
// Seed alternating old-frame colors so a logical fill cannot hide a missed pixel.
static bool check_map_dialog_frame(int width, bool clipped)
{
    const int height = 1440;
    const float canvas_width = width / (height / 900.0f);
    SDL_Surface* surface = SDL_CreateSurface(width, height, SDL_PIXELFORMAT_RGBA32);
    SDL_Renderer* renderer = surface ? SDL_CreateSoftwareRenderer(surface) : NULL;
    SDL_Rect clip = { 8, 6, (int)canvas_width - 16, 888 };
    bool ok = renderer
        && SDL_SetRenderLogicalPresentation(renderer, (int)canvas_width, 900, SDL_LOGICAL_PRESENTATION_LETTERBOX)
        && SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_BLEND)
        && (!clipped || SDL_SetRenderClipRect(renderer, &clip));
    SDL_FRect logical;
    ok = ok && SDL_GetRenderLogicalPresentationRect(renderer, &logical);
    const SDL_FRect background = { 0, 0, canvas_width, 900 };
    const SDL_FRect artwork = { (canvas_width - 1600) / 2, 0, 1600, 900 };
    for (int frame = 0; ok && frame < 2; ++frame) {
        ok = SDL_SetRenderDrawColor(renderer, 0, 0, frame == 0 ? 125 : 255, SDL_ALPHA_OPAQUE)
            && SDL_RenderClear(renderer);
        modern_map_dialog_clear_frame(renderer);
        ok = ok && SDL_SetRenderDrawColor(renderer, 0, 0, 0, SDL_ALPHA_OPAQUE)
            && SDL_RenderFillRect(renderer, &background)
            && SDL_SetRenderDrawColor(renderer, 79, 51, 13, SDL_ALPHA_OPAQUE)
            && SDL_RenderFillRect(renderer, &artwork)
            && SDL_FlushRenderer(renderer)
            && SDL_LockSurface(surface);
        if (!ok) break;
        for (int y = 0; ok && y < height; ++y) {
            const Uint8* row = (const Uint8*)surface->pixels + y * surface->pitch;
            for (int x = 0; x < width; ++x) {
                const Uint8* pixel = row + 4 * x;
                bool black = pixel[0] == 0 && pixel[1] == 0 && pixel[2] == 0;
                bool art = pixel[0] == 79 && pixel[1] == 51 && pixel[2] == 13;
                if (pixel[3] != SDL_ALPHA_OPAQUE || (!black && !art)
                    || ((x == 0 || x == width - 1) && !black)
                    || ((x == width / 2 && y == height / 2) && !art)) {
                    fprintf(stderr, "Map startup %dx%d frame %d: unexpected pixel at %d,%d\n", width, height, frame, x, y);
                    ok = false;
                    break;
                }
            }
        }
        SDL_UnlockSurface(surface);
        SDL_FRect actual_logical;
        ok = ok && SDL_GetRenderLogicalPresentationRect(renderer, &actual_logical)
            && SDL_RectsEqualFloat(&logical, &actual_logical) && !SDL_GetRenderTarget(renderer);
        SDL_Rect actual_clip;
        if (ok && clipped) {
            ok = SDL_GetRenderClipRect(renderer, &actual_clip) && SDL_RectsEqual(&actual_clip, &clip);
        }
    }
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(surface);
    return ok;
}

int main(void)
{
    if (!check("game/modern-ui/character-panels.png", 1847, 851, modern_character_panels_png, modern_character_panels_png_size)
        || !check("game/modern-ui/character-sheet.png", 1774, 887, modern_character_sheet_png, modern_character_sheet_png_size)
        || !check("game/modern-ui/confirmation.png", 1472, 864, modern_confirmation_png, modern_confirmation_png_size)
        || !check("game/modern-ui/gamepad-buttons.png", 2016, 384, modern_gamepad_buttons_png, modern_gamepad_buttons_png_size)
        || !check("game/modern-ui/gamepad-wheel.png", 1536, 2048, modern_gamepad_wheel_png, modern_gamepad_wheel_png_size)
        || !check("game/modern-ui/inventory-actions.png", 2172, 724, modern_inventory_actions_png, modern_inventory_actions_png_size)
        || !check("game/modern-ui/inventory-rack.png", 1254, 1254, modern_inventory_rack_png, modern_inventory_rack_png_size)) {
        fprintf(stderr, "Interface artwork check failed: %s\n", SDL_GetError());
        return 1;
    }
    if (!check_map_dialog_frame(3440, false) || !check_map_dialog_frame(3441, false)
        || !check_map_dialog_frame(3440, true)) {
        fprintf(stderr, "Map startup framebuffer check failed: %s\n", SDL_GetError());
        return 1;
    }
    puts("PASS: stock PNG bytes, embedded decoding and external artwork; stable map startup gutters");
    return 0;
}
