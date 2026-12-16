/* Physical bindings: labels follow the active SDL keyboard layout. */
enum {KB_INVENTORY,KB_JOURNAL,KB_CHARACTER,KB_MAP,KB_SPELLS,KB_SKILLS,
    KB_SCHEMATICS,KB_REST,KB_STEALTH,KB_STEAL,KB_END,
    KB_UP,KB_LEFT,KB_DOWN,KB_RIGHT,KB_COMBAT,KB_SORT,KB_LAST,
#ifdef ARC_HD_SLICE
    KB_GRAPHICS,
#endif
    KB_COUNT};
enum {KEY_SHIFT=1<<16,KEY_MOUSE=1<<17};
#include <limits.h>
// Upstream v2 disk slot only. The fork has no combat-mode event handler yet.
// In HD builds its internal KB_GRAPHICS index may have the same number; never
// use an in-memory graphics index to address the numbered file.
enum { KB_MODE = 18,
    KEY_INI_UNKNOWN_MAX = 64 };
_Static_assert(KB_LAST + 1 == KB_MODE, "numbered actions must match upstream order");
static int key_mode_binding = SDL_SCANCODE_SPACE;
#ifdef ARC_HD_SLICE
#define CLASSIC_HD_KEY "classic_hd"
enum { CLASSIC_HD_DEFAULT = SDL_SCANCODE_F5 | KEY_SHIFT };
#endif
static int key_binding[KB_COUNT];
/* Original shortcuts, with A/S/W moved to leave physical WASD available. */
static const int key_defaults[KB_COUNT] = { SDL_SCANCODE_I, SDL_SCANCODE_L, SDL_SCANCODE_C, SDL_SCANCODE_G,
    SDL_SCANCODE_M, SDL_SCANCODE_K, SDL_SCANCODE_T, SDL_SCANCODE_H, SDL_SCANCODE_H | KEY_SHIFT, SDL_SCANCODE_P,
    SDL_SCANCODE_E, SDL_SCANCODE_W, SDL_SCANCODE_A, SDL_SCANCODE_S, SDL_SCANCODE_D, SDL_SCANCODE_R, KEY_MOUSE | SDL_BUTTON_MIDDLE, SDL_SCANCODE_A | KEY_SHIFT
#ifdef ARC_HD_SLICE
    ,
    [KB_GRAPHICS] = CLASSIC_HD_DEFAULT
#endif
};
static const int key_legacy_defaults[]={SDL_SCANCODE_I,SDL_SCANCODE_J,SDL_SCANCODE_C,SDL_SCANCODE_G,
    SDL_SCANCODE_M,SDL_SCANCODE_K,SDL_SCANCODE_T,SDL_SCANCODE_R,SDL_SCANCODE_H,SDL_SCANCODE_P,
    SDL_SCANCODE_E,SDL_SCANCODE_W,SDL_SCANCODE_A,SDL_SCANCODE_S,SDL_SCANCODE_D,SDL_SCANCODE_SPACE|KEY_SHIFT,KEY_MOUSE|SDL_BUTTON_MIDDLE};
