#define _GNU_SOURCE
#include "hd_manifest.h"
#include "hd_json.h"
#include "hd_provenance.h"

#include <SDL3/SDL_stdinc.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/openat2.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#define ALNUM "0123456789abcdefghijklmnopqrstuvwxyz"
#define SEGMENT ALNUM "_-"
#define MANIFEST_LIMIT (16 * 1024 * 1024)

static const char *str(json_t *obj, const char *key)
{
    const char *s = json_string_value(json_object_get(obj, key));
    return s ? s : "";
}

static int canonical(const char *s, int image)
{
    const char *prefix = image ? "images/" : "art/", *slash;
    if (!s || strlen(s) > 512 || strncmp(s, prefix, strlen(prefix))) return 0;
    s += strlen(prefix);
    while ((slash = strchr(s, '/'))) {
        if (slash == s || strspn(s, SEGMENT) != (size_t)(slash - s)) return 0;
        s = slash + 1;
    }
    size_t n = strlen(s);
    if (n <= 4 || strcmp(s + n - 4, image ? ".png" : ".art")) return 0;
    return image ? strspn(s, SEGMENT) == n - 4 : strspn(s, SEGMENT ".") == n;
}

bool hd_manifest_art_path(const char* path)
{
    return canonical(path, 0);
}

static int version(const char *s)
{
    int end = 0;
    sscanf(s, "%*[0123456789].%*[0123456789].%*[0123456789]%n", &end);
    return end != 0 && !s[end];
}

static int digest(const char *s)
{
    return strlen(s) == 64 && strspn(s, "0123456789abcdef") == 64;
}

static int integer(json_t *v, int lo, int hi)
{
    double n = json_number_value(v);
    return json_is_number(v) && n >= lo && n <= hi && n == (int64_t)n;
}

static int index_of(json_t *obj, const char *key, int hi)
{
    json_t *v = json_object_get(obj, key);
    return integer(v, 0, hi) ? (int)json_number_value(v) : -1;
}

static int pair(json_t *v, int lo, int hi)
{
    return json_array_size(v) == 2 && integer(json_array_get(v, 0), lo, hi)
        && integer(json_array_get(v, 1), lo, hi);
}

static int resource_ok(json_t *r)
{
    int scale = index_of(r, "scale", 4), rotations = index_of(r, "rotations", 8);
    int count = index_of(r, "frames_per_rotation", 4096);
    json_t *frames = json_object_get(r, "frames"), *v;
    size_t n = json_array_size(frames), i;
    if (json_object_size(r) != 8 || !canonical(str(r, "art_path"), 0)
        || !digest(str(r, "source_sha256")) || (scale != 2 && scale != 4)
        || (rotations != 1 && rotations != 8) || count < 1
        || !integer(json_object_get(r, "fps"), 1, 1000)
        // The native one-based action marker can name the final frame.
        || !integer(json_object_get(r, "action_frame"), -1, count)
        || !n || n > 131072) return 0;

    uint32_t seen[4096] = {0}; /* bounded independently of declared counts */
    json_array_foreach(frames, i, v) {
        int f = index_of(v, "frame", count - 1), d = index_of(v, "rotation", rotations - 1);
        int p = index_of(v, "palette", 3);
        if (json_object_size(v) != 8 || f < 0 || d < 0 || p < 0
            || !pair(json_object_get(v, "logical_size"), 1, 16384)
            || !pair(json_object_get(v, "anchor"), INT32_MIN, INT32_MAX)
            || !pair(json_object_get(v, "offset"), INT32_MIN, INT32_MAX)
            || !canonical(str(v, "image"), 1) || !digest(str(v, "image_sha256"))) return 0;
        uint32_t bit = UINT32_C(1) << (8 * p + d);
        if (seen[f] & bit) return 0;
        seen[f] |= bit;
    }
    return 1;
}

