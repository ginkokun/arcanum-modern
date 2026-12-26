/* Runs the real set.json parser on one file. No store, pointer or part is opened.
 *   FILE [LEVEL]        result, then the compact table and lookups
 *   --faults FILE       fails every allocation once, then every one from there on
 *   --no-growth FILE    the same result while every realloc fails
 *   --same FILE         the document equals one parsed without the guard
 *   --no-realloc FILE   the installed allocator has no realloc
 *   --layout FILE       the library asks for something else first
 *   --reenter FILE      a second parse from inside the first
 *   --thread FILE       a parse on another thread
 *   --unopened FILE     a parse before the guard was opened
 *   --asserts           whether misuse asserts in this build */
#include "hd_json.h"
#include "hd_set.h"

#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void* __real_malloc(size_t size);
void* __real_calloc(size_t count, size_t size);
void* __real_realloc(void* old, size_t size);
void __real_free(void* p);
void* __real_jsonp_malloc(size_t size); /* the library's own entry, by its internal name */

static bool counting, persistent, hit, no_growth, other_layout;
static size_t calls, fail_at;
static long live;

static bool refuse(void)
{
    if (!counting) return false;
    ++calls;
    if (!fail_at || calls < fail_at || (calls > fail_at && !persistent)) return false;
    hit = true;
    return true;
}

void* __wrap_malloc(size_t size)
{
    void* p = refuse() ? NULL : __real_malloc(size);
    if (counting && p) ++live;
    return p;
}

void* __wrap_calloc(size_t count, size_t size)
{
    void* p = refuse() ? NULL : __real_calloc(count, size);
    if (counting && p) ++live;
    return p;
}

void* __wrap_realloc(void* old, size_t size)
{
    void* p = refuse() || (counting && no_growth) ? NULL : __real_realloc(old, size);
    if (counting && p && !old) ++live;
    return p;
}

void __wrap_free(void* p)
{
    if (counting && p) --live;
    __real_free(p);
}

void* __wrap_jsonp_malloc(size_t size)
{
    if (other_layout) {
        other_layout = false;
        size *= 2;
    }
    return __real_jsonp_malloc(size);
}

static char* read_file(const char* path, size_t* size)
{
    FILE* fp = fopen(path, "rb");
    if (!fp) return NULL;
    char* bytes = NULL;
    if (!fseek(fp, 0, SEEK_END) && (*size = (size_t)ftell(fp)) != (size_t)-1 && !fseek(fp, 0, SEEK_SET)) {
        /* Exactly the file, so that a sanitizer sees any read past it. */
        bytes = malloc(*size ? *size : 1);
        if (bytes && fread(bytes, 1, *size, fp) != *size) {
            free(bytes);
            bytes = NULL;
        }
    }
    fclose(fp);
    return bytes;
}

static void hex(const uint8_t digest[32])
{
    for (size_t i = 0; i < 32; ++i)
        printf("%02x", (unsigned)digest[i]);
}

/* The table must be one block, of the size it reports, without a pointer elsewhere. */
static bool compact(const HdSet* set, size_t file)
{
    const char* base = (const char*)set;
    size_t strings = 0;
    for (uint32_t i = 0; i < set->art_count; ++i) {
        if (set->arts[i].path != strings || set->arts[i].part >= set->part_count) return false;
        strings += strlen(set->strings + strings) + 1;
    }
    return (const char*)set->parts == base + sizeof(*set) && (const char*)set->arts == (const char*)(set->parts + set->part_count)
        && set->strings == (const char*)(set->arts + set->art_count) && set->strings + strings == base + set->bytes
        && set->bytes <= file + sizeof(*set);
}

static bool same(const HdSet* a, const HdSet* b)
{
    return a->bytes == b->bytes && a->part_count == b->part_count && a->art_count == b->art_count
        && !memcmp(a + 1, b + 1, a->bytes - sizeof(*a));
}

