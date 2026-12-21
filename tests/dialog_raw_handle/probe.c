/* Standalone authored fixture. This descriptor transition is NOT production. */
#if defined(ARCANUM_REQUIRE_NATIVE_WINDOWS) && (!defined(_WIN32) || !defined(_MSC_VER))
#error Native MSVC and Windows CRT are required for this proof
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <io.h>
#include <windows.h>
#endif

#include "game/dialog_utf8_gate.h"

typedef FILE TigFile;
#define tig_file_fgets fgets
#define tig_debug_printf(...) ((void)0)
#include "legacy_reader.inc"

typedef enum RawFailure {
    RAW_OK,
    RAW_SOURCE,
    RAW_SEEK,
    RAW_READ,
} RawFailure;

static unsigned int opens;

static FILE* open_text(void)
{
#ifdef _WIN32
    FILE* file = _wfopen(L"authored.dlg", L"rt");
#else
    FILE* file = fopen("authored.dlg", "rt");
#endif
    assert(file != NULL);
    ++opens;
    dialog_file_tmp_str_pos = 0;
    dialog_file_tmp_str_size = 0;
    return file;
}

static bool check_raw(FILE* text, const uint8_t* expected, size_t length, RawFailure failure)
{
    if (ferror(text) || failure == RAW_SOURCE) {
        return false;
    }
#ifdef _WIN32
    int fd = _fileno(text);
    assert(fd >= 0);
    intptr_t os_handle = _get_osfhandle(fd);
    assert(os_handle != -1);
    HANDLE handle = (HANDLE)os_handle;
    BY_HANDLE_FILE_INFORMATION before, after;
    assert(GetFileInformationByHandle(handle, &before));
    /* Borrow the synchronous disk handle only after the last parser read.
     * This FILE is exclusively owned here. Do not mix subsequent CRT I/O,
     * duplicate/reopen the source, or close the borrowed OS handle. */
    LARGE_INTEGER zero = { 0 };
    if (GetFileType(handle) != FILE_TYPE_DISK
        || failure == RAW_SEEK || !SetFilePointerEx(handle, zero, NULL, FILE_BEGIN)) {
        return false;
    }
#else
    if (failure == RAW_SEEK || fseek(text, 0, SEEK_SET) != 0) {
        return false;
    }
#endif

    DialogUtf8Gate utf8 = { 0 };
    bool valid = true;
    size_t seen = 0;
    for (;;) {
        /* Deliberately small to exercise a split UTF-8 scalar. */
        uint8_t bytes[7];
        if (failure == RAW_READ) {
            return false;
        }
#ifdef _WIN32
        DWORD result = 0;
        if (!ReadFile(handle, bytes, (DWORD)sizeof(bytes), &result, NULL)) {
            return false;
        }
        size_t count = (size_t)result;
#else
        size_t count = fread(bytes, 1, sizeof(bytes), text);
        if (ferror(text)) {
            return false;
        }
#endif
        if (!count) {
            break;
        }
        assert(seen <= length && count <= length - seen);
        assert(!memcmp(expected + seen, bytes, count));
        seen += count;
        if (valid) {
            valid = dialog_utf8_gate_feed(&utf8, bytes, count);
        }
    }
    assert(seen == length);
#ifdef _WIN32
    assert(_fileno(text) == fd && _get_osfhandle(fd) == os_handle);
    assert(GetFileInformationByHandle(handle, &after));
    assert(before.dwVolumeSerialNumber == after.dwVolumeSerialNumber);
    assert(before.nFileIndexHigh == after.nFileIndexHigh && before.nFileIndexLow == after.nFileIndexLow);
#endif
    return valid && utf8.pending == 0;
}

static void parse(FILE* file, char* field, int* line)
{
    *line = 1;
    assert(dialog_parse_field(file, field, line));
}

static void trial(const uint8_t* bytes, size_t length, const char* field,
    const char* second, bool valid, RawFailure failure)
{
    FILE* write = fopen("authored.dlg", "wb");
    assert(write != NULL && fwrite(bytes, 1, length, write) == length);
    assert(fclose(write) == 0);

    char stock[1000], tagged[1000];
    int stock_line, tagged_line;
    FILE* base = open_text();
    parse(base, stock, &stock_line);
    assert(!strcmp(stock, field));
    if (second) {
        char next[1000];
        int next_line = stock_line;
        assert(dialog_parse_field(base, next, &next_line) && !strcmp(next, second));
    }
    assert(fclose(base) == 0);
    unsigned int previous_opens = opens;
    FILE* file = open_text();
    parse(file, tagged, &tagged_line);
    assert(!strcmp(tagged, stock) && tagged_line == stock_line);
    assert(check_raw(file, bytes, length, failure) == valid);
    assert(opens == previous_opens + 1);
    assert(fclose(file) == 0);
    assert(remove("authored.dlg") == 0);
}

int main(void)
{
#ifdef _WIN32
    const char* field = "A\nB";
#else
    const char* field = "A\r\nB";
#endif
    static const uint8_t valid[] = "{A\r\nB}\r\n{NNNN\xC5\x81}\r\n{unread}";
    static const uint8_t nul[] = "{A\r\nB}\r\n\0{unread}";
    static const uint8_t ctrlz[] = "{A\r\nB}\r\n\x1A{unread}";
    trial(valid, sizeof(valid) - 1, field, "NNNN\xC5\x81", true, RAW_OK);
    trial(nul, sizeof(nul) - 1, field, NULL, false, RAW_OK);
    trial(ctrlz, sizeof(ctrlz) - 1, field, NULL, true, RAW_OK);

    /* A separate stock comparison proves the native text reader treats the
     * marker as EOF, even though the same-handle raw trial saw the tail. */
    FILE* fixture = fopen("authored.dlg", "wb");
    assert(fixture && fwrite(ctrlz, 1, sizeof(ctrlz) - 1, fixture) == sizeof(ctrlz) - 1);
    assert(fclose(fixture) == 0);
    FILE* stock = open_text();
    char value[1000];
    int line;
    parse(stock, value, &line);
#ifdef _WIN32
    assert(!dialog_parse_field(stock, value, &line));
#else
    assert(dialog_parse_field(stock, value, &line) && !strcmp(value, "unread"));
#endif
    assert(fclose(stock) == 0);
    assert(remove("authored.dlg") == 0);
    trial(valid, sizeof(valid) - 1, field, NULL, false, RAW_SOURCE);
    trial(valid, sizeof(valid) - 1, field, NULL, false, RAW_SEEK);
    trial(valid, sizeof(valid) - 1, field, NULL, false, RAW_READ);
    return 0;
}
