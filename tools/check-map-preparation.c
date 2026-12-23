/* Run only against an isolated game copy marked .map-export-sandbox. */
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <unistd.h>
#include <tig/tig.h>
#include "game/gamelib.h"
#include "game/gsound.h"
#include "game/highres_config.h"
#include "game/name.h"
#include "ui/gameuilib.h"
#include "ui/iso.h"
#define modern_maps_start test_maps_start
#define modern_maps_progress test_maps_progress
#define modern_maps_cached_ready test_maps_ready
static void test_delay(Uint32 ms);
#define SDL_Delay test_delay
#include "../source/src/ui/modern_ui.c"
#undef SDL_Delay
static int starts, polls, choice;
static bool ready, manual;
static SDL_Scancode presses[4];
static int press_count;

/* The offer starts on Play now; the layout itself is checked by tests/hd_files. */
static void press(SDL_Scancode code)
{
    assert(press_count < 4);
    presses[press_count++] = code;
}

/* The window drops input from before it opened, so send presses once it is drawn. */
static void test_delay(Uint32 ms)
{
    bool open = hd_dialog_state.item_count && hd_dialog_state.files.known;
    for (int i = 0; open && i < press_count; i++) {
        SDL_Event e = { 0 };
        e.key.scancode = presses[i];
        e.type = SDL_EVENT_KEY_DOWN;
        assert(SDL_PushEvent(&e));
        e.type = SDL_EVENT_KEY_UP;
        assert(SDL_PushEvent(&e));
    }
    if (open) press_count = 0;
    static Uint64 unknown_since;
    if (!hd_dialog_state.item_count || open)
        unknown_since = 0;
    else if (!unknown_since)
        unknown_since = SDL_GetTicks();
    else if (SDL_GetTicks() - unknown_since > 15000) {
        fprintf(stderr, "Free space stays unknown: the copy needs a working ArcanumModern/hd/hd-media-helper\n");
        exit(3);
    }
    SDL_Delay(ms);
}
bool test_maps_ready(void){return ready;}
SDL_Process* test_maps_start(const char* executable)
{
    (void)executable;starts++;polls=0;
    const char* args[]={"/usr/bin/sleep","30",NULL};
    SDL_Process* p=SDL_CreateProcess(args,false);assert(p);return p;
}
void test_maps_progress(ModernMapProgress* progress)
{
    (void)progress;
    polls++;
    if(choice==2) {
        if(polls!=2 && polls!=3 && polls!=7)return;
        SDL_Event key={0};key.type=polls==7?SDL_EVENT_KEY_UP:SDL_EVENT_KEY_DOWN;
        key.key.scancode=SDL_SCANCODE_ESCAPE;key.key.repeat=polls==3;
        assert(SDL_PushEvent(&key));
        if (polls == 7) press(SDL_SCANCODE_ESCAPE);
        return;
    }
    /* Stop, then leave the file list when it was opened from the options. */
    if (polls == 2) {
        press(SDL_SCANCODE_ESCAPE);
        if (manual) press(SDL_SCANCODE_ESCAPE);
    }
}

static bool manage(bool start)
{
    manual = true;
    press(start ? SDL_SCANCODE_RETURN : SDL_SCANCODE_ESCAPE);
    bool proceed = prepare_maps("unused", true);
    manual = false;
    return proceed;
}

void sub_549A70(void);

int main(int argc,char** argv)
{
    if((argc!=2 && argc!=4) || chdir(argv[1]) || access(".map-export-sandbox",R_OK))return 2;
    setvbuf(stdout,NULL,_IOLBF,0);
    SDL_SetHintWithPriority(SDL_HINT_VIDEO_DRIVER,"dummy",SDL_HINT_OVERRIDE);
    SDL_SetHintWithPriority(SDL_HINT_AUDIO_DRIVER,"dummy",SDL_HINT_OVERRIDE);
    SDL_SetHintWithPriority(SDL_HINT_RENDER_DRIVER,"software",SDL_HINT_OVERRIDE);
    highres_config_load();
    TigInitInfo init={0};init.width=1600;init.height=900;init.bpp=32;
    init.texture_width=init.texture_height=2048;init.flags=TIG_INITIALIZE_WINDOWED|TIG_INITIALIZE_NO_SOUND;
    init.art_file_path_resolver=name_resolve_path;init.art_id_reset_func=name_normalize_aid;init.sound_file_path_resolver=gsound_resolve_path;
    assert(tig_init(&init)==TIG_OK);intgame_set_iso_window_width(init.width);intgame_set_iso_window_height(init.height);
    GameInitInfo game={0};assert(intgame_create_iso_window(&game.iso_window_handle)&&gamelib_init(&game));
    sub_549A70();assert(gameuilib_init(&game)&&gamelib_mod_load("Arcanum")&&gameuilib_mod_load());
    gamelib_splash_clear();assert(modern_ui_init());
    printf("Test process %ld, SDL window %u, isolated directory %s\n",(long)getpid(),SDL_GetWindowID(window),argv[1]);
    SDL_Texture* target=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_TARGET,1600,900);
    assert(target && SDL_SetRenderTarget(renderer,target));update_geometry();
    SDL_SetRenderLogicalPresentation(renderer,(int)canvas_w,(int)canvas_h,SDL_LOGICAL_PRESENTATION_LETTERBOX);


    assert(confirmation_texture);
    skip_map_generation=false;save_settings();
    text_scale=button_scale=100;update_geometry();
    press(SDL_SCANCODE_RETURN);
    assert(modern_ui_prepare_maps("unused"));
    assert(!starts && !skip_map_generation);
    press(SDL_SCANCODE_DOWN);
    press(SDL_SCANCODE_RETURN);
    assert(modern_ui_prepare_maps("unused"));
    assert(!starts && skip_map_generation);
    skip_map_generation=false;load_settings();assert(skip_map_generation);
    assert(modern_ui_prepare_maps("unused"));assert(!starts);
    assert(manage(true));
    assert(starts == 1 && skip_map_generation);
    skip_map_generation=false;save_settings();
    text_scale=button_scale=150;update_geometry();
    press(SDL_SCANCODE_UP);
    press(SDL_SCANCODE_RETURN);
    assert(modern_ui_prepare_maps("unused"));
    assert(starts == 2 && !skip_map_generation);
    ready=true;assert(modern_ui_prepare_maps("unused"));assert(starts==2);
    assert(manage(false));
    assert(starts == 2);
    mainmenu_ui_window_type_set(MM_WINDOW_OPTIONS);mainmenu_ui_open();modern_ui_menu_tick();
    for(int scale=100;scale<=150;scale+=50){
        button_scale=text_scale=scale;update_geometry();button_count=0;draw_menu();
        bool found=false;for(int i=0;i<button_count;i++)if(buttons[i].action==446)found=true;
        assert(found);
        char path[128];snprintf(path,sizeof(path),"/tmp/maps-options-%d.png",scale);
        SDL_Surface* surface=SDL_RenderReadPixels(renderer,NULL);assert(surface&&SDL_SavePNG(surface,path));SDL_DestroySurface(surface);
    }
    ready = false;
    manual = true;
    press(SDL_SCANCODE_RETURN);
    pending_action = 446;
    modern_ui_menu_tick();
    assert(starts == 3);
    choice = 2;
    map_cache_id = 42;
    assert(manage(true));
    assert(starts == 4 && polls == 7 && map_cache_id == -1);
    puts("PASS: explicit startup choice, skip, persistent opt-out, manual HD map preparation, cache reuse, options dispatch and delayed Escape release");
    return 0;
}
