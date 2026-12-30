static int world_lines;
static char last_graphics[768];
static void SDLCALL capture_graphics(void *data, int category, SDL_LogPriority priority, const char *line) {
    (void)data; (void)category; (void)priority;
    if (strncmp(line,"Graphics generation=",20)) return;
    if (strstr(line," world_requested=") && !strstr(line," summary=")) ++world_lines;
    SDL_strlcpy(last_graphics,line,sizeof(last_graphics));
}
static int overlays, reads;
static bool reset_at_cursor;
static SDL_Surface *base_capture;
static SDL_Texture *marker;
static void verify_solid(SDL_Surface *box, int reason, uint32_t color) {
    uint64_t serial = published.serial;
    int before = present_count, tick = frame;
    CHECK(!tig_video_flip() && present_count == before+1 && published.serial == serial+1 && frame == tick);
    CHECK(published.reason == reason && published.hd == (reason == HD_READY));
    for (int y = 0; y < 2*HEIGHT; ++y) {
        uint32_t *p = (uint32_t *)((Uint8 *)box->pixels + y*box->pitch);
        for (int x = 0; x < 2*WIDTH; ++x) CHECK((p[1+x] & 0xffffff) == color);
    }
}
static void test_reject_recovery(SDL_Surface *front, SDL_Surface *box) {
    TigVideoBuffer dst = {.surface=front, .frame=world.frame};
    TigVideoBuffer small = {.surface=SDL_CreateSurface(3,2,front->format), .frame={0,0,3,2}};
    TigVideoBuffer clean = {.surface=SDL_CreateSurface(WIDTH,HEIGHT,front->format), .frame=world.frame};
    TigVideoBufferBlitInfo stretch = {.src_video_buffer=&small, .src_rect=&small.frame,
        .dst_video_buffer=&dst, .dst_rect=&dst.frame};
    TigVideoBufferBlitInfo copy = {.src_video_buffer=&clean, .src_rect=&clean.frame,
        .dst_video_buffer=&dst, .dst_rect=&dst.frame};
    CHECK(small.surface && clean.surface && !tig_video_buffer_fill(&small,NULL,0x862419)
        && !tig_video_buffer_fill(&clean,NULL,0x674529));
    CHECK(hd_target_get(front) && hd_target_get(front)->valid);
    uint64_t generation = hd_target_get(front)->generation;
    CHECK(!tig_video_buffer_blit(&stretch) && !hd_failed_count && !hd_front_incomplete);
    verify_solid(box, HD_READY, 0x862419); /* a scaled copy shows its original pixels */
    CHECK(!tig_video_buffer_blit(&copy));
    verify_solid(box,HD_READY,0x674529);
    CHECK(published.generation == generation && !hd_targets_rejections());

    /* A failed flip is not a boundary. Even a full write in A cannot recover A. */
    hd_targets_reject(); /* as after a failed draw */
    int before = present_count;
    fail_uploads = 1;
    CHECK(tig_video_flip() && published.reason == HD_HELD && present_count == before);
    CHECK(!tig_video_buffer_blit(&copy) && !hd_target_get(front)->valid);
    const HdTarget *late = hd_target_begin(front,NULL);
    CHECK(late);
    uint64_t stale = late->order;
    verify_solid(box,HD_REJECTED,0x674529);
    hd_target_finish(front,stale,true);
    CHECK(!hd_target_get(front)->valid && !hd_targets_pending());
    verify_solid(box,HD_INCOMPLETE,0x674529);
    CHECK(SDL_SetSurfaceClipRect(front,&(SDL_Rect){1,0,WIDTH-1,HEIGHT}) && !tig_video_buffer_blit(&copy));
    CHECK(SDL_SetSurfaceClipRect(front,NULL));
    verify_solid(box,HD_INCOMPLETE,0x674529);
    /* The HD copy of this input is incomplete, but its original pixels are not. */
    CHECK(!tig_video_blit(&world,&world.frame,&dst.frame));
    verify_solid(box, HD_READY, 0x102030);
    CHECK(hd_targets_rejections() == 1 && !tig_video_fill(NULL, 0xabc123));
    verify_solid(box,HD_READY,0xabc123);
    SDL_DestroySurface(small.surface);
    SDL_DestroySurface(clean.surface);
    fputs("PASS: rejected frame falls back once; only a new complete overwrite restores HD\n",stderr);
}
static void capture(SDL_Renderer *r) {
    base_capture = SDL_RenderReadPixels(r, NULL);
    CHECK(base_capture && base_capture->w == WIDTH*2 && base_capture->h == HEIGHT*2);
}
static void native_cursor(SDL_Renderer *r) {
    ++overlays;
    if (reset_at_cursor) CHECK(SDL_PushEvent(&(SDL_Event){.type=SDL_EVENT_RENDER_DEVICE_RESET}));
    CHECK(SDL_SetRenderLogicalPresentation(r,0,0,SDL_LOGICAL_PRESENTATION_DISABLED)
        && SDL_RenderTexture(r,marker,NULL,&(SDL_FRect){9,6,1,1})
        && SDL_SetRenderLogicalPresentation(r,WIDTH,HEIGHT,SDL_LOGICAL_PRESENTATION_LETTERBOX));
}
static void read_world(SDL_Renderer *r) {
    unsigned color;
    CHECK(!hd_targets_rejected() && ++reads == 1 && !tig_video_buffer_get_pixel_color(&world, 0, 0, &color)
        && color == 0x102030 && !hd_targets_rejected()); /* a read changes nothing */
    capture(r);
}
static void verify_frame(SDL_Surface *output, int reason) {
    uint64_t serial = published.serial;
    int attempts = present_count, layers = overlays, tick = frame;
    CHECK(!tig_video_flip() && present_count == attempts+1 && overlays == layers+1 && frame == tick && reads == (reason == HD_REJECTED));
    HdPublication result = tig_video_publication();
    CHECK(result.serial == serial+1 && result.reason == reason && result.hd == (reason == HD_READY));
    for (int y = 0; y < HEIGHT*2; ++y) for (int x = 0; x < WIDTH*2; ++x) {
        uint32_t expected = x/2 == 2 && y/2 == 1 ? 0x456789 : result.hd ? checker(x,y) : 0x102030;
        uint32_t *p = (uint32_t *)((Uint8 *)base_capture->pixels + y*base_capture->pitch);
        CHECK((p[x] & 0xffffff) == expected);
        p = (uint32_t *)((Uint8 *)output->pixels + y*output->pitch);
        CHECK((p[1+x] & 0xffffff) == (x+1 == 9 && y == 6 ? 0xaabb77 : expected));
        float u,v;
        CHECK(SDL_RenderCoordinatesFromWindow(tig_video_state.renderer,1+x,y,&u,&v) && (int)u == x/2 && (int)v == y/2);
    }
    SDL_DestroySurface(base_capture);
}
static void draw_live(GameDrawInfo *d) {
    CHECK((*d->rects)->rect.width == WIDTH && (*d->rects)->rect.height == HEIGHT && tig_video_flip());
    CHECK(!tig_video_buffer_fill(&world,NULL,0x10202f+live.generation));
}
static void test_actor_live(SDL_Surface *box) {
    int saved = frame;
    unsigned char rgba[6*4*4] = {0};
    for (int pass=0; pass<2; ++pass) {
        frame = 0;
        combat_action_points = 9;
        AnimRunInfo run={.flags=0x10}; run.params[0].obj=ACTOR;
        for (int step=0; step<3; ++step) {
            CHECK(frame == step && !tig_video_buffer_fill(&world,NULL,0x102034));
            HdImage detail = {6,4,rgba};
            actor_sample = &detail;
            for (int i=0; i<24; ++i) {
                rgba[4*i] = pass ? i+1 : 7; rgba[4*i+1] = step; rgba[4*i+3] = 255;
            }
            sprite(actor_id(),1-meta.hot_x,2-meta.hot_y,3,2);
            TigRect roof = roof_rect;
            CHECK(!tig_video_buffer_fill(&world,&roof,0x121314));
            tig_window_invalidate_rect(NULL);
            CHECK(!tig_window_display() && published.hd && frame==step);
            uint32_t *row = (uint32_t*)box->pixels + 4*(box->pitch/4);
            CHECK((row[7]&0xffffff)==((pass?15:7)<<16 | step<<8));
            CHECK((row[8]&0xffffff)==((pass?16:7)<<16 | step<<8));
            CHECK((((uint32_t*)box->pixels)[2*(box->pitch/4)+7]&0xffffff)==0x121314);
            int64_t obj=0;
            CHECK(object_pick_at(3, 2, &obj, 0, classic_pick_exclude, ACTOR) && obj == ACTOR && !object_pick_at(3, 1, &obj, 0, classic_pick_exclude, ACTOR));
            CHECK(object_pick_at(2, 2, &obj, 0, classic_pick_exclude, ACTOR) && obj == WALL && object_pick_at(2, 1, &obj, 0, classic_pick_exclude, ACTOR) && obj == WALL);
            CHECK(sub_42CC80(&run)==(step<2) && !!(run.flags&4)==(step>=1));
            if (!(run.flags&16)) CHECK(combat_consume_action_points(ACTOR,3));
            CHECK(combat_action_points==(step==2 ? 6 : 9));
        }
    }
    actor_sample = NULL;
    frame = saved;
}
static void test_live(SDL_Surface *box) {
    gamelib_iso_content_rect = gamelib_iso_content_rect_ex = world.frame;
    gamelib_draw_func = draw_live; windows[1].flags = 0;
    CHECK(SDL_SetSurfaceBlendMode(panel.surface,SDL_BLENDMODE_NONE) && SDL_SetSurfaceAlphaMod(panel.surface,255));
    CHECK(!tig_video_buffer_fill(&panel,NULL,0x7090ab));
    CHECK(!tig_video_hd_desired() && !tig_video_hd_pending());
    tig_video_hd_request(true); tig_video_hd_request(false);
    CHECK(!tig_video_hd_pending() && !live.generation);
    int tick = frame;
    for (int i=0; i<6; ++i) {
        bool hd = !(i%2); have_pack = i >= 2;
        uint64_t serial = published.serial;
        tig_video_hd_request(hd); tig_video_hd_request(hd);
        if (i == 4) {
            tig_window_num_windows = 2;
            gamelib_invalidate_rect(&(TigRect){1,1,1,1});
            TigRectListNode *free_list = tig_rect_free_node_head, *dirty = gamelib_dirty_rects_head;
            invalid_projection = true;
            for (int j=0; j<5; ++j) CHECK(!gamelib_draw() && tig_rect_free_node_head == free_list
                && gamelib_dirty_rects_head == dirty && tig_video_hd_pending() && live.generation == (unsigned)i);
            invalid_projection = false;
        }
        CHECK(gamelib_draw() && !gamelib_dirty && !tig_video_hd_pending() && live.generation == (unsigned)i+1);
        bad_group = i == 2;
        CHECK(tig_video_flip() && published.serial == serial);
        fail_uploads = i == 5;
        if (fail_uploads) CHECK(!tig_window_display() && hd_transition && physical && published.serial == serial && published.hd);
        if (i == 4) CHECK(SDL_SetSurfaceClipRect(panel.surface,&(SDL_Rect){0,0,1,1}) && !tig_window_display()
            && hd_front_incomplete && published.serial == serial && SDL_SetSurfaceClipRect(panel.surface,NULL));
        CHECK(!tig_window_display() && published.serial == serial+1 && !hd_transition);
        CHECK(published.reason == (!hd ? HD_CLASSIC : i == 4 ? HD_READY : HD_PACK));
        CHECK(((uint32_t*)box->pixels)[1] % 0x1000000 == 0x102030+i && frame == tick);
        CHECK(tig_video_hd_desired() == hd && published.hd == (i == 4));
        if (!hd) CHECK(!physical && !hd_targets_bytes() && strstr(last_graphics,"desired=Classic")
            && !strstr(last_graphics,"world_"));
        else CHECK(strstr(last_graphics,"world_requested=1 ") && strstr(last_graphics,
            i == 4 ? "world_shown=1 " : "world_pack=1 "));
        if (i == 4) {
            CHECK(hd_transition_peak >= hd_targets_bytes() && hd_transition_peak);
            CHECK(sample(hd_target_get(tig_video_state.surface),2,6) == 0x7090ab);
            tig_window_num_windows = 1; tig_window_invalidate_rect(&windows[1].frame);
            CHECK(!tig_window_display() && published.hd && frame == tick);
            CHECK(sample(hd_target_get(tig_video_state.surface),2,6) == 0x102034);
            /* Synthetic in-memory scenery through W, actual D0 and final letterbox. */
            unsigned char rgba[6*8*4] = {32,64,96,255,1,2,3,255};
            prop = &(HdImage){6,8,rgba};
            sprite(TIG_ART_TYPE_SCENERY<<ART_ID_TYPE_SHIFT,1,0,3,4);
            prop = NULL;
            tig_window_invalidate_rect(NULL);
            CHECK(!tig_window_display() && published.hd && frame == tick);
            CHECK((((uint32_t*)box->pixels)[3]&0xffffff) == 0x204060);
            CHECK((((uint32_t*)box->pixels)[4]&0xffffff) == 0x010203);
            test_actor_live(box);
        }
    }
}
#include "recovery.inc"

