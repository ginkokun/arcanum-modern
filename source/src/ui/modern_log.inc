/* What was said and what happened in fights since the game was opened or
 * loaded, in order. Kept in memory only, never in a save. */
enum { LOG_CAPACITY = 10000, LOG_TEXT_LIMIT = 4*1024*1024, LOG_ENTRY_LIMIT = 8192 };
typedef enum { LOG_ENTRY_COMBAT, LOG_ENTRY_NPC, LOG_ENTRY_PLAYER } LogEntryType;
typedef struct LogEntry {
    char* text;
    int size, rows; /* Bytes with the terminator, and lines at the measured width. */
    unsigned short name; /* Length of the speaker's name at the start of the text. */
    unsigned char type;
    bool start; /* First line of a conversation. */
} LogEntry;
static LogEntry log_entries[LOG_CAPACITY];
static int log_count, log_head, log_bytes, log_rows, fight_log_scroll;
static unsigned log_serial;
static bool log_conversation_start;
/* Everything that changes line breaks. Zero width: nothing measured yet. */
static struct {float width,advance,density;} log_measured;

/* Oldest first. */
static LogEntry* log_entry(int index)
{
    return &log_entries[(log_head-log_count+index+LOG_CAPACITY)%LOG_CAPACITY];
}

/* Fights carry a mark and answers a bar in this margin. */
static float log_margin(const LogEntry* entry)
{
    return entry->type==LOG_ENTRY_COMBAT?11:entry->type==LOG_ENTRY_PLAYER?16:0;
}

static int log_entry_rows(const LogEntry* entry)
{
    return SDL_max(1,menu_paragraph(entry->text,(SDL_FRect){0,0,log_measured.width-log_margin(entry),0},0,MUTED));
}

/* Wrap every entry again only when the width or the text changes size. */
static void log_measure(float width)
{
    float density=fonts[1].density,advance=fonts[1].glyphs[glyph_index('n')].xadvance;
    if(log_measured.width==width && log_measured.advance==advance && log_measured.density==density)return;
    log_measured.width=width;log_measured.advance=advance;log_measured.density=density;
    log_rows=0;
    for(int i=0;i<log_count;i++)log_rows+=log_entry(i)->rows=log_entry_rows(log_entry(i));
}

static void log_drop_oldest(void)
{
    LogEntry* entry=log_entry(0);
    log_rows-=entry->rows;
    log_bytes-=entry->size;
    SDL_free(entry->text);*entry=(LogEntry){0};
    log_count--;
}

static void log_append(LogEntryType type,const char* name,const char* text)
{
    char line[LOG_ENTRY_LIMIT];
    /* Cut between characters, never inside one. */
    size_t used=SDL_utf8strlcpy(line,name,1024),name_length=used;
    if(used)used+=SDL_utf8strlcpy(line+used," : ",sizeof(line)-used);
    SDL_utf8strlcpy(line+used,text,sizeof(line)-used);
    int size=(int)strlen(line)+1;
    char* copy=SDL_strdup(line);
    if(!copy)return;
    while(log_count && (log_count==LOG_CAPACITY || log_bytes+size>LOG_TEXT_LIMIT))log_drop_oldest();
    LogEntry* entry=&log_entries[log_head];
    *entry=(LogEntry){.text=copy,.size=size,.name=(unsigned short)name_length,.type=(unsigned char)type,
        .start=type!=LOG_ENTRY_COMBAT && log_conversation_start};
    if(type!=LOG_ENTRY_COMBAT)log_conversation_start=false;
    log_head=(log_head+1)%LOG_CAPACITY;
    log_count++;log_serial++;log_bytes+=size;
    if(log_measured.width<=0)return;
    entry->rows=log_entry_rows(entry);
    log_rows+=entry->rows;
    /* Keep the entries being read in place. */
    if(fight_log_scroll>0)fight_log_scroll+=entry->rows;
}

static void log_clear(void)
{
    while(log_count)log_drop_oldest();
    log_head=log_rows=fight_log_scroll=0;
    log_conversation_start=false;
}

void modern_conversation_begin(void) {log_conversation_start=true;}

/* The line as the player reads it: the full Modern text when there is one. */
void modern_conversation_line(int64_t speaker,const char* raw,const char* full,bool answer)
{
    int64_t viewer=player_get_local_pc_obj();
    if(!enabled || !raw || !viewer || !obj_handle_is_valid(viewer) || !speaker || !obj_handle_is_valid(speaker))return;
    char text[LOG_ENTRY_LIMIT],name[1024],from[1024];
    if(full)SDL_utf8strlcpy(text,full,sizeof(text));
    else from_game(raw,text,sizeof(text));
    if(!text[strspn(text," \t\r\n")])return;
    object_examine_display(speaker,viewer,name,sizeof(name));from_game(name,from,sizeof(from));
    log_append(answer?LOG_ENTRY_PLAYER:LOG_ENTRY_NPC,from,text);
}

static void log_draw_entry(int index,SDL_FRect rect,int skip,bool first)
{
    const LogEntry* entry=log_entry(index);
    const SDL_Color fight[2]={{158,147,128,255},{184,172,150,255}},spoken={245,237,216,255},answer={168,204,150,255};
    float margin=log_margin(entry),step=text_line_height();
    if(entry->start && !skip && !first)rule(rect.x,rect.y-1,rect.w,(SDL_Color){137,115,75,190});
    if(entry->type==LOG_ENTRY_COMBAT && !skip)fill((SDL_FRect){rect.x+1,rect.y+step*.5f-3,5,5},fight[0]);
    if(entry->type==LOG_ENTRY_PLAYER)fill((SDL_FRect){rect.x+5,rect.y+2,2,rect.h-4},answer);
    rect.x+=margin;rect.w-=margin;
    /* Two shades separate wrapped fight entries. */
    menu_paragraph(entry->text,rect,skip,entry->type==LOG_ENTRY_NPC?spoken:entry->type==LOG_ENTRY_PLAYER?answer
        :fight[(log_serial-log_count+index)%2]);
    if(!entry->name || entry->type==LOG_ENTRY_COMBAT)return;
    /* The name wraps alone exactly as it does at the start of the line. */
    char name[1024];
    memcpy(name,entry->text,entry->name);name[entry->name]=0;
    menu_paragraph(name,rect,skip,GOLD);
}
