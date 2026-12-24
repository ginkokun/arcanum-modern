#ifndef TIG_HD_STORE_H
#define TIG_HD_STORE_H
#include "hd_manifest.h"
#include "hd_set.h"

/* What the active file of a store names. */
typedef enum {
    HD_STORE_NONE, /* no usable name: a v1 reader finds nothing here either */
    HD_STORE_V1, /* a folder with manifest.json: hd_manifest_active reads it */
    HD_STORE_REFUSED, /* no HD until the process ends, v1 included */
    HD_STORE_SET,
} HdStoreKind;

/* Pending until a listing of this run shows the part's name. That name is the
 * installer's claim, not proof: whoever opens the part checks what is there. */
typedef enum {
    HD_PART_PENDING,
    HD_PART_READY,
} HdPartState;

/* The descriptor, the set and the states exist only for HD_STORE_SET. */
typedef struct {
    HdStoreKind kind;
    const char* reason; /* static name; NULL for a set, v1 and an ordinary HD_STORE_NONE */
    int root_fd;
    HdSet* set;
    uint8_t* parts; /* one state per part of the set */
} HdStore;

/* Main thread only, like the JSON guard. Opens no part and lists none. */
void hd_store_open(HdStore* out, const char* path);
/* Lists the part folders. Parts it shows become ready; nothing becomes pending
 * again. A failed listing changes no part. Only for HD_STORE_SET. */
HdReadResult hd_store_list(HdStore* store);
HdPartState hd_store_part(const HdStore* store, uint32_t part);
void hd_store_close(HdStore* store);

/* The one store of the process. The first start reads the pointer and the set
 * and lists the parts; later starts return the same store and read nothing. */
const HdStore* hd_store_start(const char* path);
/* The listing of a map load the player sees. Does nothing without a set. */
void hd_store_refresh(void);
/* At process exit only: a later start stays without a store. */
void hd_store_stop(void);
#endif
