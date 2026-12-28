#ifndef ARCANUM_GAME_DIALOG_INTERNAL_H_
#define ARCANUM_GAME_DIALOG_INTERNAL_H_

#include "game/dialog.h"
#include "game/timeevent.h"

typedef struct DialogFileEntry {
    /* 0000 */ int num;
    /* 0004 */ char* str;
    union {
        /* 0008 */ int gender;
        /* 0008 */ char* female_str;
    } data;
    /* 000C */ int iq;
    /* 0010 */ char* conditions;
    /* 0014 */ int response_val;
    /* 0018 */ char* actions;
    char* full_text;
    char* full_female;
} DialogFileEntry;

typedef struct DialogFile {
    /* 0000 */ char path[TIG_MAX_PATH];
    /* 0104 */ int refcount;
    /* 0108 */ DateTime timestamp;
    /* 0110 */ int entries_length;
    /* 0114 */ int entries_capacity;
    /* 0118 */ DialogFileEntry* entries;
    bool confirmed_utf8;
    TigTextEncoding source_encoding;
} DialogFile;

int dialog_entry_compare(const void* va, const void* vb);
bool dialog_conditions_met(DialogState* state, char* conditions);

#endif
