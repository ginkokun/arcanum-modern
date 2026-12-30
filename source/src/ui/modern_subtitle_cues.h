#ifndef ARCANUM_UI_MODERN_SUBTITLE_CUES_H_
#define ARCANUM_UI_MODERN_SUBTITLE_CUES_H_

#include <stdbool.h>
#include <stddef.h>

#define MODERN_SUBTITLE_MAX_CUES 1024
#define MODERN_SUBTITLE_MAX_BYTES (256 * 1024)

typedef struct ModernSubtitleCue {
    unsigned start_ms;
    unsigned end_ms;
    const char* text; // UTF-8; lines separated by '\n'.
} ModernSubtitleCue;

typedef struct ModernSubtitleTrack {
    ModernSubtitleCue* cues; // Sorted by start time.
    int count;
    int skipped; // Malformed or empty blocks ignored while parsing.
    char* storage;
} ModernSubtitleTrack;

/* Parses SubRip (.srt) text. Accepts a UTF-8 BOM, CRLF or LF line endings
 * and ',' or '.' before milliseconds. Returns false for oversized or
 * non-UTF-8 input, or when no cue is usable. */
bool modern_subtitle_parse(const char* data, size_t size, ModernSubtitleTrack* track);
void modern_subtitle_free(ModernSubtitleTrack* track);

/* Index of the cue shown at `ms`, or -1. Overlaps prefer the later cue. */
int modern_subtitle_find(const ModernSubtitleTrack* track, unsigned ms);

#endif /* ARCANUM_UI_MODERN_SUBTITLE_CUES_H_ */
