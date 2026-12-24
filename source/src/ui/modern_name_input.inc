#include "modern_encoding.h"

static bool character_name_received;

static void character_name_log(const char* event)
{
    char line[128];
    snprintf(line,sizeof(line),"ticks_ms=%llu event=%s active=%d window_focus=%d",
        (unsigned long long)SDL_GetTicks(),event,SDL_TextInputActive(window),SDL_GetKeyboardFocus()==window);
    modern_diagnostic_log_append("ArcanumModern/character-name.log","ArcanumModern/character-name.previous.log",line);
}

static void menu_character_name_focus(void)
{
    // Repeated clicks keep the current edit, including any partially typed name.
    bool again=name_focused;
    if(!again) {
        character_name_received=false;
        name_replace=true;
    }
    name_focused=SDL_TextInputActive(window) || SDL_StartTextInput(window);
    character_name_log(!name_focused ? "start_failed" : again ? "refocus" : "focus");
}

static void menu_name_input(const char* utf8,bool backspace)
{
    bool saving=mainmenu_ui_window_type_get()==MM_WINDOW_SAVE_GAME;
    ModernCharacter c;
    if(!saving && (!modern_mainmenu_character(&c,description_tab) || !c.editable))return;
    char name[24],encoded[24];
    SDL_strlcpy(name,saving?modern_mainmenu_save_description():c.name,sizeof(name));
    if(name_replace)name[0]=0;
    size_t n=strlen(name);
    if(backspace) {
        if (n && game_encoding == GAME_TEXT_UTF8) {
            const char* end = name + n;
            SDL_StepBackUTF8(name, &end);
            name[end - name] = 0;
        } else if (n) {
            name[n - 1] = 0;
        }
    } else {
        to_game(utf8,encoded,sizeof(name)-n);
        if(!saving && !character_name_received) {
            character_name_log(*encoded ? "text_accepted" : "text_rejected");
            character_name_received=true;
        }
        if(!*encoded)return;
        SDL_strlcat(name,encoded,sizeof(name));
    }
    name_replace=false;
    if(saving)modern_mainmenu_save_description_set(name);else modern_mainmenu_name(name);
}
