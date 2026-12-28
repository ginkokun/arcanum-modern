/* Standalone test: TIG file reads use stdio; no game, pack loader or VFS mount. */
#include "game/dialog_presentation.h"
#include "game/mes.h"
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

typedef FILE TigFile;
#define consume_next_char fgetc
#define dialog_file_fgetc fgetc
#define SDL_isdigit(c) isdigit((unsigned char)(c))
#define SDL_isspace(c) isspace((unsigned char)(c))
#define tig_debug_printf(...) ((void)sizeof(printf(__VA_ARGS__)))
#define SDL_strcasecmp strcasecmp
#define SDL_arraysize(a) (sizeof(a) / sizeof((a)[0]))
#define SDL_strcmp strcmp
#define SDL_strlen strlen
#define SDL_strchr strchr
#define SDL_strncmp strncmp
#define SDL_snprintf snprintf
#define SDL_free free
#define SDL_qsort qsort
#define SDL_bsearch bsearch
enum { SDL_PATHTYPE_FILE = 1 };
typedef struct {
    int type;
    size_t size;
} SDL_PathInfo;
/* No interface language pack in this baseline. */
static const char* SDL_getenv(const char* name)
{
    (void)name;
    return NULL;
}
static bool SDL_GetPathInfo(const char* path, SDL_PathInfo* info)
{
    (void)path;
    (void)info;
    return false;
}
static void* SDL_LoadFile(const char* path, size_t* size)
{
    (void)path;
    (void)size;
    return NULL;
}
static int mes_file_parse_line;
static const char* current_mes_file_path = "mes\\probe.mes";
static const mes_file_handle_t intgame_mes_file = 1;
static char level[MAX_STRING];
static const char* modern_ui_character_sheet_title(void)
{
    assert(!"unused sheet title");
    return "";
}

void mes_get_msg(mes_file_handle_t handle, MesFileEntry* entry)
{
    assert(handle == intgame_mes_file && entry->num == 0);
    entry->str = level;
}

/* The runner puts the engine's exact parsers, entry type and UI functions here. */
#include "engine.inc"

int main(int argc, char** argv)
{
    (void)current_mes_file_path;
    assert(argc >= 3);
    FILE* file = fopen(argv[2], "rb");
    assert(file != NULL);
    if (!strcmp(argv[1], "mes-text") || !strcmp(argv[1], "dlg-text")) {
        char text[MAX_STRING];
        if (!strcmp(argv[1], "mes-text")) {
            MesFileEntry e = { .str = text };
            assert(parse_entry(file, &e, sizeof(text), false, MES_TEXT_DEFAULT) && e.num == 401);
        } else {
            char alternate[1000], conditions[1000], actions[1000];
            DialogFileEntry e = { .str = text, .data.female_str = alternate,
                                  .conditions = conditions, .actions = actions };
            int line = 1;
            assert(dialog_parse_entry(file, &e, &line, NULL, NULL) && e.num == 401 && e.data.gender == 1);
        }
        assert(fputs(text, stdout) >= 0);
    } else if (strcmp(argv[1], "dlg") == 0) {
        char text[1000], alternate[1000], conditions[1000], actions[1000];
        DialogFileEntry e = { .str = text, .data.female_str = alternate,
                             .conditions = conditions, .actions = actions };
        int line = 1;
        assert(dialog_parse_entry(file, &e, &line, NULL, NULL));
        assert(e.num == 401 && e.iq == 0 && e.response_val == 402);
        assert(!strcmp(e.str, "Probe NPC") && !strcmp(e.data.female_str, "Probe alternate"));
        assert(!strcmp(e.conditions, "condA") && !strcmp(e.actions, "actA"));
        assert(dialog_parse_entry(file, &e, &line, NULL, NULL));
        assert(e.num == 402 && e.iq == 5 && e.data.gender == 1 && e.response_val == 401);
        assert(!strcmp(e.str, "Probe PC") && !strcmp(e.conditions, "condB") && !strcmp(e.actions, "actB"));
        assert(!dialog_parse_entry(file, &e, &line, NULL, NULL));
    } else {
        char text[MAX_STRING];
        MesFileEntry e = { .str = text };
        assert(argc == 4 && parse_entry(file, &e, sizeof(text), false, MES_TEXT_DEFAULT));
        if (strcmp(argv[1], "ui") == 0) {
            assert(e.num == 7 && parse_entry(file, &e, sizeof(text), false, MES_TEXT_DEFAULT) && e.num == 0);
            strcpy(level, e.str);
            assert(!strcmp(modern_ui_translate("FR", "EN"), argv[3]));
        } else {
            assert(!strcmp(argv[1], "mes") && e.num == 401 && !strcmp(e.str, argv[3]));
        }
        assert(!parse_entry(file, &e, sizeof(text), false, MES_TEXT_DEFAULT));
    }
    assert(fclose(file) == 0);
    return 0;
}
