#ifndef TIG_HD_MANIFEST_H
#define TIG_HD_MANIFEST_H
#include <jansson.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

/* What an open or a read taught about the store. Shortage says nothing about the
 * bytes: only ENOMEM, EMFILE, ENFILE, EINTR or an allocation that returned no
 * memory. Every other failure, an unknown error included, is damage. */
typedef enum {
    HD_READ_OK,
    HD_READ_SHORTAGE,
    HD_READ_DAMAGE,
} HdReadResult;

/* Entries own their directory descriptor and JSON. Borrow values until close. */
typedef struct HdManifestRow HdManifestRow;
typedef struct HdManifest {
    int root_fd;
    json_t *document, *by_art;
    HdManifestRow* rows; /* optional compact path-to-row lookup, owned with document */
} HdManifest;

/* One-based row in this manifest's resource array, or zero for no match. */
uint32_t hd_manifest_row(const HdManifest* pack, const char* path);
uint32_t hd_manifest_row_count(const HdManifest* pack);

/* Opens and checks one v1 root. *out is a manifest to close, or an empty one. If
 * no guarded JSON parse is possible in this process, that is a shortage: the
 * store is not to blame. Main thread only, like the JSON guard. */
HdReadResult hd_manifest_load(HdManifest* out, const char* root);
/* Call once per configuration generation. out has count slots, highest priority first. */
size_t hd_manifests_load(HdManifest *out, const char *const *roots, size_t count);
void hd_manifest_close(HdManifest *pack);
/* The v1 art_path rule, shared with the set index. */
bool hd_manifest_art_path(const char* path);
bool hd_manifest_active(HdManifest *out, const char *store);
FILE *hd_manifest_open_image(const HdManifest *pack, const char *path);
HdReadResult hd_manifest_open_image_result(FILE** out, const HdManifest* pack, const char* path);
/* Shared exact-spelling, no-link, regular-file opener. Caller supplies a validated relative path. */
FILE *hd_open_beneath(int root, const char *path);
/* The same with the reason. *out is NULL unless the result is HD_READ_OK. */
HdReadResult hd_open_beneath_result(FILE** out, int root, const char* path);
/* Reads a whole regular file of 1 to limit bytes from its start. *out is a block
 * to free, or NULL. */
HdReadResult hd_read_bytes(unsigned char** out, size_t* size, FILE* fp, size_t limit);
#endif
