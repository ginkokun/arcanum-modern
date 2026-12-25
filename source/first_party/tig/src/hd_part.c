#include "hd_part.h"
#include "hd_json.h"
#include "world_updates_codec.h"

#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* A valid row is longer in the file than in the table: a frame spells its eight
 * members, a 64-digit hash and its image name, an ART its eight members, a hash
 * and its path. So a table never exceeds its manifest by more than the header,
 * and no size below can overflow. */
_Static_assert(sizeof(HdPartFrame) <= 128 && sizeof(HdPartArt) <= 128, "compact rows");
_Static_assert(HD_SET_MANIFEST_LIMIT <= UINT32_MAX / 4, "offsets and counts fit");
/* The index and one table always fit together, whatever the store holds. */
_Static_assert(HD_METADATA_LIMIT >= 2 * (size_t)HD_SET_MANIFEST_LIMIT + 65536
        && HD_SET_FILE_LIMIT <= HD_SET_MANIFEST_LIMIT,
    "metadata budget");

static int number(const json_t* row, const char* key)
{
    return (int)json_number_value(json_object_get(row, key));
}

static int element(const json_t* row, const char* key, size_t i)
{
    return (int)json_number_value(json_array_get(json_object_get(row, key), i));
}

static int row_order(const void* a, const void* b)
{
    uint32_t x = ((const HdPartArt*)a)->row, y = ((const HdPartArt*)b)->row;
    return (x > y) - (x < y);
}

/* The manifest passed the v1 check. Compares it with the index and copies it. */
static HdReadResult build(HdPartTable** out, const HdSet* set, uint32_t part, const json_t* doc)
{
    const json_t* resources = json_object_get(doc, "resources");
    size_t art_count = json_array_size(resources), frame_count = 0, strings = 0, i, k;
    json_t *row, *item;
    if (art_count != set->parts[part].arts) return HD_READ_DAMAGE;
    json_array_foreach(resources, i, row)
    {
        const json_t* frames = json_object_get(row, "frames");
        frame_count += json_array_size(frames);
        json_array_foreach(frames, k, item) strings += json_string_length(json_object_get(item, "image")) + 1;
    }
    size_t bytes = sizeof(HdPartTable) + art_count * sizeof(HdPartArt) + frame_count * sizeof(HdPartFrame) + strings;
    HdPartTable* table = malloc(bytes);
    if (!table) return HD_READ_SHORTAGE;
    memset(table, 0, bytes);
    HdPartArt* arts = (HdPartArt*)(table + 1);
    HdPartFrame* frame = (HdPartFrame*)(arts + art_count);
    char* text = (char*)(frame + frame_count);
    *table = (HdPartTable) { bytes, (uint32_t)art_count, (uint32_t)frame_count, arts, frame, text };

    uint32_t used = 0, first = 0;
    json_array_foreach(resources, i, row)
    {
        const json_t* frames = json_object_get(row, "frames");
        uint32_t number_in_set = hd_set_row(set, json_string_value(json_object_get(row, "art_path")));
        const HdSetArt* art = number_in_set ? &set->arts[number_in_set - 1] : NULL;
        uint8_t source[32];
        if (!art || art->part != part || !hd_digest_read(source, json_string_value(json_object_get(row, "source_sha256")))
            || memcmp(source, art->source_sha256, 32)) goto damage;
        arts[i] = (HdPartArt) {
            .row = number_in_set,
            .first = first,
            .frames = (uint32_t)json_array_size(frames),
            .action = number(row, "action_frame"),
            .fps = (uint16_t)number(row, "fps"),
            .count = (uint16_t)number(row, "frames_per_rotation"),
            .scale = (uint8_t)number(row, "scale"),
            .rotations = (uint8_t)number(row, "rotations"),
        };
        first += arts[i].frames;
        json_array_foreach(frames, k, item)
        {
            const json_t* image = json_object_get(item, "image");
            *frame = (HdPartFrame) {
                .image = used,
                .anchor = { element(item, "anchor", 0), element(item, "anchor", 1) },
                .offset = { element(item, "offset", 0), element(item, "offset", 1) },
                .size = { (uint16_t)element(item, "logical_size", 0), (uint16_t)element(item, "logical_size", 1) },
                .frame = (uint16_t)number(item, "frame"),
                .rotation = (uint8_t)number(item, "rotation"),
                .palette = (uint8_t)number(item, "palette"),
            };
            if (!hd_digest_read(frame->image_sha256, json_string_value(json_object_get(item, "image_sha256")))) goto damage;
            ++frame;
            size_t length = json_string_length(image) + 1;
            memcpy(text + used, json_string_value(image), length);
            used += (uint32_t)length;
        }
    }
    /* As many rows as the index has for this part, each of them this part's and
     * none twice: exactly the same rows. */
    qsort(arts, art_count, sizeof(*arts), row_order);
    for (i = 1; i < art_count; ++i)
        if (arts[i - 1].row == arts[i].row) goto damage;
    *out = table;
    return HD_READ_OK;

damage:
    free(table);
    return HD_READ_DAMAGE;
}

