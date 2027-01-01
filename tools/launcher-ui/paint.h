/* How the window is painted: letters, the pictures of the game's menu, wells and keys.
 * Places are in units of the canvas. What does not move is calculated once for the present
 * size of the window, one texel for each pixel, so that it looks the same with every driver. */
#define MENU_TURN 6.283185307179586

static SDL_Renderer* renderer;
static int canvas_w, canvas_h;
static float density = 1; // Pixels in one unit of the canvas.
/* The canvas can begin between two pixels when it does not fill its window. */
static SDL_FPoint grid;

static float snap(float v) { return SDL_floorf(v * density + .5f) / density; }
static int to_pixels(float v) { return (int)SDL_floorf(v * density + .5f); }
static SDL_FRect snapped(SDL_FRect r)
{
    float x = snap(r.x), y = snap(r.y);
    return (SDL_FRect){x, y, SDL_max(snap(r.x + r.w) - x, 1 / density), SDL_max(snap(r.y + r.h) - y, 1 / density)};
}
static SDL_FRect on_grid(SDL_FRect r) { return (SDL_FRect){r.x + grid.x, r.y + grid.y, r.w, r.h}; }
static bool inside(SDL_FRect r, float x, float y) { return x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h; }
static SDL_Color color(Uint32 rgb) { return (SDL_Color){(Uint8)(rgb >> 16), (Uint8)(rgb >> 8), (Uint8)rgb, 255}; }
static void clip_to(SDL_FRect r)
{
    SDL_Rect whole = {(int)SDL_floorf(r.x), (int)SDL_floorf(r.y), 0, 0};
    whole.w = (int)SDL_ceilf(r.x + r.w) - whole.x;
    whole.h = (int)SDL_ceilf(r.y + r.h) - whole.y;
    SDL_SetRenderClipRect(renderer, &whole);
}
static void fill(SDL_FRect r, SDL_Color c)
{
    r = on_grid(snapped(r));
    SDL_SetRenderDrawColor(renderer, c.r, c.g, c.b, c.a);
    SDL_RenderFillRect(renderer, &r);
}
static void frame(SDL_FRect r, float thick, SDL_Color c)
{
    fill((SDL_FRect){r.x, r.y, r.w, thick}, c);
    fill((SDL_FRect){r.x, r.y + r.h - thick, r.w, thick}, c);
    fill((SDL_FRect){r.x, r.y + thick, thick, r.h - 2 * thick}, c);
    fill((SDL_FRect){r.x + r.w - thick, r.y + thick, thick, r.h - 2 * thick}, c);
}

typedef struct Stop { float at; Uint32 rgba; } Stop;
/* Bands of colour from left to right, or from top to bottom. */
static void ramp(SDL_FRect r, bool down, const Stop* stops, int count)
{
    r = on_grid(snapped(r));
    for (int i = 0; i + 1 < count; ++i) {
        SDL_Vertex v[4];
        for (int n = 0; n < 4; ++n) {
            const Stop* s = &stops[i + ((down ? n / 2 : n % 2) != 0)];
            float along = n % 2 ? 1.f : 0.f, across = n / 2 ? 1.f : 0.f;
            v[n].position.x = r.x + r.w * (down ? along : s->at);
            v[n].position.y = r.y + r.h * (down ? s->at : across);
            v[n].color = (SDL_FColor){(s->rgba >> 24) / 255.f, (s->rgba >> 16 & 255) / 255.f,
                (s->rgba >> 8 & 255) / 255.f, (s->rgba & 255) / 255.f};
            v[n].tex_coord = (SDL_FPoint){0, 0};
        }
        const int order[] = {0, 1, 2, 1, 3, 2};
        SDL_RenderGeometry(renderer, NULL, v, 4, order, 6);
    }
}

/* ---- Letters ---- */
enum Face { BOOK, HEADING, FACE_COUNT };
static struct { unsigned char* bytes; stbtt_fontinfo info; } faces[FACE_COUNT];

enum { ATLAS_SIDE = 2048, GLYPH_SLOTS = 4096 };
typedef struct Glyph { Uint32 code, key; short x, y, w, h, left, top; } Glyph;
static SDL_Texture* atlas;
static Glyph glyphs[GLYPH_SLOTS];
static int glyph_count, shelf_x, shelf_y, shelf_height;
/* Letters below the first line lose strength until the second. */
static float fade_from, fade_to;
/* How much of the colour is left at this height. */
static float fading(float y) { return fade_to > 0 ? SDL_clamp((fade_to - y) / (fade_to - fade_from), 0.f, 1.f) : 1; }

static void forget_glyphs(void)
{
    SDL_memset(glyphs, 0, sizeof(glyphs));
    glyph_count = shelf_x = shelf_y = shelf_height = 0;
}