/* Without an index it checks everything but repeated paths. */
static HdReadResult index_resources(json_t* index, json_t* doc)
{
    const char *id = str(doc, "pack_id");
    json_t *res = json_object_get(doc, "resources"), *entry;
    size_t i, n = json_array_size(res);
    if (json_object_size(doc) != 5 || !integer(json_object_get(doc, "schema_version"), 1, 1)
        || !*id || !strchr(ALNUM, *id) || strlen(id) > 64 || id[strspn(id, SEGMENT ".")]
        || !version(str(doc, "pack_version")) || strcmp(str(doc, "pixel_format"), "rgba8-srgb-straight")
        || !n || n > 100000) return HD_READ_DAMAGE;
    json_array_foreach(res, i, entry) {
        const char *path = str(entry, "art_path");
        if (!resource_ok(entry) || (index && json_object_get(index, path))) return HD_READ_DAMAGE;
        /* Both values are valid here, so only an allocation can fail. */
        if (index && json_object_set(index, path, entry)) return HD_READ_SHORTAGE;
    }
    return HD_READ_OK;
}

bool hd_manifest_valid(json_t* document)
{
    return index_resources(NULL, document) == HD_READ_OK;
}

/* Keep the validated v1 JSON and its existing by_art index unchanged. This
 * optional lookup accelerates numeric bookkeeping IDs without adding a new
 * reason to reject the manifest if memory is short. */
struct HdManifestRow {
    const char* path;
    uint32_t number;
};

uint32_t hd_manifest_row_count(const HdManifest* pack)
{
    /* index_resources has already bounded this at 100000. */
    return (uint32_t)json_array_size(json_object_get(pack->document, "resources"));
}

static int row_order(const void* a, const void* b)
{
    return strcmp(((const HdManifestRow*)a)->path, ((const HdManifestRow*)b)->path);
}

static HdManifestRow* index_rows(const HdManifest* pack)
{
    uint32_t count = hd_manifest_row_count(pack);
    HdManifestRow* rows = malloc(count * sizeof(*rows));
    if (!rows) return NULL;
    json_t* resources = json_object_get(pack->document, "resources");
    for (uint32_t i = 0; i < count; ++i) {
        rows[i] = (HdManifestRow) { str(json_array_get(resources, i), "art_path"), i + 1 };
    }
    qsort(rows, count, sizeof(*rows), row_order);
    return rows;
}

uint32_t hd_manifest_row(const HdManifest* pack, const char* path)
{
    uint32_t count = hd_manifest_row_count(pack);
    if (pack->rows) {
        uint32_t low = 0, high = count;
        while (low < high) {
            uint32_t mid = low + (high - low) / 2;
            int order = strcmp(path, pack->rows[mid].path);
            if (!order) return pack->rows[mid].number;
            if (order < 0)
                high = mid;
            else
                low = mid + 1;
        }
    } else {
        /* Allocation of the optional index must not change any decision.
         * The existing index still proves which resource owns this path. */
        json_t* resource = json_object_get(pack->by_art, path);
        if (!resource) return 0;
        json_t* resources = json_object_get(pack->document, "resources");
        for (uint32_t i = 0; i < count; ++i)
            if (json_array_get(resources, i) == resource) return i + 1;
    }
    return 0;
}

/* Takes errno of the failing call, before a cleanup can overwrite it. */
HdReadResult hd_read_fault(int error)
{
    return error == ENOMEM || error == EMFILE || error == ENFILE || error == EINTR ? HD_READ_SHORTAGE : HD_READ_DAMAGE;
}

/* Hands every name of a folder to see, which answers false to stop with damage.
 * Consumes fd. After any other result than HD_READ_OK the names are not complete. */
static HdReadResult list_names(int fd, bool (*see)(void* data, const char* name), void* data)
{
    DIR *dir = fdopendir(fd);
    if (!dir) {
        HdReadResult result = hd_read_fault(errno);
        close(fd);
        return result;
    }
    HdReadResult result = HD_READ_OK;
    size_t remaining = HD_MAX_PROVENANCE_ENTRIES;
    for (;;) {
        errno = 0;
        struct dirent* e = readdir(dir);
        if (!e) {
            if (errno) result = hd_read_fault(errno);
            break;
        }
        if (!remaining-- || !see(data, e->d_name)) {
            result = HD_READ_DAMAGE;
            break;
        }
    }
    closedir(dir);
    return result;
}

typedef struct {
    const char* name;
    bool found;
} Spelling;

static bool see_spelling(void* data, const char* name)
{
    Spelling* wanted = data;
    if (!strcmp(name, wanted->name)) return wanted->found = true;
    return SDL_strcasecmp(name, wanted->name) != 0;
}

