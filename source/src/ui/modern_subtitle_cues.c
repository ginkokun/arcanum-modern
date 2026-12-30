#include "ui/modern_subtitle_cues.h"

#include <stdlib.h>
#include <string.h>

static bool valid_utf8(const unsigned char* p, size_t size)
{
    size_t i = 0;
    while (i < size) {
        unsigned char c = p[i];
        size_t extra;
        unsigned min;
        unsigned code;
        if (c < 0x80) {
            if (c == 0) return false;
            i++;
            continue;
        }
        if ((c & 0xE0) == 0xC0) { extra = 1; min = 0x80; code = c & 0x1F; }
        else if ((c & 0xF0) == 0xE0) { extra = 2; min = 0x800; code = c & 0x0F; }
        else if ((c & 0xF8) == 0xF0) { extra = 3; min = 0x10000; code = c & 0x07; }
        else return false;
        if (size - i <= extra) return false;
        for (size_t k = 1; k <= extra; k++) {
            if ((p[i + k] & 0xC0) != 0x80) return false;
            code = (code << 6) | (p[i + k] & 0x3F);
        }
        if (code < min || code > 0x10FFFF || (code >= 0xD800 && code <= 0xDFFF)) return false;
        i += extra + 1;
    }
    return true;
}

static bool digits(const char** p, int count, unsigned* value)
{
    unsigned v = 0;
    for (int i = 0; i < count; i++) {
        char c = (*p)[i];
        if (c < '0' || c > '9') return false;
        v = v * 10 + (unsigned)(c - '0');
    }
    *p += count;
    *value = v;
    return true;
}

// HH:MM:SS,mmm (hours may have one or more digits).
static bool timestamp(const char** p, unsigned* ms)
{
    const char* s = *p;
    unsigned hours = 0;
    int n = 0;
    while (*s >= '0' && *s <= '9' && n < 3) {
        hours = hours * 10 + (unsigned)(*s++ - '0');
        n++;
    }
    unsigned minutes, seconds, millis;
    if (n == 0 || *s++ != ':' || !digits(&s, 2, &minutes) || *s++ != ':'
        || !digits(&s, 2, &seconds) || (*s != ',' && *s != '.')) return false;
    s++;
    if (!digits(&s, 3, &millis) || minutes > 59 || seconds > 59) return false;
    *ms = ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis;
    *p = s;
    return true;
}

static bool timing_line(const char* line, unsigned* start, unsigned* end)
{
    const char* p = line;
    while (*p == ' ' || *p == '\t') p++;
    if (!timestamp(&p, start)) return false;
    while (*p == ' ' || *p == '\t') p++;
    if (strncmp(p, "-->", 3) != 0) return false;
    p += 3;
    while (*p == ' ' || *p == '\t') p++;
    if (!timestamp(&p, end)) return false;
    // Positioning hints after the end time are ignored.
    return *end > *start;
}

static int cue_order(const void* a, const void* b)
{
    const ModernSubtitleCue* x = a;
    const ModernSubtitleCue* y = b;
    if (x->start_ms != y->start_ms) return x->start_ms < y->start_ms ? -1 : 1;
    return 0;
}

void modern_subtitle_free(ModernSubtitleTrack* track)
{
    if (!track) return;
    free(track->cues);
    free(track->storage);
    memset(track, 0, sizeof(*track));
}

bool modern_subtitle_parse(const char* data, size_t size, ModernSubtitleTrack* track)
{
    memset(track, 0, sizeof(*track));
    if (!data || size == 0 || size > MODERN_SUBTITLE_MAX_BYTES) return false;
    if (size >= 3 && memcmp(data, "\xEF\xBB\xBF", 3) == 0) {
        data += 3;
        size -= 3;
    }
    if (!valid_utf8((const unsigned char*)data, size)) return false;

    // Copy with normalized line endings; every line becomes NUL-terminated.
    char* text = malloc(size + 2);
    ModernSubtitleCue* cues = malloc(sizeof(*cues) * MODERN_SUBTITLE_MAX_CUES);
    if (!text || !cues) {
        free(text);
        free(cues);
        return false;
    }
    size_t length = 0;
    for (size_t i = 0; i < size; i++) {
        char c = data[i];
        if (c == '\r') {
            if (i + 1 < size && data[i + 1] == '\n') continue;
            c = '\n';
        }
        text[length++] = c;
    }
    text[length++] = '\n';
    text[length] = '\0';

    int count = 0;
    int skipped = 0;
    char* line = text;
    char* limit = text + length;
    while (line < limit) {
        // Skip blank lines between blocks.
        char* eol = memchr(line, '\n', (size_t)(limit - line));
        *eol = '\0';
        const char* probe = line;
        while (*probe == ' ' || *probe == '\t') probe++;
        if (*probe == '\0') {
            line = eol + 1;
            continue;
        }

        // A block: optional numeric counter, timing line, text lines.
        unsigned start = 0;
        unsigned end = 0;
        bool timed = timing_line(line, &start, &end);
        if (!timed) {
            char* next = eol + 1;
            if (next < limit) {
                char* eol2 = memchr(next, '\n', (size_t)(limit - next));
                *eol2 = '\0';
                timed = timing_line(next, &start, &end);
                eol = eol2;
            }
        }
        char* body = eol + 1;
        char* out = body;
        char* cursor = body;
        bool any = false;
        while (cursor < limit) {
            char* end_of_line = memchr(cursor, '\n', (size_t)(limit - cursor));
            *end_of_line = '\0';
            const char* s = cursor;
            while (*s == ' ' || *s == '\t') s++;
            if (*s == '\0') {
                cursor = end_of_line + 1;
                break;
            }
            size_t n = strlen(s);
            while (n > 0 && (s[n - 1] == ' ' || s[n - 1] == '\t')) n--;
            if (any) *out++ = '\n';
            memmove(out, s, n);
            out += n;
            any = true;
            cursor = end_of_line + 1;
        }
        *out = '\0';
        line = cursor;
        if (!timed || !any || count >= MODERN_SUBTITLE_MAX_CUES) {
            skipped++;
            continue;
        }
        cues[count].start_ms = start;
        cues[count].end_ms = end;
        cues[count].text = body;
        count++;
    }

    if (count == 0) {
        free(text);
        free(cues);
        track->skipped = skipped;
        return false;
    }
    qsort(cues, (size_t)count, sizeof(*cues), cue_order);
    track->cues = cues;
    track->count = count;
    track->skipped = skipped;
    track->storage = text;
    return true;
}

int modern_subtitle_find(const ModernSubtitleTrack* track, unsigned ms)
{
    if (!track) return -1;
    int found = -1;
    for (int i = 0; i < track->count && track->cues[i].start_ms <= ms; i++) {
        if (ms < track->cues[i].end_ms) found = i;
    }
    return found;
}