static Uint64 big_endian(const unsigned char* p) { return (Uint64)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
/* stb_truetype trusts a font: each of its tables has to lie inside the file. */
static bool is_font(const unsigned char* data, size_t size)
{
    size_t tables = size < 12 ? 0 : (size_t)(data[4] << 8 | data[5]);
    if (!tables || 12 + 16 * tables > size) return false;
    for (const unsigned char* table = data + 12; tables-- > 0; table += 16)
        if (big_endian(table + 8) + big_endian(table + 12) > size) return false;
    return true;
}

static void load_face(enum Face face, const char* path)
{
    size_t size;
    faces[face].bytes = SDL_LoadFile(path, &size);
    if (faces[face].bytes && (!is_font(faces[face].bytes, size) || !stbtt_InitFont(&faces[face].info, faces[face].bytes, 0))) {
        SDL_free(faces[face].bytes);
        faces[face].bytes = NULL;
    }
}

static unsigned codepoint(const char** text)
{
    const char* start = *text;
    unsigned c = SDL_StepUTF8(text, NULL);
    if (*text == start) ++*text; // Never stay in place.
    return c;
}

/* A font may lack an arrow or a typographic quote, but never its plain relative. */
static int find_glyph(enum Face* face, unsigned c)
{
    for (int plain = 0; plain < 3; ++plain) {
        for (int i = 0; i < 2; ++i) {
            enum Face f = i ? BOOK : *face;
            int index = faces[f].bytes ? stbtt_FindGlyphIndex(&faces[f].info, (int)c) : 0;
            if (index) {
                *face = f;
                return index;
            }
        }
        switch (plain ? 0 : c) {
        case 0x2192: case 0x203a: c = '>'; break;
        case 0x201c: case 0x201d: c = '"'; break;
        case 0x2018: case 0x2019: c = '\''; break;
        case 0x2010: case 0x2011: case 0x2013: case 0x2014: case 0x2022: c = '-'; break;
        default: c = '?';
        }
    }
    return 0;
}

static const Glyph* glyph(enum Face face, int index, float size, int phase)
{
    Uint32 key = ((Uint32)(size * 16 + .5f) << 3 | (Uint32)phase << 1 | (Uint32)face) + 1;
    Uint32 slot = ((Uint32)index * 2654435761u ^ key * 40503u) % GLYPH_SLOTS;
    for (; glyphs[slot].key; slot = (slot + 1) % GLYPH_SLOTS)
        if (glyphs[slot].key == key && glyphs[slot].code == (Uint32)index) return &glyphs[slot];
    const stbtt_fontinfo* info = &faces[face].info;
    float scale = stbtt_ScaleForMappingEmToPixels(info, size);
    int x0, y0, x1, y1;
    stbtt_GetGlyphBitmapBoxSubpixel(info, index, scale, scale, phase / 4.f, 0, &x0, &y0, &x1, &y1);
    int w = x1 - x0, h = y1 - y0;
    if (w < 0 || h < 0 || w + 2 > 512 || h + 2 > 512) return NULL;
    if (shelf_x + w + 2 > ATLAS_SIDE) {
        shelf_y += shelf_height;
        shelf_x = shelf_height = 0;
    }
    if (shelf_y + h + 2 > ATLAS_SIDE || glyph_count >= GLYPH_SLOTS * 3 / 4) {
        forget_glyphs();
        slot = ((Uint32)index * 2654435761u ^ key * 40503u) % GLYPH_SLOTS;
    }
    if (!atlas) {
        atlas = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, ATLAS_SIDE, ATLAS_SIDE);
        if (!atlas) return NULL;
        SDL_SetTextureBlendMode(atlas, SDL_BLENDMODE_BLEND);
    }
    Glyph* g = &glyphs[slot];
    *g = (Glyph){(Uint32)index, key, (short)(shelf_x + 1), (short)(shelf_y + 1), (short)w, (short)h, (short)x0, (short)y0};
    ++glyph_count;
    if (w && h) {
        SDL_Rect tile = {shelf_x, shelf_y, w + 2, h + 2};
        unsigned char* mask = SDL_calloc((size_t)tile.w * tile.h, 5);
        if (!mask) return NULL;
        unsigned char* rgba = mask + tile.w * tile.h;
        stbtt_MakeGlyphBitmapSubpixel(info, mask + tile.w + 1, w, h, tile.w, scale, scale, phase / 4.f, 0, index);
        for (int i = 0; i < tile.w * tile.h; ++i) {
            rgba[4 * i] = rgba[4 * i + 1] = rgba[4 * i + 2] = 255;
            rgba[4 * i + 3] = mask[i];
        }
        SDL_UpdateTexture(atlas, &tile, rgba, 4 * tile.w);
        SDL_free(mask);
        shelf_x += tile.w;
        shelf_height = SDL_max(shelf_height, tile.h);
    }
    return g;
}

/* Looking up a pair walks through the tables of the font. */
static float kerning(enum Face face, int left, int right)
{
    static struct { Uint32 pair; int value; } known[4096];
    Uint32 pair = ((Uint32)left << 16 | (Uint32)right) * 2 + (Uint32)face + 1;
    Uint32 slot = pair * 2654435761u >> 20;
    if (known[slot].pair != pair) {
        known[slot].pair = pair;
        known[slot].value = stbtt_GetGlyphKernAdvance(&faces[face].info, left, right);
    }
    return (float)known[slot].value;
}

typedef struct Pen {
    enum Face face;
    float size, spacing, slant;
    SDL_Color color;
    enum Face last_face;
    int last; // The letter before, for the distance to the next.
} Pen;

/* Draws one letter if a baseline is given, and returns how far the pen moves. */
static float put_letter(Pen* pen, unsigned c, float x, const float* baseline)
{
    enum Face face = pen->face;
    int index = find_glyph(&face, c);
    const stbtt_fontinfo* info = &faces[face].info;
    float em = stbtt_ScaleForMappingEmToPixels(info, pen->size);
    int advance, bearing;
    stbtt_GetGlyphHMetrics(info, index, &advance, &bearing);
    float kern = pen->last && pen->last_face == face ? kerning(face, pen->last, index) * em : 0;
    pen->last = index;
    pen->last_face = face;
    if (baseline && c != ' ' && c != '\t' && c != 0xa0) {
        int quarters = (int)SDL_floorf((x + kern) * density * 4 + .5f);
        const Glyph* g = glyph(face, index, pen->size * density, c >= 0x2e80 ? 0 : quarters & 3);
        if (g && g->w && g->h) {
            SDL_FRect src = {g->x, g->y, g->w, g->h};
            SDL_FRect dst = on_grid((SDL_FRect){((quarters >> 2) + g->left) / density,
                (to_pixels(*baseline) + g->top) / density, g->w / density, g->h / density});
            if (fade_to > 0 && dst.y + dst.h > fade_from) {
                // Full colour down to the line where the fading begins.
                const float rows[] = {dst.y, SDL_max(dst.y, fade_from), dst.y + dst.h};
                SDL_Vertex v[6];
                for (int n = 0; n < 6; ++n) {
                    int right = n % 2;
                    float y = rows[n / 2];
                    v[n].position = (SDL_FPoint){dst.x + right * dst.w, y};
                    v[n].color = (SDL_FColor){pen->color.r / 255.f, pen->color.g / 255.f, pen->color.b / 255.f, fading(y)};
                    v[n].tex_coord = (SDL_FPoint){(src.x + right * src.w) / ATLAS_SIDE, (src.y + (y - dst.y) / dst.h * src.h) / ATLAS_SIDE};
                }
                const int order[] = {0, 1, 2, 1, 3, 2, 2, 3, 4, 3, 5, 4};
                SDL_SetTextureColorMod(atlas, 255, 255, 255);
                SDL_SetTextureAlphaMod(atlas, 255);
                SDL_RenderGeometry(renderer, atlas, v, 6, order, 12);
            } else {
                SDL_SetTextureColorMod(atlas, pen->color.r, pen->color.g, pen->color.b);
                SDL_SetTextureAlphaMod(atlas, pen->color.a);
                if (pen->slant != 0) {
                    float base = to_pixels(*baseline) / density + grid.y, lean = pen->slant;
                    SDL_FPoint origin = {dst.x + (base - dst.y) * lean, dst.y}, right = {origin.x + dst.w, dst.y};
                    SDL_FPoint down = {origin.x - dst.h * lean, dst.y + dst.h};
                    SDL_RenderTextureAffine(renderer, atlas, &src, &origin, &right, &down);
                } else SDL_RenderTexture(renderer, atlas, &src, &dst);
            }
        }
    }
    return kern + advance * em * (c == '\t' ? 4 : 1) + pen->spacing;
}