/* Case-insensitive hosts must not silently open a differently spelled component. */
static HdReadResult unique_spelling(int fd, const char* name)
{
    Spelling wanted = { name, false };
    HdReadResult result = list_names(fd, see_spelling, &wanted);
    return result == HD_READ_OK && !wanted.found ? HD_READ_DAMAGE : result;
}

/* Enumeration checks spelling; only the kernel resolves a prefix or name beneath root. */
static HdReadResult open_beneath(int* out, int root, const char* path, uint64_t last)
{
    if (!path || !*path || strlen(path) > 512) return HD_READ_DAMAGE;
    struct open_how how = { .resolve = RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS | RESOLVE_NO_XDEV };
    char prefix[513], *name = prefix;
    strcpy(prefix, path);
    int fd = openat(root, ".", O_DIRECTORY | O_RDONLY | O_CLOEXEC);
    while (fd >= 0) {
        char *slash = strchr(name, '/');
        if (slash) *slash = 0;
        HdReadResult listed = unique_spelling(fd, name); /* consumes directory fd */
        if (listed != HD_READ_OK) return listed;
        how.flags = O_RDONLY | O_NONBLOCK | O_CLOEXEC | (slash ? O_DIRECTORY : last);
        fd = syscall(SYS_openat2, root, prefix, &how, sizeof(how));
        if (!slash) break;
        *slash = '/';
        name = slash + 1;
    }
    if (fd < 0) return hd_read_fault(errno); /* including an unavailable openat2; no weaker fallback */
    *out = fd;
    return HD_READ_OK;
}

HdReadResult hd_open_folder_beneath(int* out, int root, const char* path)
{
    return open_beneath(out, root, path, O_DIRECTORY);
}

HdReadResult hd_list_beneath(int root, const char* path, bool (*see)(void* data, const char* name), void* data)
{
    int fd;
    HdReadResult result = hd_open_folder_beneath(&fd, root, path);
    return result == HD_READ_OK ? list_names(fd, see, data) : result;
}

HdReadResult hd_open_beneath_result(FILE** out, int root, const char* path)
{
    *out = NULL;
    int fd;
    HdReadResult result = open_beneath(&fd, root, path, O_NOCTTY);
    if (result != HD_READ_OK) return result;
    struct stat st;
    if (fstat(fd, &st))
        result = hd_read_fault(errno);
    else if (!S_ISREG(st.st_mode))
        result = HD_READ_DAMAGE;
    else if (!(*out = fdopen(fd, "rb")))
        result = hd_read_fault(errno);
    if (!*out) close(fd);
    return result;
}

FILE* hd_open_beneath(int root, const char* path)
{
    FILE* fp;
    hd_open_beneath_result(&fp, root, path);
    return fp;
}

/* Recheck spelling and file identity beneath the actual winning loose root. */
bool hd_loose_unique(char *resolved, const char *logical, FILE *winner)
{
    size_t n=strlen(resolved), k=strlen(logical);
    if (n<=k || resolved[n-k-1]!='/' || SDL_strcasecmp(resolved+n-k,logical)) return false;
    resolved[n-k-1]=0;
    int root=open(resolved,O_RDONLY|O_DIRECTORY|O_CLOEXEC);
    if (root<0) return false;
    FILE *proof=hd_open_beneath(root,resolved+n-k);
    close(root);
    struct stat a,b;
    bool ok=proof && !fstat(fileno(proof),&a) && !fstat(fileno(winner),&b) && a.st_dev==b.st_dev && a.st_ino==b.st_ino;
    if (proof) fclose(proof);
    return ok;
}

HdReadResult hd_manifest_open_image_result(FILE** out, const HdManifest* pack, const char* path)
{
    *out = NULL;
    return canonical(path, 1) ? hd_open_beneath_result(out, pack->root_fd, path) : HD_READ_DAMAGE;
}

FILE *hd_manifest_open_image(const HdManifest *pack, const char *path)
{
    FILE* fp;
    hd_manifest_open_image_result(&fp, pack, path);
    return fp;
}