/* Display order is independent of the persisted binding IDs. */
enum {KEY_ROWS_PER_PAGE=9};
static const int key_display_order[KB_COUNT]={KB_INVENTORY,KB_SORT,KB_JOURNAL,KB_CHARACTER,
    KB_MAP,KB_SPELLS,KB_SKILLS,KB_SCHEMATICS,KB_REST,KB_STEALTH,KB_STEAL,KB_END,
    KB_UP,KB_LEFT,KB_DOWN,KB_RIGHT,KB_COMBAT,KB_LAST,
#ifdef ARC_HD_SLICE
    KB_GRAPHICS,
#endif
};
static int key_edit=-1,key_page,key_mouse_capture;
static bool key_gamepad;
static char key_status[256];
static const char* tr(const char* fr,const char* en)
{return modern_ui_translate(fr,en);}
static const char* key_label(int i)
{
    const int labels[]={1006,1004,1005,1007,1000,1001,1003,1009};
#ifdef ARC_HD_SLICE
    if(i==KB_GRAPHICS)return tr("Graphismes : classique / HD","Graphics: Classic / HD");
#endif
    if(i==KB_LAST)return tr("Dernier raccourci actif","Last active shortcut");
    if(i==KB_SORT)return tr("Trier l’inventaire","Sort inventory");
    if(i==KB_COMBAT)return game_text(modern_intgame_text(1002));
    if(i<8)return game_text(modern_intgame_text(labels[i]));
    if(i==KB_STEALTH || i==KB_STEAL)return game_text(sub_57A700(i==KB_STEALTH?0:1));
    const char* fr[]={"Fin du tour","Déplacement vers le haut","Déplacement à gauche","Déplacement vers le bas","Déplacement à droite"};
    const char* en[]={"End turn","Move up","Move left","Move down","Move right"};
    return tr(fr[i-KB_END],en[i-KB_END]);
}
static int key_chord(int key,int mods)
{
    return key|((mods&SDL_KMOD_SHIFT)?KEY_SHIFT:0);
}
static bool key_is(int i,int key,int mods)
{
    return key_binding[i]!=0 && key_binding[i]==key_chord(key,mods);
}
static const char* key_name(int i)
{
    static char names[KB_COUNT][96];
    if(!key_binding[i])return tr("Aucune","None");
    const char* name;
    if(key_binding[i]&KEY_MOUSE) {
        int button=key_binding[i]&~(KEY_SHIFT|KEY_MOUSE);
        name=button==SDL_BUTTON_MIDDLE?tr("Clic molette","Middle click"):
            button==SDL_BUTTON_X1?tr("Souris 4","Mouse 4"):tr("Souris 5","Mouse 5");
    } else name=SDL_GetKeyName(SDL_GetKeyFromScancode(key_binding[i]&~KEY_SHIFT,SDL_KMOD_NONE,false));
    snprintf(names[i],sizeof(names[i]),"%s%s",(key_binding[i]&KEY_SHIFT)?tr("Maj + ","Shift + "):"",name);
    return names[i];
}
/* Translate canonical letter defaults to the current keyboard layout. */
static int key_default(int i)
{
    int binding=key_defaults[i],key=binding&~KEY_SHIFT;
    if(i>=KB_UP && i<=KB_RIGHT)return binding; // Physical WASD becomes ZQSD on AZERTY.
    if(key>=SDL_SCANCODE_A && key<=SDL_SCANCODE_Z)
        return SDL_GetScancodeFromKey('a'+key-SDL_SCANCODE_A,NULL)|(binding&KEY_SHIFT);
    return binding;
}
static void key_reset_defaults(int* bindings)
{
    for(int i=0;i<KB_COUNT;i++)bindings[i]=key_default(i);
}
static int key_ini_id(const char* line, const char** value)
{
    char* end;
    errno = 0;
    long id = strtol(line, &end, 10);
    if (errno == ERANGE || end == line || *end != '=' || id < 0 || id > KB_MODE)
        return -1;
    if (value)
        *value = end + 1;
    return (int)id;
}

static bool key_ini_value(const char* value, int* result)
{
    char* end;
    errno = 0;
    long parsed = strtol(value, &end, 10);
    if (errno == ERANGE || end == value || parsed < 0 || parsed > INT_MAX
        || end[strspn(end, " \t\r\n\v\f")] != '\0')
        return false;
    *result = (int)parsed;
    return true;
}

static bool key_ini_known(const char* line)
{
    return modern_ini_key(line, "version") || modern_ini_key(line, "inventory_middle_sort")
#ifdef ARC_HD_SLICE
        || modern_ini_key(line, CLASSIC_HD_KEY)
#endif
        || key_ini_id(line, NULL) >= 0;
}

static void key_save(void)
{
    const char* path = "modern-ui/keys.ini";
    char temporary[MODERN_INI_TEMP_PATH];
    FILE* f = modern_ini_begin(path, temporary);
    if (!f)
        return;
    fputs("version=2" MODERN_INI_EOL, f);
    for (int i = 0; i < KB_MODE; ++i)
        fprintf(f, "%d=%d" MODERN_INI_EOL, i, key_binding[i]);
    fprintf(f, "%d=%d" MODERN_INI_EOL, KB_MODE, key_mode_binding);
#ifdef ARC_HD_SLICE
    fprintf(f, CLASSIC_HD_KEY "=%d" MODERN_INI_EOL, key_binding[KB_GRAPHICS]);
#endif
    // Exceeding the 64-record/127-byte limit leaves the existing file intact.
    modern_ini_finish(f, path, temporary, key_ini_known, KEY_INI_UNKNOWN_MAX);
}

