/* Creation-only customization. Native statistics, money and items enter the save.
 * Additional native effects use immutable records kept with the saves.
 * Keep drafts separate from the character until the player applies them. */
static bool background_editor;
static int background_text_field;
static bool background_text_replace;
static bool background_write_failed;
static int background_story_scroll,background_story_max;
static bool background_story_follow;
static SDL_FRect background_story_rect;
#include "modern_background_loadout.inc"
#include "modern_background_choices.inc"
static int background_bonuses[2];
static bool background_bonus_step_allowed(int64_t obj,int which,int delta);
#include "modern_background_rules.inc"
static void background_editor_text(const char* text,bool backspace)
{
    char* field=background_text_field==1?background_title:background_text_field==3?background_money:
        background_text_field==4?background_item_search:background_text_field==5?background_rules_draft.text:background_story;
    size_t cap=background_text_field==1?sizeof(background_title):background_text_field==3?sizeof(background_money):
        background_text_field==4?sizeof(background_item_search):background_text_field==5?sizeof(background_rules_draft.text):sizeof(background_story);
    if(!background_text_field)return;
    char normalized[BACKGROUND_RULE_TEXT];
    if(!backspace) {
        if(!text || !*text)return;
        size_t used=0;
        for(const char* p=text;*p;p++) {
            char ch=*p;
            if(ch=='\r' || ch=='\n') {
                if(background_text_field!=2 && background_text_field!=5)return;
                if(ch=='\r' && p[1]=='\n')p++;
                ch='\n';
            }
            if(used>=sizeof(normalized)-1)return;
            normalized[used++]=ch;
        }
        normalized[used]=0;text=normalized;
    }
    size_t retained=background_text_replace?0:strlen(field);
    if(!backspace && strlen(text)>=cap-retained)return;
    if(!backspace && background_text_field==3) {
        char candidate[sizeof(background_money)];int value;
        SDL_strlcpy(candidate,background_text_replace?"":field,sizeof(candidate));
        SDL_strlcat(candidate,text,sizeof(candidate));
        if(!background_money_value(candidate,&value))return;
    }
    if(background_text_replace)field[0]=0;
    background_text_replace=false;
    background_write_failed=false;
    size_t n=strlen(field);
    if(backspace) {if(n){do {n--;}while(n && ((unsigned char)field[n]&0xc0)==0x80);field[n]=0;}}
    else SDL_strlcat(field,text,cap);
    if(background_text_field==2)background_story_follow=true;
    if(background_text_field==4)background_item_page=0;
    if(background_text_field==5)background_rules_scroll=INT_MAX;
}
static int background_draft[8];
static int64_t background_editor_object;
static const int background_stats[8] = {
    STAT_STRENGTH, STAT_CONSTITUTION, STAT_DEXTERITY, STAT_BEAUTY,
    STAT_INTELLIGENCE, STAT_WILLPOWER, STAT_PERCEPTION, STAT_CHARISMA
};

static void background_preview(int64_t obj,int values[16])
{
    int primary[8];
    for(int i=0;i<8;i++)primary[background_stats[i]]=stat_base_get(obj,background_stats[i])+background_draft[i];
    bool preview=background_rules_preview_begin(obj,background_effect_get(background_get(obj)),
        background_current_rules(obj),background_rules_draft.text,background_rules_draft.inherit);
    modern_background_preview(obj,primary,background_bonuses,values);
    if(preview)background_rules_preview_end(obj);
}

static bool background_bonus_step_allowed(int64_t obj,int which,int delta)
{
    if(!modern_background_bonuses_available())return false;
    int stat=modern_background_bonus_stats[which];
    int limit=stat_level_max(obj,stat)-stat_level_min(obj,stat);
    int wanted=background_bonuses[which]+delta;
    if(wanted < -limit || wanted > limit)return false;
    /* Allow undoing an existing adjustment even if another attribute has since
     * moved the effective value to an engine cap. */
    if((background_bonuses[which]>0 && delta<0) || (background_bonuses[which]<0 && delta>0))return true;
    int values[16];background_preview(obj,values);
    return delta<0?values[stat]>stat_level_min(obj,stat):values[stat]<stat_level_max(obj,stat);
}

static bool background_draft_valid(int64_t obj)
{
    if(!*background_title || !background_rules_validate(background_rules_draft.text,NULL,0))return false;
    int money;
    if(!background_money_value(background_money,&money))return false;
    for(int i=0;i<8;i++) {
        int value=stat_base_get(obj,background_stats[i])+background_draft[i];
        if(value<stat_level_min(obj,background_stats[i])
            || value>stat_level_max(obj,background_stats[i])) return false;
    }
    return true;
}