/* Up to the end of the line. */
static float put_text(Pen pen, const char* text, float x, const float* baseline)
{
    float start = x;
    while (*text && *text != '\n') x += put_letter(&pen, codepoint(&text), x, baseline);
    return x - start;
}
static float text_width(enum Face face, float size, const char* text)
{
    return put_text((Pen){.face = face, .size = size}, text, 0, NULL);
}
/* Capitals and small letters together look centred on this line. */
static float baseline_in(SDL_FRect r, float size) { return r.y + r.h / 2 + .388f * size - .2f; }
/* A size at which the whole text stays in its room. */
static float fitted(enum Face face, float size, const char* text, float room)
{
    float w = text_width(face, size, text);
    return w > room && room > 0 ? size * room / w : size;
}

enum Align { LEFT, CENTER, RIGHT };
static void text_in(SDL_FRect r, enum Face face, float size, const char* text, SDL_Color c, enum Align align)
{
    size = fitted(face, size, text, r.w);
    float space = r.w - text_width(face, size, text), baseline = baseline_in(r, size);
    put_text((Pen){.face = face, .size = size, .color = c}, text, r.x + space * (align == LEFT ? 0 : align == CENTER ? .5f : 1), &baseline);
}

/* Cuts a name between letters and marks the cut. */
static void shorten(char* text, size_t capacity, float size, float room)
{
    static const char ellipsis[] = "…";
    if (text_width(BOOK, size, text) <= room) return;
    Pen pen = {.face = BOOK, .size = size};
    float x = text_width(BOOK, size, ellipsis);
    const char* end = text;
    while (*end) {
        const char* next = end;
        x += put_letter(&pen, codepoint(&next), x, NULL);
        if (x > room || (size_t)(next - text) + sizeof(ellipsis) > capacity) break;
        end = next;
    }
    memcpy(text + (end - text), ellipsis, sizeof(ellipsis));
}

/* ---- Pictures in memory. Colours are already multiplied by their alpha. ---- */
typedef struct Picture {
    unsigned char* rgba;
    int w, h;
    float unit; // A replaced picture can have more or fewer texels than the one that was measured here.
} Picture;

static Picture blank(int w, int h)
{
    Picture p = {w > 0 && h > 0 && w <= 16384 && h <= 16384 ? SDL_calloc((size_t)w * h, 4) : NULL, w, h, 1};
    return p;
}
static void drop(Picture* p)
{
    SDL_free(p->rgba);
    p->rgba = NULL;
}

static Picture read_picture(const unsigned char* png, size_t size)
{
    Picture p = {0};
    int channels;
    unsigned char* rgba = png && size <= SDL_MAX_SINT32 ? stbi_load_from_memory(png, (int)size, &p.w, &p.h, &channels, 4) : NULL;
    if (!rgba) return p;
    Picture copy = blank(p.w, p.h);
    if (copy.rgba) {
        for (size_t i = 0, n = (size_t)p.w * p.h * 4; i < n; i += 4) {
            int alpha = rgba[i + 3];
            for (int c = 0; c < 3; ++c) copy.rgba[i + c] = (Uint8)((rgba[i + c] * alpha + 127) / 255);
            copy.rgba[i + 3] = (Uint8)alpha;
        }
    }
    stbi_image_free(rgba);
    return copy;
}

enum Mix { OVER, UNDER, ADD };
static void mix(unsigned char* to, const float* from, float strength, enum Mix how)
{
    for (int c = 0; c < 4; ++c) {
        float keep = 1, add = strength;
        if (how == OVER) keep = 1 - from[3] * strength / 255;
        else if (how == UNDER) add *= 1 - to[3] / 255.f;
        if (how == ADD && c == 3) continue;
        float v = to[c] * keep + from[c] * add + .5f;
        to[c] = (Uint8)SDL_clamp(v, 0.f, 255.f);
    }
}

/* For every pixel of a line: which texels it covers, and how much of each. */
typedef struct Span { int first, count; } Span;
static float* spans(Span* span, int pixels, float from, float size, int limit, bool mirrored, int* stride)
{
    float step = size / pixels, half = SDL_max(step, 1.f) / 2;
    *stride = (int)SDL_ceilf(2 * half) + 1;
    float* weights = SDL_calloc((size_t)pixels * *stride, sizeof(float));
    if (!weights) return NULL;
    for (int i = 0; i < pixels; ++i) {
        float middle = (i + .5f) * step, low, high, total = 0;
        middle = from + (mirrored ? size - middle : middle);
        low = middle - half;
        high = middle + half;
        span[i].first = (int)SDL_floorf(low);
        span[i].count = SDL_min((int)SDL_ceilf(high) - span[i].first, *stride);
        for (int n = 0; n < span[i].count; ++n) {
            float w = SDL_min(high, span[i].first + n + 1.f) - SDL_max(low, (float)(span[i].first + n));
            weights[i * *stride + n] = SDL_max(w, 0.f);
            total += weights[i * *stride + n];
        }
        for (int n = 0; n < span[i].count; ++n) weights[i * *stride + n] /= total;
        // Beyond the edge the last texel goes on.
        for (; span[i].first < 0 && span[i].count > 1; ++span[i].first, --span[i].count) {
            weights[i * *stride + 1] += weights[i * *stride];
            memmove(&weights[i * *stride], &weights[i * *stride + 1], sizeof(float) * (size_t)(span[i].count - 1));
        }
        for (; span[i].first + span[i].count > limit && span[i].count > 1; --span[i].count)
            weights[i * *stride + span[i].count - 2] += weights[i * *stride + span[i].count - 1];
        span[i].first = SDL_clamp(span[i].first, 0, limit - 1);
    }
    return weights;
}

