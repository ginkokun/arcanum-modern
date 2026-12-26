/* Runs the real store reads and says why one failed: ok, shortage or damage.
 *   --manifest ROOT         one v1 root
 *   --image ROOT [STAGING]  the first image of the first row, with its pixels
 *   --open ROOT PATH        only the open: beneath the root, then as an image of a pack
 *   --active STORE          the pack the store's active file names
 *   --staging ROOT BYTES    every staging cap up to BYTES: too small is damage
 *   --faults ROOT           fails every call with every errno, and every allocation
 *   --no-realloc ROOT       the installed JSON allocator has no realloc
 *   --store STORE           the store of the process, one command per line of input
 *   --store-faults STORE    the same faults, opening a set and listing its parts
 *   --parts STORE [BUDGET]  a set and its part tables, one command per line of input
 *   --part-faults STORE     the same faults, up to a lease of every part
 *   --marker-faults STORE   the same faults while part 0, which is damaged, is quarantined
 *   --scale STORE SET   time and memory of opening the set, and of finding each of its rows
 *   --part-scratch STORE    the largest memory one lease of part 0 takes */
#define _GNU_SOURCE
#include "hd_group.h"
#include "hd_json.h"
#include "hd_part.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <malloc.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { OPEN,
    OPENAT,
    OPENAT2,
    FDOPENDIR,
    READDIR,
    FSTAT,
    FDOPEN,
    FREAD,
    FGETC,
    KINDS };
static const char* const kinds[KINDS] = { "open", "openat", "openat2", "fdopendir", "readdir", "fstat", "fdopen", "fread", "fgetc" };
static const int shortages[] = { ENOMEM, EMFILE, ENFILE, EINTR };
static const int damages[] = { EIO, EACCES, ENOENT, ELOOP, EXDEV, ENOSYS, EAGAIN, EPERM };

static bool counting, persistent, cut_short;
static int inject, hit_kind;
static size_t calls, fail_call, allocations, fail_allocation;
static bool hit;
static long live;
static size_t held, peak;

static void took(void* p)
{
    if (!counting || !p) return;
    held += malloc_usable_size(p);
    if (held > peak) peak = held;
}

static void gave(void* p)
{
    if (counting && p) held -= malloc_usable_size(p);
}

/* True if this call must fail now, with errno set. */
static bool fails(int kind)
{
    if (!counting || ++calls != fail_call) return false;
    hit = true;
    hit_kind = kind;
    errno = inject;
    return true;
}

static bool refuse(void)
{
    if (!counting) return false;
    ++allocations;
    if (!fail_allocation || allocations < fail_allocation || (allocations > fail_allocation && !persistent)) return false;
    hit = true;
    errno = 0; /* the reason must not come from errno */
    return true;
}

/* A cleanup may leave any errno behind. This one names the other outcome. */
static void clobber(void)
{
    if (counting) errno = inject == ENOMEM || inject == EMFILE || inject == ENFILE || inject == EINTR ? EIO : ENOMEM;
}

int __real_open(const char* path, int flags, ...);
int __real_openat(int fd, const char* path, int flags, ...);
long __real_syscall(long number, ...);
DIR* __real_fdopendir(int fd);
struct dirent* __real_readdir(DIR* dir);
int __real_fstat(int fd, struct stat* st);
FILE* __real_fdopen(int fd, const char* mode);
size_t __real_fread(void* out, size_t size, size_t count, FILE* fp);
size_t __real___fread_chk(void* out, size_t room, size_t size, size_t count, FILE* fp);
int __real_fgetc(FILE* fp);
int __real_close(int fd);
int __real_closedir(DIR* dir);
void* __real_malloc(size_t size);
void* __real_calloc(size_t count, size_t size);
void* __real_realloc(void* old, size_t size);
void __real_free(void* p);

