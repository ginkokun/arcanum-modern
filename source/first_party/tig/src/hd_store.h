#ifndef TIG_HD_STORE_H
#define TIG_HD_STORE_H
#include "hd_manifest.h"
#include "hd_set.h"

/* What the active file of a store names. */
typedef enum {
    HD_STORE_NONE, /* no usable name, or a shortage before the kind was known: v1 decides for itself */
    HD_STORE_V1, /* a folder with manifest.json: hd_manifest_active reads it */
    HD_STORE_REFUSED, /* no HD until the process ends, v1 included */
    HD_STORE_SET,
} HdStoreKind;

/* Pending until a listing of this run shows the part's name. That name is the
 * installer's claim, not proof: whoever opens the part checks what is there. */
typedef enum {
    HD_PART_PENDING,
    HD_PART_READY,
    HD_PART_QUARANTINED, /* damaged, until the process ends; no listing changes it */
} HdPartState;

/* What all metadata of a set may take: the index and the open part tables, each
 * charged its exact size. Fixed after the figures of the full build. */
#define HD_METADATA_LIMIT ((size_t)48 * 1024 * 1024)
#define HD_PARTS_OPEN 64

/* An open part, see hd_part.h. Without a table the slot is free. */
typedef struct HdPartTable HdPartTable;
typedef struct {
    HdPartTable* table;
    uint32_t part;
    int folder;
    unsigned leases;
    uint64_t used;
} HdPartSlot;

/* The descriptor, the set, the states and open parts exist only for HD_STORE_SET. */
typedef struct {
    HdStoreKind kind;
    const char* reason; /* static name; NULL for a set, v1 and an ordinary HD_STORE_NONE */
    int root_fd;
    HdSet* set;
    uint8_t* parts; /* one state per part of the set, and its marks */
    uint32_t quarantined; /* how many parts are */
    uint32_t listings; /* successful ones: what failed for a while may be tried again */
    size_t budget, table_bytes;
    uint64_t clock;
    HdPartSlot open[HD_PARTS_OPEN];
} HdStore;

/* Main thread only, like the JSON guard. Opens no part and lists none. */
void hd_store_open(HdStore* out, const char* path);
/* Lists the part folders. Parts it shows become ready; nothing becomes pending
 * again. A failed listing changes no part. Only for HD_STORE_SET. */
HdReadResult hd_store_list(HdStore* store);
HdPartState hd_store_part(const HdStore* store, uint32_t part);
/* After a shortage: nobody touches the part again before a listing succeeds. */
void hd_store_hold(HdStore* store, uint32_t part);
bool hd_store_held(const HdStore* store, uint32_t part);
/* Quarantines the part and tries once to leave the installer an empty marker,
 * STORE/reports/<Part ID>.quarantine. The folder is the installer's: without it
 * there is no marker. Nothing else is ever written to a store. */
void hd_store_quarantine(HdStore* store, uint32_t part);
/* Open leases of all parts. Zero whenever no prepare or load call runs. */
unsigned hd_store_leases(const HdStore* store);
void hd_store_close(HdStore* store);

/* The one store of the process. The first start reads the pointer and the set
 * and lists the parts; later starts return the same store and read nothing. It
 * is closed when the process exits, whatever happens to the video before. */
HdStore* hd_store_start(const char* path);
/* The listing of a map load the player sees. Does nothing without a set. */
void hd_store_refresh(void);
/* Runs at process exit, and only there: a later start stays without a store. */
void hd_store_stop(void);
#endif