/* A part of a picture, averaged over the texels that each pixel covers. */
static void paste(Picture* to, const Picture* from, SDL_FRect src, SDL_Rect dst, bool mirrored, float soft, float strength, enum Mix how)
{
    if (!to->rgba || !from->rgba || dst.w <= 0 || dst.h <= 0) return;
    src = (SDL_FRect){src.x * from->unit, src.y * from->unit, src.w * from->unit, src.h * from->unit};
    Span *across = SDL_malloc(sizeof(Span) * (size_t)dst.w), *down = SDL_malloc(sizeof(Span) * (size_t)dst.h);
    float* line = SDL_malloc(sizeof(float) * 4 * (size_t)from->w);
    int stride_x = 1, stride_y = 1;
    float* weight_x = across ? spans(across, dst.w, src.x, src.w, from->w, mirrored, &stride_x) : NULL;
    float* weight_y = down ? spans(down, dst.h, src.y, src.h, from->h, false, &stride_y) : NULL;
    if (weight_x && weight_y && line) {
        int left = SDL_max(0, -dst.x), right = SDL_min(dst.w, to->w - dst.x);
        int first = from->w, last = 0;
        for (int x = left; x < right; ++x) {
            first = SDL_min(first, across[x].first);
            last = SDL_max(last, across[x].first + across[x].count);
        }
        for (int y = SDL_max(0, -dst.y); y < SDL_min(dst.h, to->h - dst.y); ++y) {
            for (int i = first * 4; i < last * 4; ++i) line[i] = 0;
            for (int n = 0; n < down[y].count; ++n) {
                const unsigned char* row = from->rgba + (size_t)(down[y].first + n) * from->w * 4;
                float w = weight_y[y * stride_y + n];
                for (int i = first * 4; i < last * 4; ++i) line[i] += row[i] * w;
            }
            float edge_y = soft > 0 ? SDL_min(1.f, SDL_min(y + .5f, dst.h - y - .5f) / soft) : 1;
            unsigned char* out = to->rgba + ((size_t)(dst.y + y) * to->w + dst.x + left) * 4;
            for (int x = left; x < right; ++x, out += 4) {
                float sum[4] = {0};
                const float* w = weight_x + x * stride_x;
                for (int n = 0; n < across[x].count; ++n)
                    for (int c = 0; c < 4; ++c) sum[c] += line[(across[x].first + n) * 4 + c] * w[n];
                float edge = soft > 0 ? SDL_min(1.f, SDL_min(x + .5f, dst.w - x - .5f) / soft) * edge_y : 1;
                mix(out, sum, strength * edge, how);
            }
        }
    }
    SDL_free(across);
    SDL_free(down);
    SDL_free(line);
    SDL_free(weight_x);
    SDL_free(weight_y);
}

/* A picture of other proportions would be cut in wrong places. */
static void measure(Picture* p, int w, int h)
{
    p->unit = (float)p->w / w;
    if (SDL_fabsf(p->h - h * p->unit) > 1) drop(p);
}

/* The picture is used up. */
static SDL_Texture* to_texture(Picture* p)
{
    SDL_Texture* texture = p->rgba ? SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, p->w, p->h) : NULL;
    if (texture) {
        for (size_t i = 0, n = (size_t)p->w * p->h * 4; i < n; i += 4) {
            int alpha = p->rgba[i + 3];
            if (alpha && alpha < 255)
                for (int c = 0; c < 3; ++c) p->rgba[i + c] = (Uint8)SDL_min(255, (p->rgba[i + c] * 255 + alpha / 2) / alpha);
        }
        SDL_SetTextureBlendMode(texture, SDL_BLENDMODE_BLEND);
        if (!SDL_UpdateTexture(texture, NULL, p->rgba, p->w * 4)) {
            SDL_DestroyTexture(texture);
            texture = NULL;
        }
    }
    drop(p);
    return texture;
}

/* ---- The table, the board and the light on it ---- */
enum { SCENE_WHOLE_W = 3346, SCENE_WHOLE_H = 941, SCENE_LEFT = 725, SCENE_W = 1860, SCENE_H = 600, BOARD_W = 1156, BOARD_H = 928 };
enum { LAMP_ENDS = 700, ORB_BEGINS = 1075, ORB_ENDS = 1600 }; // Their light; the rest of the table is dark.
static Picture scene, lamp, orb, board, logo, plaques, signs;
static SDL_Texture *back, *front, *lamp_light, *orb_light;
static SDL_FRect back_place;
static bool still; // The light stands still.
static bool apart; // Black bars stand at both sides of the canvas.
static struct { float scale, top, left, right, size, board; } stage; // See set_stage().

static double menu_swell(double seconds, double period)
{
    double turn = seconds * MENU_TURN / period;
    return .5 + .5 * (.55 * SDL_sin(turn) + .3 * SDL_sin(turn / .43 + 1.7) + .15 * SDL_sin(turn / .19 + .4));
}

/* Two sizes are designed, 900 and 1170 wide. Between them everything follows a straight line;
 * above, the picture grows with the root of the window, so that most of the gain is for text. */
static void set_stage(void)
{
    float between = SDL_clamp((canvas_w - 900) / 270.f, 0.f, 1.f), more = SDL_sqrtf(SDL_max(1.f, canvas_w / 1170.f));
    stage.scale = (.485f + .077f * between) * more;
    stage.top = SDL_floorf((138 + 22 * between) * more + .5f);
    stage.left = -8 * stage.scale;
    stage.right = canvas_w - (208.5f + 62.5f * between) * more - 1391 * stage.scale;
    stage.size = canvas_w / 900.f;
    stage.board = (canvas_h - stage.top - 5) / BOARD_H;
}

static void paste_scene(Picture* to, const Picture* from, float strength, enum Mix how)
{
    int half = to->w / 2;
    for (int side = 0; side < 2; ++side) {
        float x = side ? stage.right : stage.left, k = stage.scale * density;
        // In a wide window neither half reaches the light of the other.
        int from_x = side ? SDL_max(half, to_pixels(x + LAMP_ENDS * stage.scale)) : 0;
        int end_x = side ? to->w : SDL_min(half, to_pixels(x + ORB_BEGINS * stage.scale));
        // Whole pixels for the edges, and the texels that belong to them.
        SDL_Rect dst = {from_x, 0, end_x - from_x, to->h};
        SDL_FRect src = {(dst.x - x * density) / k, (stage.top - 356 * stage.scale) * -density / k, dst.w / k, dst.h / k};
        src.w = SDL_min(src.w, SCENE_W - src.x);
        src.h = SDL_min(src.h, SCENE_H - src.y);
        dst.w = (int)(src.w * k);
        dst.h = (int)(src.h * k);
        src = (SDL_FRect){src.x + SCENE_LEFT, src.y, dst.w / k, dst.h / k};
        paste(to, from, src, dst, false, 0, strength, how);
    }
}

static void paste_board(Picture* to, float left, float top, float width)
{
    float k = stage.board * density, w = width / stage.board, middle = w - 162 - 166;
    int count = SDL_max(2, (int)SDL_floorf(middle / 275 + .5f));
    int y = to_pixels(top), h = to_pixels(top + BOARD_H * stage.board) - y, from = to_pixels(left);
    float at = 0;
    // Longer by whole pieces of its frame.
    for (int i = -1; i <= count; ++i) {
        float a = i < 0 ? 0 : i == 0 ? 162 : i == count ? 990 : i == count - 1 ? 712 : 437;
        float b = i < 0 ? 162 : i == 0 ? 437 : i == count ? BOARD_W : i == count - 1 ? 990 : 712;
        at += i < 0 || i == count ? b - a : middle / count;
        int next = to_pixels(left) + (int)SDL_floorf(at * k + .5f);
        paste(to, &board, (SDL_FRect){a, 0, b - a, BOARD_H}, (SDL_Rect){from, y, next - from, h}, false, 0, 1, OVER);
        from = next;
    }
    // The wood inside is one piece.
    float in_w = w - 200, in_h = BOARD_H - 96 - 86, zoom = SDL_max(in_w / 956, in_h / 746);
    SDL_Rect wood = {to_pixels(left + 100 * stage.board), to_pixels(top + 96 * stage.board), (int)(in_w * k), (int)(in_h * k)};
    paste(to, &board, (SDL_FRect){100, 96, in_w / zoom, in_h / zoom}, wood, false, 26 * k, 1, OVER);
}