/* Only the marker of a quarantined part creates a file. */
int __wrap_open(const char* path, int flags, ...) { return fails(OPEN) ? -1 : __real_open(path, flags, 0); }
int __wrap_openat(int fd, const char* path, int flags, ...)
{
    int mode = 0;
    if (flags & O_CREAT) {
        va_list args;
        va_start(args, flags);
        mode = va_arg(args, int);
        va_end(args);
    }
    return fails(OPENAT) ? -1 : __real_openat(fd, path, flags, mode);
}
DIR* __wrap_fdopendir(int fd) { return fails(FDOPENDIR) ? NULL : __real_fdopendir(fd); }
struct dirent* __wrap_readdir(DIR* dir) { return fails(READDIR) ? NULL : __real_readdir(dir); }
int __wrap_fstat(int fd, struct stat* st) { return fails(FSTAT) ? -1 : __real_fstat(fd, st); }
FILE* __wrap_fdopen(int fd, const char* mode) { return fails(FDOPEN) ? NULL : __real_fdopen(fd, mode); }

long __wrap_syscall(long number, ...)
{
    if (fails(OPENAT2)) return -1;
    long a[6];
    va_list args;
    va_start(args, number);
    for (int i = 0; i < 6; ++i)
        a[i] = va_arg(args, long);
    va_end(args);
    return __real_syscall(number, a[0], a[1], a[2], a[3], a[4], a[5]);
}

/* Writing to a stream opened for reading sets its error flag for real. */
static void break_stream(FILE* fp)
{
    int reason = errno;
    fputc('x', fp);
    errno = reason;
}

size_t __wrap_fread(void* out, size_t size, size_t count, FILE* fp)
{
    if (counting && cut_short) { /* the file shrank: a clean end and an errno that means nothing */
        size_t n = __real_fread(out, size, count - 1, fp);
        errno = ENOMEM;
        return n;
    }
    if (!fails(FREAD)) return __real_fread(out, size, count, fp);
    break_stream(fp);
    return 0;
}

/* The same call as a hardened build spells it. */
size_t __wrap___fread_chk(void* out, size_t room, size_t size, size_t count, FILE* fp)
{
    (void)room;
    return __wrap_fread(out, size, count, fp);
}

int __wrap_fgetc(FILE* fp)
{
    if (!fails(FGETC)) return __real_fgetc(fp);
    break_stream(fp);
    return EOF;
}

int __wrap_close(int fd)
{
    int result = __real_close(fd);
    clobber();
    return result;
}

int __wrap_closedir(DIR* dir)
{
    int result = __real_closedir(dir);
    clobber();
    return result;
}

void* __wrap_malloc(size_t size)
{
    void* p = refuse() ? NULL : __real_malloc(size);
    if (counting && p) ++live;
    took(p);
    return p;
}

void* __wrap_calloc(size_t count, size_t size)
{
    void* p = refuse() ? NULL : __real_calloc(count, size);
    if (counting && p) ++live;
    took(p);
    return p;
}

void* __wrap_realloc(void* old, size_t size)
{
    if (refuse()) return NULL;
    gave(old);
    void* p = __real_realloc(old, size);
    if (counting && p && !old) ++live;
    took(p);
    return p;
}

void __wrap_free(void* p)
{
    if (counting && p) --live;
    gave(p);
    __real_free(p);
}

static const char* name(HdReadResult result)
{
    return result == HD_READ_OK ? "ok" : result == HD_READ_SHORTAGE ? "shortage"
        : result == HD_READ_DAMAGE                                  ? "damage"
                                                                    : "unknown";
}

static int descriptors(void)
{
    int count = 0;
    DIR* dir = opendir("/proc/self/fd");
    while (dir && __real_readdir(dir))
        ++count;
    if (dir) __real_closedir(dir);
    return count;
}

