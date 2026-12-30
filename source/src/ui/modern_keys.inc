/* Physical bindings: labels follow the active SDL keyboard layout. */
// clang-format off
enum {KB_INVENTORY,KB_JOURNAL,KB_CHARACTER,KB_MAP,KB_SPELLS,KB_SKILLS,
    KB_SCHEMATICS,KB_REST,KB_STEALTH,KB_STEAL,KB_END,
    KB_UP,KB_LEFT,KB_DOWN,KB_RIGHT,KB_COMBAT,KB_SORT,KB_LAST,KB_MODE,KB_HUD,KB_PARTY_PREVIOUS,KB_PARTY_NEXT,
#ifdef ARC_HD_SLICE
    KB_GRAPHICS,
#endif
    KB_COUNT};
// clang-format on
enum {KEY_SHIFT=1<<16,KEY_MOUSE=1<<17};
#ifdef ARC_HD_SLICE
#define CLASSIC_HD_KEY "classic_hd"
#define CLASSIC_HD_DEFAULT SDL_SCANCODE_B
/* The default before; saved settings can still contain it. */
#define CLASSIC_HD_OLD_DEFAULT (SDL_SCANCODE_F5 | KEY_SHIFT)
#endif
static int key_binding[KB_COUNT];
/* Original shortcuts, with A/S/W moved to leave physical WASD available. */
static const int key_defaults[KB_COUNT]={SDL_SCANCODE_I,SDL_SCANCODE_L,SDL_SCANCODE_C,SDL_SCANCODE_G,
    SDL_SCANCODE_M,SDL_SCANCODE_K,SDL_SCANCODE_T,SDL_SCANCODE_H,SDL_SCANCODE_H|KEY_SHIFT,SDL_SCANCODE_P,
    SDL_SCANCODE_E,SDL_SCANCODE_W,SDL_SCANCODE_A,SDL_SCANCODE_S,SDL_SCANCODE_D,SDL_SCANCODE_R,KEY_MOUSE|SDL_BUTTON_MIDDLE,SDL_SCANCODE_A|KEY_SHIFT,SDL_SCANCODE_SPACE,
    SDL_SCANCODE_U,SDL_SCANCODE_LEFTBRACKET,SDL_SCANCODE_RIGHTBRACKET};
static const int key_legacy_defaults[]={SDL_SCANCODE_I,SDL_SCANCODE_J,SDL_SCANCODE_C,SDL_SCANCODE_G,
    SDL_SCANCODE_M,SDL_SCANCODE_K,SDL_SCANCODE_T,SDL_SCANCODE_R,SDL_SCANCODE_H,SDL_SCANCODE_P,
    SDL_SCANCODE_E,SDL_SCANCODE_W,SDL_SCANCODE_A,SDL_SCANCODE_S,SDL_SCANCODE_D,SDL_SCANCODE_SPACE|KEY_SHIFT,KEY_MOUSE|SDL_BUTTON_MIDDLE};
/* Display order is independent of the persisted binding IDs. */
enum {
    KEY_ROWS_PER_PAGE = 10,
    KEY_BINDING_ACTION_BASE = 480,
    KEY_NATIVE_MENU_ACTION_BASE = 500,
    KEY_PARTY_ACTION = 678,
#ifdef ARC_HD_SLICE
    KEY_NUMBERED_COUNT = KB_PARTY_PREVIOUS,
    // Use the free action between the keyboard/gamepad tabs and pad options.
    KEY_GRAPHICS_BINDING_ACTION = 462,
#else
    KEY_NUMBERED_COUNT = KB_PARTY_PREVIOUS,
#endif
};
_Static_assert(KEY_BINDING_ACTION_BASE + KEY_NUMBERED_COUNT <= KEY_NATIVE_MENU_ACTION_BASE,
    "Keyboard binding actions must not overlap native menu buttons");