/* The lamp and the orb shine on what the board already is: dark wood stays dark. */
static void light_board(Picture* to, float left, float top, float right)
{
    float edge = 15 * stage.board / .62f, lamp_x = (1011 - SCENE_LEFT) * stage.scale + stage.left;
    float orb_x = (2116 - SCENE_LEFT) * stage.scale + stage.right;
    const struct { float x, r, g, b, radius, strength, height; } lights[] = {
        {lamp_x, 255, 176, 84, 300 * stage.size, .5f, edge}, {lamp_x, 255, 150, 70, 240 * stage.size, .2f, 64},
        {orb_x, 86, 128, 255, 210 * stage.size, .42f, edge}, {orb_x, 60, 100, 255, 170 * stage.size, .16f, 64},
    };
    for (size_t n = 0; n < SDL_arraysize(lights); ++n) {
        float fall[10] = {0};
        for (int i = 0; i < 8; ++i) fall[i] = lights[n].strength * SDL_powf(1 - i / 8.f, 1.7f);
        const float rgb[] = {lights[n].r / 255, lights[n].g / 255, lights[n].b / 255};
        int y0 = to_pixels(top), rows = (int)(lights[n].height * density), x0 = to_pixels(left), x1 = SDL_min(to_pixels(right), to->w);
        for (int y = 0; y < rows && y0 + y < to->h; ++y) {
            float down = (y + .5f) / (lights[n].height * density);
            float mask = down < .35f ? 1 - .267f * down / .35f : .733f * (1 - down) / .65f;
            float dy = (y + .5f) / density + 4;
            unsigned char* p = to->rgba + ((size_t)(y0 + y) * to->w + x0) * 4;
            for (int x = x0; x < x1; ++x, p += 4) {
                float dx = (x + .5f) / density - lights[n].x, far = SDL_sqrtf(dx * dx + dy * dy) * 8 / lights[n].radius;
                if (far >= 8 || !p[3]) continue;
                float a = (fall[(int)far] + (fall[(int)far + 1] - fall[(int)far]) * (far - (int)far)) * mask * p[3] / 255;
                for (int c = 0; c < 3; ++c) {
                    float v = p[c] / 255.f, lit = v <= 0 ? 0 : rgb[c] >= 1 ? 1 : SDL_min(1.f, v / (1 - rgb[c]));
                    p[c] = (Uint8)SDL_min((float)p[3], (v + (lit - v) * a) * 255 + .5f);
                }
            }
        }
    }
}

/* The part of a bell curve below x. */
static float bell(float x)
{
    float t = 1 / (1 + .2316419f * SDL_fabsf(x));
    float tail = .3989423f * SDL_expf(-x * x / 2) * t * (.3193815f + t * (-.3565638f + t * (1.781478f + t * (-1.821256f + t * 1.330274f))));
    return x > 0 ? 1 - tail : tail;
}

static void shade_under(Picture* to, SDL_FRect r, float blur, float strength)
{
    float* across = SDL_malloc(sizeof(float) * (size_t)to->w);
    if (!across) return;
    float soft = blur * density / 2;
    for (int x = 0; x < to->w; ++x)
        across[x] = bell((x + .5f - r.x * density) / soft) - bell((x + .5f - (r.x + r.w) * density) / soft);
    for (int y = 0; y < to->h; ++y) {
        float down = bell((y + .5f - r.y * density) / soft) - bell((y + .5f - (r.y + r.h) * density) / soft);
        unsigned char* p = to->rgba + (size_t)y * to->w * 4;
        for (int x = 0; x < to->w; ++x, p += 4) {
            const float black[] = {0, 0, 0, 255};
            if (p[3] < 255) mix(p, black, strength * across[x] * down, UNDER);
        }
    }
    SDL_free(across);
}

static void forget_stage(void)
{
    SDL_DestroyTexture(back);
    SDL_DestroyTexture(front);
    SDL_DestroyTexture(lamp_light);
    SDL_DestroyTexture(orb_light);
    back = front = lamp_light = orb_light = NULL;
}

/* The table ends in the dark, not at a line. */
static void fade_sides(Picture* to)
{
    enum { FADE = 40 };
    for (int y = 0; y < to->h && apart; ++y)
        for (int x = 0; x < to->w; ++x) {
            float side = (SDL_min(x, to->w - 1 - x) + .5f) / (FADE * density);
            unsigned char* p = to->rgba + ((size_t)y * to->w + x) * 4;
            for (int c = 0; c < 3 && side < 1; ++c) p[c] = (Uint8)(p[c] * side * side * (3 - 2 * side));
        }
}

static void build_stage(void)
{
    forget_stage();
    int w = to_pixels((float)canvas_w), h = to_pixels((float)canvas_h);
    int high = SDL_min(h, to_pixels(stage.top + (SCENE_H - 356) * stage.scale));
    back_place = (SDL_FRect){0, 0, w / density, high / density};
    const float lamp_still = .993f, orb_still = .941f;
    Picture table = blank(w, high), light = {0};
    if (table.rgba) {
        for (size_t i = 3; i < (size_t)w * high * 4; i += 4) table.rgba[i] = 255;
        paste_scene(&table, &scene, 1, OVER);
        if (still) {
            paste_scene(&table, &lamp, lamp_still, ADD);
            paste_scene(&table, &orb, orb_still, ADD);
        }
        fade_sides(&table);
    }
    back = to_texture(&table);
    for (int i = 0; i < 2 && !still; ++i) {
        const Picture* from = i ? &orb : &lamp;
        light = blank(w, high);
        if (from->rgba && light.rgba) {
            for (size_t n = 3; n < (size_t)w * high * 4; n += 4) light.rgba[n] = 255;
            paste_scene(&light, from, 1, ADD);
            fade_sides(&light);
            SDL_Texture* texture = to_texture(&light);
            if (texture) SDL_SetTextureBlendMode(texture, SDL_BLENDMODE_ADD);
            *(i ? &orb_light : &lamp_light) = texture;
        }
        drop(&light);
    }

    Picture wood = blank(w, h);
    const float left = 10, width = canvas_w - 20.f;
    if (!board.rgba || !wood.rgba) {
        drop(&wood);
        return;
    }
    paste_board(&wood, left, stage.top, width);
    light_board(&wood, left, stage.top, left + width);
    shade_under(&wood, (SDL_FRect){left, stage.top - 3, width, BOARD_H * stage.board}, 14, .8f);
    float logo_w = 290 * SDL_powf(stage.size, .6f), logo_h = logo_w * 172 / 440;
    SDL_FRect name = {canvas_w / 2.f - logo_w / 2 + 1, stage.top / 2 - logo_h / 2 + 2, logo_w, logo_h};
    paste(&wood, &logo, (SDL_FRect){0, 0, (float)logo.w, (float)logo.h}, (SDL_Rect){to_pixels(name.x), to_pixels(name.y),
        to_pixels(name.w), to_pixels(name.h)}, false, 0, 1, UNDER);
    // What lies on the table beyond the orb would show over the board and beside it.
    for (int y = to_pixels(stage.top - 12 * stage.scale); y < h; ++y)
        for (int x = to_pixels(stage.right + ORB_ENDS * stage.scale); x < w; ++x) {
            const float black[] = {0, 0, 0, 255};
            mix(wood.rgba + ((size_t)y * w + x) * 4, black, 1, UNDER);
        }
    front = to_texture(&wood);
}