/* One operation from open to cleanup. *rows says whether the optional index exists. */
typedef struct {
    const char* root;
    const HdManifest* pack; /* NULL: load the manifest itself */
    unsigned char* pixels; /* NULL: check the image and drop it */
    size_t staging;
    const char* store; /* not NULL: open it and list its parts */
    bool parts; /* then lease each of them */
} Work;

static json_t* first_image(const HdManifest* pack)
{
    json_t* row = json_array_get(json_object_get(pack->document, "resources"), 0);
    return json_array_get(json_object_get(row, "frames"), 0);
}

static HdImage shape(const HdManifest* pack, unsigned char* pixels)
{
    json_t* size = json_object_get(first_image(pack), "logical_size");
    return (HdImage) { 2 * (int)json_integer_value(json_array_get(size, 0)), 2 * (int)json_integer_value(json_array_get(size, 1)), pixels };
}

/* The reason tells a shortage; the state must match the outcome. */
static HdReadResult store_work(const char* path, bool parts)
{
    HdStore store;
    hd_store_open(&store, path);
    HdReadResult result = HD_READ_DAMAGE;
    if (store.kind == HD_STORE_SET) {
        if (store.reason) exit(9);
        result = hd_store_list(&store);
        for (uint32_t i = 0; i < store.set->part_count; ++i)
            if (hd_store_part(&store, i) != (result == HD_READ_OK ? HD_PART_READY : HD_PART_PENDING)) exit(9);
        for (uint32_t i = 0; parts && result == HD_READ_OK && i < store.set->part_count; ++i) {
            HdPartLease lease;
            HdPartResult leased = hd_part_lease(&store, i, &lease);
            if (leased == HD_PART_OPEN) {
                if (!lease.table || lease.folder < 0) exit(9);
                hd_part_return(&store, i);
            } else {
                if (lease.table || lease.folder >= 0 || hd_store_leases(&store)) exit(9);
                result = leased == HD_PART_SHORTAGE ? HD_READ_SHORTAGE : HD_READ_DAMAGE;
            }
        }
    } else {
        const char* why = store.reason ? store.reason : "";
        bool early = !strcmp(why, "store_io");
        if (early || !strcmp(why, "set_io") || !strcmp(why, "set_no_memory")) result = HD_READ_SHORTAGE;
        /* Before the kind is known nothing may be refused. */
        if (store.kind != (early || !*why ? HD_STORE_NONE : HD_STORE_REFUSED)) exit(9);
        if (store.set || store.parts || store.root_fd >= 0) exit(9);
    }
    hd_store_close(&store);
    return result;
}

static int store_commands(const char* path)
{
    static const char* const names[] = { "none", "v1", "refused", "set" };
    const HdStore* store = NULL;
    char line[16];
    while (fgets(line, sizeof(line), stdin)) {
        line[strcspn(line, "\n")] = 0;
        if (!strcmp(line, "v1")) {
            HdManifest any;
            char version[65];
            int fd = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
            bool named = fd >= 0 && hd_pointer_read(version, fd) == HD_READ_OK;
            if (fd >= 0) close(fd);
            bool found = hd_manifest_active(&any, path);
            puts(found ? "active" : named ? "failed"
                                          : "none");
            if (found) hd_manifest_close(&any);
        } else if (!strcmp(line, "toggle")) {
            SDL_setenv_unsafe("ARC_HD_STORE", path, 1);
            bool hd = hd_live_pack(true, 16384);
            if (hd_live_pack(false, 0) || hd_live_pack(true, 16384) != hd || hd_live_pack(false, 0)) return 9;
            puts(hd ? "hd" : "none");
        } else {
            calls = 0;
            counting = true;
            if (!strcmp(line, "start")) store = hd_store_start(path);
            if (!strcmp(line, "load")) hd_store_refresh();
            if (!strcmp(line, "stop")) hd_store_stop();
            counting = false;
            printf("%s", names[store->kind]);
            if (store->reason) printf(" %s", store->reason);
            if (store->set) putchar(' ');
            for (uint32_t i = 0; store->set && i < store->set->part_count; ++i)
                putchar(hd_store_part(store, i) == HD_PART_READY ? 'R' : 'P');
            printf(" calls %zu\n", calls);
        }
        fflush(stdout);
    }
    hd_store_stop();
    return 0;
}