static void background_editor_open(int64_t obj)
{
    memset(background_draft,0,sizeof(background_draft));
    for(int i=0;i<2;i++)background_bonuses[i]=modern_background_bonus_get(obj,i);
    background_rules_mode=background_rules_page=background_rules_scroll=0;
    const BackgroundRules* current=background_current_rules(obj);
    background_rules_draft=current?*current:(BackgroundRules){.inherit=true};
    background_rules_error[0]=0;
    background_loadout_open(obj);
    background_profile_read(obj,background_title,sizeof(background_title),background_story,sizeof(background_story));
    if(background_choice_state.object!=obj || background_choice_state.selected<0) {
        if(background_get(obj)) {
            snprintf(background_title,sizeof(background_title),tr("Copie : %s","Copy: %s"),
                game_text(background_description_get_name(background_text_get(obj))));
            SDL_strlcpy(background_story,game_text(background_description_get_body(background_text_get(obj))),sizeof(background_story));
        } else {
            SDL_strlcpy(background_title,tr("Antécédent personnel","Personal background"),sizeof(background_title));
            background_story[0]=0;
        }
    }
    background_text_field=0;
    background_write_failed=false;background_story_scroll=background_story_max=0;background_story_follow=false;
    background_editor_object=obj;
    background_editor=true;
}

static bool background_editor_action(int action)
{
    if(!background_editor) return false;
    ModernCharacter c;
    if(mainmenu_ui_window_type_get()!=MM_WINDOW_NEW_CHAR
        || !modern_mainmenu_character(&c,2) || c.object!=background_editor_object) {
        background_editor=false;background_text_field=0;SDL_StopTextInput(window); return true;
    }
    if(action==591 || action==592) {background_story_scroll+=action==591?-1:1;
        if(background_story_scroll<0)background_story_scroll=0;
        if(background_story_scroll>background_story_max)background_story_scroll=background_story_max;
        return true;}
    if(action==589 || action==590 || action==595 || action==596) {
        background_text_field=action==589?1:action==590?2:action==595?3:4;
        if(background_text_field==2)background_story_follow=true;
        background_text_replace=false;SDL_StartTextInput(window);return true;
    }
    background_text_field=0;SDL_StopTextInput(window);
    if(background_rules_action(action))return true;
    if(action==593 || action==594) {
        background_rules_mode=0;
        background_equipment=action==594;return true;
    }
    if(action>=614 && action<618 && background_rules_mode==1) {
        int which=(action-614)/2,delta=action%2?1:-1;
        if(background_bonus_step_allowed(c.object,which,delta))background_bonuses[which]+=delta;
        return true;
    }
    if(action==597 || action==598) {
        if(action==597 && background_item_page>0)background_item_page--;
        if(action==598 && background_item_page+1<background_item_pages)background_item_page++;
        return true;
    }
    if(action>=600 && action<614 && background_equipment) {
        int id=background_item_rows[(action-600)/2];
        if(id && background_item_allowed(id)) {
            if(action%2 && background_quantities[id]<INT_MAX)background_quantities[id]++;
            if(!(action%2) && background_quantities[id]>0)background_quantities[id]--;
        }
        return true;
    }
    if(action>=570 && action<586) {
        int i=(action-570)/2,delta=(action%2)?1:-1;
        int wanted=stat_base_get(c.object,background_stats[i])+background_draft[i]+delta;
        if(wanted>=stat_level_min(c.object,background_stats[i]) && wanted<=stat_level_max(c.object,background_stats[i]))
            background_draft[i]+=delta;
    } else if(action==586) {
        background_editor=false;
    } else if(action==587 && background_draft_valid(c.object)) {
        if(!background_rules_prepare(&background_rules_draft,background_rules_error,sizeof(background_rules_error))) {
            background_write_failed=true;return true;
        }
        const BackgroundRules* current=background_current_rules(c.object);
        BackgroundRules old=current?*current:(BackgroundRules){.inherit=true};
        int before[8];
        for(int i=0;i<8;i++) before[i]=stat_base_get(c.object,background_stats[i]);
        bool ok=true;
        for(int i=0;i<8;i++) {
            int wanted=before[i]+background_draft[i];
            if(stat_base_set(c.object,background_stats[i],wanted)!=wanted) {ok=false;break;}
        }
        int delta[8];for(int i=0;i<8;i++)delta[background_stats[i]]=background_draft[i];
        if(ok && !background_choice_commit(c.object,delta,background_bonuses))ok=false;
        if(!ok) {
            background_write_failed=true;
            for(int i=0;i<8;i++) stat_base_set(c.object,background_stats[i],before[i]);
        } else {
            background_rules_remove(c.object,&old);
            for(int i=0;i<2;i++)modern_background_bonus_set(c.object,i,background_bonuses[i]);
            background_rules_apply(c.object,background_effect_get(background_get(c.object)),&background_rules_draft);
            background_loadout_commit();background_editor=false;
        }
    }
    return true;
}

