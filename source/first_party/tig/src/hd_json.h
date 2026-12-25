#ifndef TIG_HD_JSON_H
#define TIG_HD_JSON_H
#include <jansson.h>
#include <stdbool.h>
#include <stddef.h>

/* The only place that may replace the JSON library's allocator, which is one
 * triple for the whole process. Main thread only and not re-entrant: while a
 * parse runs, nothing else may call the library. There is no lock on purpose. */

typedef enum {
    HD_JSON_OK,
    HD_JSON_INVALID, /* the bytes are no document the library accepts */
    HD_JSON_NO_MEMORY, /* nothing was learned about the bytes */
    HD_JSON_UNAVAILABLE, /* no guarded parse is possible until the process ends */
} HdJsonResult;

/* Call before a parse. The first call records this thread as the owner; the same
 * thread may call again, and every reader of a document does. False if the
 * installed allocator cannot be guarded; that is final and logged once. */
bool hd_json_open(void);

/* Parses exact bytes, refusing repeated members. *out is a document to release
 * with json_decref, or NULL. Use before hd_json_open, on another thread or
 * during a parse is a programming error: it asserts, and without asserts gives
 * HD_JSON_NO_MEMORY and leaves the allocator alone.
 *
 * The library skips a raw NUL that follows a number or a literal, so a caller
 * must refuse NUL bytes itself, before this call. */
HdJsonResult hd_json_parse(json_t** out, const char* json, size_t size);
#endif
