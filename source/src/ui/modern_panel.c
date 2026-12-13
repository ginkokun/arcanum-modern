#define _GNU_SOURCE
#include "modern_panel.h"
#include "hd_group.h"
#include "tig/video.h"
#include "world_updates_codec.h"
#include <fcntl.h>
#include <linux/openat2.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

enum { WIDTH = 1370, HEIGHT = 92, BYTES = WIDTH * HEIGHT * 4, MIB = 1024 * 1024 };
static SDL_Texture *alternate;

void panel_release(void)
{
    if (alternate) SDL_DestroyTexture(alternate);
    alternate = NULL;
}

static size_t read_file(int root, const char *id, const char *leaf, unsigned char *bytes, size_t cap)
{
    char path[64];
    snprintf(path, sizeof(path), "%s/%s", id, leaf);
    FILE *f = hd_open_beneath(root, path);
    if (!f) return 0;
    struct stat s;
    size_t n = !fstat(fileno(f), &s) && s.st_nlink == 1 && s.st_size > 0 && (size_t)s.st_size <= cap
        ? fread(bytes, 1, cap, f) : 0;
    if (!n || n != (size_t)s.st_size || fgetc(f) != EOF || ferror(f)) n = 0;
    fclose(f);
    return n;
}

/* Jansson verifies UTF-8/duplicates. Reject nested input before recursion: all
 * legal fields are flat ASCII scalars and cannot contain brackets or braces. */
static bool metadata(int root, const char *id, char digest[65])
{
    unsigned char buf[4096];
    size_t n = read_file(root, id, "theme.json", buf, sizeof(buf));
    if (!n || memchr(buf, '[', n) || memchr(buf, 0, n)) return false;
    unsigned char *begin = memchr(buf, '{', n);
    if (!begin || memchr(begin+1, '{', buf+n-begin-1)) return false;
    json_t *doc = json_loadb((char *)buf, n, JSON_REJECT_DUPLICATES, NULL);
    json_t *key = json_object_get(doc, "id"), *slot = json_object_get(doc, "slot");
    const char *sha = json_string_value(json_object_get(doc, "sha256"));
    bool ok = json_object_size(doc) == 4 && json_integer_value(json_object_get(doc, "version")) == 1
        && json_is_string(key) && !strcmp(json_string_value(key), id)
        && json_is_string(slot) && !strcmp(json_string_value(slot), "hud.top.background")
        && sha && strlen(sha) == 64 && strspn(sha, "0123456789abcdef") == 64;
    if (ok) memcpy(digest, sha, 65);
    json_decref(doc);
    return ok;
}

/* Admit only IHDR/sRGB/IDAT+/IEND. libpng checks signature, CRCs, dimensions,
 * bit depth, color type and stream exhaustion with a separate allocation cap. */
static bool still(const unsigned char *p, size_t n)
{
    if (n < 33 || p[28]) return false; /* IHDR interlace */
    size_t at = 8;
    for (int i = 0; n-at >= 12; ++i) {
        Uint32 len;
        memcpy(&len, p+at, 4);
        len = SDL_Swap32BE(len);
        if (len > n-at-12) return false;
        const unsigned char *type = p+at+4;
        at += len+12;
        if (i >= 3 && !memcmp(type, "IEND", 4)) return !len && at == n;
        if (memcmp(type, i == 0 ? "IHDR" : i == 1 ? "sRGB" : "IDAT", 4)) return false;
    }
    return false;
}

static const char *prepare(SDL_Renderer *r, SDL_Surface *stock, int root, const char *id)
{
    char expected[65], actual[65];
    uint8_t hash[32];
    if (!metadata(root, id, expected)) return "manifest";
    unsigned char *bytes = malloc(MIB);
    if (!bytes) return "budget";
    size_t n = read_file(root, id, "background.png", bytes, MIB);
    rw_sha256(bytes, n, hash);
    for (int i=0; i<32; ++i) snprintf(actual+i*2, 3, "%02x", hash[i]);
    if (!n || strcmp(actual, expected) || !still(bytes, n)) {
        free(bytes);
        return "image";
    }
    HdImage img = {WIDTH, HEIGHT, malloc(BYTES)};
    bool ok = img.rgba && hd_decode_rgba(&img, bytes, n, MIB, WIDTH);
    free(bytes);
    if (!ok) {
        free(img.rgba);
        return "decode";
    }
    SDL_Surface *surface = SDL_ConvertSurface(stock, SDL_PIXELFORMAT_RGBA32);
    if (surface && surface->pitch == WIDTH*4 && !SDL_MUSTLOCK(surface)) {
        /* Only the gutters between controls (end 420), maintained spells
         * (535..875) and the right button (start 998), plus generous bleed. */
        for (int y=10; y<82; ++y) {
            for (int x=432; x<986; ++x) {
                if (x >= 523 && x < 887) continue;
                size_t at = (y*WIDTH+x)*4;
                memcpy((uint8_t *)surface->pixels+at, img.rgba+at, 3); /* retain stock alpha */
            }
        }
        alternate = SDL_CreateTextureFromSurface(r, surface);
        if (alternate && !SDL_SetTextureScaleMode(alternate, SDL_SCALEMODE_LINEAR)) panel_release();
    }
    SDL_DestroySurface(surface);
    free(img.rgba);
    return alternate ? "prepared" : "texture";
}

const char *panel_prepare(SDL_Renderer *renderer, SDL_Surface *stock)
{
    panel_release();
    const char *id = SDL_getenv("ARC_PANEL_THEME"), *root = SDL_getenv("ARC_PANEL_ROOT");
    if (SDL_getenv("ARC_PANEL_BYPASS")) return "bypass";
    if (!id || !*id || !strcmp(id,"stock")) return "stock";
    const char *reason = "id";
    if (*id >= 'a' && *id <= 'z' && strlen(id) <= 32
        && !id[strspn(id, "abcdefghijklmnopqrstuvwxyz0123456789-")]) {
        reason = "stock-layout";
        if (stock && stock->w == WIDTH && stock->h == HEIGHT && !SDL_SurfaceHasColorKey(stock)
            && SDL_GetNumberProperty(SDL_GetRendererProperties(renderer),
                SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, WIDTH) >= WIDTH) {
            const struct open_how how = { .flags = O_RDONLY|O_DIRECTORY|O_CLOEXEC, .resolve = RESOLVE_NO_SYMLINKS };
            int fd = root && *root ? syscall(SYS_openat2, AT_FDCWD, root, &how, sizeof(how)) : -1;
            reason = fd < 0 ? "root" : prepare(renderer, stock, fd, id);
            if (fd >= 0) close(fd);
        }
    }
    SDL_Log("hud.top.background: %s", reason);
    return reason;
}

bool panel_draw_alternate(SDL_Renderer *renderer, const SDL_FRect *rect)
{
    if (!alternate) return false;
    HdPublication last = tig_video_publication();
    if (last.reason != HD_RESET && last.reason != HD_HELD
        && SDL_RenderTexture(renderer, alternate, NULL, rect)) return true;
    panel_release();
    SDL_Log("hud.top.background: stock after failed draw or flip");
    return false;
}