static bool key_allowed(int key)
{
    key&=~KEY_SHIFT;
    if(key&KEY_MOUSE)return key==(KEY_MOUSE|SDL_BUTTON_MIDDLE)
        || key==(KEY_MOUSE|SDL_BUTTON_X1) || key==(KEY_MOUSE|SDL_BUTTON_X2);
    /* AZERTY places M on the physical semicolon key. */
    SDL_Keycode letter=SDL_GetKeyFromScancode(key,SDL_KMOD_NONE,false);
    /* Numbers, modal controls and function keys belong to the engine. */
    return (letter>=SDLK_A && letter<=SDLK_Z) || (key>=SDL_SCANCODE_A && key<=SDL_SCANCODE_Z) || key==SDL_SCANCODE_SPACE
        || key==SDL_SCANCODE_UP || key==SDL_SCANCODE_LEFT || key==SDL_SCANCODE_DOWN || key==SDL_SCANCODE_RIGHT;
}

#ifdef ARC_HD_SLICE
static bool key_graphics_f5_mods(int mods)
{
    return (mods & SDL_KMOD_SHIFT)
        && !(mods & (SDL_KMOD_CTRL | SDL_KMOD_ALT | SDL_KMOD_GUI | SDL_KMOD_MODE | SDL_KMOD_LEVEL5));
}
#endif

static bool key_allowed_for(int i, int key)
{
#ifdef ARC_HD_SLICE
    if (i == KB_GRAPHICS && key == CLASSIC_HD_DEFAULT)
        return true;
#else
    (void)i;
#endif
    return key_allowed(key);
}

