#include "../../shared/world_updates_codec.h"
#include "hd_group.h"

#include <stdlib.h>
#include <string.h>

#define MIB ((size_t)1024 * 1024)

static void hex_digest(char hex[65], const void* bytes, size_t size)
{
    uint8_t digest[32];
    rw_sha256(bytes, size, digest);
    for (size_t i = 0; i < sizeof(digest); ++i) {
        snprintf(hex + 2 * i, 3, "%02x", (unsigned)digest[i]);
    }
}

static const char* verify_part_image(const HdManifest* pack, json_t* frame, size_t* total, size_t limit, char rgba_sha256[65])
{
    json_t* size = json_object_get(frame, "logical_size");
    int w = (int)json_number_value(json_array_get(size, 0));
    int h = (int)json_number_value(json_array_get(size, 1));
    if (w < 1 || h < 1 || w > 8192 || h > 8192 || (size_t)w * h > MIB) return "invalid part image geometry";
    size_t decoded = (size_t)w * h * 16;
    if (*total > limit || decoded > limit - *total) return "part decoded byte budget exceeded";

    FILE* fp = hd_manifest_open_image(pack, json_string_value(json_object_get(frame, "image")));
    if (!fp) return "part image unavailable";
    long n = fseek(fp, 0, SEEK_END) ? -1 : ftell(fp);
    unsigned char* bytes = n > 0 && (size_t)n <= 17 * MIB && !fseek(fp, 0, SEEK_SET) ? malloc((size_t)n) : NULL;
    bool read_ok = bytes && fread(bytes, 1, (size_t)n, fp) == (size_t)n && fgetc(fp) == EOF && !ferror(fp);
    fclose(fp);
    const char* error = "part image read failed";
    if (read_ok) {
        char hex[65];
        hex_digest(hex, bytes, (size_t)n);
        error = "part image digest mismatch";
        if (!strcmp(hex, json_string_value(json_object_get(frame, "image_sha256")))) {
            HdImage image = { .w = 2 * w, .h = 2 * h, .rgba = malloc(decoded) };
            error = "part image allocation failed";
            if (image.rgba) {
                error = "part image decode failed";
                if (hd_decode_rgba(&image, bytes, (size_t)n, 17 * MIB, 16384)) {
                    hex_digest(rgba_sha256, image.rgba, decoded);
                    *total += decoded;
                    error = NULL;
                }
            }
            free(image.rgba);
        }
    }
    free(bytes);
    return error;
}

/* Mirror the offline singleton admission as an independent test-side
 * check. The runtime validates these tuples against the actual source ART
 * again; this probe also bounds the total and detects partial palettes. */
static bool singleton_limit(json_t* resources, size_t* limit)
{
    if (json_array_size(resources) != 1) return false;
    json_t* resource = json_array_get(resources, 0);
    size_t n = (size_t)json_integer_value(json_object_get(resource, "rotations"))
        * (size_t)json_integer_value(json_object_get(resource, "frames_per_rotation"));
    size_t frames_per_rotation = (size_t)json_integer_value(json_object_get(resource, "frames_per_rotation"));
    json_t* frames = json_object_get(resource, "frames");
    if (!n || n > 4096 || json_array_size(frames) > 4096) return false;
    size_t total = 0, counts[4] = { 0 }, bytes[4] = { 0 };
    json_t* geometry[4096] = { NULL };
    size_t i;
    json_t* frame;
    json_array_foreach(frames, i, frame)
    {
        json_t* size = json_object_get(frame, "logical_size");
        int w = (int)json_number_value(json_array_get(size, 0));
        int h = (int)json_number_value(json_array_get(size, 1));
        if (w < 1 || h < 1 || w > 8192 || h > 8192 || (size_t)w * h > MIB) return false;
        size_t decoded = (size_t)w * h * 16;
        size_t p = (size_t)json_number_value(json_object_get(frame, "palette"));
        size_t k = (size_t)json_number_value(json_object_get(frame, "rotation")) * frames_per_rotation
            + (size_t)json_number_value(json_object_get(frame, "frame"));
        if (p >= 4 || k >= n || decoded > 256 * MIB - total) return false;
        if (geometry[k]) {
            bool logical = json_equal(size, json_object_get(geometry[k], "logical_size"));
            bool anchor = json_equal(json_object_get(frame, "anchor"), json_object_get(geometry[k], "anchor"));
            bool offset = json_equal(json_object_get(frame, "offset"), json_object_get(geometry[k], "offset"));
            if (!logical || !anchor || !offset) return false;
        }
        geometry[k] = frame;
        total += decoded;
        bytes[p] += decoded;
        ++counts[p]; /* the manifest loader already checked tuple uniqueness */
    }
    if (total <= 64 * MIB) return false; /* ordinary rule unchanged */
    if (counts[0] != n) return false;
    for (size_t p = 0; p < 4; ++p) {
        if (counts[p] && (counts[p] != n || bytes[p] > 64 * MIB - 520 - 44 * n)) return false;
    }
    *limit = total;
    return true;
}