static void show_table(const HdStore* store, const HdPartTable* table)
{
    for (uint32_t i = 0; i < table->art_count; ++i) {
        const HdPartArt* art = &table->arts[i];
        if (hd_part_art(table, art->row) != art) exit(9);
        printf(" %s %d %d %d %d %d", store->set->strings + store->set->arts[art->row - 1].path, art->scale, art->rotations, art->count,
            art->fps, art->action);
        for (uint32_t k = 0; k < art->frames; ++k) {
            const HdPartFrame* f = &table->frames[art->first + k];
            char sha[65];
            hd_digest_text(sha, f->image_sha256);
            printf(" %d %d %d %d %d %d %d %d %d %s %s", f->rotation, f->frame, f->palette, f->size[0], f->size[1], f->anchor[0],
                f->anchor[1], f->offset[0], f->offset[1], table->strings + f->image, sha);
        }
    }
}

static int part_commands(const char* path, size_t budget)
{
    static const char* const names[] = { "open", "pending", "shortage", "no_room", "damage" };
    HdStore store;
    int before = descriptors();
    hd_store_open(&store, path);
    if (store.kind != HD_STORE_SET) return 1;
    if (budget) store.budget = store.set->bytes + budget;
    char line[32], word[16];
    while (fgets(line, sizeof(line), stdin)) {
        unsigned part = 0;
        if (sscanf(line, "%15s %u", word, &part) < 1 || part >= store.set->part_count) return 1;
        HdPartLease lease;
        calls = 0;
        counting = true;
        HdPartResult result = HD_PART_OPEN;
        if (!strcmp(word, "load")) {
            if (hd_store_list(&store) != HD_READ_OK) return 1;
        } else if (!strcmp(word, "drop")) {
            hd_part_return(&store, part);
        } else {
            result = hd_part_lease(&store, part, &lease);
        }
        counting = false;
        printf("%s", names[result]);
        if (!strcmp(word, "show") && result == HD_PART_OPEN) show_table(&store, lease.table);
        if ((!strcmp(word, "use") || !strcmp(word, "show")) && result == HD_PART_OPEN) hd_part_return(&store, part);
        unsigned tables = 0;
        size_t bytes = 0;
        for (size_t i = 0; i < HD_PARTS_OPEN; ++i) {
            if (!store.open[i].table) continue;
            ++tables;
            bytes += store.open[i].table->bytes;
        }
        if (bytes != store.table_bytes) return 9;
        printf(" | tables %u bytes %zu leases %u calls %zu\n", tables, bytes, hd_store_leases(&store), calls);
        fflush(stdout);
    }
    hd_store_close(&store);
    return descriptors() == before ? 0 : 9;
}

/* Whatever fails, the part is quarantined or untouched and held, never usable,
 * and nothing leaks. Returns through the marker count how often it was left. */
