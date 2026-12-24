#include "hd_json.h"

#include <SDL3/SDL_thread.h>
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

/* Jansson 2.15.1 ignores a failed growth of its token buffer. It then drops a
 * byte, and a dropped closing quote sends it past both of its buffers before
 * any caller can look. So that buffer never grows here: the first allocation of
 * a parse is the buffer, this size, and it gets room for the whole document. */
#define TOKEN_REQUEST 16

static SDL_ThreadID owner;
static bool active, unavailable;
static struct {
    json_malloc_t malloc;
    json_realloc_t realloc;
    json_free_t free;
    void* token;
    size_t token_space;
    bool started, failed, layout_changed;
} guard;

static void* guard_malloc(size_t size)
{
    bool first = !guard.started;
    guard.started = true;
    if (first && size != TOKEN_REQUEST) {
        guard.layout_changed = true;
        return NULL;
    }
    void* p = guard.malloc(first ? guard.token_space : size);
    if (!p && size) guard.failed = true;
    if (first) guard.token = p;
    return p;
}

static void* guard_realloc(void* old, size_t size)
{
    /* The library may name more than the reserve; it never writes more. */
    if (old && old == guard.token) return old;
    void* p = guard.realloc(old, size);
    if (!p && size) guard.failed = true;
    return p;
}

static void guard_free(void* p)
{
    if (p == guard.token) guard.token = NULL;
    guard.free(p);
}

static HdJsonResult disable(const char* why)
{
    if (!unavailable) fprintf(stderr, "HD: unavailable until restart: %s\n", why);
    unavailable = true;
    return HD_JSON_UNAVAILABLE;
}

/* Without a realloc the library copies through malloc and frees the old block,
 * so the reserve cannot stand in for a grown buffer. */
static bool read_allocator(void)
{
    json_get_alloc_funcs2(&guard.malloc, &guard.realloc, &guard.free);
    if (!guard.realloc) disable("the JSON allocator has no realloc");
    return !unavailable;
}

static bool misused(void)
{
    const char* why = !owner                ? "before it was opened"
        : owner != SDL_GetCurrentThreadID() ? "on another thread"
        : active                            ? "during another parse"
                                            : NULL;
    if (why) fprintf(stderr, "HD: JSON guard used %s\n", why);
    return why != NULL;
}

bool hd_json_open(void)
{
    if (!owner) owner = SDL_GetCurrentThreadID();
    if (misused()) {
        assert(!"JSON guard misused");
        return false;
    }
    return !unavailable && read_allocator();
}

HdJsonResult hd_json_parse(json_t** out, const char* json, size_t size)
{
    *out = NULL;
    if (misused()) {
        assert(!"JSON guard misused");
        return HD_JSON_NO_MEMORY;
    }
    if (unavailable || !read_allocator()) return HD_JSON_UNAVAILABLE;
    if (!size || size == SIZE_MAX) return HD_JSON_INVALID;

    guard.token = NULL;
    guard.token_space = size < TOKEN_REQUEST ? TOKEN_REQUEST : size + 1;
    guard.started = guard.failed = guard.layout_changed = false;
    active = true;
    json_set_alloc_funcs2(guard_malloc, guard_realloc, guard_free);
    json_t* doc = json_loadb(json, size, JSON_REJECT_DUPLICATES, NULL);
    json_set_alloc_funcs2(guard.malloc, guard.realloc, guard.free);
    active = false;

    /* What the library returned counts only if every allocation succeeded. */
    if (guard.layout_changed || guard.failed) json_decref(doc);
    if (guard.layout_changed) return disable("the JSON library allocates in another order");
    if (guard.failed) return HD_JSON_NO_MEMORY;
    *out = doc;
    return doc ? HD_JSON_OK : HD_JSON_INVALID;
}