static void draw_stage(double seconds)
{
    SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255);
    SDL_RenderClear(renderer);
    SDL_FRect table = on_grid(back_place);
    if (back) SDL_RenderTexture(renderer, back, NULL, &table);
    if (lamp_light) {
        SDL_SetTextureAlphaModFloat(lamp_light, (float)menu_swell(seconds, 7));
        SDL_RenderTexture(renderer, lamp_light, NULL, &table);
    }
    if (orb_light) {
        SDL_SetTextureAlphaModFloat(orb_light, (float)menu_swell(seconds + 3, 11));
        SDL_RenderTexture(renderer, orb_light, NULL, &table);
    }
    SDL_FRect all = on_grid((SDL_FRect){0, 0, (float)canvas_w, (float)canvas_h});
    if (front) {
        SDL_RenderTexture(renderer, front, NULL, &all);
        return;
    }
    // Without its picture the board is plain.
    SDL_FRect plain = {10, stage.top, canvas_w - 20.f, canvas_h - stage.top - 5};
    fill(plain, color(0x1d110b));
    frame(plain, 2, color(0x9c7432));
    frame((SDL_FRect){plain.x + 6, plain.y + 6, plain.w - 12, plain.h - 12}, 1, color(0x624423));
    text_in((SDL_FRect){canvas_w / 2.f - 160, 20, 320, stage.top - 40}, HEADING, 30, "Arcanum Renaissance", color(0xf1d08c), CENTER);
}

/* ---- Wells, keys and signs ---- */
enum Piece {
    KEY_DARK, KEY_LIT, PLAQUE, WELL, WELL_OPEN, PANEL, RING, BADGE, BUTTON_ROUND, BUTTON_WIDE,
    SIGN_WEBSITE, SIGN_DISCORD, SIGN_GITHUB, SIGN_WEBSITE_LIT, SIGN_DISCORD_LIT, SIGN_GITHUB_LIT,
    ICON_DOWN, ICON_UP, ICON_CROSS, ICON_TICK, ICON_CHOSEN, ICON_DOWNLOAD, ICON_DONE, ICON_BIN, ICON_BIN_LIT
};
enum { PANEL_MARGIN = 18, BUTTON_MARGIN = 5, KEPT_PIECES = 64 };
static struct { int piece, w, h; SDL_Texture* texture; } kept[KEPT_PIECES];
static int next_kept;
static Uint8 shade = 255; // A pressed sign is darker.

static void forget_pieces(void)
{
    for (int i = 0; i < KEPT_PIECES; ++i) SDL_DestroyTexture(kept[i].texture);
    SDL_memset(kept, 0, sizeof(kept));
    next_kept = 0;
}

/* menu_plaque_part() of the game: fixed ends, and the middle repeated and mirrored. */
enum { PLAQUE_W = 348, PLAQUE_WHOLE_H = 336, PLAQUE_H = 83, PLAQUE_CAP = 44, PLAQUE_LIT = 85 };
static void paste_key(Picture* to, bool lit)
{
    float k = (float)to->h / PLAQUE_H, length = to->w / k - 2 * PLAQUE_CAP, more = SDL_max(0.f, length - 260) / 2, half = length / 2;
    const struct { float from, to; bool mirrored; } all[] = {
        {0, 44, false}, {44, more > 0 ? 174 + more / 2 : 44 + half, false}, {174 - more / 2, 174 + more / 2, true},
        {more > 0 ? 174 - more / 2 : 304 - half, 304, false}, {304, PLAQUE_W, false},
    };
    float at = 0;
    int x = 0;
    for (size_t i = 0; i < SDL_arraysize(all); ++i) {
        if (all[i].to <= all[i].from) continue;
        at += all[i].to - all[i].from;
        int next = i + 1 == SDL_arraysize(all) ? to->w : (int)(at * k + .5f);
        paste(to, &plaques, (SDL_FRect){all[i].from, lit ? PLAQUE_LIT : 0, all[i].to - all[i].from, PLAQUE_H},
            (SDL_Rect){x, 0, next - x, to->h}, all[i].mirrored, 0, 1, OVER);
        x = next;
    }
}

static void paste_plaque(Picture* to, float border)
{
    const float u[] = {0, 44, 304, 348}, v[] = {0, 34, 46, 83};
    int e = (int)(border * density + .5f);
    const int x[] = {0, e, to->w - e, to->w}, y[] = {0, e, to->h - e, to->h};
    for (int j = 0; j < 3; ++j)
        for (int i = 0; i < 3; ++i)
            paste(to, &plaques, (SDL_FRect){u[i], v[j], u[i + 1] - u[i], v[j + 1] - v[j]},
                (SDL_Rect){x[i], y[j], x[i + 1] - x[i], y[j + 1] - y[j]}, false, 0, 1, OVER);
}

static void dab(unsigned char* p, Uint32 rgb, float alpha)
{
    const float c[] = {(float)(rgb >> 16), (float)(rgb >> 8 & 255), (float)(rgb & 255), 255};
    mix(p, c, alpha, OVER);
}

/* Sunk into the board: dark under its upper edge, a little light on the others. */
static void paint_well(Picture* to, bool open)
{
    int line = SDL_max(1, (int)(density + .5f));
    for (int y = 0; y < to->h; ++y) {
        float v = (y + .5f) / density, h = to->h / density, w = to->w / density;
        float down = bell((v - 2) / 3.5f) - bell((v - h - 8) / 3.5f);
        for (int x = 0; x < to->w; ++x) {
            unsigned char* p = to->rgba + ((size_t)y * to->w + x) * 4;
            float u = (x + .5f) / density;
            dab(p, 0x070402, .588f);
            if (open) {
                if (y < 3 * line) dab(p, 0, .72f);
                if (x < line || y < line || x >= to->w - line || y >= to->h - line) dab(p, 0xd2a45a, 1);
                continue;
            }
            if (y >= to->h - line) dab(p, 0x805c30, .47f);
            if (x >= to->w - line) dab(p, 0x805c30, .275f);
            if (x < line) dab(p, 0, .733f);
            dab(p, 0, .8f * (1 - (bell((u + 3) / 3.5f) - bell((u - w - 3) / 3.5f)) * down));
            if (y < 2 * line) dab(p, 0, .72f);
        }
    }
}