static int marker_faults(const char* path)
{
    size_t points = 0, held_parts = 0, unmarked = 0;
    for (size_t e = 0; e < 12; ++e) {
        inject = e < 4 ? shortages[e] : damages[e - 4];
        for (fail_call = 1;; ++fail_call) {
            HdStore store;
            HdPartLease lease;
            hd_store_open(&store, path);
            if (store.kind != HD_STORE_SET || hd_store_list(&store) != HD_READ_OK) return 1;
            char marker[512];
            int length = snprintf(marker, sizeof(marker), "%s/reports/", path);
            hd_digest_text(marker + length, store.set->parts[0].id);
            strcat(marker, ".quarantine");
            unlink(marker);
            int before = descriptors();
            calls = 0;
            live = 0;
            hit = false;
            counting = true;
            HdPartResult result = hd_part_lease(&store, 0, &lease);
            counting = false;
            if (live || descriptors() != before) return 2;
            HdPartState state = hd_store_part(&store, 0);
            bool left = !access(marker, F_OK);
            if (result == HD_PART_SHORTAGE) {
                if (!hit || state != HD_PART_READY || !hd_store_held(&store, 0) || store.quarantined || left) return 3;
                ++held_parts;
            } else if (result != HD_PART_DAMAGE || state != HD_PART_QUARANTINED || store.quarantined != 1 || (!left && !hit)) {
                return 4;
            } else if (!left) {
                ++unmarked;
            }
            unlink(marker);
            if (hd_part_lease(&store, 0, &lease) != result || !access(marker, F_OK)) return 5;
            hd_store_close(&store);
            if (!hit) break;
            ++points;
        }
    }
    printf("%zu held %zu unmarked %zu\n", points, held_parts, unmarked);
    return 0;
}

void rw_sha256(const void*, size_t, uint8_t*); /* of the shared codec */

static double seconds(void)
{
    return SDL_GetTicksNS() / 1e9;
}

static int scale(const char* path, const char* json)
{
    double best = 1e9, worst = 0;
    HdStore store;
    size_t size;
    HdSet* parsed;
    const char* reason;
    uint8_t digest[32];
    char* bytes = SDL_LoadFile(json, &size);
    if (!bytes || !hd_json_open()) return 4;
    double start = seconds();
    rw_sha256(bytes, size, digest);
    double hashing = seconds() - start;
    start = seconds();
    if (hd_set_parse(&parsed, bytes, size, HD_SET_READER_LEVEL, &reason) != HD_SET_OK) return 4;
    double parsing = seconds() - start;
    hd_set_free(parsed);
    SDL_free(bytes);
    for (int i = 0; i < 5; ++i) {
        double start = seconds();
        hd_store_open(&store, path);
        double took = seconds() - start;
        if (store.kind != HD_STORE_SET) return 1;
        if (took < best) best = took;
        if (took > worst) worst = took;
        if (i < 4) hd_store_close(&store);
    }
    start = seconds();
    if (hd_store_list(&store) != HD_READ_OK) return 2;
    double listing = seconds() - start;
    const HdSet* set = store.set;
    char missing[600];
    unsigned found = 0;
    start = seconds();
    for (uint32_t row = 0; row < set->art_count; ++row)
        found += hd_set_row(set, set->strings + set->arts[row].path) == row + 1;
    double hit = seconds() - start;
    start = seconds();
    for (uint32_t row = 0; row < set->art_count; ++row) {
        snprintf(missing, sizeof(missing), "%s0", set->strings + set->arts[row].path);
        found += hd_set_row(set, missing) != 0;
    }
    double miss = seconds() - start;
    uint32_t ready = 0;
    for (uint32_t i = 0; i < set->part_count; ++i)
        ready += hd_store_part(&store, i) == HD_PART_READY;
    if (found != set->art_count) return 3;
    printf("parts %u arts %u ready %u resident %zu open_ms %.1f worst_ms %.1f hash_ms %.1f parse_ms %.1f list_ms %.2f hit_ns %.0f miss_ns %.0f\n",
        (unsigned)set->part_count, (unsigned)set->art_count, (unsigned)ready, set->bytes + set->part_count, best * 1e3, worst * 1e3, hashing * 1e3, parsing * 1e3,
        listing * 1e3, hit * 1e9 / set->art_count, miss * 1e9 / set->art_count);
    hd_store_close(&store);
    return 0;
}

