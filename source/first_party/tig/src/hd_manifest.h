#ifndef TIG_HD_MANIFEST_H
#define TIG_HD_MANIFEST_H
#include <jansson.h>
#include <stdio.h>
#include <stdbool.h>

/* Entries own their directory descriptor and JSON. Borrow values until close. */
typedef struct HdManifest {
    int root_fd;
    json_t *document, *by_art;
} HdManifest;

/* Call once per configuration generation. out has count slots, highest priority first. */
size_t hd_manifests_load(HdManifest *out, const char *const *roots, size_t count);
void hd_manifest_close(HdManifest *pack);
bool hd_manifest_art_path(const char *path);
bool hd_manifest_active(HdManifest *out, const char *store);
FILE *hd_manifest_open_image(const HdManifest *pack, const char *path);
/* Shared exact-spelling, no-link, regular-file opener. Caller supplies a validated relative path. */
FILE *hd_open_beneath(int root, const char *path);
#endif