/* The open list lies above the board. */
static void paint_panel(Picture* to)
{
    SDL_FRect r = {PANEL_MARGIN, PANEL_MARGIN, to->w / density - 2 * PANEL_MARGIN, to->h / density - 2 * PANEL_MARGIN};
    for (int y = 0; y < to->h; ++y)
        for (int x = 0; x < to->w; ++x) {
            unsigned char* p = to->rgba + ((size_t)y * to->w + x) * 4;
            float u = (x + .5f) / density - r.x, v = (y + .5f) / density - r.y;
            float in = SDL_min(SDL_min(u, r.w - u), SDL_min(v, r.h - v));
            if (in < -1) continue;
            float t = SDL_clamp(v / r.h, 0.f, 1.f);
            if (in < 0) dab(p, 0x0a0503, 1);
            else if (in < 1.5f) dab(p, 0x8a642f, 1);
            else dab(p, (Uint32)(36 - 13 * t) << 16 | (Uint32)(21 - 9 * t) << 8 | (Uint32)(14 - 6 * t), 1);
        }
    shade_under(to, (SDL_FRect){r.x - 2, r.y + 1, r.w + 4, r.h + 4}, 14, .867f);
}

/* The distance to the edge of a rectangle with round corners, less than nothing inside it. */
static float round_edge(float x, float y, float w, float h, float radius)
{
    float dx = SDL_fabsf(x - w / 2) - w / 2 + radius, dy = SDL_fabsf(y - h / 2) - h / 2 + radius;
    float ox = SDL_max(dx, 0.f), oy = SDL_max(dy, 0.f);
    return SDL_sqrtf(ox * ox + oy * oy) + SDL_min(SDL_max(dx, dy), 0.f) - radius;
}
static float covers(float distance) { return SDL_clamp(.5f - distance * density, 0.f, 1.f); }

typedef struct Icon { float side, stroke; Uint32 rgb; int count; float lines[9][4]; } Icon;
/* The lid, its handle, the sides and the bottom, and two ribs. */
#define BIN_LINES {3, 4.6f, 14, 4.6f}, {6.5f, 4.4f, 6.5f, 2.7f}, {6.5f, 2.7f, 10.5f, 2.7f}, {10.5f, 2.7f, 10.5f, 4.4f}, \
    {4.4f, 4.8f, 5.1f, 14.4f}, {5.1f, 14.4f, 11.9f, 14.4f}, {11.9f, 14.4f, 12.6f, 4.8f}, {7.2f, 7.2f, 7.2f, 12}, {9.8f, 7.2f, 9.8f, 12}
static const Icon icons[] = {
    [ICON_DOWN - ICON_DOWN] = {12, 2, 0xd2a45a, 2, {{1, 3.5f, 6, 8.5f}, {6, 8.5f, 11, 3.5f}}},
    [ICON_UP - ICON_DOWN] = {12, 2, 0xd2a45a, 2, {{1, 8.5f, 6, 3.5f}, {6, 3.5f, 11, 8.5f}}},
    [ICON_CROSS - ICON_DOWN] = {12, 2, 0xd2a45a, 2, {{1.5f, 1.5f, 10.5f, 10.5f}, {10.5f, 1.5f, 1.5f, 10.5f}}},
    [ICON_TICK - ICON_DOWN] = {18, 2.4f, 0xf1d08c, 2, {{4, 9.5f, 7.6f, 13.3f}, {7.6f, 13.3f, 14, 5}}},
    [ICON_CHOSEN - ICON_DOWN] = {17, 1.6f, 0xf1d08c, 2, {{2.5f, 9, 6.5f, 13}, {6.5f, 13, 14.5f, 4}}},
    [ICON_DOWNLOAD - ICON_DOWN] = {17, 1.6f, 0xb9925a, 4, {{8.5f, 2, 8.5f, 10.5f}, {5, 7.3f, 8.5f, 10.9f}, {8.5f, 10.9f, 12, 7.3f}, {3, 14.3f, 14, 14.3f}}},
    [ICON_DONE - ICON_DOWN] = {16, 2.1f, 0xd9c07f, 2, {{2.7f, 8.4f, 6.2f, 12}, {6.2f, 12, 13.3f, 3.6f}}},
    [ICON_BIN - ICON_DOWN] = {17, 1.6f, 0xb9925a, 9, {BIN_LINES}},
    [ICON_BIN_LIT - ICON_DOWN] = {17, 1.6f, 0xf03728, 9, {BIN_LINES}},
};

static void paint_shape(Picture* to, enum Piece piece)
{
    float w = to->w / density, h = to->h / density;
    const Icon* icon = piece >= ICON_DOWN ? &icons[piece - ICON_DOWN] : NULL;
    for (int y = 0; y < to->h; ++y)
        for (int x = 0; x < to->w; ++x) {
            unsigned char* p = to->rgba + ((size_t)y * to->w + x) * 4;
            float u = (x + .5f) / density, v = (y + .5f) / density;
            if (piece == RING) {
                float edge = round_edge(u, v, w, h, 9);
                dab(p, 0xffe3a6, SDL_min(covers(edge), covers(-edge - 2)));
            } else if (piece == BADGE) {
                dab(p, 0, .6f * covers((round_edge(u - 1, v - 2, w - 2, h - 2, h / 2 - 1)) * .7f));
                dab(p, 0x8d2417, covers(round_edge(u - 1, v - 1, w - 2, h - 2, h / 2 - 1)));
            } else if (piece == BUTTON_ROUND || piece == BUTTON_WIDE) {
                // A dark button in a brass ring, lit from above.
                float bw = w - 2 * BUTTON_MARGIN, bh = h - 2 * BUTTON_MARGIN, radius = piece == BUTTON_ROUND ? bh / 2 : 7;
                float bx = u - BUTTON_MARGIN, by = v - BUTTON_MARGIN, edge = round_edge(bx, by, bw, bh, radius);
                dab(p, 0, .8f * SDL_clamp(.5f - round_edge(bx, by - 2, bw, bh, radius) / 4.5f, 0.f, 1.f));
                dab(p, 0xb08a4d, covers(edge - 1.5f));
                float far_x = .62f * bw, far_y = .7f * bh, dx = bx - .38f * bw, dy = by - .3f * bh;
                float t = SDL_min(1.f, SDL_sqrtf((dx * dx + dy * dy) / (far_x * far_x + far_y * far_y)) / .72f);
                Uint32 dark = (Uint32)(0x4a - t * (0x4a - 0x15)) << 16 | (Uint32)(0x3a - t * (0x3a - 0x10)) << 8 | (Uint32)(0x28 - t * (0x28 - 0x0b));
                dab(p, dark, covers(edge));
            } else {
                float near = icon->side;
                u *= icon->side / w;
                v *= icon->side / h;
                for (int i = 0; i < icon->count; ++i) {
                    const float* l = icon->lines[i];
                    float dx = l[2] - l[0], dy = l[3] - l[1];
                    float t = SDL_clamp(((u - l[0]) * dx + (v - l[1]) * dy) / (dx * dx + dy * dy), 0.f, 1.f);
                    float ax = u - l[0] - t * dx, ay = v - l[1] - t * dy;
                    near = SDL_min(near, SDL_sqrtf(ax * ax + ay * ay));
                }
                dab(p, icon->rgb, covers((near - icon->stroke / 2) * w / icon->side));
            }
        }
}