static int part_scratch(const char* path)
{
    HdStore store;
    hd_store_open(&store, path);
    if (store.kind != HD_STORE_SET || hd_store_list(&store) != HD_READ_OK) return 1;
    HdPartLease lease;
    held = peak = 0;
    counting = true;
    HdPartResult result = hd_part_lease(&store, 0, &lease);
    counting = false;
    if (result != HD_PART_OPEN) return 2;
    printf("%u %zu %zu %zu\n", store.set->parts[0].manifest_bytes, peak, held, lease.table->bytes);
    hd_part_return(&store, 0);
    hd_store_close(&store);
    return 0;
}

static HdReadResult work(const Work* w, bool* rows)
{
    *rows = true;
    if (w->store) return store_work(w->store, w->parts);
    if (w->pack) {
        HdImage image = shape(w->pack, w->pixels);
        return hd_image_read(w->pack, first_image(w->pack), &image, w->staging, 16384);
    }
    HdManifest pack;
    HdReadResult result = hd_manifest_load(&pack, w->root);
    if (result == HD_READ_OK) {
        *rows = pack.rows != NULL;
        const char* path = json_string_value(json_object_get(json_array_get(json_object_get(pack.document, "resources"), 0), "art_path"));
        if (hd_manifest_row(&pack, path) != 1) exit(9);
    } else if (pack.document || pack.by_art || pack.rows || pack.root_fd >= 0) {
        exit(9);
    }
    hd_manifest_close(&pack);
    return result;
}

static HdReadResult counted(const Work* w, bool* rows)
{
    int before = descriptors();
    calls = allocations = 0;
    live = 0;
    hit = false;
    counting = true;
    HdReadResult result = work(w, rows);
    counting = false;
    if (live || descriptors() != before) {
        fprintf(stderr, "call %zu allocation %zu: %ld blocks or a descriptor leaked\n", fail_call, fail_allocation, live);
        exit(9);
    }
    return result;
}

static int sweep(const Work* w, const char* label, size_t optional)
{
    size_t points = 0, at[KINDS] = { 0 }, blocks = 0;
    bool rows;
    for (size_t e = 0; e < 12; ++e) {
        HdReadResult wanted = e < 4 ? HD_READ_SHORTAGE : HD_READ_DAMAGE;
        inject = e < 4 ? shortages[e] : damages[e - 4];
        for (fail_call = 1;; ++fail_call) {
            HdReadResult result = counted(w, &rows);
            if (!hit) {
                if (result != HD_READ_OK) return 2;
                break;
            }
            if (result != wanted) {
                fprintf(stderr, "%s: %s (call %zu) with errno %d: %s\n", label, kinds[hit_kind], fail_call, inject, name(result));
                return 3;
            }
            ++at[hit_kind];
            ++points;
        }
    }
    fail_call = 0;
    for (int mode = 0; mode < 2; ++mode) {
        persistent = mode;
        size_t kept = 0;
        for (fail_allocation = 1;; ++fail_allocation) {
            HdReadResult result = counted(w, &rows);
            if (!hit) {
                if (result != HD_READ_OK) return 4;
                break;
            }
            /* Without the optional index the manifest is still good. */
            if (result == HD_READ_OK && !rows) {
                ++kept;
            } else if (result != HD_READ_SHORTAGE) {
                fprintf(stderr, "%s: allocation %zu mode %d: %s\n", label, fail_allocation, mode, name(result));
                return 5;
            }
            ++blocks;
        }
        if (kept != optional) return 6;
    }
    fail_allocation = 0;
    cut_short = true;
    HdReadResult result = counted(w, &rows);
    cut_short = false;
    if (result != HD_READ_DAMAGE) return 7;
    printf("%s calls %zu allocations %zu:", label, points, blocks);
    for (int k = 0; k < KINDS; ++k) {
        if (at[k]) printf(" %s", kinds[k]);
    }
    puts("");
    return 0;
}

static void* own_malloc(size_t size) { return malloc(size); }
static void own_free(void* p) { free(p); }