/* Explicit root, no live configuration: uses only the existing manifest and raster readers. */
static int verify_part(const char* root)
{
    HdManifest pack;
    if (hd_manifests_load(&pack, &root, 1) != 1) return 1;
    json_t* resources = json_object_get(pack.document, "resources");
    json_t* rgba = json_array();
    size_t count = json_array_size(resources), images = 0, decoded = 0, i, j;
    size_t decoded_limit = 64 * MIB;
    singleton_limit(resources, &decoded_limit);
    json_t* resource;
    json_t* frame;
    const char* error = rgba ? NULL : "part report allocation failed";
    if (count > 64) error = "part resource budget exceeded";
    json_array_foreach(resources, i, resource)
    {
        if (error) break;
        if (json_number_value(json_object_get(resource, "scale")) != 2) {
            error = "invalid part scale";
            break;
        }
        json_array_foreach(json_object_get(resource, "frames"), j, frame)
        {
            if (images >= 4096) {
                error = "part image budget exceeded";
                break;
            }
            char digest[65];
            error = verify_part_image(&pack, frame, &decoded, decoded_limit, digest);
            if (error) break;
            if (json_array_append_new(rgba, json_string(digest))) {
                error = "part report allocation failed";
                break;
            }
            ++images;
        }
    }
    hd_manifest_close(&pack);
    char* digests = error ? NULL : json_dumps(rgba, JSON_COMPACT);
    json_decref(rgba);
    if (!error && !digests) error = "part report allocation failed";
    if (error) {
        fprintf(stderr, "%s\n", error);
        return 1;
    }
    printf("{\"event\":\"verified_v1_part\",\"resources\":%zu,\"images\":%zu,\"decoded_bytes\":%zu,\"rgba_sha256\":%s}\n",
        count, images, decoded, digests);
    free(digests);
    return 0;
}

/* Compare accelerated and allocation-free row lookup on the same validated
 * manifest, without changing its JSON or the existing probe modes. */
static int probe_rows(int argc, char** argv)
{
    HdManifest pack;
    const char* root = argv[2];
    if (hd_manifests_load(&pack, &root, 1) != 1) return 1;
    if (!pack.rows) {
        hd_manifest_close(&pack);
        return 1; /* the tiny test must exercise both lookup paths */
    }
    printf("%u\n", (unsigned)hd_manifest_row_count(&pack));
    for (int i = 3; i < argc; ++i) {
        uint32_t indexed = hd_manifest_row(&pack, argv[i]);
        HdManifestRow* rows = pack.rows;
        pack.rows = NULL;
        uint32_t scanned = hd_manifest_row(&pack, argv[i]);
        pack.rows = rows;
        printf("%u %u\n", (unsigned)indexed, (unsigned)scanned);
    }
    hd_manifest_close(&pack);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 3 && !strcmp(argv[1], "--verify-part")) return verify_part(argv[2]);
    if (argc >= 3 && !strcmp(argv[1], "--rows")) return probe_rows(argc, argv);
    HdManifest packs[2]; /* the fixture configures up to two roots */
    if (argc > 3) return 1;
    size_t n = hd_manifests_load(packs, (const char *const *)(argv + 1), argc - 1);
    for (size_t i = 0; i < n; i++)
        puts(json_string_value(json_object_get(packs[i].document, "pack_id")));
    puts("ready");
    fflush(stdout);
    getchar(); /* parent can replace an image after indexing */
    for (size_t i = 0; i < n; i++) {
        FILE *fp = hd_manifest_open_image(&packs[i], "images/unit.png");
        putchar(fp ? fgetc(fp) : '-');
        if (fp) fclose(fp);
        hd_manifest_close(&packs[i]);
    }
    puts("");
}