/* The JSON and the bytes are gone when this returns. */
static HdReadResult read_table(HdPartTable** out, const HdSet* set, uint32_t part, int folder)
{
    const HdSetPart* wanted = &set->parts[part];
    FILE* fp;
    unsigned char* bytes;
    size_t size;
    HdReadResult result = hd_open_beneath_result(&fp, folder, "manifest.json");
    if (result != HD_READ_OK) return result;
    result = hd_read_bytes(&bytes, &size, fp, wanted->manifest_bytes);
    fclose(fp);
    if (result != HD_READ_OK) return result;
    uint8_t id[32];
    json_t* doc = NULL;
    rw_sha256(bytes, size, id);
    if (size != wanted->manifest_bytes || memcmp(id, wanted->id, 32))
        result = HD_READ_DAMAGE;
    else
        result = hd_document_parse(&doc, bytes, size);
    free(bytes);
    if (result == HD_READ_OK) result = hd_manifest_valid(doc) ? build(out, set, part, doc) : HD_READ_DAMAGE;
    json_decref(doc);
    return result;
}

static HdPartSlot* find(HdStore* store, uint32_t part)
{
    for (size_t i = 0; i < HD_PARTS_OPEN; ++i)
        if (store->open[i].table && store->open[i].part == part) return &store->open[i];
    return NULL;
}

static void close_slot(HdStore* store, HdPartSlot* slot)
{
    store->table_bytes -= slot->table->bytes;
    free(slot->table);
    close(slot->folder);
    *slot = (HdPartSlot) { 0 };
}

/* A free slot with room for the table, or NULL. Closes nothing in vain. */
static HdPartSlot* make_room(HdStore* store, size_t bytes)
{
    size_t kept = store->set->bytes;
    unsigned leased = 0;
    for (size_t i = 0; i < HD_PARTS_OPEN; ++i) {
        if (!store->open[i].leases) continue;
        ++leased;
        kept += store->open[i].table->bytes;
    }
    if (leased == HD_PARTS_OPEN || kept > store->budget || bytes > store->budget - kept) return NULL;
    for (;;) {
        HdPartSlot *spare = NULL, *oldest = NULL;
        for (size_t i = 0; i < HD_PARTS_OPEN; ++i) {
            HdPartSlot* slot = &store->open[i];
            if (!slot->table)
                spare = slot;
            else if (!slot->leases && (!oldest || slot->used < oldest->used))
                oldest = slot;
        }
        if (spare && store->set->bytes + store->table_bytes + bytes <= store->budget) return spare;
        close_slot(store, oldest);
    }
}

void hd_part_report(HdStore* store, uint32_t part, HdReadResult result)
{
    if (result == HD_READ_SHORTAGE) hd_store_hold(store, part);
    if (result == HD_READ_DAMAGE) hd_store_quarantine(store, part);
}

static HdPartResult failed(HdStore* store, uint32_t part, HdReadResult result)
{
    hd_part_report(store, part, result);
    return result == HD_READ_SHORTAGE ? HD_PART_SHORTAGE : HD_PART_DAMAGE;
}

static HdPartResult open_part(HdStore* store, uint32_t part, HdPartSlot** out)
{
    char path[80] = "parts/";
    hd_digest_text(path + 6, store->set->parts[part].id);
    int folder;
    HdReadResult result = hd_open_folder_beneath(&folder, store->root_fd, path);
    if (result != HD_READ_OK) return failed(store, part, result);
    HdPartTable* table = NULL;
    result = read_table(&table, store->set, part, folder);
    if (result != HD_READ_OK) {
        close(folder);
        return failed(store, part, result);
    }
    HdPartSlot* slot = make_room(store, table->bytes);
    if (!slot) {
        free(table);
        close(folder);
        return HD_PART_NO_ROOM;
    }
    *slot = (HdPartSlot) { .table = table, .part = part, .folder = folder };
    store->table_bytes += table->bytes;
    *out = slot;
    return HD_PART_OPEN;
}

HdPartResult hd_part_lease(HdStore* store, uint32_t part, HdPartLease* out)
{
    *out = (HdPartLease) { .folder = -1 };
    HdPartState state = hd_store_part(store, part);
    if (state == HD_PART_QUARANTINED) return HD_PART_DAMAGE;
    if (state != HD_PART_READY) return HD_PART_NOT_SHOWN;
    if (hd_store_held(store, part)) return HD_PART_SHORTAGE;
    HdPartSlot* slot = find(store, part);
    if (!slot) {
        HdPartResult result = open_part(store, part, &slot);
        if (result != HD_PART_OPEN) return result;
    }
    ++slot->leases;
    slot->used = ++store->clock;
    *out = (HdPartLease) { slot->table, slot->folder };
    return HD_PART_OPEN;
}

void hd_part_return(HdStore* store, uint32_t part)
{
    HdPartSlot* slot = find(store, part); /* a leased table is never closed */
    if (!--slot->leases && hd_store_part(store, part) == HD_PART_QUARANTINED) close_slot(store, slot);
}

const HdPartArt* hd_part_art(const HdPartTable* table, uint32_t row)
{
    uint32_t low = 0, high = table->art_count;
    while (low < high) {
        uint32_t mid = low + (high - low) / 2;
        if (table->arts[mid].row == row) return &table->arts[mid];
        if (row < table->arts[mid].row)
            high = mid;
        else
            low = mid + 1;
    }
    return NULL;
}
