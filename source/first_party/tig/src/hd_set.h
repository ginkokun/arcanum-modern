#ifndef TIG_HD_SET_H
#define TIG_HD_SET_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Raised by every change in how the reader interprets pack data or in what a
 * set may rely on. It is not the game version. */
#define HD_SET_READER_LEVEL 1
#define HD_SET_FILE_LIMIT ((size_t)16 * 1024 * 1024)
/* The manifest limit the reader, the planner and the builder enforce today. */
#define HD_SET_MANIFEST_LIMIT (16 * 1024 * 1024)

typedef enum {
    HD_SET_OK,
    HD_SET_REFUSED, /* the bytes break the contract */
    HD_SET_NO_MEMORY, /* nothing was learned about the bytes */
    HD_SET_UNAVAILABLE, /* no set can be read until the process ends */
} HdSetResult;

typedef struct {
    uint8_t id[32];
    uint32_t manifest_bytes;
    uint32_t arts; /* rows that name this part, never zero */
    bool starter; /* the installer's mark; the reader does not act on it */
} HdSetPart;

typedef struct {
    uint8_t source_sha256[32];
    uint32_t path; /* offset into HdSet.strings */
    uint32_t part; /* index into HdSet.parts */
} HdSetArt;

/* One block without JSON. Parts ascend by ID, arts by path in byte order. */
typedef struct {
    size_t bytes; /* exact size of the block */
    uint32_t part_count, art_count;
    const HdSetPart* parts;
    const HdSetArt* arts;
    const char* strings;
} HdSet;

/* Parses the exact bytes of a schema 1 set.json for a reader of this level.
 * *out is a set to free with hd_set_free, or NULL. *reason is a static name,
 * or NULL on success. Needs hd_json_open first and its rules: main thread, not
 * re-entrant.
 *
 * The JSON library first accepts or refuses the document as a whole; unknown
 * members are ignored only in an accepted one. So a repeated member, an escaped
 * NUL, an integer beyond 64 signed bits, a real out of range or more than 2048
 * levels, the root included, refuse the set wherever they stand. */
HdSetResult hd_set_parse(HdSet** out, const char* json, size_t size, int level, const char** reason);
void hd_set_free(HdSet* set);

/* 64 lowercase digits, and nothing else, to 32 bytes; NULL is no digest. */
bool hd_digest_read(uint8_t out[32], const char* text);
void hd_digest_text(char out[65], const uint8_t digest[32]);

/* Index of the part with this ID in 64 lowercase digits, or part_count. */
uint32_t hd_set_part(const HdSet* set, const char* id);
/* One-based row of an exact ART path, or zero. */
uint32_t hd_set_row(const HdSet* set, const char* path);
#endif