HdReadResult hd_read_bytes(unsigned char** out, size_t* size, FILE* fp, size_t limit)
{
    *out = NULL;
    *size = 0;
    struct stat st;
    if (fstat(fileno(fp), &st)) return hd_read_fault(errno);
    if (st.st_size <= 0 || (uintmax_t)st.st_size > limit) return HD_READ_DAMAGE;
    size_t n = (size_t)st.st_size;
    unsigned char* bytes = malloc(n);
    if (!bytes) return HD_READ_SHORTAGE;
    errno = 0;
    if (fread(bytes, 1, n, fp) != n || fgetc(fp) != EOF || ferror(fp)) {
        /* A clean end or an extra byte is another size; only an error has a reason. */
        int error = errno;
        HdReadResult result = ferror(fp) ? hd_read_fault(error) : HD_READ_DAMAGE;
        free(bytes);
        return result;
    }
    *out = bytes;
    *size = n;
    return HD_READ_OK;
}

HdReadResult hd_document_parse(json_t** out, const unsigned char* bytes, size_t size)
{
    *out = NULL;
    /* The library itself skips some NUL bytes. */
    if (memchr(bytes, 0, size)) return HD_READ_DAMAGE;
    if (!hd_json_open()) return HD_READ_SHORTAGE;
    HdJsonResult parsed = hd_json_parse(out, (const char*)bytes, size);
    return parsed == HD_JSON_OK ? HD_READ_OK : parsed == HD_JSON_INVALID ? HD_READ_DAMAGE
                                                                         : HD_READ_SHORTAGE;
}

static HdReadResult read_document(json_t** out, FILE* fp, size_t limit)
{
    *out = NULL;
    unsigned char* bytes;
    size_t n;
    HdReadResult result = hd_read_bytes(&bytes, &n, fp, limit);
    if (result != HD_READ_OK) return result;
    result = hd_document_parse(out, bytes, n);
    free(bytes);
    return result;
}

HdReadResult hd_manifest_load(HdManifest* out, const char* root)
{
    HdManifest pack = { .root_fd = open(root, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC) };
    *out = (HdManifest) { .root_fd = -1 };
    if (pack.root_fd < 0) return hd_read_fault(errno);
    FILE* fp;
    HdReadResult result = hd_open_beneath_result(&fp, pack.root_fd, "manifest.json");
    if (result == HD_READ_OK) {
        result = read_document(&pack.document, fp, MANIFEST_LIMIT);
        fclose(fp);
    }
    if (result == HD_READ_OK && !(pack.by_art = json_object())) result = HD_READ_SHORTAGE;
    if (result == HD_READ_OK) result = index_resources(pack.by_art, pack.document);
    if (result != HD_READ_OK) {
        hd_manifest_close(&pack);
        return result;
    }
    pack.rows = index_rows(&pack);
    *out = pack;
    return result;
}

size_t hd_manifests_load(HdManifest *out, const char *const *roots, size_t count)
{
    size_t used = 0;
    for (size_t i = 0; i < count; i++) {
        HdManifest pack;
        if (hd_manifest_load(&pack, roots[i]) == HD_READ_OK)
            out[used++] = pack;
        else
            fprintf(stderr, "HD: disabled root %zu: unreadable or invalid v1 manifest\n", i);
    }
    return used;
}

HdReadResult hd_pointer_read(char version[65], int store)
{
    FILE* fp;
    json_t* list = NULL;
    HdReadResult result = hd_open_beneath_result(&fp, store, "active");
    if (result == HD_READ_OK) {
        result = read_document(&list, fp, 256);
        fclose(fp);
    }
    if (result != HD_READ_OK) return result;
    const char* name = json_string_value(json_array_get(list, 0));
    const char* previous = json_string_value(json_array_get(list, 1));
    size_t count = json_array_size(list);
    if (name && digest(name) && (count == 1 || (count == 2 && previous && digest(previous))))
        memcpy(version, name, 65);
    else
        result = HD_READ_DAMAGE;
    json_decref(list);
    return result;
}

/* Resolve only the active slot under a pinned store. */
bool hd_manifest_active(HdManifest *out, const char *store) {
    if (!store || !*store) return false;
    int fd = open(store, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) return false;
    char version[65];
    bool ok = false;
    if (hd_pointer_read(version, fd) == HD_READ_OK) {
        char path[128]; const char *root = path;
        snprintf(path, sizeof(path), "/proc/self/fd/%d/%s", fd, version);
        ok = hd_manifests_load(out, &root, 1) == 1;
    }
    close(fd);
    return ok;
}

void hd_manifest_close(HdManifest *pack)
{
    if (pack->root_fd >= 0) close(pack->root_fd);
    free(pack->rows);
    json_decref(pack->by_art);
    json_decref(pack->document);
}
