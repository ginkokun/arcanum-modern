#include "hd_set.h"
#include "hd_json.h"
#include "hd_manifest.h"

#include <stdlib.h>
#include <string.h>

/* A valid row is longer in the file than in the table: a part spells 64
 * digits, an ART 128 digits and its path in quotes. The table therefore never
 * exceeds the file by more than its header, and no size below can overflow. */
_Static_assert(sizeof(HdSetPart) <= 64 && sizeof(HdSetArt) <= 128, "compact rows");
_Static_assert(HD_SET_FILE_LIMIT <= UINT32_MAX / 4, "offsets and counts fit");

static bool whole(const json_t* v, json_int_t low, json_int_t high)
{
    return json_is_integer(v) && json_integer_value(v) >= low && json_integer_value(v) <= high;
}

static const char digits[] = "0123456789abcdef";

bool hd_digest_read(uint8_t out[32], const char* s)
{
    if (!s || strlen(s) != 64 || strspn(s, digits) != 64) return false;
    for (size_t i = 0; i < 32; ++i) {
        size_t high = (size_t)(strchr(digits, s[2 * i]) - digits);
        out[i] = (uint8_t)(high << 4 | (size_t)(strchr(digits, s[2 * i + 1]) - digits));
    }
    return true;
}

void hd_digest_text(char out[65], const uint8_t digest[32])
{
    for (size_t i = 0; i < 32; ++i) {
        out[2 * i] = digits[digest[i] >> 4];
        out[2 * i + 1] = digits[digest[i] & 15];
    }
    out[64] = 0;
}

static bool read_part(const json_t* row, HdSetPart* part)
{
    const json_t* bytes = json_object_get(row, "manifest_bytes");
    const json_t* starter = json_object_get(row, "starter");
    if (!hd_digest_read(part->id, json_string_value(json_object_get(row, "id"))) || !json_is_boolean(starter)
        || !whole(bytes, 1, HD_SET_MANIFEST_LIMIT)) return false;
    part->manifest_bytes = (uint32_t)json_integer_value(bytes);
    part->starter = json_is_true(starter);
    part->arts = 0;
    return true;
}

/* Everything about one ART row except its reference into the parts. */
static const char* read_art(const json_t* row, uint8_t part[32], uint8_t source[32])
{
    const char* path = json_string_value(json_object_get(row, "path"));
    return path && hd_manifest_art_path(path) && hd_digest_read(part, json_string_value(json_object_get(row, "part")))
            && hd_digest_read(source, json_string_value(json_object_get(row, "source_sha256")))
        ? path
        : NULL;
}

/* Checks each row alone and the order of both lists, before the table exists.
 * Returns a reason, or NULL and the space all paths need. */
static const char* check_rows(const json_t* parts, const json_t* arts, size_t* strings)
{
    size_t i;
    json_t* row;
    if (!json_array_size(parts) || !json_array_size(arts)) return "set_invalid";
    HdSetPart part, last_part;
    json_array_foreach(parts, i, row)
    {
        if (!read_part(row, &part) || (i && memcmp(last_part.id, part.id, 32) >= 0)) return "set_invalid";
        last_part = part;
    }
    const char* last = NULL;
    uint8_t id[32], source[32], last_source[32];
    *strings = 0;
    json_array_foreach(arts, i, row)
    {
        const char* path = read_art(row, id, source);
        if (!path) return "set_invalid";
        int order = last ? strcmp(last, path) : -1;
        if (!order) return memcmp(last_source, source, 32) ? "set_conflicting_digest" : "set_duplicate_path";
        if (order > 0) return "set_invalid";
        *strings += strlen(path) + 1;
        last = path;
        memcpy(last_source, source, 32);
    }
    return NULL;
}

/* Index of an ID, or count. */
static uint32_t find_part(const HdSetPart* parts, uint32_t count, const uint8_t id[32])
{
    uint32_t low = 0, high = count;
    while (low < high) {
        uint32_t mid = low + (high - low) / 2;
        int order = memcmp(id, parts[mid].id, 32);
        if (!order) return mid;
        if (order < 0)
            high = mid;
        else
            low = mid + 1;
    }
    return count;
}

