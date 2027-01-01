/* Only a marked editor playtest enables this bridge. All state stays in
 * the test tree. Sampling is bounded independently of the script rate. */
#define PREVIEW_CODE_SLOTS 64
#define PREVIEW_EVENTS 96
#define PREVIEW_MAX_ROWS 65536
#define PREVIEW_MAX_TOTAL_ROWS 131072

typedef struct PreviewCode {
    int id;
    int locks;
    ScriptHeader header;
    ScriptFile* code;
} PreviewCode;

typedef struct PreviewEvent {
    int id, attachment, line, condition, branch, action;
    ScriptHeader header;
    int locals[10];
} PreviewEvent;

static struct {
    bool active;
    unsigned count, last_count;
    int last_revision;
    int variables[MAX_GLOBAL_VARS], flags[MAX_GLOBAL_FLAGS];
    int loaded, entries, revision;
    PreviewCode slots[PREVIEW_CODE_SLOTS];
    PreviewEvent events[PREVIEW_EVENTS];
} preview_scripts;

void script_preview_begin(void)
{
    preview_scripts.active = true;
    preview_scripts.last_revision = -1;
}

static void script_preview_end(void)
{
    if (!preview_scripts.active) return;
    for (int i = 0; i < PREVIEW_CODE_SLOTS; i++) {
        if (preview_scripts.slots[i].code) script_file_destroy(preview_scripts.slots[i].code);
    }
    memset(&preview_scripts, 0, sizeof(preview_scripts));
}

static PreviewCode* preview_code(int id)
{
    if (!preview_scripts.active || id <= 0) return NULL;
    for (int i = 0; i < PREVIEW_CODE_SLOTS; i++) {
        if (preview_scripts.slots[i].id == id) return &preview_scripts.slots[i];
    }
    return NULL;
}

/* Called between frames. Refuse an in-use script and keep its last valid
 * code. Existing attachments retain their saved flags and counters. */
static bool preview_replace(FILE* f, int id)
{
    if (id <= 0 || id > 99999) return false;
    for (int i = 0; i < MAX_CACHE_ENTRIES; i++) {
        if (script_cache_entries[i].script_id == id && script_cache_entries[i].ref_count != 0) return false;
    }
    PreviewCode* slot = preview_code(id);
    for (int i = 0; !slot && i < PREVIEW_CODE_SLOTS; i++) {
        if (!preview_scripts.slots[i].id) slot = &preview_scripts.slots[i];
    }
    if (!slot || slot->locks) return false;
    ScriptHeader header;
    ScriptFile* code;
    int count, capacity, unused;
    char description[40];
    ScriptFlags flags;
    if (fread(&header, sizeof(header), 1, f) != 1
        || fread(description, sizeof(description), 1, f) != 1
        || fread(&flags, sizeof(flags), 1, f) != 1
        || fread(&count, sizeof(count), 1, f) != 1
        || fread(&capacity, sizeof(capacity), 1, f) != 1
        || fread(&unused, sizeof(unused), 1, f) != 1
        || count < 0 || count > PREVIEW_MAX_ROWS || count > capacity) return false;
    int total = preview_scripts.entries + count - (slot->code ? slot->code->num_entries : 0);
    if (total > PREVIEW_MAX_TOTAL_ROWS || !script_file_create(&code)) return false;
    memcpy(code->description, description, sizeof(description));
    code->description[sizeof(description) - 1] = 0;
    code->flags = flags;
    code->num_entries = count;
    code->max_entries = count;
    if (count) code->entries = CALLOC(count, sizeof(ScriptCondition));
    if ((count && fread(code->entries, sizeof(ScriptCondition), count, f) != (size_t)count)
        || fgetc(f) != EOF || ferror(f)) {
        script_file_destroy(code);
        return false;
    }
    if (slot->code) script_file_destroy(slot->code);
    slot->id = id;
    slot->header = header;
    slot->code = code;
    preview_scripts.entries = total;
    return true;
}

static void preview_record(ScriptState* state, ScriptAction* action, int line)
{
    const ScriptCondition* test = state->test;
    ScriptInvocation* call = state->invocation;
    PreviewEvent* e = &preview_scripts.events[preview_scripts.count++ % PREVIEW_EVENTS];
    e->id = call->script->num;
    e->attachment = call->attachment_point;
    e->line = line;
    e->condition = test->type;
    e->branch = action == &test->action;
    e->action = action->type;
    e->header = call->script->hdr;
    memcpy(e->locals, state->lc_vars, sizeof(e->locals));
}

void script_preview_tick(void)
{
    if (!preview_scripts.active) return;
    FILE* input = fopen(".worlded-reload", "rb");
    if (input) {
        int id = 0;
        bool ok = fread(&id, sizeof(id), 1, input) == 1 && preview_replace(input, id);
        fclose(input);
        remove(".worlded-reload");
        preview_scripts.loaded = id > 0 && id <= 99999 ? (ok ? id : -id) : 0;
        preview_scripts.revision++;
    }
    if (preview_scripts.count == preview_scripts.last_count
        && preview_scripts.revision == preview_scripts.last_revision
        && !memcmp(preview_scripts.variables, script_global_vars, sizeof(preview_scripts.variables))
        && !memcmp(preview_scripts.flags, script_global_flags, sizeof(preview_scripts.flags))) return;
    FILE* f = fopen(".worlded-trace.next", "wb");
    if (!f) return;
    fprintf(f, "{\"reload\":%d,\"revision\":%d,\"sequence\":%u,\"events\":[",
        preview_scripts.loaded, preview_scripts.revision, preview_scripts.count);
    unsigned n = preview_scripts.count < PREVIEW_EVENTS ? preview_scripts.count : PREVIEW_EVENTS;
    for (unsigned i = 0; i < n; i++) {
        PreviewEvent* e = &preview_scripts.events[(preview_scripts.count - n + i) % PREVIEW_EVENTS];
        fprintf(f, "%s{\"id\":%d,\"attachment\":%d,\"line\":%d,\"condition\":%d,\"passed\":%s,"
            "\"action\":%d,\"flags\":%u,\"counters\":%u,\"locals\":[",
            i ? "," : "", e->id, e->attachment, e->line, e->condition, e->branch ? "true" : "false",
            e->action, e->header.flags, e->header.counters);
        for (int j = 0; j < 10; j++) fprintf(f, "%s%d", j ? "," : "", e->locals[j]);
        fputs("]}", f);
    }
    fputs("],\"globals\":[", f);
    for (int i = 0; i < MAX_GLOBAL_VARS; i++) fprintf(f, "%s%d", i ? "," : "", script_global_vars[i]);
    fputs("],\"flags\":[", f);
    for (int i = 0; i < MAX_GLOBAL_FLAGS; i++) fprintf(f, "%s%u", i ? "," : "", (unsigned)script_global_flags[i]);
    fputs("]}", f);
    bool ok = !ferror(f);
    if (!fclose(f) && ok && SDL_RenamePath(".worlded-trace.next", ".worlded-trace")) {
        preview_scripts.last_count = preview_scripts.count;
        preview_scripts.last_revision = preview_scripts.revision;
        memcpy(preview_scripts.variables, script_global_vars, sizeof(preview_scripts.variables));
        memcpy(preview_scripts.flags, script_global_flags, sizeof(preview_scripts.flags));
    }
}