/* Uses helpers from recovery.inc. */
#include "lit_ground.inc"

/* Uses the synthetic art of lit_ground.inc. */
#include "effect_exact.inc"

#include "scale.inc"
/* The renderer keeps its own copy: it moves the picture and receives only the
 * changed regions. After every present the output must be the whole picture. */
static void test_renderer_copy(SDL_Surface* front, SDL_Surface* box)
{
    unsigned seed = 11, moves = 0;
    const struct HdWorldCounts counts = world_counts; /* these presents are not part of the totals below */
    int lines = world_lines;
#define PICK(n) ((int)((seed = seed * 1103515245u + 12345u) >> 16) % (n))
    const HdTarget* t = hd_target_get(world.surface);
    for (int step = 0; step < 600; ++step) {
        if (PICK(2)) {
            int dx = PICK(5) - 2, dy = PICK(3) - 1;
            SDL_Rect from = { SDL_max(0, -dx), SDL_max(0, -dy), WIDTH - SDL_abs(dx), HEIGHT - SDL_abs(dy) };
            /* The size of a scroll, but one column too far: the edge is lost. */
            int off = dx > 0 && PICK(4) == 0;
            from.x += off;
            CHECK(hd_ops_blit(world.surface, &from, world.surface, &(SDL_Rect) { SDL_max(0, dx) + off, SDL_max(0, dy), from.w, from.h }, 0));
            moves += dx || dy;
        }
        for (int n = PICK(3); n > 0; --n) {
            TigRect r = { PICK(WIDTH), PICK(HEIGHT), 1 + PICK(3), 1 + PICK(2) };
            CHECK(hd_target_begin(world.surface, &r) == t);
            for (int y = t->clip.y; y < t->clip.y + t->clip.h; ++y)
                for (int x = t->clip.x; x < t->clip.x + t->clip.w; ++x)
                    t->pixels[y * (t->pitch / 4) + x] = PICK(0x7fff);
            hd_target_finish(world.surface, t->order, false);
        }
        hd_targets_window(true);
        CHECK(hd_ops_blit(world.surface, NULL, front, NULL, 0));
        hd_targets_window(false);
        CHECK(!tig_video_flip() && published.hd);
        for (int y = 0; y < t->h; ++y) {
            const uint32_t* row = (const uint32_t*)((const Uint8*)box->pixels + y * box->pitch);
            for (int x = 0; x < t->w; ++x)
                CHECK((row[1 + x] & 0xffffff) == (t->pixels[y * (t->pitch / 4) + x] & 0xffffff));
        }
    }
#undef PICK
    CHECK(shifted && moves > 200);
    for (int i = 0; i <= HD_STILL_PRESENTS; ++i)
        CHECK(!tig_video_flip());
    CHECK(!shifted && published.hd); /* memory for scrolling is not kept */
    CHECK(!tig_video_buffer_fill(&world, NULL, 0x102030));
    world_counts = counts;
    world_lines = lines;
    fprintf(stderr, "PASS: 600 presents through the renderer equal the whole picture (%u moved)\n", moves);
}
static void test_publish(SDL_Surface *front) {
    TigVideoState saved = tig_video_state;
    CHECK(SDL_Init(SDL_INIT_EVENTS));
    hd_start_watch();
    SDL_Surface *box = SDL_CreateSurface(2*WIDTH+2,2*HEIGHT,SDL_PIXELFORMAT_XRGB8888);
    SDL_Renderer *r = tig_video_state.renderer = SDL_CreateSoftwareRenderer(box);
    CHECK(watching && box && r && SDL_SetRenderLogicalPresentation(r,WIDTH,HEIGHT,SDL_LOGICAL_PRESENTATION_LETTERBOX));
    CHECK(SDL_SetDefaultTextureScaleMode(r,SDL_SCALEMODE_NEAREST));
    tig_video_state.texture = SDL_CreateTexture(r,front->format,SDL_TEXTUREACCESS_STREAMING,WIDTH,HEIGHT);
    marker = SDL_CreateTexture(r,front->format,SDL_TEXTUREACCESS_STREAMING,1,1);
    CHECK(marker && SDL_UpdateTexture(marker,NULL,&(uint32_t){0xaabb77},4));
    tig_fade_state.enabled = false; cursor_overlay = NULL;
    test_world_scale(1720, 720, 3440, 1440, SDL_SCALEMODE_NEAREST, true);
    test_world_scale(1280, 720, 1920, 1080, SDL_SCALEMODE_LINEAR, true);
    test_world_scale(1280, 720, 2560, 1440, SDL_SCALEMODE_NEAREST, true);
    test_world_scale(1152, 720, 2560, 1600, SDL_SCALEMODE_LINEAR, true);
    test_world_scale(1280, 720, 3840, 2160, SDL_SCALEMODE_LINEAR, true);
    test_world_scale(1152, 720, 1920, 1200, SDL_SCALEMODE_LINEAR, true);
    test_world_scale(6, 4, 25, 16, SDL_SCALEMODE_NEAREST, false); /* 4x with a half-pixel margin */
    test_world_scale(6, 4, 26, 16, SDL_SCALEMODE_NEAREST, false); /* a whole-pixel margin at both sides */
    test_world_scale(6, 4, 18, 12, SDL_SCALEMODE_LINEAR, false); /* 3x logical = 1.5x backing */
    fputs("PASS: HD world scaling, exact 2x bytes, 1080p at 1.5, four edge picks and Classic return\n", stderr);
    SDL_LogOutputFunction previous;
    void *data;
    SDL_GetLogOutputFunction(&previous,&data);
    SDL_LogPriority level = SDL_GetLogPriority(SDL_LOG_CATEGORY_APPLICATION);
    SDL_SetLogOutputFunction(capture_graphics,NULL);
    SDL_SetLogPriority(SDL_LOG_CATEGORY_APPLICATION,SDL_LOG_PRIORITY_INFO);
    test_live(box);
    CHECK(world_lines == 3); /* only the three HD switch boundaries at info */
    SDL_SetLogPriority(SDL_LOG_CATEGORY_APPLICATION,SDL_LOG_PRIORITY_VERBOSE);
    world_lines = 0;
    tig_video_hd_request(true);
    CHECK(gamelib_draw() && live.attempted);
    hd_targets_configure(4096,4096);
    CHECK(!tig_video_buffer_fill(&world,NULL,0x102030));
    const HdTarget *t = hd_target_begin(world.surface,NULL);
    CHECK(t && tig_video_state.texture);
    for (int y = 0; y < t->h; ++y)
        for (int x = 0; x < t->w; ++x) t->pixels[y*(t->pitch/4)+x] = checker(x,y);
    hd_target_finish(world.surface,t->order,true);
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display() && published.hd && SDL_SetRenderLogicalPresentation(r,8,4,SDL_LOGICAL_PRESENTATION_LETTERBOX));
    CHECK(!tig_video_flip() && published.reason == HD_OUTPUT && !published.hd);
    CHECK(SDL_SetRenderLogicalPresentation(r,WIDTH,HEIGHT,SDL_LOGICAL_PRESENTATION_LETTERBOX));
    tig_video_world_layers(native_overlay = capture, cursor_overlay = native_cursor);
    CHECK(!tig_video_fill(&(TigRect){2,1,1,1},0x456789));
    verify_frame(box,HD_READY);
    /* An unchanged picture is already on the renderer; a changed one is sent. */
    fail_uploads = 1;
    verify_frame(box, HD_READY);
    CHECK(fail_uploads == 1 && !tig_video_fill(&(TigRect) { 2, 1, 1, 1 }, 0x456789));
    verify_frame(box, HD_TEXTURE);
    CHECK(!fail_uploads && !physical);
    int before = present_count;
    fail_uploads = 2;
    CHECK(tig_video_flip() && !fail_uploads && published.reason == HD_HELD && present_count == before);
    verify_frame(box,HD_READY);
    native_overlay = cursor_overlay = NULL;
    test_renderer_copy(front, box);
    test_reject_recovery(front,box);
    CHECK(!tig_video_buffer_fill(&world,NULL,0x102030) && !tig_video_blit(&world,&world.frame,&world.frame));
    CHECK(!tig_video_fill(&(TigRect){2,1,1,1},0x456789));
    cursor_overlay = native_cursor;
    native_overlay = read_world; verify_frame(box,HD_REJECTED);
    native_overlay = cursor_overlay = NULL;
    bad_group = true;
    CHECK(!tig_video_flip() && published.reason == HD_PACK);
    bad_group = false;
    hd_targets_configure(1,4096);
    CHECK(!hd_target_begin(front,NULL));
    CHECK(!tig_video_flip() && published.reason == HD_MEMORY);
    CHECK(!tig_video_flip() && published.reason == HD_MEMORY);
    const char* totals = "world_requested=17 world_shown=8 world_incomplete=2 world_rejected=2"
                         " world_output=1 world_texture=1 world_pack=1 world_memory=2";
    CHECK(world_lines == 17 && strstr(last_graphics, totals));
    /* While the zoom still changes, a draw stays in Classic and starts nothing. */
    struct HdSwitch switched = live;
    live.attempted = false;
    live.restore_after_resize = true;
    tig_video_hd_settle();
    CHECK(tig_video_hd_settling() && tig_video_hd_pending());
    gamelib_draw();
    CHECK(live.generation == switched.generation && !live.attempted);
    live.settled = SDL_GetTicksNS();
    CHECK(!tig_video_hd_settling() && tig_video_hd_pending());
    live = switched;
    tig_video_hd_request(false);
    CHECK(gamelib_draw() && !live.attempted);
    CHECK(strstr(last_graphics," summary=1 ") && strstr(last_graphics,totals));
    CHECK(!tig_window_display() && published.reason == HD_CLASSIC);
    hd_targets_configure(0,0);
    CHECK(!tig_video_flip() && published.reason == HD_CLASSIC && !physical);
    hd_targets_configure(4096,4096);
    before = present_count;
    int tick = frame;
    CHECK(!tig_video_buffer_fill(&world,NULL,0x536789) && SDL_LockSurface(panel.surface));
    CHECK(!tig_video_blit(&panel,&panel.frame,&panel.frame) && hd_failed_count && tig_video_flip());
    SDL_UnlockSurface(panel.surface);
    CHECK(SDL_SetSurfaceClipRect(front,&(SDL_Rect){1,0,WIDTH-1,HEIGHT}) && !tig_window_display() && hd_failed_count);
    CHECK(SDL_SetSurfaceClipRect(front,NULL) && SDL_LockSurface(world.surface));
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display() && hd_front_incomplete && present_count == before);
    SDL_UnlockSurface(world.surface);
    CHECK(!tig_window_display() && !hd_front_incomplete && !hd_failed_count && present_count == before+1);
    CHECK(frame == tick && (((uint32_t *)box->pixels)[1] & 0xffffff) == 0x536789);
    hd_targets_configure(4096,4096);
    CHECK(hd_target_begin(world.surface,NULL) && !tig_video_flip() && published.reason == HD_INCOMPLETE);
    CHECK(!tig_video_buffer_fill(&world,&(TigRect){0,0,1,1},0xee0011) && SDL_LockSurface(panel.surface));
    CHECK(tig_video_buffer_blit(&(TigVideoBufferBlitInfo){.src_video_buffer=&panel,.dst_video_buffer=&world,
        .src_rect=&panel.frame,.dst_rect=&(TigRect){1,0,2,1}}));
    SDL_UnlockSurface(panel.surface);
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display() && present_count == before+2 && tig_video_flip());
    SDL_Surface *d = world.surface, *s = SDL_CreateSurface(WIDTH,HEIGHT,d->format);
    CHECK(s && hd_ops_blit(d,NULL,s,NULL,0) && hd_ops_blit(s,NULL,d,NULL,0) && hd_failed_count == 2);
    CHECK(hd_ops_fill(s,NULL,0x667788) && hd_failed_count == 1);
    CHECK(hd_ops_blit(s,&(SDL_Rect){0,0,1,1},d,NULL,0) && hd_failed_count);
    CHECK(SDL_SetSurfaceColorKey(s,true,0) && hd_ops_blit(s,NULL,d,NULL,0) && hd_failed_count);
    CHECK(SDL_SetSurfaceColorKey(s,false,0) && SDL_SetSurfaceBlendMode(s,SDL_BLENDMODE_BLEND));
    CHECK(hd_ops_blit(s,NULL,d,NULL,0) && hd_failed_count && SDL_SetSurfaceBlendMode(s,SDL_BLENDMODE_NONE));
    CHECK(hd_ops_blit(d,NULL,d,NULL,0) && hd_failed_count && tig_video_flip());
    CHECK(hd_ops_blit(s,NULL,d,NULL,1) && hd_failed_count);
    SDL_Surface *alias = SDL_CreateSurfaceFrom(d->w,d->h,d->format,d->pixels,d->pitch);
    CHECK(alias && hd_ops_blit(alias,NULL,d,NULL,0) && hd_failed_count);
    SDL_DestroySurface(alias);
    TigVideoBuffer clean = {.surface=s,.frame=world.frame};
    CHECK(!tig_video_buffer_blit(&(TigVideoBufferBlitInfo){.src_video_buffer=&clean,.src_rect=&clean.frame,
        .dst_video_buffer=&world,.dst_rect=&world.frame}) && !tig_window_display() && present_count == before+3);
    CHECK((*(uint32_t *)front->pixels & 0xffffff) == 0x667788);
    SDL_DestroySurface(s);
    cursor_overlay = native_cursor;
    uint64_t serial = published.serial;
    reset_at_cursor = true;
    CHECK(SDL_UpdateTexture(marker,NULL,&(uint32_t){0},4));
    CHECK(tig_video_flip() && tig_video_flip() && published.reason == HD_RESET && published.serial == serial && present_count == before+3);
    CHECK(world_lines == 17);
    SDL_SetLogOutputFunction(previous,data);
    SDL_SetLogPriority(SDL_LOG_CATEGORY_APPLICATION,level);
    /* Start the separate recovery test after the injected device-loss case. */
    SDL_RemoveEventWatch(hd_reset_watch, NULL);
    hd_start_watch();
    test_hd_recovery(box);
    test_lit_ground(box);
    test_effect_exact();
    fputs("PASS: world publication log, all fallback buckets, no held/reset or HD-off presents\n",stderr);
    hd_targets_configure(0,0); SDL_RemoveEventWatch(hd_reset_watch,NULL);
    hd_release_texture();
    SDL_DestroyRenderer(r); SDL_DestroySurface(box);
    SDL_QuitSubSystem(SDL_INIT_EVENTS);
    tig_video_state = saved;
    fputs("PASS: physical publication, occlusion, native edges, producer/rejection/reset recovery gates\n",stderr);
}
