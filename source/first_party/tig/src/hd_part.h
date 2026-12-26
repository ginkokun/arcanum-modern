#ifndef TIG_HD_PART_H
#define TIG_HD_PART_H
#include "hd_store.h"

/* One frame of a part. Its values passed the v1 manifest check. */
typedef struct {
    uint8_t image_sha256[32];
    uint32_t image; /* offset into HdPartTable.strings */
    int32_t anchor[2], offset[2];
    uint16_t size[2], frame;
    uint8_t rotation, palette;
} HdPartFrame;

typedef struct {
    uint32_t row; /* the one-based row of the set index: path and source hash */
    uint32_t first, frames; /* slice of HdPartTable.frames, in manifest order */
    int32_t action;
    uint16_t fps, count;
    uint8_t scale, rotations;
} HdPartArt;

/* The manifest of one part in one block, without JSON. Arts ascend by row. */
struct HdPartTable {
    size_t bytes; /* exact size of the block */
    uint32_t art_count, frame_count;
    const HdPartArt* arts;
    const HdPartFrame* frames;
    const char* strings;
};

typedef enum {
    HD_PART_OPEN,
    HD_PART_NOT_SHOWN, /* pending: no listing of this run showed it, nothing was read */
    HD_PART_SHORTAGE, /* nothing was learned about the part, now or since the last listing */
    HD_PART_NO_ROOM, /* the table does not fit beside the leased ones */
    HD_PART_DAMAGE, /* quarantined, now or before: what was read is not the part the index names */
} HdPartResult;

/* Borrowed until hd_part_return. The folder is where the images are opened. */
typedef struct {
    const HdPartTable* table;
    int folder;
} HdPartLease;

/* Main thread only. Opens the part on first use: the exact bytes of its
 * manifest must have the size and the hash the index names, pass the v1 check
 * and declare exactly the index rows of this part. At most HD_PARTS_OPEN tables
 * stay, within the budget; the least recently used one without a lease closes
 * first, and only once the new table is read and sound.
 *
 * Damage quarantines the part and nothing of it is read again. After a shortage
 * nothing is read until a listing succeeds.
 *
 * A lease lives inside one prepare or load call and is never stored. Only
 * HD_PART_OPEN gives one to return. */
HdPartResult hd_part_lease(HdStore* store, uint32_t part, HdPartLease* out);
void hd_part_return(HdStore* store, uint32_t part);
/* What reading an image of a part or keeping its pixels came to, under a lease. */
void hd_part_report(HdStore* store, uint32_t part, HdReadResult result);
/* The part's entry for a row of the set, or NULL. */
const HdPartArt* hd_part_art(const HdPartTable* table, uint32_t row);
#endif