// clang-format off
static const int key_display_order[KB_COUNT]={KB_INVENTORY,KB_SORT,KB_JOURNAL,KB_CHARACTER,
    KB_MAP,KB_SPELLS,KB_SKILLS,KB_SCHEMATICS,KB_REST,KB_STEALTH,KB_STEAL,KB_END,
    KB_COMBAT,KB_MODE,KB_LAST,KB_HUD,KB_UP,KB_LEFT,KB_DOWN,KB_RIGHT,KB_PARTY_PREVIOUS,KB_PARTY_NEXT,
#ifdef ARC_HD_SLICE
    KB_GRAPHICS,
#endif
};
// clang-format on
static int key_edit=-1,key_page,key_mouse_capture;
static char key_status[256];
static const char* tr(const char* fr,const char* en)
{return modern_ui_translate(fr,en);}
static const char* combat_mode_text(int mode)
{
    MesFileEntry entry={.num=mode};
    if(combat_mode_file!=MES_FILE_HANDLE_INVALID && mes_search(combat_mode_file,&entry))return game_text(entry.str);
    return tr("Changer de mode de combat","Switch combat mode");
}
static const char* key_label(int i)
{
    const int labels[]={1006,1004,1005,1007,1000,1001,1003,1009};
#ifdef ARC_HD_SLICE
    if(i==KB_GRAPHICS)return tr("Graphismes : classique / HD","Graphics: Classic / HD");
#endif
    if(i==KB_MODE){
        static char modes[256];
        snprintf(modes,sizeof(modes),"%s / %s",combat_mode_text(0),combat_mode_text(1));
        return modes;
    }
    if(i==KB_LAST)return tr("Dernier raccourci actif","Last active shortcut");
    if(i==KB_HUD)return tr("Afficher / masquer l’interface","Show / hide HUD");
    if(i==KB_PARTY_PREVIOUS)return tr("Membre précédent du groupe","Previous party member");
    if(i==KB_PARTY_NEXT)return tr("Membre suivant du groupe","Next party member");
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
    } else if((key_binding[i]&~KEY_SHIFT)==SDL_SCANCODE_SPACE)name=tr("Espace","Space");
    else name=SDL_GetKeyName(SDL_GetKeyFromScancode(key_binding[i]&~KEY_SHIFT,SDL_KMOD_NONE,false));
    snprintf(names[i],sizeof(names[i]),"%s%s",(key_binding[i]&KEY_SHIFT)?tr("Maj + ","Shift + "):"",name);
    return names[i];
}
/* Translate canonical letter defaults to the current keyboard layout. */
static int key_default(int i)
{
    int binding = key_defaults[i];
#ifdef ARC_HD_SLICE
    if (i == KB_GRAPHICS) binding = CLASSIC_HD_DEFAULT;
#endif
    int key = binding & ~KEY_SHIFT;
    if(i>=KB_UP && i<=KB_RIGHT)return binding; // Physical WASD becomes ZQSD on AZERTY.
    if(key>=SDL_SCANCODE_A && key<=SDL_SCANCODE_Z)
        return SDL_GetScancodeFromKey('a'+key-SDL_SCANCODE_A,NULL)|(binding&KEY_SHIFT);
    return binding;
}
static void key_reset_defaults(int* bindings)
{
    for(int i=0;i<KB_COUNT;i++)bindings[i]=key_default(i);
}
// clang-format off
static void key_save(void)
{
    FILE* f=fopen("modern-ui/keys.ini.tmp","w");if(!f)return;
    fprintf(f,"version=2\n");
    for(int i=0;i<=KB_PARTY_NEXT;i++)fprintf(f,"%d=%d\n",i,key_binding[i]);
#ifdef ARC_HD_SLICE
    fprintf(f,CLASSIC_HD_KEY "=%d\n",key_binding[KB_GRAPHICS]);
#endif
    if(fclose(f)==0)SDL_RenamePath("modern-ui/keys.ini.tmp","modern-ui/keys.ini");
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
        || key==SDL_SCANCODE_LEFTBRACKET || key==SDL_SCANCODE_RIGHTBRACKET
        || key==SDL_SCANCODE_UP || key==SDL_SCANCODE_LEFT || key==SDL_SCANCODE_DOWN || key==SDL_SCANCODE_RIGHT;
}
static bool key_binding_allowed(int i, int key)
{
#ifdef ARC_HD_SLICE
    if (i == KB_GRAPHICS && key == CLASSIC_HD_OLD_DEFAULT) {
        return true;
    }
#endif
    return key_allowed(key) && (!(key & KEY_MOUSE) || i == KB_SORT);
}
#ifdef ARC_HD_SLICE
static bool key_read_graphics(const char* line, int* key)
{
    const char prefix[] = CLASSIC_HD_KEY "=";
    if (strncmp(line, prefix, sizeof(prefix) - 1) != 0) {
        return false;
    }
    const char* number = line + sizeof(prefix) - 1;
    char* end;
    errno = 0;
    long parsed = strtol(number, &end, 10);
    if (errno == ERANGE || number == end || parsed < 0 || parsed > INT_MAX || *end != '\0') {
        return false;
    }
    *key = (int)parsed;
    return !*key || key_binding_allowed(KB_GRAPHICS, *key);
}

