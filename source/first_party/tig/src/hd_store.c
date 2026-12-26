#define _GNU_SOURCE
#include "hd_store.h"
#include "hd_part.h"
#include "world_updates_codec.h"

#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SEEN 0x80 /* a mark of the running listing, not a state */
#define HELD 0x40 /* a shortage since the last successful listing */
#define STATE 0x0f

typedef struct {
    bool manifest, set;
} Names;

static bool see_kind(void* data, const char* name)
{
    Names* names = data;
    names->manifest |= !strcmp(name, "manifest.json");
    names->set |= !strcmp(name, "set.json");
    return true;
}

/* The folder is named by the SHA-256 of the exact bytes. */
static bool named_by(const char* version, const unsigned char* bytes, size_t size)
{
    uint8_t raw[32];
    char text[65];
    rw_sha256(bytes, size, raw);
    hd_digest_text(text, raw);
    return !strcmp(text, version);
}

/* Returns a reason, or NULL with a set to free. */
static const char* read_set(HdSet** out, int root, const char* version)
{
    char path[80];
    snprintf(path, sizeof(path), "%s/set.json", version);
    FILE* fp;
    unsigned char* bytes = NULL;
    size_t size;
    HdReadResult result = hd_open_beneath_result(&fp, root, path);
    if (result == HD_READ_OK) {
        result = hd_read_bytes(&bytes, &size, fp, HD_SET_FILE_LIMIT);
        fclose(fp);
    }
    if (result != HD_READ_OK) return result == HD_READ_SHORTAGE ? "set_io" : "set_unreadable";
    const char* reason = "set_hash";
    /* Reading the pointer opened the JSON guard. */
    if (named_by(version, bytes, size)) hd_set_parse(out, (const char*)bytes, size, HD_SET_READER_LEVEL, &reason);
    free(bytes);
    return reason;
}

void hd_store_open(HdStore* out, const char* path)
{
    *out = (HdStore) { .root_fd = -1, .budget = HD_METADATA_LIMIT };
    if (!path || !*path) return;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    char version[65];
    Names names = { 0 };
    HdReadResult result = fd < 0 ? hd_read_fault(errno) : hd_pointer_read(version, fd);
    if (result == HD_READ_OK) result = hd_list_beneath(fd, version, see_kind, &names);
    if (result == HD_READ_SHORTAGE) {
        out->reason = "store_io";
    } else if (result == HD_READ_DAMAGE) {
        /* No name to act on. Whether v1 can still use the folder is its own check. */
    } else if (names.manifest && names.set) {
        out->reason = "pointer_both";
    } else if (names.manifest) {
        out->kind = HD_STORE_V1;
    } else if (!names.set) {
        out->reason = "pointer_neither";
    } else if (!(out->reason = read_set(&out->set, fd, version))) {
        if ((out->parts = calloc(out->set->part_count, 1))) {
            out->kind = HD_STORE_SET;
            out->root_fd = fd;
            return;
        }
        hd_set_free(out->set);
        out->set = NULL;
        out->reason = "set_no_memory";
    }
    if (result == HD_READ_OK && out->reason) out->kind = HD_STORE_REFUSED;
    if (fd >= 0) close(fd);
}

static bool see_part(void* data, const char* name)
{
    HdStore* store = data;
    uint32_t part = hd_set_part(store->set, name);
    if (part < store->set->part_count) store->parts[part] |= SEEN;
    return true;
}

HdReadResult hd_store_list(HdStore* store)
{
    HdReadResult result = hd_list_beneath(store->root_fd, "parts", see_part, store);
    if (result == HD_READ_OK) ++store->listings;
    for (uint32_t i = 0; i < store->set->part_count; ++i) {
        bool seen = store->parts[i] & SEEN;
        store->parts[i] &= (uint8_t)~SEEN;
        if (result != HD_READ_OK) continue;
        store->parts[i] &= (uint8_t)~HELD;
        if (seen && store->parts[i] == HD_PART_PENDING) store->parts[i] = HD_PART_READY;
    }
    return result;
}

HdPartState hd_store_part(const HdStore* store, uint32_t part)
{
    return (HdPartState)(store->parts[part] & STATE);
}

void hd_store_hold(HdStore* store, uint32_t part)
{
    store->parts[part] |= HELD;
}

bool hd_store_held(const HdStore* store, uint32_t part)
{
    return store->parts[part] & HELD;
}

/* No write, no sync: a marker lost in a power cut comes back at the next start,
 * because the part is still damaged. */
static bool leave_marker(int root, const char* id)
{
    char name[80];
    int folder;
    snprintf(name, sizeof(name), "%s.quarantine", id);
    if (hd_open_folder_beneath(&folder, root, "reports") != HD_READ_OK) return false;
    int fd = openat(folder, name, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0644);
    bool left = fd >= 0 || errno == EEXIST;
    if (fd >= 0) close(fd);
    close(folder);
    return left;
}

void hd_store_quarantine(HdStore* store, uint32_t part)
{
    if (hd_store_part(store, part) == HD_PART_QUARANTINED) return;
    store->parts[part] = HD_PART_QUARANTINED;
    ++store->quarantined;
    char id[65];
    hd_digest_text(id, store->set->parts[part].id);
    bool left = leave_marker(store->root_fd, id);
    fprintf(stderr, "HD: part %s quarantined until restart (%s)\n", id, left ? "marker left" : "no marker");
}

unsigned hd_store_leases(const HdStore* store)
{
    unsigned count = 0;
    for (size_t i = 0; i < HD_PARTS_OPEN; ++i)
        count += store->open[i].leases;
    return count;
}

void hd_store_close(HdStore* store)
{
    for (size_t i = 0; i < HD_PARTS_OPEN; ++i) {
        if (!store->open[i].table) continue;
        close(store->open[i].folder);
        free(store->open[i].table);
    }
    if (store->root_fd >= 0) close(store->root_fd);
    hd_set_free(store->set);
    free(store->parts);
    *store = (HdStore) { .root_fd = -1 };
}

static HdStore process = { .root_fd = -1 };
static bool started;

void hd_store_refresh(void)
{
    if (process.kind != HD_STORE_SET) return;
    HdReadResult result = hd_store_list(&process);
    if (result != HD_READ_OK)
        fprintf(stderr, "HD: part folders not listed (%s)\n", result == HD_READ_SHORTAGE ? "parts_io" : "parts_unreadable");
}

HdStore* hd_store_start(const char* path)
{
    if (started) return &process;
    started = true;
    atexit(hd_store_stop);
    hd_store_open(&process, path);
    if (process.reason) fprintf(stderr, "HD: no set until restart (%s)\n", process.reason);
    hd_store_refresh();
    return &process;
}

void hd_store_stop(void)
{
    started = true;
    hd_store_close(&process);
}