static HdSetResult build(HdSet** out, const json_t* parts, const json_t* arts, size_t strings, const char** reason)
{
    size_t part_count = json_array_size(parts), art_count = json_array_size(arts), i;
    size_t bytes = sizeof(HdSet) + part_count * sizeof(HdSetPart) + art_count * sizeof(HdSetArt) + strings;
    HdSet* set = malloc(bytes);
    if (!set) {
        *reason = "set_no_memory";
        return HD_SET_NO_MEMORY;
    }
    memset(set, 0, bytes); /* equal files give equal rows, padding included */
    HdSetPart* part = (HdSetPart*)(set + 1);
    HdSetArt* art = (HdSetArt*)(part + part_count);
    char* text = (char*)(art + art_count);
    *set = (HdSet) { bytes, (uint32_t)part_count, (uint32_t)art_count, part, art, text };

    json_t* row;
    json_array_foreach(parts, i, row) read_part(row, &part[i]);
    size_t used = 0;
    json_array_foreach(arts, i, row)
    {
        uint8_t id[32];
        const char* path = read_art(row, id, art[i].source_sha256);
        art[i].part = find_part(part, set->part_count, id);
        if (art[i].part == set->part_count) goto mismatch;
        ++part[art[i].part].arts;
        art[i].path = (uint32_t)used;
        size_t length = strlen(path) + 1;
        memcpy(text + used, path, length);
        used += length;
    }
    for (i = 0; i < part_count; ++i)
        if (!part[i].arts) goto mismatch;
    *out = set;
    return HD_SET_OK;

mismatch:
    free(set);
    *reason = "set_part_mismatch";
    return HD_SET_REFUSED;
}

HdSetResult hd_set_parse(HdSet** out, const char* json, size_t size, int level, const char** reason)
{
    *out = NULL;
    *reason = "set_invalid";
    if (!size || size > HD_SET_FILE_LIMIT || memchr(json, 0, size)) return HD_SET_REFUSED;
    json_t* doc;
    HdJsonResult parsed = hd_json_parse(&doc, json, size);
    if (parsed == HD_JSON_NO_MEMORY) {
        *reason = "set_no_memory";
        return HD_SET_NO_MEMORY;
    }
    if (parsed == HD_JSON_UNAVAILABLE) {
        *reason = "set_unavailable";
        return HD_SET_UNAVAILABLE;
    }

    HdSetResult result = HD_SET_REFUSED;
    const json_t* engine = json_object_get(doc, "engine");
    const json_t *min = json_object_get(engine, "min"), *below = json_object_get(engine, "below");
    const json_t *parts = json_object_get(doc, "parts"), *arts = json_object_get(doc, "arts");
    size_t strings = 0;
    if (!doc) {
        /* set_invalid */
    } else if (!whole(json_object_get(doc, "schema"), 1, 1)) {
        *reason = "set_schema";
    } else if (!json_is_integer(min) || !json_is_integer(below) || json_integer_value(min) < 1
        || json_integer_value(min) >= json_integer_value(below)) {
        /* set_invalid */
    } else if (level < json_integer_value(min) || level >= json_integer_value(below)) {
        *reason = "set_engine";
    } else if (!(*reason = check_rows(parts, arts, &strings))) {
        result = build(out, parts, arts, strings, reason);
    }
    json_decref(doc);
    return result;
}

void hd_set_free(HdSet* set)
{
    free(set);
}

uint32_t hd_set_part(const HdSet* set, const char* id)
{
    uint8_t raw[32];
    return hd_digest_read(raw, id) ? find_part(set->parts, set->part_count, raw) : set->part_count;
}

uint32_t hd_set_row(const HdSet* set, const char* path)
{
    uint32_t low = 0, high = set->art_count;
    while (low < high) {
        uint32_t mid = low + (high - low) / 2;
        int order = strcmp(path, set->strings + set->arts[mid].path);
        if (!order) return mid + 1;
        if (order < 0)
            high = mid;
        else
            low = mid + 1;
    }
    return 0;
}