static int key_graphics_without_conflict(int key, const int* numbered)
{
    for (int i = 0; i < KB_GRAPHICS; ++i) {
        if (key == numbered[i]) {
            return 0;
        }
    }
    return key;
}
#endif
static void key_load(void)
{
    key_reset_defaults(key_binding);
#ifdef ARC_HD_SLICE
    FILE* f=fopen("modern-ui/keys.ini","rb");
#else
    FILE* f=fopen("modern-ui/keys.ini","r");
#endif
    if(!f)return;
    int next[KB_COUNT];memcpy(next,key_binding,sizeof(next));int i,k,version=0;bool sort_loaded=false;int legacy_sort=1;
    bool loaded[KB_COUNT]={0};
    char line[128];
#ifdef ARC_HD_SLICE
    while(read_hd_ini_line(f,line,sizeof(line))) {
#else
    while(fgets(line,sizeof(line),f)) {
#endif
        if(sscanf(line,"version=%d",&k)==1)version=k;
        else if(sscanf(line,"inventory_middle_sort=%d",&k)==1) {
            if(k==0 || k==1)legacy_sort=k;
#ifdef ARC_HD_SLICE
        } else if(key_read_graphics(line,&k)) {
            next[KB_GRAPHICS]=k;loaded[KB_GRAPHICS]=true;
#endif
        } else if(sscanf(line,"%d=%d",&i,&k)==2 && i>=0 && i<=KB_PARTY_NEXT && (!k || key_allowed(k))
            && (!(k&KEY_MOUSE) || i==KB_SORT)) {next[i]=k;loaded[i]=true;if(i==KB_SORT)sort_loaded=true;}
    }
    fclose(f);
    if(!sort_loaded && !legacy_sort)next[KB_SORT]=0;
    // Migrate only the complete old default profile; preserve custom bindings.
    bool legacy=version<2;
    for(i=0;i<KB_SORT;i++)if(!loaded[i] || next[i]!=key_legacy_defaults[i])legacy=false;
    if(next[KB_SORT])for(i=0;i<KB_COUNT;i++)
        if(i!=KB_SORT && next[KB_SORT]==key_default(i))legacy=false;
    if(legacy){
        int sort=next[KB_SORT];
#ifdef ARC_HD_SLICE
        int graphics=next[KB_GRAPHICS];
#endif
        key_reset_defaults(next);next[KB_SORT]=sort;
#ifdef ARC_HD_SLICE
        next[KB_GRAPHICS]=graphics;
#endif
    }
    for(int id=KB_LAST;id<KB_COUNT;id++)if(!loaded[id])
        for(i=0;i<id;i++)if(next[i]==next[id])next[id]=0;
#ifdef ARC_HD_SLICE
    // A new HUD default cannot take over an already configured HD shortcut.
    if(!loaded[KB_HUD] && loaded[KB_GRAPHICS] && next[KB_HUD]==next[KB_GRAPHICS])
        next[KB_HUD]=0;
#endif
    for(i=0;i<=KB_PARTY_NEXT;i++)for(int j=0;j<i;j++)if(next[i] && next[i]==next[j]) {
#ifdef ARC_HD_SLICE
        // Reject the numbered map, not a separately valid named choice.
        if(loaded[KB_GRAPHICS]) {
            if(!loaded[KB_HUD] && key_binding[KB_HUD]==next[KB_GRAPHICS])key_binding[KB_HUD]=0;
            key_binding[KB_GRAPHICS]=key_graphics_without_conflict(next[KB_GRAPHICS],key_binding);
        }
#endif
        return;
    }
#ifdef ARC_HD_SLICE
    // A conflicting HD toggle loses its key; numbered bindings stay as saved.
    next[KB_GRAPHICS]=key_graphics_without_conflict(next[KB_GRAPHICS],next);
#endif
    memcpy(key_binding,next,sizeof(next));
    if(legacy)key_save();
}
// clang-format on
static bool key_assign(int i,int key)
{
    if (i < 0 || i >= KB_COUNT || (key && !key_binding_allowed(i, key))) {
        SDL_strlcpy(key_status,tr("Touche réservée : utilisez une lettre, une flèche ou Espace.","Reserved key: use a letter, arrow or Space."),sizeof(key_status));return false;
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
        else if(event->key.scancode!=SDL_SCANCODE_LSHIFT && event->key.scancode!=SDL_SCANCODE_RSHIFT
            && !(event->key.mod&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI)))
            key_assign(key_edit,key_chord(event->key.scancode,event->key.mod));
    }
    return event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP || event->type==SDL_EVENT_TEXT_INPUT;
}
static int key_binding_action(int binding)
{
#ifdef ARC_HD_SLICE
    if (binding == KB_GRAPHICS) return KEY_GRAPHICS_BINDING_ACTION;
#endif
    if (binding >= KB_PARTY_PREVIOUS && binding <= KB_PARTY_NEXT) return KEY_PARTY_ACTION + binding - KB_PARTY_PREVIOUS;
    return KEY_BINDING_ACTION_BASE + binding;
}