static void draw_background_history(float x,float y,float w,float bottom)
{
    bool focused=background_text_field==2;
    background_story_rect=(SDL_FRect){x,y,w,bottom-y-34};
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){background_story_rect,590,true};
    char visible[sizeof(background_story)+2];
    SDL_strlcpy(visible,background_story,sizeof(visible));
    if(focused)SDL_strlcat(visible,"|",sizeof(visible));
    const char* display=*visible?visible:tr("Écrivez ici l’histoire de votre personnage…","Write your character's history here…");
    if(background_story_follow)background_story_scroll=INT_MAX;
    background_story_follow=false;
    background_story_max=menu_text_well(background_story_rect,display,&background_story_scroll,*visible?MENU_IVORY:MUTED,591,592);
    if(focused)outline(background_story_rect,GOLD);
    if(focused && background_text_replace && *background_story)
        fill((SDL_FRect){x+10,y+8,w-20,background_story_rect.h-16},(SDL_Color){110,80,34,100});
    button_label(0,tr("Entrée : nouvelle ligne","Enter: new line"),(SDL_FRect){x,bottom-30,w,30},false,MUTED);
}

static void draw_background_editor(ModernCharacter* c,float x,float y,float w,MenuWindow m)
{
    button_label(2,tr("Personnaliser l’antécédent","Customize background"),(SDL_FRect){x,y-4,w,36},false,GOLD);
    const char* tabs[]={tr("Initiales","Primary"),tr("Effets","Effects"),tr("Avancé","Advanced"),tr("Objets","Items")};
    const int actions[]={593,618,619,594};
    int open=background_rules_mode>=2?2:background_rules_mode==1?1:background_equipment?3:0;
    /* Equal tabs, or as wide as their words when a word is too long for that. */
    float widths[4],sum=0,widest=0,left=x;
    for(int i=0;i<4;i++){widths[i]=button_text_bounds(MENU_BUTTON_FONT,tabs[i]).w;sum+=widths[i];widest=fmaxf(widest,widths[i]);}
    for(int i=0;i<4;i++) {
        float tab=widest+28<=(w-24)/4?(w-24)/4:widths[i]*fminf(1,(w-24-112)/sum)+(w-24-sum*fminf(1,(w-24-112)/sum))/4;
        text_in_button((SDL_FRect){left,y+42,tab,36},actions[i],tabs[i],open==i,true);
        left+=tab+8;
    }
    if(background_rules_mode)draw_background_rules(c->object,x,y,w);
    else if(background_equipment)draw_background_equipment(x,y,w);
    else {
    /* The rows give way to a longer explanation and end above the buttons. */
    const char* help=tr("Ajustez librement les valeurs dans les limites du moteur. Les règles de l’antécédent sélectionné restent actives.",
        "Adjust values freely within engine limits. The selected background's rules remain active.");
    float first=y+92,room=m.foot-24-8*MENU_ROW-first;
    int lines=SDL_min(menu_paragraph(help,(SDL_FRect){x,first,w,0},0,MUTED),(int)(room/text_line_height()));
    menu_paragraph(help,(SDL_FRect){x,first,w,lines*text_line_height()+1},0,MUTED);
    first+=fminf(room,fmaxf(90,lines*text_line_height()+14));
    int values[16];background_preview(c->object,values);
    for(int i=0;i<8;i++) {
        float row=first+i*MENU_ROW;
        int stat=background_stats[i];
        char value[64];
        int adjustment=background_draft[i];
        if(background_choice_state.object==c->object && background_choice_state.selected>=0)
            adjustment+=background_choice_state.applied[stat];
        snprintf(value,sizeof(value),"%d  (%+d)",values[stat],adjustment);
        button_label(1,game_text(stat_name(stat)),(SDL_FRect){x,row,w-196,MENU_ROW},false,GOLD);
        int base=stat_base_get(c->object,stat)+background_draft[i];
        menu_stepper(x+w,row+3,value,570+i*2,571+i*2,base>stat_level_min(c->object,stat),base<stat_level_max(c->object,stat));
        rule(x,row+MENU_ROW,w,MENU_ROW_LINE);
    }
    }
    if(background_write_failed)
        button_label(0,tr("Enregistrement impossible. Aucune modification appliquée.","Could not save. No changes applied."),
            (SDL_FRect){m.x+216,m.foot,m.w-432,MENU_BUTTON},true,UI_RED);
    menu_window_rule(m);
    menu_button((SDL_FRect){m.x,m.foot,200,MENU_BUTTON},586,tr("Annuler","Cancel"),true);
    menu_button((SDL_FRect){m.x+m.w-200,m.foot,200,MENU_BUTTON},587,tr("Appliquer","Apply"),background_draft_valid(c->object));
}
