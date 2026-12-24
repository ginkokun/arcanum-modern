#ifndef TIG_TEXT_ENCODING_H_
#define TIG_TEXT_ENCODING_H_

#include <stdbool.h>

/* A declaration attached to a repository, never a guess from its bytes. */
typedef enum TigTextEncoding {
    TIG_TEXT_UNKNOWN,
    TIG_TEXT_UTF8,
    TIG_TEXT_WINDOWS_1250,
    TIG_TEXT_WINDOWS_1251,
    TIG_TEXT_WINDOWS_1252,
} TigTextEncoding;

static inline bool tig_text_encoding_is_legacy(TigTextEncoding encoding)
{
    return encoding == TIG_TEXT_WINDOWS_1250 || encoding == TIG_TEXT_WINDOWS_1251
        || encoding == TIG_TEXT_WINDOWS_1252;
}

#endif