static void paint_sign(Picture* to, int sign, float light)
{
    paste(to, &signs, (SDL_FRect){sign * (signs.w / 3.f), 0, signs.w / 3.f, (float)signs.h}, (SDL_Rect){0, 0, to->w, to->h}, false, 0, 1, OVER);
    for (size_t i = 0; light > 1 && i < (size_t)to->w * to->h * 4; ++i)
        if (i % 4 != 3) to->rgba[i] = (Uint8)SDL_min((float)to->rgba[i | 3], to->rgba[i] * light);
}

static bool draw_piece(enum Piece piece, SDL_FRect r)
{
    r = snapped(r);
    int w = (int)(r.w * density + .5f), h = (int)(r.h * density + .5f), i = 0;
    while (i < KEPT_PIECES && !(kept[i].texture && kept[i].piece == (int)piece && kept[i].w == w && kept[i].h == h)) ++i;
    if (i == KEPT_PIECES) {
        bool key = piece <= PLAQUE, sign = piece >= SIGN_WEBSITE && piece <= SIGN_GITHUB_LIT;
        if ((key && !plaques.rgba) || (sign && !signs.rgba)) return false;
        Picture p = blank(w, h);
        if (!p.rgba) return false;
        if (piece == PLAQUE) paste_plaque(&p, r.h > 38 ? 14.5f : 12.3f);
        else if (key) paste_key(&p, piece == KEY_LIT);
        else if (sign) paint_sign(&p, (piece - SIGN_WEBSITE) % 3, piece >= SIGN_WEBSITE_LIT ? 1.35f : 1);
        else if (piece == PANEL) paint_panel(&p);
        else if (piece == WELL || piece == WELL_OPEN) paint_well(&p, piece == WELL_OPEN);
        else paint_shape(&p, piece);
        SDL_Texture* texture = to_texture(&p);
        if (!texture) return false;
        i = next_kept;
        next_kept = (next_kept + 1) % KEPT_PIECES;
        SDL_DestroyTexture(kept[i].texture);
        kept[i].piece = piece;
        kept[i].w = w;
        kept[i].h = h;
        kept[i].texture = texture;
    }
    SDL_SetTextureColorMod(kept[i].texture, shade, shade, shade);
    r = on_grid(r);
    return SDL_RenderTexture(renderer, kept[i].texture, NULL, &r);
}

static void draw_well(SDL_FRect r, bool open)
{
    if (!draw_piece(open ? WELL_OPEN : WELL, r)) fill(r, color(0x0b0604));
}

static void draw_ring(SDL_FRect r, float away)
{
    draw_piece(RING, (SDL_FRect){r.x - away - 2, r.y - away - 2, r.w + 2 * away + 4, r.h + 2 * away + 4});
}

/* Letters cut into a plaque. */
static void draw_label(SDL_FRect r, float size, const char* label, SDL_Color c)
{
    size = fitted(HEADING, size, label, r.w - 28);
    Pen pen = {.face = HEADING, .size = size, .spacing = .02f * size};
    float w = put_text(pen, label, 0, NULL), x = r.x + (r.w - w) / 2, baseline = baseline_in(r, size);
    const float below[][3] = {{0, 1.5f, .5f}, {-.5f, 1.5f, .3f}, {.5f, 1.5f, .3f}};
    for (int i = 0; i < 3; ++i) {
        float y = baseline + below[i][1];
        pen.color = (SDL_Color){12, 7, 3, (Uint8)(below[i][2] * 255)};
        put_text(pen, label, x + below[i][0], &y);
    }
    pen.color = c;
    put_text(pen, label, x, &baseline);
}

static void draw_plaque(SDL_FRect r, enum Piece piece, float size, const char* label, SDL_Color c)
{
    if (!draw_piece(piece, r)) {
        fill(r, color(piece == KEY_LIT ? 0x6d4a20 : 0x24150e));
        frame(r, 1, color(piece == KEY_LIT ? 0xf1d08c : 0x8a642f));
    }
    draw_label(r, size, label, c);
}

/* A hollow with a brass rod in it: how far something has come, or where the text stands. */
/* A button of the controller. Its name is the one that it has on the device. */
static void draw_button(float x, float y, const char* name)
{
    bool wide = name[1] != 0;
    SDL_FRect r = {x, y, wide ? 34.f : 24.f, 24};
    draw_piece(wide ? BUTTON_WIDE : BUTTON_ROUND, (SDL_FRect){r.x - BUTTON_MARGIN, r.y - BUTTON_MARGIN, r.w + 2 * BUTTON_MARGIN, r.h + 2 * BUTTON_MARGIN});
    text_in(r, HEADING, wide ? 13 : 15, name, color(0xf6e7c6), CENTER);
}

static void draw_groove(SDL_FRect r, float from, float to, bool down)
{
    static const Stop brass[] = {{0, 0x603a16ff}, {.16f, 0xbe883eff}, {.33f, 0xe8c074ff}, {.5f, 0xce9848ff},
        {.66f, 0xa46e2eff}, {.83f, 0x7c4e1eff}, {1, 0x4e2e12ff}};
    static const Stop narrow[] = {{0, 0x603a16ff}, {.4f, 0xe8c074ff}, {.75f, 0xa46e2eff}, {1, 0x4e2e12ff}};
    static const Stop hollow[] = {{0, 0x050302ff}, {.55f, 0x050302ff}, {1, 0x180d08ff}};
    frame((SDL_FRect){r.x - 1, r.y - 1, r.w + 2, r.h + 2}, 1, color(0x704c24));
    if (down) {
        fill(r, color(0x050302));
        ramp((SDL_FRect){r.x + 1, r.y + r.h * from, r.w - 2, r.h * (to - from)}, false, narrow, SDL_arraysize(narrow));
    } else {
        ramp(r, true, hollow, SDL_arraysize(hollow));
        if (to > from) ramp((SDL_FRect){r.x + 1, r.y + 1, (r.w - 2) * (to - from), r.h - 2}, true, brass, SDL_arraysize(brass));
    }
}