static int key_action_binding(int action)
{
#ifdef ARC_HD_SLICE
    if (action == KEY_GRAPHICS_BINDING_ACTION) return KB_GRAPHICS;
#endif
    if (action >= KEY_PARTY_ACTION && action <= KEY_PARTY_ACTION + KB_PARTY_NEXT - KB_PARTY_PREVIOUS)
        return KB_PARTY_PREVIOUS + action - KEY_PARTY_ACTION;
    if (action >= KEY_BINDING_ACTION_BASE && action < KEY_BINDING_ACTION_BASE + KEY_NUMBERED_COUNT)
        return action - KEY_BINDING_ACTION_BASE;
    return -1;
}

static void draw_key_options(float x,float y,float w)
{
    int pages=(KB_COUNT+KEY_ROWS_PER_PAGE-1)/KEY_ROWS_PER_PAGE;
    option_tab((SDL_FRect) { x, y + 143, w / 2 - 4, 38 }, 460, tr("Clavier / souris", "Keyboard / mouse"), !key_gamepad, true);
    option_tab((SDL_FRect) { x + w / 2 + 4, y + 143, w / 2 - 4, 38 }, 461, tr("Manette", "Gamepad"), key_gamepad, true);
    if(key_gamepad){draw_pad_options(x,y,w);return;}
    for(int row=0;row<KEY_ROWS_PER_PAGE;row++){
        int index=key_page*KEY_ROWS_PER_PAGE+row;
        if(index>=KB_COUNT)break;
        int i=key_display_order[index];
        float yy=y+190+row*40;
        option_row(x,yy,w,key_label(i),true);
        option_button((SDL_FRect) { x + option_label_width(w), yy + 2, 228, 36 }, key_binding_action(i),
            key_edit == i ? tr("Appuyez sur une touche", "Press a key") : key_name(i), key_edit == i, true);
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
    int binding = key_action_binding(action);
    if (binding >= 0) {
        key_edit = binding;
        key_status[0] = 0;
        return true;
    }
    if(action==419 || action==420){
        int next=key_page+(action==419?-1:1);
        if(next>=0 && next*KEY_ROWS_PER_PAGE<KB_COUNT)key_page=next;
        key_edit=-1;return true;
    }
    if(action>=422 && action<=424){
        int sort=key_binding[KB_SORT];
        key_reset_defaults(key_binding);
        if(action!=424){
            key_binding[KB_SORT]=sort;
            const char* keys=action==422?"zqsd":"wasd";
            for (int j = 0; j < 4; j++) {
                int key = SDL_GetScancodeFromKey(keys[j], NULL);
                /* BÉPO places Z and W on the physical bracket keys. Movement keeps them. */
                for (int id = KB_PARTY_PREVIOUS; id <= KB_PARTY_NEXT; id++)
                    if (key_binding[id] == key) key_binding[id] = 0;
                key_binding[KB_UP + j] = key;
            }
        }
        key_edit=-1;key_status[0]=0;key_save();return true;
    }
    return false;
}
static int key_for_action(int action)
{
    switch(action){case 2:case 1104:return KB_INVENTORY;case 0:return KB_JOURNAL;
    case 1:case 1105:return KB_CHARACTER;case 3:return KB_MAP;case 6:return KB_SPELLS;
    case 7:case 1103:return KB_COMBAT;case 5:return KB_SKILLS;case 8:return KB_SCHEMATICS;case 9:return KB_REST;
    case 952:return KB_LAST;case 731:return KB_SORT;case 951:return KB_STEALTH;case 950:return KB_STEAL;case 1100:return KB_END;case 1112:return KB_MODE;default:return -1;}
}