int main(int argc, char** argv)
{
    if (argc < 3 || argc > 4) return 1;
    const char *mode = argv[1], *root = argv[2];
    if (!strcmp(mode, "--open")) {
        FILE* fp;
        HdManifest any = { .root_fd = open(root, O_RDONLY | O_DIRECTORY | O_CLOEXEC) };
        const char* path = argc == 4 ? argv[3] : "";
        printf("%s ", name(hd_open_beneath_result(&fp, any.root_fd, path)));
        if (fp) fclose(fp);
        puts(name(hd_manifest_open_image_result(&fp, &any, path)));
        if (fp) fclose(fp);
        close(any.root_fd);
        return 0;
    }
    if (!strcmp(mode, "--active")) {
        HdManifest any;
        bool found = hd_manifest_active(&any, root);
        puts(found ? "active" : "none");
        if (found) hd_manifest_close(&any);
        return 0;
    }
    if (!strcmp(mode, "--store")) return store_commands(root);
    if (!strcmp(mode, "--store-faults")) {
        /* The first parse of a process also seeds the library, which may fail unnoticed. */
        if (store_work(root, false) != HD_READ_OK) return 1;
        return sweep(&(Work) { .store = root }, "store", 0);
    }
    if (!strcmp(mode, "--part-faults")) {
        if (store_work(root, true) != HD_READ_OK) return 1;
        return sweep(&(Work) { .store = root, .parts = true }, "parts", 0);
    }
    if (!strcmp(mode, "--parts")) return part_commands(root, argc == 4 ? strtoull(argv[3], NULL, 10) : 0);
    if (!strcmp(mode, "--marker-faults")) return marker_faults(root);
    if (!strcmp(mode, "--scale")) return argc == 4 ? scale(root, argv[3]) : 1;
    if (!strcmp(mode, "--part-scratch")) return part_scratch(root);
    size_t staging = argc == 4 ? strtoull(argv[3], NULL, 10) : (size_t)1 << 20;
    if (!strcmp(mode, "--no-realloc")) json_set_alloc_funcs(own_malloc, own_free);
    HdManifest pack;
    HdReadResult result = hd_manifest_load(&pack, root);
    if (!strcmp(mode, "--manifest") || !strcmp(mode, "--no-realloc")) {
        puts(name(result));
        hd_manifest_close(&pack);
        return 0;
    }
    if (result != HD_READ_OK) return 1;
    HdImage image = shape(&pack, NULL);
    size_t bytes = (size_t)image.w * image.h * 4;
    image.rgba = calloc(1, bytes);
    if (!image.rgba) return 1;
    int status = 0;
    if (!strcmp(mode, "--image")) {
        HdImage dropped = shape(&pack, NULL);
        result = hd_image_read(&pack, first_image(&pack), &image, staging, 16384);
        if (hd_image_read(&pack, first_image(&pack), &dropped, staging, 16384) != result) status = 8;
        printf("%s\n", name(result));
        for (size_t i = 0; result == HD_READ_OK && i < bytes; ++i)
            printf("%02x", image.rgba[i]);
        puts("");
    } else if (!strcmp(mode, "--staging")) {
        size_t limit = staging, enough = 0;
        for (staging = 0; staging <= limit && !status; ++staging) {
            result = hd_image_read(&pack, first_image(&pack), &image, staging, 16384);
            if (result == HD_READ_OK && !enough) enough = staging;
            if (result != (enough ? HD_READ_OK : HD_READ_DAMAGE)) status = 8;
        }
        printf("%zu\n", enough);
    } else if (!strcmp(mode, "--faults")) {
        status = sweep(&(Work) { .root = root }, "manifest", 1);
        if (!status) status = sweep(&(Work) { .pack = &pack, .pixels = image.rgba, .staging = staging }, "image", 0);
        if (!status) status = sweep(&(Work) { .pack = &pack, .staging = staging }, "dropped", 0);
    } else {
        status = 1;
    }
    free(image.rgba);
    hd_manifest_close(&pack);
    return status;
}