static int print(const char* json, size_t size, int level)
{
    HdSet *set, *again;
    const char* reason;
    HdSetResult result = hd_set_parse(&set, json, size, level, &reason);
    if (result != HD_SET_OK) {
        if (set || !reason) return 1;
        printf("%s %s\n", result == HD_SET_REFUSED ? "refused" : "memory", reason);
        return 0;
    }
    if (!set || reason || !compact(set, size)) return 1;
    for (int i = 0; i < (size > 1024 * 1024 ? 1 : 20); ++i) {
        if (hd_set_parse(&again, json, size, level, &reason) != HD_SET_OK || !same(set, again)) return 1;
        hd_set_free(again);
    }
    printf("ok %u %u %zu\n", (unsigned)set->part_count, (unsigned)set->art_count, set->bytes - sizeof(*set));
    for (uint32_t i = 0; i < set->part_count && set->part_count <= 64; ++i) {
        printf("part ");
        hex(set->parts[i].id);
        printf(" %u %u %d\n", (unsigned)set->parts[i].manifest_bytes, (unsigned)set->parts[i].arts, set->parts[i].starter);
    }
    for (uint32_t i = 0; i < set->art_count; ++i) {
        const char* path = set->strings + set->arts[i].path;
        if (hd_set_row(set, path) != i + 1) return 1;
        if (set->art_count > 64) continue;
        printf("art %s %u ", path, (unsigned)set->arts[i].part);
        hex(set->arts[i].source_sha256);
        puts("");
    }
    char beyond[600];
    snprintf(beyond, sizeof(beyond), "%s0", set->strings + set->arts[set->art_count - 1].path);
    if (hd_set_row(set, beyond) || hd_set_row(set, "") || hd_set_row(set, "zzz") || hd_set_row(set, "art/A.art")) return 1;
    hd_set_free(set);
    return 0;
}

typedef struct {
    json_malloc_t malloc;
    json_realloc_t realloc;
    json_free_t free;
} Triple;

static Triple installed(void)
{
    Triple t;
    json_get_alloc_funcs2(&t.malloc, &t.realloc, &t.free);
    return t;
}

static bool same_triple(Triple a, Triple b)
{
    return a.malloc == b.malloc && a.realloc == b.realloc && a.free == b.free;
}

static void* own_malloc(size_t size) { return malloc(size); }
static void* own_realloc(void* old, size_t size) { return realloc(old, size); }
static void own_free(void* p) { free(p); }

/* The library's default allocator and one that is not. */
static const Triple triples[2] = { { malloc, realloc, free }, { own_malloc, own_realloc, own_free } };

static void install(Triple t)
{
    json_set_alloc_funcs2(t.malloc, t.realloc, t.free);
}

static HdSetResult parse(HdSet** set, const char* json, size_t size, const char** reason)
{
    return hd_set_parse(set, json, size, HD_SET_READER_LEVEL, reason);
}

static int faults(const char* json, size_t size)
{
    HdSet *golden, *set;
    const char* reason;
    if (parse(&golden, json, size, &reason) != HD_SET_OK) return 1;
    size_t points = 0;
    for (int mode = 0; mode < 4; ++mode) {
        persistent = mode & 1;
        install(triples[mode >> 1]);
        for (fail_at = 1;; ++fail_at) {
            calls = 0;
            live = 0;
            hit = false;
            counting = true;
            HdSetResult result = parse(&set, json, size, &reason);
            counting = false;
            if (!same_triple(installed(), triples[mode >> 1])) return 2;
            if (!hit) { /* one past the last allocation: the plain result again */
                if (result != HD_SET_OK || live != 1 || !same(golden, set)) return 3;
                hd_set_free(set);
                break;
            }
            if (result != HD_SET_NO_MEMORY || set || strcmp(reason, "set_no_memory") || live) {
                fprintf(stderr, "allocation %zu mode %d: result %d, reason %s, live %ld\n", fail_at, mode, result, reason ? reason : "none", live);
                return 4;
            }
            ++points;
        }
    }
    hd_set_free(golden);
    printf("faults %zu\n", points);
    return 0;
}

static int without_growth(const char* json, size_t size)
{
    HdSet *golden, *set;
    const char* reason;
    if (parse(&golden, json, size, &reason) != HD_SET_OK) return 1;
    no_growth = counting = true;
    HdSetResult result = parse(&set, json, size, &reason);
    no_growth = counting = false;
    if (live != (result == HD_SET_OK) || !same_triple(installed(), triples[0])) return 2;
    if (result == HD_SET_OK && !same(golden, set)) return 3;
    puts(result == HD_SET_OK ? "ok" : reason);
    hd_set_free(set);
    hd_set_free(golden);
    return 0;
}

