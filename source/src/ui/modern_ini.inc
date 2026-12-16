/* Preserve records this build does not own, even when their bytes are not text. */
#include <errno.h>

#ifdef _WIN32
#define MODERN_INI_EOL "\r\n"
#else
#define MODERN_INI_EOL "\n"
#endif

enum { MODERN_INI_PREFIX = 128 };

static bool modern_ini_key(const char* line, const char* key)
{
    size_t length = strlen(key);
    return !strncmp(line, key, length) && line[length] == '=';
}

static size_t modern_ini_prefix(FILE* input, char line[MODERN_INI_PREFIX])
{
    size_t size = 0;
    int c;
    while (size + 1 < MODERN_INI_PREFIX && (c = fgetc(input)) != EOF) {
        line[size++] = (char)c;
        if (c == '\n')
            break;
    }
    line[size] = 0;
    return size;
}

static bool modern_ini_rest(FILE* input, FILE* copy, const char* line, size_t size, bool* longer)
{
    // Do not mistake continuations of a long physical line for new keys.
    if (size && line[size - 1] != '\n') {
        int c;
        while ((c = fgetc(input)) != EOF) {
            if (longer)
                *longer = true;
            if (copy && fputc(c, copy) == EOF)
                return false;
            if (c == '\n')
                break;
        }
    }
    return !ferror(input);
}

static bool modern_ini_read(FILE* input, char line[MODERN_INI_PREFIX], bool* complete)
{
    size_t size = modern_ini_prefix(input, line);
    bool longer = false;
    bool ok = size && modern_ini_rest(input, NULL, line, size, &longer);
    if (complete)
        *complete = ok && !longer && !memchr(line, '\0', size);
    return ok;
}

static bool modern_ini_preserve(FILE* input, FILE* output,
    bool (*known)(const char*), unsigned max_unknown)
{
    char line[MODERN_INI_PREFIX];
    unsigned unknown = 0;
    size_t size;
    while ((size = modern_ini_prefix(input, line)) != 0) {
        // Append unknown records after canonical known records. Keeping them
        // in order also preserves an unterminated final record exactly.
        FILE* copy = !memchr(line, '\0', size) && known(line) ? NULL : output;
        if (max_unknown) {
            // The profile format retains at most 127 bytes per physical line.
            if (size == MODERN_INI_PREFIX - 1 && line[size - 1] != '\n'
                && (fgetc(input) != EOF || ferror(input)))
                return false;
            if (copy && ++unknown > max_unknown)
                return false;
            if (copy && fwrite(line, 1, size, copy) != size)
                return false;
        } else {
            if (copy && fwrite(line, 1, size, copy) != size)
                return false;
            if (!modern_ini_rest(input, copy, line, size, NULL))
                return false;
        }
    }
    return !ferror(input);
}

static void modern_ini_finish(FILE* output, const char* path, const char* temporary,
    bool (*known)(const char*), unsigned max_unknown)
{
    bool ok = !ferror(output);
    if (ok) {
        FILE* input = fopen(path, "rb");
        if (input) {
            ok = modern_ini_preserve(input, output, known, max_unknown);
            if (fclose(input) != 0)
                ok = false;
        } else {
            ok = errno == ENOENT;
        }
    }
    if (fclose(output) != 0)
        ok = false;
    if (!ok || !SDL_RenamePath(temporary, path))
        remove(temporary);
}
