#ifndef MODERN_DIAGNOSTIC_LOG_H_
#define MODERN_DIAGNOSTIC_LOG_H_

#include <errno.h>
#include <stdio.h>
#include <string.h>

// Best effort: a diagnostic failure must not change caller state or let
// an unrotatable active log grow. Keep one previous segment, as save-events does.
static inline void modern_diagnostic_log_append(const char* path, const char* previous, const char* message)
{
    const long limit = 1024L * 1024L;
    int saved_errno = errno;
    size_t length = strlen(message);
    FILE* log = length < (size_t)limit ? fopen(path, "ab+") : NULL;
    if (log != NULL) {
        long size = fseek(log, 0, SEEK_END) == 0 ? ftell(log) : -1;
        if (size < 0 || size > limit - 1 - (long)length) {
            fclose(log);
            log = NULL;
            if (size >= 0
                && (remove(previous) == 0 || errno == ENOENT)
                && rename(path, previous) == 0) {
                log = fopen(path, "ab");
            }
        }
        if (log != NULL) {
            fprintf(log, "%s\n", message);
            fclose(log);
        }
    }
    errno = saved_errno;
}

#endif