static int same_document(const char* json, size_t size)
{
    json_t* guarded;
    json_t* plain = json_loadb(json, size, JSON_REJECT_DUPLICATES, NULL);
    install(triples[1]);
    if (hd_json_parse(&guarded, json, size) != HD_JSON_OK || !same_triple(installed(), triples[1])) return 1;
    if (!plain || !json_equal(plain, guarded)) return 2;
    json_decref(guarded); /* outlives the guard; the installed free releases it */
    install(triples[0]);
    json_decref(plain);
    puts("same");
    return 0;
}

/* Both refusals are final, logged once and leave the allocator alone. */
static int unavailable(const char* json, size_t size, bool layout)
{
    HdSet* set;
    const char* reason;
    if (!layout) json_set_alloc_funcs(own_malloc, own_free);
    Triple before = installed();
    if (hd_json_open() != layout) return 1;
    other_layout = layout;
    for (int i = 0; i < 3; ++i) {
        calls = 0;
        counting = true;
        HdSetResult result = parse(&set, json, size, &reason);
        counting = false;
        if (result != HD_SET_UNAVAILABLE || set || strcmp(reason, "set_unavailable") || calls) return 2;
        if (!same_triple(installed(), before) || hd_json_open()) return 3;
        install(triples[0]); /* a usable allocator later changes nothing */
        before = triples[0];
    }
    puts("unavailable");
    return 0;
}

static const char* misuse_json;
static size_t misuse_size;
static bool misuse_ok;

static void misuse(void)
{
    HdSet* set;
    const char* reason;
    Triple before = installed();
    HdSetResult result = parse(&set, misuse_json, misuse_size, &reason);
    misuse_ok = result == HD_SET_NO_MEMORY && !set && same_triple(installed(), before);
}

static void* misuse_malloc(size_t size)
{
    static bool once;
    if (!once) {
        once = true;
        misuse();
    }
    return malloc(size);
}

static void* misuse_thread(void* unused)
{
    misuse();
    return unused;
}

/* Without asserts the wrong call parses nothing and the next right one works. */
static int misused(const char* mode, const char* json, size_t size)
{
    HdSet* set;
    const char* reason;
    pthread_t thread;
    Triple mine = triples[0];
    misuse_json = json;
    misuse_size = size;
    if (!strcmp(mode, "--unopened")) {
        misuse();
        if (!hd_json_open()) return 1;
    } else if (!strcmp(mode, "--thread")) {
        if (pthread_create(&thread, NULL, misuse_thread, NULL) || pthread_join(thread, NULL)) return 1;
    } else {
        mine = (Triple) { misuse_malloc, own_realloc, own_free };
        install(mine);
    }
    if (parse(&set, json, size, &reason) != HD_SET_OK || !misuse_ok || !same_triple(installed(), mine)) return 2;
    hd_set_free(set);
    puts("refused");
    return 0;
}

static int run(const char* mode, const char* json, size_t size, int level)
{
    if (!strcmp(mode, "--no-realloc") || !strcmp(mode, "--layout")) return unavailable(json, size, mode[2] == 'l');
    if (!strcmp(mode, "--unopened")) return misused(mode, json, size);
    if (!hd_json_open() || !hd_json_open()) return 1;
    if (!*mode) return print(json, size, level);
    if (!strcmp(mode, "--faults")) return faults(json, size);
    if (!strcmp(mode, "--no-growth")) return without_growth(json, size);
    if (!strcmp(mode, "--same")) return same_document(json, size);
    if (!strcmp(mode, "--reenter") || !strcmp(mode, "--thread")) return misused(mode, json, size);
    return 1;
}

int main(int argc, char** argv)
{
    if (argc == 2 && !strcmp(argv[1], "--asserts")) {
#ifdef NDEBUG
        puts("no");
#else
        puts("yes");
#endif
        return 0;
    }
    if (argc < 2 || argc > 3) return 1;
    bool mode = !strncmp(argv[1], "--", 2);
    if (mode && argc != 3) return 1;
    size_t size;
    char* json = read_file(argv[mode ? 2 : 1], &size);
    if (!json) return 1;
    int status = run(mode ? argv[1] : "", json, size, !mode && argc == 3 ? atoi(argv[2]) : HD_SET_READER_LEVEL);
    free(json);
    return status;
}