static void key_load(void)
{
    key_reset_defaults(key_binding);
    key_mode_binding = SDL_SCANCODE_SPACE;
    FILE* f = fopen("modern-ui/keys.ini", "rb");
    if (!f) return;
    int next[KB_COUNT];
    memcpy(next, key_binding, sizeof(next));
    int i, k, legacy_sort = 1;
    bool sort_loaded = false, legacy_version = true;
    bool loaded[KB_COUNT]={0};
    char line[MODERN_INI_PREFIX];
    bool complete, mode_loaded = false;
    int mode = SDL_SCANCODE_SPACE;
#ifdef ARC_HD_SLICE
    int graphics = key_default(KB_GRAPHICS);
#endif
    while (modern_ini_read(f, line, &complete)) {
        if (modern_ini_key(line, "version")) {
            if (!complete || !key_ini_value(line + sizeof("version"), &k) || k >= 2)
                legacy_version = false;
            continue;
        }
        if (!complete)
            continue;
        if (modern_ini_key(line, "inventory_middle_sort")) {
            if (key_ini_value(line + sizeof("inventory_middle_sort"), &k) && (k == 0 || k == 1))
                legacy_sort = k;
#ifdef ARC_HD_SLICE
        } else if (modern_ini_key(line, CLASSIC_HD_KEY)) {
            if (key_ini_value(line + sizeof(CLASSIC_HD_KEY), &k)
                && (!k || (key_allowed_for(KB_GRAPHICS, k) && !(k & KEY_MOUSE))))
                graphics = k;
#endif
        } else {
            const char* value;
            i = key_ini_id(line, &value);
            if (i >= 0 && key_ini_value(value, &k) && (!k || key_allowed(k))
                && (!(k & KEY_MOUSE) || i == KB_SORT)) {
                if (i == KB_MODE) {
                    mode = k;
                    mode_loaded = true;
                } else {
                    next[i] = k;
                    loaded[i] = true;
                    if (i == KB_SORT)
                        sort_loaded = true;
                }
            }
        }
    }
    bool readable = !ferror(f);
    if (fclose(f) != 0 || !readable)
        return;
    if(!sort_loaded && !legacy_sort)next[KB_SORT]=0;
    // Interpret only the complete old default profile as legacy. Loading is
    // read-only; the current values are persisted only on a deliberate save.
    bool legacy = legacy_version;
    for(i=0;i<KB_SORT;i++)if(!loaded[i] || next[i]!=key_legacy_defaults[i])legacy=false;
    if(next[KB_SORT])for(i=0;i<KB_COUNT;i++)
        if(i!=KB_SORT && next[KB_SORT]==key_default(i))legacy=false;
    if(legacy){int sort=next[KB_SORT];key_reset_defaults(next);next[KB_SORT]=sort;}
    if(!loaded[KB_LAST])for(i=0;i<KB_LAST;i++)if(next[i]==next[KB_LAST])next[KB_LAST]=0;
    for (i = 0; i < KB_MODE; ++i) {
        for (int j = 0; j < i; ++j) {
            if (next[i] && next[i] == next[j])
                return;
        }
        if (mode && mode == next[i]) {
            if (mode_loaded)
                return; // Explicit duplicate numeric actions retain the upstream fallback.
            mode = 0; // A missing numeric mode may use only an unoccupied Space.
        }
#ifdef ARC_HD_SLICE
        if (graphics == next[i])
            graphics = 0;
#endif
    }
#ifdef ARC_HD_SLICE
    next[KB_GRAPHICS] = graphics == mode ? 0 : graphics;
#endif
    memcpy(key_binding,next,sizeof(next));
    key_mode_binding = mode;
}
static bool key_assign(int i,int key)
{
    if (i < 0 || i >= KB_COUNT || (key && !key_allowed_for(i, key)) || ((key & KEY_MOUSE) && i != KB_SORT)) {
        SDL_strlcpy(key_status,tr("Touche réservée : utilisez une lettre, une flèche ou Espace.","Reserved key: use a letter, arrow or Space."),sizeof(key_status));return false;
    }
    if (key && key == key_mode_binding) {
        snprintf(key_status, sizeof(key_status), "%s : %s", tr("Déjà utilisée", "Already used"), key_label(KB_COMBAT));
        return false;
    }
    for(int j=0;j<KB_COUNT;j++)if(j!=i && key && key_binding[j]==key) {
        snprintf(key_status,sizeof(key_status),"%s : %s",tr("Déjà utilisée","Already used"),key_label(j));return false;
    }
    key_binding[i]=key;key_edit=-1;key_status[0]=0;key_save();return true;
}
static bool key_options_event(SDL_Event* event)
{
    /* Retain the release even if assignment ends or the menu changes. */
    if(event->type==SDL_EVENT_MOUSE_BUTTON_UP && event->button.button==key_mouse_capture) {
        key_mouse_capture=0;return true;
    }
    if(!native_menu() || mainmenu_ui_window_type_get()!=MM_WINDOW_OPTIONS || options_tab!=3 || key_edit<0)return false;
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN && key_edit==KB_SORT
        && (event->button.button==SDL_BUTTON_MIDDLE || event->button.button==SDL_BUTTON_X1 || event->button.button==SDL_BUTTON_X2)) {
        key_mouse_capture=event->button.button;
        int mods=SDL_GetModState();
        if(!(mods&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI)))
            key_assign(key_edit,key_chord(KEY_MOUSE|event->button.button,mods));
        return true;
    }
    if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat) {
        if(event->key.scancode==SDL_SCANCODE_ESCAPE){key_edit=-1;key_status[0]=0;}
        else if(event->key.scancode==SDL_SCANCODE_BACKSPACE || event->key.scancode==SDL_SCANCODE_DELETE)key_assign(key_edit,0);
        else if (event->key.scancode != SDL_SCANCODE_LSHIFT && event->key.scancode != SDL_SCANCODE_RSHIFT
            && !(event->key.mod & (SDL_KMOD_CTRL | SDL_KMOD_ALT | SDL_KMOD_GUI))) {
#ifdef ARC_HD_SLICE
            if (event->key.scancode == SDL_SCANCODE_F5 && !key_graphics_f5_mods(event->key.mod))
                return true;
#endif
            key_assign(key_edit,key_chord(event->key.scancode,event->key.mod));
        }
    }
    return event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP || event->type==SDL_EVENT_TEXT_INPUT;
}
static void draw_key_options(float x,float y,float w)
{
    int pages=(KB_COUNT+KEY_ROWS_PER_PAGE-1)/KEY_ROWS_PER_PAGE;
    option_button((SDL_FRect){x,y+143,w/2-4,38},460,tr("Clavier / souris","Keyboard / mouse"),!key_gamepad,true);
    option_button((SDL_FRect){x+w/2+4,y+143,w/2-4,38},461,tr("Manette","Gamepad"),key_gamepad,true);
    if(key_gamepad){draw_pad_options(x,y,w);return;}
    for(int row=0;row<KEY_ROWS_PER_PAGE;row++){
        int index=key_page*KEY_ROWS_PER_PAGE+row;
        if(index>=KB_COUNT)break;
        int i=key_display_order[index];
        float yy=y+191+row*44;
        option_row(x,yy,w,key_label(i),true);
        option_button((SDL_FRect){x+option_label_width(w),yy+3,228,36},480+i,
            key_edit==i?tr("Appuyez sur une touche","Press a key"):key_name(i),key_edit==i,true);
    }
    const char* hint=key_edit>=0?tr("Échap annule. Retour arrière efface le raccourci.","Escape cancels. Backspace clears the binding."):
        tr("Sélectionnez une touche pour modifier son affectation.","Select a key to change its binding.");
    button_label(1,*key_status?key_status:hint,(SDL_FRect){x,y+590,w,40},false,*key_status?GOLD:MUTED);
    char page[24];snprintf(page,sizeof(page),"%d / %d",key_page+1,pages);
    button((SDL_FRect){x,y+648,36,36},419,"<",-1,false,key_page>0);
    button_label(1,page,(SDL_FRect){x+40,y+645,66,42},true,GOLD);
    button((SDL_FRect){x+110,y+648,36,36},420,">",-1,false,key_page+1<pages);
    float cx=x+option_label_width(w),bw=(fminf(400,w-option_label_width(w))-12)/3;
    option_button((SDL_FRect){cx,y+648,bw,36},422,"AZERTY",false,true);
    option_button((SDL_FRect){cx+bw+6,y+648,bw,36},423,"QWERTY",false,true);
    option_button((SDL_FRect){cx+2*(bw+6),y+648,bw,36},424,tr("Par défaut","Defaults"),false,true);
}
static bool key_options_action(int action)
{
    if(action==418){options_tab=3;key_edit=-1;key_status[0]=0;return true;}
    if(options_tab!=3)return false;
    if(action==460 || action==461){key_gamepad=action==461;key_edit=-1;return true;}
    if(key_gamepad && pad_options_action(action))return true;
    if(action>=480 && action<480+KB_COUNT){key_edit=action-480;key_status[0]=0;return true;}
    if(action==419 || action==420){
        int next=key_page+(action==419?-1:1);
        if(next>=0 && next*KEY_ROWS_PER_PAGE<KB_COUNT)key_page=next;
        key_edit=-1;return true;
    }
    if(action>=422 && action<=424){
        int next[KB_COUNT];
        key_reset_defaults(next);
        if (action != 424) {
            next[KB_SORT] = key_binding[KB_SORT];
#ifdef ARC_HD_SLICE
            next[KB_GRAPHICS] = key_binding[KB_GRAPHICS];
#endif
            const char* keys = action == 422 ? "zqsd" : "wasd";
            for (int j = 0; j < 4; ++j)
                next[KB_UP + j] = SDL_GetScancodeFromKey(keys[j], NULL);
        }
        // Never install a preset that invalidates a preserved binding on reload.
        for (int i = 0; i < KB_MODE; ++i) {
            if (!next[i])
                continue;
            bool occupied = next[i] == key_mode_binding;
            for (int j = 0; j < i; ++j)
                occupied |= next[i] == next[j];
#ifdef ARC_HD_SLICE
            occupied |= next[i] == next[KB_GRAPHICS];
#endif
            if (occupied) {
                snprintf(key_status, sizeof(key_status), "%s : %s", tr("Déjà utilisée", "Already used"), key_label(i));
                return true;
            }
        }
        memcpy(key_binding, next, sizeof(next));
        key_edit=-1;key_status[0]=0;key_save();return true;
    }
    return false;
}
static int key_for_action(int action)
{
    switch(action){case 2:case 1104:return KB_INVENTORY;case 0:return KB_JOURNAL;
    case 1:case 1105:return KB_CHARACTER;case 3:return KB_MAP;case 6:return KB_SPELLS;
    case 7:case 1103:return KB_COMBAT;case 5:return KB_SKILLS;case 8:return KB_SCHEMATICS;case 9:return KB_REST;
    case 952:return KB_LAST;case 731:return KB_SORT;case 951:return KB_STEALTH;case 950:return KB_STEAL;case 1100:return KB_END;default:return -1;}
}
