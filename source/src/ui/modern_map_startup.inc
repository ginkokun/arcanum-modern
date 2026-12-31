#include "modern_map_dialog_frame.h"
#include <tig/bench_trace.h>

/* The one place where optional HD files are offered, prepared and managed.
 * Options, Graphics shows one row for each kind of file. At the start two
 * questions may follow each other: downloading what makes the game look better,
 * as one choice, and making local maps on this computer. No kind of file has a
 * switch of its own: whoever does not want a download deletes it. In the first
 * question only the movies can be left out, under Advanced. */

/* Space for all generated maps of the campaign and Vormantown. */
#define HD_MAP_BYTES 8000000000ULL

typedef enum HdScreen { HD_OFFER,
    HD_PROGRESS,
    HD_PAGE /* the rows in the options, not a window of its own */ } HdScreen;

typedef enum HdAction {
    HD_NONE,
    HD_MOVIES,
    HD_START,
    HD_RETRY,
    HD_PLAY,
    HD_ADVANCED,
    HD_SKIP,
    HD_LESS, /* mouse only: the arrows inside the movie row */
    HD_MORE,
} HdAction;

typedef struct HdItem {
    SDL_FRect rect;
    HdAction action;
    bool available;
} HdItem;

typedef struct HdDialog {
    HdScreen screen;
    bool manual, movies_supported;
    bool preset_chosen; /* by the player, so a later answer does not change it */
    bool no_helper; /* a package that downloads nothing */
    bool ask_source; /* the disk was read first; the file list may take longer */
    ModernHdFiles files;
    int suggested, preset, confirm; /* confirm: the part whose next press deletes, or -1 */
    Uint64 confirm_until;
    bool maps_ready, maps_offered; /* the offer is about local maps, not about downloads */
    bool blocked; /* there may be something to offer, but the helper cannot run */
    bool movies_offered, pictures_offered, take_movies, advanced;
    bool map_job, media_job; /* shown on the progress screen */
    ModernHdJobState maps;
    SDL_Process* map_process;
    ModernMapProgress map_progress;
    int map_code;
    char map_error[160];
    SDL_Process* task; /* a status or removal request in flight */
    bool task_removes, refusing;
    bool resume; /* other parts go on as soon as it is known which were agreed to */
    int remove_code; /* why the last removal failed, or 0 */
    Uint64 retry_at; /* when to ask again while the free space is unknown */
    ModernHdJobState seen_download;
    int seen_preset; /* the pictures are complete once a movie size follows */
    HdAction selected, pressed;
    HdItem items[12];
    int item_count;
} HdDialog;

static HdDialog hd_dialog_state; /* one dialog at a time; readable in a crash dump */

static void map_progress_bar(SDL_FRect track, float fraction, bool waiting)
{
    fill(track,(SDL_Color){12,6,3,255});
    outline(track,(SDL_Color){145,100,47,255});
    float width=track.w-8;
    SDL_FRect bar={track.x+4,track.y+4,width*fraction,track.h-8};
    if(waiting) {
        bar.w=width/5;
        bar.x+=(width-bar.w)*(0.5f-0.5f*cosf((SDL_GetTicks()%2400)*6.2831853f/2400));
    }
    if(bar.w<1)return;
    fill(bar,(SDL_Color){169,104,34,255});
    fill((SDL_FRect){bar.x,bar.y,bar.w,bar.h/2},GOLD);
    rule(bar.x,bar.y,bar.w,MENU_IVORY);
}

static const char* hd_size(char* text, size_t capacity, Uint64 bytes)
{
    unsigned tenths = (unsigned)((bytes + 50000000) / 100000000);
    if (tenths < 10)
        SDL_snprintf(text, capacity, tr("%u Mo", "%u MB"), (unsigned)((bytes + 999999) / 1000000));
    else
        SDL_snprintf(text, capacity, tr("%u,%u Go", "%u.%u GB"), tenths / 10, tenths % 10);
    return text;
}

static Uint64 hd_map_need(const HdDialog* d)
{
    return d->files.map_bytes < HD_MAP_BYTES ? HD_MAP_BYTES - d->files.map_bytes : 0;
}

/* A movie size, or all pictures as the part after the last size. */
static ModernHdPreset hd_part(const HdDialog* d, int i)
{
    return i < MODERN_HD_PRESETS ? d->files.presets[i] : modern_hd_pictures(&d->files);
}

/* For a request without a movie size. Movies that are switched off are left alone. */
static int hd_no_size(const HdDialog* d)
{
    return d->movies_supported ? -1 : MODERN_HD_NO_MOVIES;
}

static Uint64 hd_offer_need(const HdDialog* d, bool movies)
{
    return (d->pictures_offered ? hd_part(d, MODERN_HD_PRESETS).needed : 0) + (movies ? d->files.presets[d->preset].needed : 0);
}

/* What a running download will still take, apart from the part in question. */
static Uint64 hd_reserved(const HdDialog* d, int except)
{
    Uint64 bytes = 0;
    if (modern_hd_download_poll()->state != MODERN_HD_JOB_RUNNING) return 0;
    for (int i = 0; i <= MODERN_HD_PRESETS; i++) {
        ModernHdPreset part = hd_part(d, i);
        if (i != except && part.wanted) bytes += part.needed;
    }
    return bytes;
}

static Uint64 hd_need_missing(const HdDialog* d, Uint64 need, int except)
{
    return need ? modern_hd_space_missing(&d->files, need + hd_reserved(d, except)) : 0;
}

/* The offer replaces an unfinished movie size, which gives its space back. */
static Uint64 hd_offer_missing(const HdDialog* d, bool movies)
{
    Uint64 missing = hd_need_missing(d, hd_offer_need(d, movies), -1), freed = 0;
    for (int i = 0; d->movies_offered && i < MODERN_HD_PRESETS; i++) {
        if ((!movies || i != d->preset) && d->files.presets[i].wanted) freed += d->files.presets[i].received;
    }
    return missing > freed ? missing - freed : 0;
}

/* The row deletes what is complete, and what cannot be completed now. */
static bool hd_row_deletes(const HdDialog* d, int i)
{
    ModernHdPreset part = hd_part(d, i);
    return part.removable
        && (!part.files || modern_hd_preset_ready(&part) || part.source != MODERN_HD_SOURCE_READY || hd_need_missing(d, part.needed, i));
}

/* Pictures come first, so while they arrive the agreed movies wait in line. */
static bool hd_row_running(const HdDialog* d, int i)
{
    const ModernHdDownload* download = modern_hd_download_poll();
    if (download->state != MODERN_HD_JOB_RUNNING) return false;
    if (i == MODERN_HD_PRESETS ? download->pictures : download->preset == i) return true;
    return download->preset < 0 && hd_part(d, i).wanted;
}

static bool hd_unreached(ModernHdSource source)
{
    return source == MODERN_HD_SOURCE_OFFLINE || source == MODERN_HD_SOURCE_BUSY;
}

static const char* hd_failure(int code)
{
    switch (code) {
    case MODERN_HD_DISK_FULL:
        return tr("Espace disque insuffisant.", "Not enough disk space.");
    case MODERN_HD_UNAVAILABLE:
        return tr("Pas de connexion. La partie téléchargée est conservée.", "No connection. The downloaded part is kept.");
    case MODERN_HD_OVERLOADED:
        return tr("Forte demande, réessayez plus tard", "High demand, try again later");
    case MODERN_HD_DAMAGED:
        return tr("Le fichier téléchargé est endommagé.", "The downloaded file is damaged.");
    case MODERN_HD_UNSAFE_DRIVE:
        return tr("Ce type de disque ne permet pas d’installer les textures HD sans risque.", "HD textures cannot be installed safely on this type of drive.");
    default:
        return tr("La préparation n’a pas pu se terminer.", "Preparation could not be completed.");
    }
}

static HdItem* hd_item(HdDialog* d, SDL_FRect rect, HdAction action, bool available)
{
    HdItem* item = &d->items[d->item_count++];
    *item = (HdItem) { rect, action, available };
    return item;
}

static void hd_stroke(float x1, float y1, float x2, float y2, float width, SDL_Color color)
{
    float dx = x2 - x1, dy = y2 - y1, length = sqrtf(dx * dx + dy * dy);
    float nx = -dy / length * width / 2, ny = dx / length * width / 2;
    SDL_FColor ink = { color.r / 255.0f, color.g / 255.0f, color.b / 255.0f, color.a / 255.0f };
    SDL_Vertex v[4] = { { { x1 + nx, y1 + ny }, ink, { 0, 0 } }, { { x2 + nx, y2 + ny }, ink, { 0, 0 } },
        { { x2 - nx, y2 - ny }, ink, { 0, 0 } }, { { x1 - nx, y1 - ny }, ink, { 0, 0 } } };
    const int order[] = { 0, 1, 2, 0, 2, 3 };
    SDL_RenderGeometry(renderer, NULL, v, 4, order, 6);
}

static void hd_arrow(SDL_FRect r, bool right, bool available)
{
    float cx = r.x + r.w / 2, cy = r.y + r.h / 2, tip = right ? 5.0f : -5.0f;
    SDL_Color color = available ? GOLD : (SDL_Color) { 104, 78, 48, 255 };
    hd_stroke(cx - tip, cy - 9, cx + tip, cy, 3, color);
    hd_stroke(cx + tip, cy, cx - tip, cy + 9, 3, color);
}

static float hd_row_height(void)
{
    return fmaxf(70, text_line_height() * 2.6f);
}

static SDL_FRect hd_snap(SDL_FRect r)
{
    float left = roundf(r.x * density), top = roundf(r.y * density);
    return (SDL_FRect) { left / density, top / density, (roundf((r.x + r.w) * density) - left) / density,
        (roundf((r.y + r.h) * density) - top) / density };
}

/* A row is a plaque like every other button. Returns its interior, right of the box. */
static SDL_FRect hd_row(HdDialog* d, float x, float y, float w, HdAction action, bool available, const char* name,
    const char* detail, float right_width)
{
    SDL_FRect r = hd_snap((SDL_FRect) { x, y, w, hd_row_height() });
    bool hot = d->selected == action;
    bool reddened = hot && !pad_focus_shown();
    if (main_menu_texture)
        menu_button_surface(r, available, hot && d->pressed == action, reddened);
    else {
        fill(r, (SDL_Color) { 54, 38, 21, 255 });
        outline(r, reddened ? GOLD : MUTED);
    }
    hd_item(d, r, action, available);
    SDL_FRect text = { x + 28, y, w - 56, r.h }; /* clear of the corner ornaments */
    SDL_FRect box = { x + 28, y + (r.h - 26) / 2, 26, 26 };
    outline(box, GOLD);
    outline((SDL_FRect) { box.x + 1, box.y + 1, 24, 24 }, GOLD);
    if (d->take_movies) {
        hd_stroke(box.x + 5, box.y + 13, box.x + 11, box.y + 20, 4, UI_RED);
        hd_stroke(box.x + 10, box.y + 20, box.x + 22, box.y + 6, 4, UI_RED);
    }
    text.x += 44;
    text.w -= 44;
    float label = text.w - right_width - 12;
    float top = r.h * 0.52f;
    button_label(2, name, (SDL_FRect) { text.x, y + 5, label, top - 5 }, false,
        reddened ? UI_RED : MENU_IVORY);
    button_label(0, detail, (SDL_FRect) { text.x, y + top, label, r.h - top - 5 }, false, MUTED);
    return text;
}

static void hd_value(SDL_FRect row, float y, float width, const char* text, SDL_Color color)
{
    float x = row.x + row.w - fminf(width, text_measure(2, text));
    button_label(2, text, (SDL_FRect) { x, y, row.x + row.w - x + 1, row.h }, false, color);
}

static float hd_button(HdDialog* d, float y, HdAction action, const char* label, bool available)
{
    float w = 420 * fmaxf(1, button_scale / 100.0f);
    SDL_FRect r = { (canvas_w - w) / 2, y, w, 58 };
    bool hot = d->selected == action && available;
    if (!available && main_menu_texture) {
        menu_plaque(r, false, false);
        button_label(MENU_BUTTON_FONT, label, (SDL_FRect) { r.x + 24, r.y + 6.5f, r.w - 48, r.h - 16 }, true, MUTED);
    } else
        confirmation_button_face(r, label, hot && !pad_focus_shown(), hot && d->pressed == action);
    hd_item(d, r, action, available);
    return y + 64;
}

static float hd_text(float x, float y, float w, int font, float step, const char* text, SDL_Color color)
{
    int lines = text_paragraph(font, step, text, (SDL_FRect) { x, y, w, 0 }, 0, color, true);
    text_paragraph(font, step, text, (SDL_FRect) { x, y, w, lines * step + 1 }, 0, color, true);
    return y + lines * step;
}

static float hd_job(float x, float y, float w, const char* name, const char* state, float fraction, bool waiting, bool failed)
{
    float step = text_line_height();
    button_label(2, name, (SDL_FRect) { x, y, w * 0.4f, step + 6 }, false, MENU_IVORY);
    float width = fminf(w * 0.6f - 12, text_measure(0, state));
    button_label(0, state, (SDL_FRect) { x + w - width, y, width + 1, step + 6 }, false, failed ? UI_RED : MUTED);
    map_progress_bar((SDL_FRect) { x, y + step + 10, w, 22 }, fraction, waiting);
    return y + step + 48;
}

/* The neighbouring size that can be downloaded, or -1. */
static int hd_next_preset(const HdDialog* d, int step)
{
    for (int i = d->preset + step; i >= 0 && i < MODERN_HD_PRESETS; i += step) {
        if (d->files.presets[i].files) return i;
    }
    return -1;
}

static const char* hd_missing(char* text, size_t capacity, Uint64 missing)
{
    char size[32];
    SDL_snprintf(text, capacity, tr("Il manque %s.", "%s more space is needed."), hd_size(size, sizeof(size), missing));
    return text;
}

static const char* hd_space_unknown(void)
{
    return tr("L’espace libre n’a pas pu être vérifié. Nouvel essai…", "Free space could not be checked. Trying again…");
}

/* Only what is really offered is named. */
static const char* hd_contents(const HdDialog* d, char* text, size_t capacity)
{
    const char* names[] = { tr("vidéos", "movies"), tr("portraits", "portraits"), tr("illustrations de l’histoire", "story slides") };
    char list[192] = "";
    for (int i = 0; i < (int)SDL_arraysize(names); i++) {
        if (i ? !d->pictures_offered || !d->files.pictures[i - 1].needed : !d->movies_offered) continue;
        if (*list) SDL_strlcat(list, ", ", sizeof(list));
        SDL_strlcat(list, names[i], sizeof(list));
    }
    SDL_snprintf(text, capacity, tr("En haute définition : %s.", "In HD: %s."), list);
    return text;
}

static const char* hd_blocked_text(void)
{
    return tr("Le téléchargement est impossible : le système n’a pas lancé ArcanumModern/hd/hd-media-helper. Autorisez son exécution, puis relancez le jeu.",
        "Nothing can be downloaded: the system did not start ArcanumModern/hd/hd-media-helper. Allow it to run, then start the game again.");
}

static float hd_offer_buttons(HdDialog* d, float y, const char* start, bool available)
{
    y = hd_button(d, y + 10, HD_START, start, available);
    y = hd_button(d, y, HD_PLAY, tr("Jouer maintenant", "Play now"), true);
    if (d->movies_offered && !d->advanced) y = hd_button(d, y, HD_ADVANCED, tr("Options avancées", "Advanced"), true);
    return hd_button(d, y, HD_SKIP, tr("Passer et ne plus demander", "Skip and don’t ask again"), true);
}

static float hd_draw_maps_offer(HdDialog* d, float x, float y, float w)
{
    char size[32], other[32], text[256];
    float step = text_line_height();
    Uint64 need = hd_map_need(d), missing = hd_need_missing(d, need, -1);
    y = hd_text(x, y, w, 0, step, tr("Créées sur cet ordinateur, 5 à 10 min", "Created on this computer, 5 to 10 min"), MENU_IVORY) + 6;
    y = hd_text(x, y, w, 0, step, tr("Vous pourrez changer d’avis dans Options > Graphismes.", "You can change this later in Options > Graphics."), MUTED) + 12;
    if (!d->files.known)
        y = hd_text(x, y, w, 0, step, hd_space_unknown(), UI_RED);
    else {
        if (missing) y = hd_text(x, y, w, 0, step, hd_missing(text, sizeof(text), missing), UI_RED) + 6;
        SDL_snprintf(text, sizeof(text), tr("Total : %s  ·  Libre : %s", "Total %s  ·  Free %s"),
            hd_size(size, sizeof(size), need), hd_size(other, sizeof(other), d->files.free_bytes));
        y = hd_text(x, y, w, 0, step, text, missing ? UI_RED : GOLD);
    }
    return hd_offer_buttons(d, y, tr("Lancer la génération…", "Start generation…"), d->files.known && !missing);
}

static float hd_draw_offer(HdDialog* d, float x, float y, float w)
{
    char size[32], other[32], text[256];
    float step = text_line_height();
    if (d->blocked) {
        y = hd_text(x, y + 8, w, 0, step, hd_blocked_text(), UI_RED);
        return hd_offer_buttons(d, y, tr("Télécharger", "Download"), false);
    }
    Uint64 need = hd_offer_need(d, d->take_movies), missing = hd_offer_missing(d, d->take_movies);
    /* The light pictures are not held up by movies that do not fit. Those give nothing back,
     * because an unfinished size is only given up for one that fits. */
    Uint64 pictures = hd_offer_need(d, false);
    bool pictures_fit = missing && d->take_movies && pictures && !hd_need_missing(d, pictures, -1);
    if (d->files.known) y = hd_text(x, y, w, 0, step, hd_contents(d, text, sizeof(text)), MENU_IVORY) + 6;
    y = hd_text(x, y, w, 0, step, tr("Les lieux que vous parcourez gardent leurs graphismes d’origine.", "The places you walk through keep their original graphics."), MUTED) + 12;
    Uint64 received = 0;
    for (int i = 0; i <= MODERN_HD_PRESETS; i++) {
        ModernHdPreset part = hd_part(d, i);
        if (part.wanted) received += part.received;
    }
    if (received) {
        bool movies = d->movies_offered && !hd_part(d, MODERN_HD_PRESETS).received;
        SDL_snprintf(text, sizeof(text), movies ? tr("Refuser ou changer de taille supprime %s déjà reçus.", "Refusing or changing the size deletes %s already received.") : tr("Refuser supprime %s déjà reçus.", "Refusing deletes %s already received."),
            hd_size(size, sizeof(size), received));
        y = hd_text(x, y - 6, w, 0, step, text, MUTED) + 12;
    }
    if (d->advanced) {
        const char* suggested = modern_hd_preset_name(d->suggested);
        SDL_snprintf(text, sizeof(text), d->preset == d->suggested ? tr("Téléchargement. %s convient à cet écran", "Download. %s suits this screen") : tr("Téléchargement. Conseillé pour cet écran : %s", "Download. Best for this screen: %s"), suggested);
        SDL_FRect row = hd_row(d, x, y, w, HD_MOVIES, true, tr("Vidéos", "Movies"), text, 270);
        float right = row.x + row.w;
        SDL_FRect less = { right - 268, y, 40, row.h }, more = { right - 160, y, 40, row.h };
        hd_arrow(less, false, hd_next_preset(d, -1) >= 0);
        hd_arrow(more, true, hd_next_preset(d, 1) >= 0);
        button_label(2, modern_hd_preset_name(d->preset), (SDL_FRect) { less.x + 40, y, 68, row.h }, true, MENU_IVORY);
        hd_item(d, less, HD_LESS, true);
        hd_item(d, more, HD_MORE, true);
        hd_value(row, y, 116, hd_size(size, sizeof(size), d->files.presets[d->preset].needed), d->take_movies ? GOLD : MUTED);
        y += hd_row_height() + 8;
    }
    if (!d->files.known)
        y = hd_text(x, y, w, 0, step, hd_space_unknown(), UI_RED);
    else {
        if (missing) {
            SDL_snprintf(text, sizeof(text), pictures_fit ? tr("Il manque %s pour les vidéos. Les images seront installées dès maintenant.", "The movies need %s more space. The pictures will be installed now.") : tr("Il manque %s.", "%s more space is needed."),
                hd_size(size, sizeof(size), missing));
            y = hd_text(x, y, w, 0, step, text, pictures_fit ? GOLD : UI_RED) + 6;
        }
        SDL_snprintf(text, sizeof(text), tr("Total : %s  ·  Libre : %s", "Total %s  ·  Free %s"),
            hd_size(size, sizeof(size), need), hd_size(other, sizeof(other), d->files.free_bytes));
        y = hd_text(x, y, w, 0, step, text, missing && !pictures_fit ? UI_RED : GOLD);
    }
    y = hd_offer_buttons(d, y, tr("Télécharger", "Download"), need && d->files.known && (!missing || pictures_fit));
    if (d->advanced && gamepad.active && gamepad.device) {
        SDL_snprintf(text, sizeof(text), tr("Croix : choisir, changer la taille  ·  %s : valider  ·  %s : jouer", "D-pad: choose, change size  ·  %s: select  ·  %s: play"),
            pad_button_text(modern_pad_confirm(&gamepad)), pad_button_text(modern_pad_back(&gamepad)));
        y = hd_text(x, y + 2, w, 0, text_line_height(), text, MUTED) + 8;
    }
    return y;
}

static bool hd_failed(const HdDialog* d)
{
    return (d->map_job && d->maps == MODERN_HD_JOB_FAILED)
        || (d->media_job && modern_hd_download_poll()->state == MODERN_HD_JOB_FAILED);
}

static float hd_draw_progress(HdDialog* d, float x, float y, float w)
{
    char text[256], size[32], other[32];
    const ModernHdDownload* movies = modern_hd_download_poll();
    y += 14;
    if (d->map_job) {
        const ModernMapProgress* p = &d->map_progress;
        bool failed = d->maps == MODERN_HD_JOB_FAILED;
        float fraction = d->maps == MODERN_HD_JOB_DONE ? 1 : p->total ? SDL_clamp((float)p->done / p->total, 0, 1)
                                                                      : 0;
        if (failed && *d->map_error)
            SDL_strlcpy(text, d->map_error, sizeof(text));
        else if (failed)
            SDL_snprintf(text, sizeof(text), tr("Code d’erreur : %d (0x%08X)", "Error code: %d (0x%08X)"), d->map_code, (unsigned)d->map_code);
        else if (d->maps == MODERN_HD_JOB_DONE)
            SDL_strlcpy(text, tr("Prêtes", "Ready"), sizeof(text));
        else if (p->total)
            SDL_snprintf(text, sizeof(text), "%d%%  —  %llu / %llu", (int)(fraction * 100), p->done, p->total);
        else
            SDL_strlcpy(text, tr("Vérification et préparation…", "Checking and preparing…"), sizeof(text));
        y = hd_job(x, y, w, tr("Cartes locales", "Local maps"), text, fraction, !failed && !fraction, failed);
        if (failed) y = hd_text(x, y - 8, w, 0, text_line_height(), tr("Journal : modern-ui/.map-work/generation.log", "Log: modern-ui/.map-work/generation.log"), MUTED) + 12;
    }
    if (d->media_job) {
        char name[64];
        bool failed = movies->state == MODERN_HD_JOB_FAILED, done = movies->state == MODERN_HD_JOB_DONE;
        int preset = movies->preset >= 0 ? movies->preset : d->preset;
        if (movies->pictures || !d->take_movies || !movies->total)
            SDL_strlcpy(name, tr("Téléchargement", "Downloading"), sizeof(name));
        else
            SDL_snprintf(name, sizeof(name), tr("Vidéos %s", "Movies %s"), modern_hd_preset_name(preset));
        float fraction = done ? 1 : movies->total ? SDL_clamp((float)((double)movies->done / (double)movies->total), 0, 1)
                                                  : 0;
        if (failed)
            SDL_strlcpy(text, hd_failure(movies->code), sizeof(text));
        else if (done)
            SDL_strlcpy(text, tr("Prêtes", "Ready"), sizeof(text));
        else if (!movies->total)
            SDL_strlcpy(text, tr("Vérification et préparation…", "Checking and preparing…"), sizeof(text));
        else {
            SDL_snprintf(text, sizeof(text), tr("%s sur %s", "%s of %s"), hd_size(size, sizeof(size), movies->done),
                hd_size(other, sizeof(other), movies->total));
            if (movies->minutes) {
                size_t used = SDL_strlen(text);
                SDL_snprintf(text + used, sizeof(text) - used, "  ·  ");
                used = SDL_strlen(text);
                SDL_snprintf(text + used, sizeof(text) - used, tr("encore %d min environ", "about %d min left"), movies->minutes);
            }
        }
        y = hd_job(x, y, w, name, text, fraction, !failed && !movies->total && !done, failed);
        Uint64 missing = failed && movies->code == MODERN_HD_DISK_FULL
            ? modern_hd_space_missing(&d->files, hd_offer_need(d, d->take_movies))
            : 0;
        if (missing) y = hd_text(x, y - 8, w, 0, text_line_height(), hd_missing(text, sizeof(text), missing), MUTED) + 12;
    }
    const char* note = NULL;
    bool maps = d->map_job && d->maps == MODERN_HD_JOB_RUNNING;
    bool download = d->media_job && movies->state == MODERN_HD_JOB_RUNNING;
    if (download)
        note = tr("Vous pouvez jouer : le téléchargement continue en arrière-plan.", "You can play now: the download continues in the background.");
    else if (maps)
        note = tr("Si vous arrêtez, les cartes déjà prêtes sont conservées.", "If you stop, the maps already made are kept.");
    if (note) y = hd_text(x, y, w, 0, text_line_height(), note, MUTED);
    y += 14;
    /* The request names the files, so they have to be known. */
    if (hd_failed(d)) y = hd_button(d, y, HD_RETRY, tr("Réessayer", "Try again"), d->files.known);
    return hd_button(d, y, HD_PLAY, d->manual ? tr("Retour", "Back") : tr("Jouer maintenant", "Play now"), true);
}

static float hd_draw_body(HdDialog* d, float x, float y, float w)
{
    d->item_count = 0;
    const char* title = d->screen == HD_OFFER && d->maps_offered ? tr("Générer les cartes HD ?", "Generate HD maps?")
        : d->screen == HD_OFFER                                  ? tr("Améliorer les graphismes ?", "Improve graphics?")
                                                                 : tr("Préparation des graphismes améliorés", "Preparing improved graphics");
    y = hd_text(x, y, w, 2, 36 * text_scale / 100.0f, title, MENU_IVORY);
    if (d->screen == HD_OFFER) return d->maps_offered ? hd_draw_maps_offer(d, x, y, w) : hd_draw_offer(d, x, y, w);
    return hd_draw_progress(d, x, y, w);
}

static void hd_draw(HdDialog* d)
{
    float w = fminf(900, canvas_w - 16), x = (canvas_w - w) / 2 + 84, inner = w - 168;
    /* Measure by drawing under the background, which then covers it. */
    float height = hd_draw_body(d, x, 138, inner) + 66;
    height = fmaxf(360, height);
    float y = fmaxf(0, (canvas_h - height) / 2);
    draw_menu_background();
    confirmation_frame(w, y, height - 360);
    hd_draw_body(d, x, y + 138, inner);
    /* Last, so that the next row does not cover the light. */
    for (int i = 0; pad_focus_shown() && i < d->item_count; i++) {
        if (d->items[i].action == d->selected && d->items[i].available)
            focus_glow(d->items[i].rect, main_menu_texture ? BRASS_MENU : BRASS_NONE);
    }
}

static bool hd_navigable(const HdItem* item)
{
    return item->available && item->action != HD_LESS && item->action != HD_MORE;
}

static void hd_move(HdDialog* d, int step)
{
    int at = -1;
    for (int i = 0; i < d->item_count; i++)
        if (d->items[i].action == d->selected) at = i;
    if (at < 0) at = step > 0 ? -1 : 0;
    for (int i = 0; i < d->item_count; i++) {
        at = (at + step + d->item_count) % d->item_count;
        if (!hd_navigable(&d->items[at])) continue;
        d->selected = d->items[at].action;
        return;
    }
}

static HdAction hd_hit(const HdDialog* d, float x, float y)
{
    /* Later items lie on top: the arrows inside a row. */
    for (int i = d->item_count - 1; i >= 0; i--) {
        if (inside(d->items[i].rect, x, y)) return d->items[i].available ? d->items[i].action : HD_NONE;
    }
    return HD_NONE;
}

static bool hd_available(const HdDialog* d, HdAction action)
{
    for (int i = 0; i < d->item_count; i++)
        if (d->items[i].action == action) return d->items[i].available;
    return false;
}

static void hd_change_preset(HdDialog* d, int step)
{
    if (d->screen != HD_OFFER || !d->advanced) return;
    int next = hd_next_preset(d, step);
    if (next < 0) return;
    d->preset = next;
    d->take_movies = true;
}

static void hd_refresh(HdDialog* d)
{
    if (d->task) return;
    d->task_removes = false;
    /* After a failure only the disk matters, not the source. Asking the source takes the lock a
     * download needs, so while one runs only the disk is read; hd_poll asks again when it ends. */
    bool running = modern_hd_download_poll()->state == MODERN_HD_JOB_RUNNING;
    d->ask_source = false;
    d->task = modern_hd_status_start(d->screen == HD_PAGE && !running);
    d->no_helper = !d->task && !modern_hd_helper_blocked();
    d->retry_at = SDL_GetTicks() + 3000;
}

/* Another part may still be on its way when one is removed. */
static void hd_resume_others(HdDialog* d)
{
    d->resume = !d->files.known && !modern_hd_helper_blocked();
    if (d->resume || !modern_visual_improvements_enabled()) return;
    for (int i = 0; i <= MODERN_HD_PRESETS; i++) {
        if (!hd_part(d, i).wanted || (i < MODERN_HD_PRESETS && !d->movies_supported)) continue;
        modern_hd_download_start(&d->files, false, hd_no_size(d), false);
        return;
    }
}

static void hd_want(HdDialog* d, int i, bool wanted)
{
    if (i < MODERN_HD_PRESETS)
        d->files.presets[i].wanted = wanted;
    else
        for (int k = 0; k < MODERN_HD_PICTURES; k++)
            d->files.pictures[k].wanted = wanted && d->files.pictures[k].files;
}

static void hd_media_start(HdDialog* d)
{
    d->media_job = true;
    /* A movie size that stopped fitting is given up with this choice. */
    modern_hd_download_start(&d->files, d->pictures_offered, d->take_movies ? d->preset : hd_no_size(d), d->movies_offered);
}

static void hd_maps_start(HdDialog* d, const char* executable)
{
    SDL_zero(d->map_progress);
    *d->map_error = 0;
    d->map_code = 0;
    d->map_job = true;
    d->map_process = modern_maps_start(executable);
    d->maps = d->map_process ? MODERN_HD_JOB_RUNNING : MODERN_HD_JOB_FAILED;
    if (!d->map_process) SDL_strlcpy(d->map_error, SDL_GetError(), sizeof(d->map_error));
}

static void hd_maps_stop(HdDialog* d)
{
    if (!d->map_process) return;
    int code;
    SDL_KillProcess(d->map_process, true);
    SDL_WaitProcess(d->map_process, true, &code);
    SDL_DestroyProcess(d->map_process);
    d->map_process = NULL;
    d->maps = MODERN_HD_JOB_OFF;
    modern_maps_cleanup();
}

/* The size on the page: what is on its way or installed, else what suits the screen. */
static void hd_choose_size(HdDialog* d)
{
    if (d->screen != HD_PAGE || d->preset_chosen) return;
    const ModernHdDownload* download = modern_hd_download_poll();
    if (download->state == MODERN_HD_JOB_RUNNING && download->preset >= 0) {
        d->preset = download->preset;
        return;
    }
    if (!d->files.known) return;
    const ModernHdPreset* sizes = d->files.presets;
    int best = -1;
    for (int i = 0; i < MODERN_HD_PRESETS; i++)
        if (sizes[i].wanted && (best < 0 || i == d->suggested)) best = i;
    for (int i = MODERN_HD_PRESETS - 1; best < 0 && i >= 0; i--)
        if (modern_hd_preset_ready(&sizes[i])) best = i;
    if (best < 0) {
        /* If this size is not published, the next larger one suits best. */
        d->preset = best = d->suggested;
        if (!sizes[best].files && !sizes[best].removable && (best = hd_next_preset(d, 1)) < 0) best = hd_next_preset(d, -1);
    }
    d->preset = best < 0 ? d->suggested : best;
}

static void hd_abandon_status(HdDialog* d)
{
    if (!d->task || d->task_removes) return;
    SDL_KillProcess(d->task, true);
    SDL_WaitProcess(d->task, true, NULL);
    SDL_DestroyProcess(d->task);
    d->task = NULL;
}

/* The page must not show the state before a download or a removal as the present one. */
static void hd_outdated(HdDialog* d)
{
    if (d->screen == HD_PAGE) SDL_zero(d->files);
}

static void hd_poll(HdDialog* d)
{
    if (d->map_process) {
        int code = 0;
        modern_maps_progress(&d->map_progress);
        if (SDL_WaitProcess(d->map_process, false, &code)) {
            modern_maps_progress(&d->map_progress);
            bool ok = code == 0 && d->map_progress.stage == 2;
            SDL_DestroyProcess(d->map_process);
            d->map_process = NULL;
            modern_maps_cleanup();
            d->map_code = code;
            d->maps = ok ? MODERN_HD_JOB_DONE : MODERN_HD_JOB_FAILED;
            d->maps_ready = ok;
        }
    }
    int task_code = 0;
    if (d->task && SDL_WaitProcess(d->task, false, &task_code)) {
        if (d->task_removes) {
            d->remove_code = task_code;
            SDL_DestroyProcess(d->task);
            d->task = NULL;
            hd_resume_others(d);
            hd_outdated(d);
            hd_refresh(d);
        } else {
            modern_hd_status_finish(d->task, &d->files);
            d->task = NULL;
            hd_choose_size(d);
            if (d->resume) hd_resume_others(d);
            if (d->files.known && d->ask_source) hd_refresh(d);
        }
    }
    ModernHdJobState state = modern_hd_download_poll()->state;
    int preset = modern_hd_download_poll()->preset;
    bool ended = d->screen == HD_PAGE && d->seen_download == MODERN_HD_JOB_RUNNING
        && (state != MODERN_HD_JOB_RUNNING || (preset >= 0 && d->seen_preset < 0 && hd_part(d, MODERN_HD_PRESETS).wanted));
    if (ended) hd_abandon_status(d); /* it may have looked before these files were complete */
    if ((state != d->seen_download || preset != d->seen_preset) && !d->task) {
        if (ended) hd_outdated(d);
        d->seen_download = state;
        d->seen_preset = preset;
        if (d->screen != HD_PROGRESS || (d->media_job && state == MODERN_HD_JOB_FAILED)) hd_refresh(d);
    }
    if (!d->files.known && !d->blocked && !d->task && SDL_GetTicks() >= d->retry_at) hd_refresh(d);
}

/* Returns true when the dialog is finished. */
static bool hd_choose(HdDialog* d, HdAction action, const char* executable)
{
    if (action != HD_PLAY && !hd_available(d, action)) return false;
    switch (action) {
    case HD_LESS:
        hd_change_preset(d, -1);
        return false;
    case HD_MORE:
        hd_change_preset(d, 1);
        return false;
    case HD_MOVIES:
        d->take_movies = !d->take_movies;
        return false;
    case HD_ADVANCED:
        d->advanced = true;
        d->selected = HD_MOVIES;
        return false;
    case HD_START:
        d->screen = HD_PROGRESS;
        d->selected = HD_PLAY;
        if (d->maps_offered)
            hd_maps_start(d, executable);
        else
            hd_media_start(d);
        return false;
    case HD_RETRY:
        if (d->media_job && modern_hd_download_poll()->state == MODERN_HD_JOB_FAILED) hd_media_start(d);
        if (d->map_job && d->maps == MODERN_HD_JOB_FAILED) hd_maps_start(d, executable);
        d->selected = HD_PLAY;
        return false;
    case HD_SKIP:
        /* Refuses what was on the screen, not a part offered by a later version. */
        if (d->maps_offered)
            skip_map_generation = true;
        else {
            skip_hd_offer = true;
            if (modern_hd_agreed()) {
                hd_abandon_status(d);
                for (int i = 0; i <= MODERN_HD_PRESETS; i++)
                    hd_want(d, i, false);
                if (!d->blocked) d->task = modern_hd_cancel_start(NULL, false, -1);
                d->task_removes = d->refusing = d->task != NULL;
                /* The refusal must also hold once the helper can run again. */
                if (!d->task) modern_hd_forget();
            }
        }
        save_settings();
        return true;
    case HD_PLAY:
        hd_maps_stop(d);
        return true;
    default:
        return false;
    }
}

/* A status still being asked for would hold the lock the download needs. */
static void hd_receive(HdDialog* d, bool pictures, int preset)
{
    hd_abandon_status(d);
    modern_hd_download_start(&d->files, pictures, preset, false);
    d->seen_download = MODERN_HD_JOB_RUNNING;
    d->seen_preset = -1;
}

/* The button of one row: download, cancel, or delete at the second press. */
static void hd_press(HdDialog* d, int part, bool again)
{
    int preset = part < MODERN_HD_PRESETS ? part : -1;
    bool pictures = preset < 0, running = hd_row_running(d, part);
    if (!running && !hd_row_deletes(d, part)) {
        hd_want(d, part, true);
        hd_receive(d, pictures, pictures ? hd_no_size(d) : preset);
    } else if (!running && !again) {
        d->confirm = part;
        d->confirm_until = SDL_GetTicks() + 6000;
    } else {
        hd_abandon_status(d);
        modern_hd_download_stop();
        hd_want(d, part, false);
        d->seen_download = MODERN_HD_JOB_OFF;
        d->seen_preset = -1;
        d->task = running ? modern_hd_cancel_start(&d->files, pictures, preset) : modern_hd_remove_start(&d->files, pictures, preset);
        d->task_removes = d->task != NULL;
    }
}

static bool hd_finished(const HdDialog* d)
{
    return d->screen == HD_PROGRESS && (d->map_job || d->media_job)
        && (!d->map_job || d->maps == MODERN_HD_JOB_DONE)
        && (!d->media_job || modern_hd_download_poll()->state == MODERN_HD_JOB_DONE);
}

typedef struct HdCanvas {
    int w, h;
    SDL_RendererLogicalPresentation mode;
    SDL_BlendMode blend;
    SDL_Texture* target;
} HdCanvas;

static HdCanvas hd_canvas_open(void)
{
    HdCanvas old = { .target = SDL_GetRenderTarget(renderer) };
    SDL_SetRenderTarget(renderer, NULL);
    SDL_GetRenderLogicalPresentation(renderer, &old.w, &old.h, &old.mode);
    SDL_GetRenderDrawBlendMode(renderer, &old.blend);
    return old;
}

static void hd_canvas_clear(void)
{
    update_geometry();
    SDL_SetRenderLogicalPresentation(renderer, (int)canvas_w, (int)canvas_h, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    modern_map_dialog_clear_frame(renderer);
    SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_BLEND);
}

/* The only place these windows show a frame, so each one is counted once. */
static void hd_present(void)
{
    BENCH_PRESENT(BENCH_PATH_MAP, BENCH_F1_ALTERNATE(SDL_RenderPresent(renderer)));
}

static void hd_canvas_close(const HdCanvas* old)
{
    SDL_SetRenderDrawBlendMode(renderer, old->blend);
    SDL_SetRenderLogicalPresentation(renderer, old->w, old->h, old->mode);
    SDL_SetRenderTarget(renderer, old->target);
}

/* Waits for a helper outside the dialog. A longer wait says what it is for. */
static bool hd_wait(SDL_Process* process, Uint64 timeout, const char* text)
{
    Uint64 started = SDL_GetTicks();
    while (!SDL_WaitProcess(process, false, NULL)) {
        Uint64 elapsed = SDL_GetTicks() - started;
        if (elapsed >= timeout) return false;
        SDL_PumpEvents();
        SDL_Delay(5);
        if (elapsed < 300) continue;
        HdCanvas canvas = hd_canvas_open();
        hd_canvas_clear();
        draw_menu_background();
        button_label(2, text, (SDL_FRect) { 0, canvas_h / 2 - 40, canvas_w, 80 }, true, MENU_IVORY);
        tig_video_apply_gamma(renderer);
        hd_present();
        hd_canvas_close(&canvas);
    }
    return true;
}

/* Runs the dialog. False means the player closed the window. */
static bool hd_dialog(HdDialog* d, const char* executable)
{
    SDL_Scancode closing_key = SDL_SCANCODE_UNKNOWN;
    bool proceed = true, finished = false;
    HdCanvas canvas = hd_canvas_open();
    bool cursor_visible = SDL_CursorVisible();
    SDL_ShowCursor();
    /* Presses meant for the movies before it must not answer the question. */
    SDL_PumpEvents();
    SDL_FlushEvents(SDL_EVENT_KEY_DOWN, SDL_EVENT_MOUSE_WHEEL);
    SDL_FlushEvents(SDL_EVENT_GAMEPAD_BUTTON_DOWN, SDL_EVENT_GAMEPAD_BUTTON_UP);
    modern_pad_barrier(&gamepad);
    pad_cursor_mode = false; /* The pad moves a focus here, there is no pad pointer. */
    while (!finished) {
        hd_poll(d);
        if (hd_finished(d)) break;
        hd_canvas_clear();
        hd_draw(d);
        if (!hd_available(d, d->selected)) hd_move(d, 1);
        tig_video_apply_gamma(renderer);
        hd_present();
        SDL_Event event;
        HdAction choice = HD_NONE;
        modern_pad_sample(&gamepad, SDL_GetKeyboardFocus() == window);
        while (choice == HD_NONE && SDL_PollEvent(&event)) {
            if (event.type == SDL_EVENT_QUIT || event.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED) {
                proceed = false;
                finished = true;
                break;
            }
            if (event.type == SDL_EVENT_WINDOW_FOCUS_LOST) {
                d->pressed = HD_NONE;
                closing_key = SDL_SCANCODE_UNKNOWN;
            }
            if (modern_pad_event(&gamepad, &event)) {
                Uint32 pressed = gamepad.pressed;
                modern_pad_clear_edges(&gamepad);
                if (pressed & PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_UP)) hd_move(d, -1);
                if (pressed & PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_DOWN)) hd_move(d, 1);
                if (d->selected == HD_MOVIES && (pressed & PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_LEFT))) hd_change_preset(d, -1);
                if (d->selected == HD_MOVIES && (pressed & PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_RIGHT))) hd_change_preset(d, 1);
                if (pressed & PAD_BUTTON(modern_pad_back(&gamepad)))
                    choice = HD_PLAY;
                else if (pressed & PAD_BUTTON(modern_pad_confirm(&gamepad)))
                    choice = d->selected;
            }
            if (event.type == SDL_EVENT_KEY_DOWN && !event.key.repeat) {
                switch (event.key.scancode) {
                case SDL_SCANCODE_UP:
                    hd_move(d, -1);
                    break;
                case SDL_SCANCODE_DOWN:
                    hd_move(d, 1);
                    break;
                case SDL_SCANCODE_TAB:
                    hd_move(d, event.key.mod & SDL_KMOD_SHIFT ? -1 : 1);
                    break;
                case SDL_SCANCODE_LEFT:
                    if (d->selected == HD_MOVIES) hd_change_preset(d, -1);
                    break;
                case SDL_SCANCODE_RIGHT:
                    if (d->selected == HD_MOVIES) hd_change_preset(d, 1);
                    break;
                case SDL_SCANCODE_SPACE:
                case SDL_SCANCODE_ESCAPE:
                case SDL_SCANCODE_KP_ENTER:
                case SDL_SCANCODE_RETURN: closing_key = event.key.scancode; break;
                default: break;
                }
            }
            if (event.type == SDL_EVENT_KEY_UP && closing_key != SDL_SCANCODE_UNKNOWN && event.key.scancode == closing_key) {
                choice = closing_key == SDL_SCANCODE_ESCAPE ? HD_PLAY : d->selected;
                closing_key = SDL_SCANCODE_UNKNOWN;
            }
            float x, y;
            if (event.type == SDL_EVENT_MOUSE_MOTION) {
                SDL_RenderCoordinatesFromWindow(renderer, event.motion.x, event.motion.y, &x, &y);
                HdAction hit = hd_hit(d, x, y);
                if (hit == HD_LESS || hit == HD_MORE) hit = HD_MOVIES;
                if (hit != HD_NONE) d->selected = hit;
            }
            if ((event.type == SDL_EVENT_MOUSE_BUTTON_DOWN || event.type == SDL_EVENT_MOUSE_BUTTON_UP)
                && event.button.button == SDL_BUTTON_LEFT) {
                SDL_RenderCoordinatesFromWindow(renderer, event.button.x, event.button.y, &x, &y);
                HdAction hit = hd_hit(d, x, y);
                if (event.type == SDL_EVENT_MOUSE_BUTTON_DOWN)
                    d->pressed = hit;
                else {
                    if (d->pressed == hit) choice = hit;
                    d->pressed = HD_NONE;
                }
            }
        }
        if (finished) break;
        if (choice != HD_NONE) {
            HdScreen before = d->screen;
            finished = hd_choose(d, choice, executable);
            if (d->screen != before) modern_pad_barrier(&gamepad);
            continue;
        }
        SDL_Delay(33);
    }
    hd_maps_stop(d);
    hd_abandon_status(d);
    if (d->task) {
        /* A removal finishes by itself if the game is closing; otherwise the
         * other downloads wait for it. */
        int code = 0;
        if (proceed && hd_wait(d->task, 60000, tr("Suppression…", "Deleting…"))) {
            SDL_WaitProcess(d->task, false, &code);
            if (d->refusing && code != 0) modern_hd_forget();
            hd_resume_others(d);
        }
        SDL_DestroyProcess(d->task);
        d->task = NULL;
    }
    modern_pad_barrier(&gamepad);
    if (!cursor_visible) SDL_HideCursor();
    hd_canvas_close(&canvas);
    return proceed;
}

static bool hd_status_wait(bool refresh, Uint64 timeout, ModernHdFiles* files)
{
    SDL_Process* process = modern_hd_status_start(refresh);
    SDL_zerop(files);
    if (!process) return false;
    if (!hd_wait(process, timeout, tr("Vérification…", "Checking…"))) {
        SDL_KillProcess(process, true);
        SDL_WaitProcess(process, true, NULL);
        SDL_DestroyProcess(process);
        return false;
    }
    return modern_hd_status_finish(process, files);
}

static bool hd_plays_movies(void)
{
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    return true;
#else
    return false;
#endif
}

static bool hd_movies_supported(void)
{
    return hd_plays_movies() && modern_visual_improvements_enabled();
}

static int hd_screen_preset(void)
{
    int w = 0, h = 0;
    SDL_Texture* target = SDL_GetRenderTarget(renderer);
    SDL_SetRenderTarget(renderer, NULL);
    SDL_GetRenderOutputSize(renderer, &w, &h);
    SDL_SetRenderTarget(renderer, target);
    return modern_hd_preset_for(w, h);
}

/* Goes on with what was agreed to earlier. True when it has to be asked about again. */
static bool hd_continue(HdDialog* d, int size)
{
    ModernHdFiles *files = &d->files, fresh;
    Uint64 pictures = 0, movies = 0;
    for (int i = 0; i < MODERN_HD_PICTURES; i++)
        pictures += files->pictures[i].wanted ? files->pictures[i].needed : 0;
    for (int i = 0; size >= 0 && i < MODERN_HD_PRESETS; i++)
        movies += files->presets[i].wanted ? files->presets[i].needed : 0;
    if (!modern_hd_space_missing(files, pictures + movies)) {
        modern_hd_download_start(NULL, false, hd_no_size(d), false);
        return false;
    }
    if (skip_hd_offer) {
        /* Nothing is asked any more, but the light pictures need not wait for the movies. */
        if (pictures && !modern_hd_space_missing(files, pictures)) modern_hd_download_start(NULL, false, MODERN_HD_NO_MOVIES, false);
        return false;
    }
    /* It stopped fitting, so ask again and show how much is missing. */
    if (hd_status_wait(true, 6000, &fresh) && fresh.source == MODERN_HD_SOURCE_READY) {
        *files = fresh;
        modern_hd_drop_unreachable(files);
    }
    d->movies_offered = d->take_movies = size >= 0 && files->presets[size].files;
    if (d->movies_offered) d->preset = size;
    d->pictures_offered = true;
    return hd_offer_need(d, d->take_movies) > 0;
}

/* Offered while something is missing that suits the screen. Once anything is
 * installed, each screen size and the pictures are mentioned a single time. */
static bool hd_offer_media(HdDialog* d)
{
    enum { PICTURES_OFFERED = 1 << MODERN_HD_PRESETS };
    ModernHdFiles* files = &d->files;
    int screen = d->suggested, size = -1;
    /* After a refusal nothing is asked, so nothing is started either. */
    if (skip_hd_offer && !modern_hd_agreed()) return false;
    if (!hd_status_wait(false, 3000, files)) return d->blocked = modern_hd_helper_blocked() && !skip_hd_offer;
    if (files->source == MODERN_HD_SOURCE_NONE) return false;
    /* Movies agreed to earlier wait until they are switched on again. */
    for (int i = MODERN_HD_PRESETS - 1; d->movies_supported && i >= 0; i--) {
        if (files->presets[i].wanted && (size < 0 || i == screen)) size = i;
    }
    ModernHdPreset pictures = modern_hd_pictures(files);
    if (size >= 0 || pictures.wanted) return hd_continue(d, size);
    bool installed = modern_hd_any_installed(files) || modern_hd_preset_ready(&pictures);
    bool ask_movies = d->movies_supported && (!installed || !(hd_presets_offered & 1 << screen));
    bool ask_pictures = !installed || !(hd_presets_offered & PICTURES_OFFERED);
    if (skip_hd_offer || (!ask_movies && !ask_pictures)) return false;
    if (!hd_status_wait(true, 6000, files) || files->source != MODERN_HD_SOURCE_READY) return false;
    modern_hd_drop_unreachable(files);
    /* Each is asked about once, even when there is nothing to offer, but not
     * while its list could not be reached. */
    int asked = hd_presets_offered | (ask_movies && !hd_unreached(files->presets[screen].source) ? 1 << screen : 0);
    bool reached = true;
    for (int i = 0; i < MODERN_HD_PICTURES; i++)
        reached = reached && !hd_unreached(files->pictures[i].source);
    if (ask_pictures && reached) asked |= PICTURES_OFFERED;
    if (asked != hd_presets_offered) {
        hd_presets_offered = asked;
        save_settings();
    }
    if (ask_movies && !modern_hd_screen_covered(files, screen)) {
        /* If this size is not published, the next larger one suits best. */
        if (!files->presets[screen].files && (d->preset = hd_next_preset(d, 1)) < 0) {
            d->preset = screen;
            d->preset = hd_next_preset(d, -1);
        }
        d->movies_offered = d->preset >= 0 && files->presets[d->preset].needed;
        if (!d->movies_offered) d->preset = screen;
        d->suggested = d->preset;
    }
    d->take_movies = d->movies_offered;
    d->pictures_offered = ask_pictures;
    return hd_offer_need(d, d->take_movies) > 0;
}

static HdDialog* hd_dialog_new(bool manual)
{
    HdDialog* d = &hd_dialog_state;
    *d = (HdDialog) { .manual = manual, .screen = manual ? HD_PAGE : HD_OFFER, .selected = HD_PLAY, .confirm = -1 };
    d->suggested = d->preset = hd_screen_preset();
    d->movies_supported = hd_movies_supported();
    d->seen_download = modern_hd_download_poll()->state;
    d->seen_preset = modern_hd_download_poll()->preset;
    return d;
}

static HdDialog* hd_page(void)
{
    return hd_dialog_state.screen == HD_PAGE ? &hd_dialog_state : NULL;
}

static bool hd_part_obtainable(const ModernHdPreset* part)
{
    return part->files && part->needed && part->source >= MODERN_HD_SOURCE_CACHED;
}

/* What "Download all" takes: the pictures, and one size of the movies. That is the size agreed to
 * earlier, else the shown one unless another is there already. Returns the bytes to receive. */
static Uint64 hd_all_need(const HdDialog* d, bool* pictures, int* preset)
{
    int size = d->preset;
    for (int i = 0; !d->files.presets[d->preset].wanted && i < MODERN_HD_PRESETS; i++)
        if (d->files.presets[i].wanted) size = i;
    ModernHdPreset images = hd_part(d, MODERN_HD_PRESETS), movies = hd_part(d, size);
    *pictures = hd_part_obtainable(&images) && !hd_row_running(d, MODERN_HD_PRESETS);
    *preset = hd_no_size(d);
    if (hd_plays_movies() && hd_part_obtainable(&movies) && !hd_row_running(d, size)
        && (movies.wanted || movies.removable || !modern_hd_any_installed(&d->files)))
        *preset = size;
    return (*pictures ? images.needed : 0) + (*preset >= 0 ? movies.needed : 0);
}

static bool hd_picture_source_busy(const HdDialog* d)
{
    for (int i = 0; i < MODERN_HD_PICTURES; i++)
        if (d->files.pictures[i].source == MODERN_HD_SOURCE_BUSY) return true;
    return false;
}

static void hd_page_all_row(const HdDialog* d, GraphicsHdRow* out)
{
    char size[32], other[32];
    bool pictures;
    int preset;
    const ModernHdDownload* download = modern_hd_download_poll();
    ModernHdPreset images = hd_part(d, MODERN_HD_PRESETS), movies = hd_part(d, d->preset);
    Uint64 need = d->files.known ? hd_all_need(d, &pictures, &preset) : 0, missing = hd_need_missing(d, need, -1);
    bool improved = modern_visual_improvements_enabled(), removing = d->task && d->task_removes;
    bool listed = images.files || images.removable, offline = images.needed && images.source == MODERN_HD_SOURCE_OFFLINE;
    bool busy = d->files.source == MODERN_HD_SOURCE_BUSY || hd_picture_source_busy(d) || (hd_plays_movies() && movies.source == MODERN_HD_SOURCE_BUSY);
    for (int i = 0; hd_plays_movies() && i < MODERN_HD_PRESETS; i++)
        listed = listed || d->files.presets[i].files || d->files.presets[i].removable;
    offline = offline || (hd_plays_movies() && movies.needed && movies.source == MODERN_HD_SOURCE_OFFLINE);
    out->row = (GraphicsRow) {
        .action = GRAPHICS_HD_ALL_ACTION,
        .label = tr("Textures HD", "HD textures"),
        .available = need && !missing && improved && !removing,
    };
    SDL_strlcpy(out->value, tr("Tout télécharger", "Download all"), sizeof(out->value));
    char* text = out->help;
    const size_t capacity = sizeof(out->help);
    if (d->remove_code)
        SDL_snprintf(text, capacity, "%s%s%s", tr("La suppression n’a pas pu se terminer.", "The files could not be deleted."),
            d->remove_code == MODERN_HD_DISK_FULL ? " " : "", d->remove_code == MODERN_HD_DISK_FULL ? hd_failure(d->remove_code) : "");
    else if (modern_hd_helper_blocked())
        SDL_strlcpy(text, hd_blocked_text(), capacity);
    else if (removing)
        SDL_strlcpy(text, tr("Suppression…", "Deleting…"), capacity);
    else if (d->no_helper)
        SDL_strlcpy(text, tr("Rien n’est encore proposé au téléchargement.", "Nothing is available for download yet."), capacity);
    else if (!d->files.known)
        SDL_strlcpy(text, d->task ? tr("Vérification…", "Checking…") : hd_space_unknown(), capacity);
    else if (download->state == MODERN_HD_JOB_FAILED && need)
        SDL_strlcpy(text, hd_failure(download->code), capacity);
    else if (need && missing)
        SDL_snprintf(text, capacity, tr("%s à télécharger. Il manque %s d’espace.", "%s to download. %s more space is needed."), hd_size(size, sizeof(size), need),
            hd_size(other, sizeof(other), missing));
    else if (need && !improved)
        SDL_strlcpy(text, tr("Activez d’abord les graphismes améliorés.", "Turn on Improved graphics first."), capacity);
    else if (need)
        SDL_snprintf(text, capacity, tr("%s à télécharger  ·  Libre : %s", "%s to download  ·  Free %s"), hd_size(size, sizeof(size), need),
            hd_size(other, sizeof(other), d->files.free_bytes));
    else if (download->state == MODERN_HD_JOB_RUNNING)
        SDL_strlcpy(text, tr("Vous pouvez jouer pendant le téléchargement.", "You can play during the download."), capacity);
    else if (busy)
        SDL_strlcpy(text, tr("Forte demande, réessayez plus tard", "High demand, try again later"), capacity);
    else if (offline || (!listed && d->files.source != MODERN_HD_SOURCE_NONE))
        SDL_strlcpy(text, tr("Pas de connexion", "No connection"), capacity);
    else if (!listed)
        SDL_strlcpy(text, tr("Rien n’est encore proposé au téléchargement.", "Nothing is available for download yet."), capacity);
    else
        SDL_snprintf(text, capacity, tr("Tout est installé  ·  Libre : %s", "Everything is installed  ·  Free %s"), hd_size(size, sizeof(size), d->files.free_bytes));
    if (busy && out->row.available && !SDL_strstr(text, tr("Forte demande, réessayez plus tard", "High demand, try again later"))) {
        SDL_strlcat(text, "  ·  ", capacity);
        SDL_strlcat(text, tr("Forte demande, réessayez plus tard", "High demand, try again later"), capacity);
    }
}

/* The pictures, or the movies in one size. */
static void hd_page_part_row(const HdDialog* d, int i, GraphicsHdRow* out)
{
    char size[32], space[128];
    bool pictures = i == MODERN_HD_PRESETS;
    const ModernHdDownload* download = modern_hd_download_poll();
    ModernHdPreset part = hd_part(d, i);
    bool removing = d->task && d->task_removes, ready = modern_hd_preset_ready(&part);
    bool busy = pictures ? hd_picture_source_busy(d) : part.source == MODERN_HD_SOURCE_BUSY;
    const char* about = pictures ? tr("Portraits, illustrations de l’histoire", "Portraits, story slides")
        : i == d->suggested      ? tr("Convient à cet écran", "Suits this screen")
                                 : "";
    char state[160] = "";
    bool available = false;
    SDL_strlcpy(out->value, tr("Télécharger", "Download"), sizeof(out->value));
    if (hd_row_running(d, i)) {
        bool now = pictures ? download->pictures : download->preset == i;
        SDL_snprintf(out->value, sizeof(out->value), tr("Annuler : %d %%", "Cancel %d%%"),
            now && download->total ? (int)((double)download->done * 100 / (double)download->total) : 0);
        SDL_strlcpy(state, tr("Téléchargement en arrière-plan", "Downloading in the background"), sizeof(state));
        available = !removing;
    } else if (hd_row_deletes(d, i)) {
        available = !removing;
        out->row.warning = d->confirm == i;
        SDL_strlcpy(out->value, d->confirm == i ? tr("Supprimer ?", "Delete?") : tr("Supprimer", "Delete"), sizeof(out->value));
        hd_size(size, sizeof(size), part.removable);
        if (d->confirm == i) {
            SDL_snprintf(state, sizeof(state), tr("Appuyez encore pour supprimer %s.", "Press again to delete %s."), size);
            about = "";
        } else if (busy)
            SDL_strlcpy(state, tr("Forte demande, réessayez plus tard", "High demand, try again later"), sizeof(state));
        else
            SDL_snprintf(state, sizeof(state), ready ? tr("Installé : %s", "Installed, %s") : tr("Incomplet : %s", "Incomplete, %s"), size);
    } else if (ready && !busy) /* The player's own files are left alone. */
        SDL_strlcpy(state, tr("Installé", "Installed"), sizeof(state));
    else if (!d->files.known)
        SDL_strlcpy(state, d->task ? tr("Vérification…", "Checking…") : tr("Non installé", "Not installed"), sizeof(state));
    else if (part.source == MODERN_HD_SOURCE_BUSY)
        SDL_strlcpy(state, tr("Forte demande, réessayez plus tard", "High demand, try again later"), sizeof(state));
    else if (!part.files || part.source == MODERN_HD_SOURCE_NONE)
        SDL_strlcpy(state, part.source == MODERN_HD_SOURCE_OFFLINE ? tr("Pas de connexion", "No connection") : tr("Pas encore proposé", "Not available yet"), sizeof(state));
    else if (part.source == MODERN_HD_SOURCE_OFFLINE)
        SDL_strlcpy(state, tr("Pas de connexion", "No connection"), sizeof(state));
    else {
        Uint64 missing = hd_need_missing(d, part.needed, i);
        available = !missing && !removing && modern_visual_improvements_enabled();
        SDL_strlcpy(state, missing ? hd_missing(space, sizeof(space), missing) : hd_size(size, sizeof(size), part.needed), sizeof(state));
    }
    if (busy && available && !ready && !hd_row_running(d, i) && d->confirm != i
        && !SDL_strstr(state, tr("Forte demande, réessayez plus tard", "High demand, try again later"))) {
        SDL_strlcat(state, "  ·  ", sizeof(state));
        SDL_strlcat(state, tr("Forte demande, réessayez plus tard", "High demand, try again later"), sizeof(state));
    }
    SDL_snprintf(out->help, sizeof(out->help), "%s%s%s", about, *about ? "  ·  " : "", state);
    out->row.action = pictures ? GRAPHICS_HD_PICTURES_ACTION : GRAPHICS_HD_MOVIES_ACTION;
    out->row.label = pictures ? tr("Illustrations HD", "HD artwork") : tr("Vidéos HD", "HD movies");
    out->row.available = available;
}

static int hd_page_next_size(const HdDialog* d)
{
    for (int k = 1; k < MODERN_HD_PRESETS; k++) {
        int i = (d->preset + k) % MODERN_HD_PRESETS;
        if (d->files.presets[i].files || d->files.presets[i].removable) return i;
    }
    return -1;
}

static void hd_page_maps_row(const HdDialog* d, GraphicsHdRow* out)
{
    char size[32], text[160];
    Uint64 missing = hd_need_missing(d, hd_map_need(d), -1);
    out->row = (GraphicsRow) {
        .action = GRAPHICS_HD_MAPS_ACTION,
        .label = tr("Cartes HD", "HD maps"),
        .available = d->maps_ready || (modern_visual_improvements_enabled() && d->files.known && !missing && !(d->task && d->task_removes)),
    };
    if (d->maps_ready) {
        SDL_snprintf(out->help, sizeof(out->help), d->files.known ? tr("Prêtes : %s", "Ready, %s") : tr("Prêtes", "Ready"),
            hd_size(size, sizeof(size), d->files.map_bytes));
        return;
    }
    SDL_strlcpy(out->value, tr("Créer", "Create"), sizeof(out->value));
    if (!d->files.known)
        SDL_strlcpy(out->help, d->task ? tr("Vérification…", "Checking…") : hd_space_unknown(), sizeof(out->help));
    else if (missing)
        SDL_strlcpy(out->help, hd_missing(text, sizeof(text), missing), sizeof(out->help));
    else if (d->map_job)
        SDL_strlcpy(out->help, tr("Génération interrompue ; reprise possible ici.", "Generation stopped; you can resume here."), sizeof(out->help));
    else
        SDL_snprintf(out->help, sizeof(out->help), "%s  ·  %s", tr("Créées sur cet ordinateur, 5 à 10 min", "Created on this computer, 5 to 10 min"),
            hd_size(size, sizeof(size), hd_map_need(d)));
}

/* A line must not begin with the separating dot, nor part a number from its unit. */
static void hd_keep_together(char* text, size_t capacity)
{
    static const char space[] = "\xC2\xA0";
    for (char* c = text; *c; c++) {
        bool number = c > text && c[-1] >= '0' && c[-1] <= '9';
        bool dot = SDL_strncmp(c + strspn(c, " "), "\xC2\xB7", 2) == 0;
        /* Of the two spaces after a dot the first ends the line, so the next one begins flush. */
        bool after = c > text + 1 && SDL_strncmp(c - 2, "\xC2\xB7 ", 3) == 0 && c[1] == ' ';
        if (*c != ' ' || !(number || dot || after) || SDL_strlen(text) + 2 > capacity) continue;
        SDL_memmove(c + 2, c + 1, SDL_strlen(c));
        SDL_memcpy(c++, space, 2);
    }
}

static int graphics_hd_rows(GraphicsHdRow* rows)
{
    const HdDialog* d = hd_page();
    int count = 0;
    if (!d) return 0;
    SDL_memset(rows, 0, sizeof(*rows) * GRAPHICS_HD_ROWS);
    hd_page_all_row(d, &rows[count++]);
#ifdef ARC_HD_SLICE
    /* World textures have no source to download from yet, so only an installed pack is named. */
    if (modern_visual_improvements_enabled() && !tig_video_hd_pending()
        && (tig_video_publication().hd || tig_video_publication().reason != HD_PACK)) {
        const char* status = graphics_status();
        GraphicsHdRow* world = &rows[count++];
        world->row = (GraphicsRow) { .action = GRAPHICS_HD_WORLD_ACTION, .label = tr("Monde HD", "HD world"), .available = true };
        SDL_strlcpy(world->help, *status ? status : tr("Installé", "Installed"), sizeof(world->help));
    }
#endif
    hd_page_part_row(d, MODERN_HD_PRESETS, &rows[count++]);
    if (hd_plays_movies()) {
        GraphicsHdRow* movies = &rows[count++];
        hd_page_part_row(d, d->preset, movies);
        movies->row.size = modern_hd_preset_name(d->preset);
        movies->row.size_action = GRAPHICS_HD_SIZE_ACTION;
        movies->row.size_available = hd_page_next_size(d) >= 0;
    }
    hd_page_maps_row(d, &rows[count++]);
    for (int i = 0; i < count; i++) {
        hd_keep_together(rows[i].help, sizeof(rows[i].help));
        rows[i].row.help = rows[i].help;
        rows[i].row.value = rows[i].value;
    }
    return count;
}

static void hd_page_make_maps(HdDialog* d)
{
    char* executable = modern_maps_executable(NULL);
    hd_abandon_status(d);
    d->screen = HD_PROGRESS;
    d->selected = HD_PLAY;
    d->media_job = false;
    hd_maps_start(d, executable);
    bool proceed = hd_dialog(d, executable);
    SDL_free(executable);
    map_cache_clear();
    d->screen = HD_PAGE;
    hd_refresh(d);
    pressed_action = -1;
    click_captured = false;
    button_count = 0;
    if (!proceed) {
        SDL_Event quit = { .type = SDL_EVENT_QUIT };
        SDL_PushEvent(&quit);
    }
}

static void hd_page_choose(HdDialog* d, int action)
{
    GraphicsHdRow rows[GRAPHICS_HD_ROWS];
    int confirm = d->confirm, count = graphics_hd_rows(rows);
    bool available = false;
    /* The state can have changed since the button was drawn. */
    for (int i = 0; i < count; i++)
        available = available || (rows[i].row.action == action && rows[i].row.available) || (rows[i].row.size_action == action && rows[i].row.size_available);
    d->confirm = -1;
    if (!available) return;
    d->remove_code = 0;
    if (action == GRAPHICS_HD_SIZE_ACTION) {
        d->preset = hd_page_next_size(d);
        d->preset_chosen = true;
        return;
    }
    if (action == GRAPHICS_HD_MAPS_ACTION) {
        if (!d->maps_ready) hd_page_make_maps(d);
        return;
    }
    int part = action == GRAPHICS_HD_PICTURES_ACTION ? MODERN_HD_PRESETS : d->preset;
    bool again = confirm == part;
    if (action != GRAPHICS_HD_ALL_ACTION) {
        hd_press(d, part, again);
        return;
    }
    bool pictures;
    int preset;
    hd_all_need(d, &pictures, &preset);
    if (pictures) hd_want(d, MODERN_HD_PRESETS, true);
    if (preset >= 0) hd_want(d, preset, true);
    hd_receive(d, pictures, preset);
}

static bool graphics_hd_action(int type, int action)
{
    if (action < GRAPHICS_HD_ALL_ACTION || action > GRAPHICS_HD_MAPS_ACTION) return false;
    HdDialog* d = hd_page();
    if (d && type == MM_WINDOW_OPTIONS && options_tab < 0 && graphics_page == 1 && !modern_graphics.deadline) hd_page_choose(d, action);
    return true;
}

/* New pictures replace what is already in memory, also when they arrive during the game. */
static void hd_watch_pictures(bool removed)
{
    static Uint64 next;
    if (!removed && SDL_GetTicks() < next) return;
    next = SDL_GetTicks() + 1000;
    if (modern_hd_pictures_arrived() || removed) refresh_media_portraits();
}

/* Every frame of the menus and the game. A removal goes on after the page is left. */
static void graphics_hd_tick(bool shown)
{
    static bool was_shown;
    HdDialog* d = hd_page();
    if (shown && !was_shown && !(d && (d->task || d->resume))) {
        d = hd_dialog_new(true);
        d->maps_ready = modern_maps_cached_ready() || modern_maps_ready();
        d->retry_at = SDL_GetTicks() + 3000;
        d->ask_source = true;
        d->task = modern_hd_status_start(false);
        d->no_helper = !d->task && !modern_hd_helper_blocked();
        hd_choose_size(d);
    }
    if (!shown && was_shown && d) {
        if (!d->resume) hd_abandon_status(d);
        d->confirm = -1;
    }
    was_shown = shown;
    if (d && SDL_GetTicks() >= d->confirm_until) d->confirm = -1;
    if (d && (shown || d->task || d->resume)) {
        bool removing = d->task_removes && d->task;
        d->movies_supported = hd_movies_supported();
        hd_poll(d);
        if (removing && !d->task_removes) hd_watch_pictures(true);
    }
    hd_watch_pictures(false);
}

static void graphics_hd_exit(void)
{
    HdDialog* d = hd_page();
    if (d) {
        hd_abandon_status(d);
        SDL_DestroyProcess(d->task); /* a removal finishes by itself */
        d->task = NULL;
    }
    modern_hd_download_stop();
}

bool modern_ui_prepare_maps(const char* executable)
{
    modern_maps_cleanup();
    if (!enabled) return true;
    HdDialog* d = hd_dialog_new(false);
    /* An answer takes a moment and the download runs on, so this comes first. */
    if (modern_visual_improvements_enabled() && hd_offer_media(d)) {
        d->retry_at = SDL_GetTicks() + 3000;
        if (!hd_dialog(d, executable)) return false;
    }
    if (!modern_visual_improvements_enabled() || skip_map_generation || modern_maps_cached_ready() || modern_maps_ready()) return true;
    d = hd_dialog_new(false);
    d->maps_offered = true;
    hd_status_wait(false, 3000, &d->files);
    d->retry_at = SDL_GetTicks() + 3000;
    return hd_dialog(d, executable);
}

/* Upstream per-town conversion retains its separate progress dialog. */
static void draw_local_map_dialog(bool failed, const char* status, float fraction, bool waiting,
    int clicked, SDL_FRect* choices)
{
    StartupLine lines[] = {
        { tr("Convertir en HD", "Convert to HD"), MENU_IVORY, 0 },
        { failed ? tr("La préparation n’a pas pu se terminer.", "Preparation could not be completed.") : NULL, MUTED, 12 },
        { failed ? tr("Journal : modern-ui/.map-work/generation.log", "Log: modern-ui/.map-work/generation.log") : NULL, GOLD, 4 },
        { status, MENU_IVORY, failed ? 12 : 50 },
    };
    draw_startup_panel(lines, SDL_arraysize(lines), choices, 1);
    if (!failed) map_progress_bar((SDL_FRect) { choices[0].x, lines[3].top - 36, choices[0].w, 22 }, fraction, waiting);
    confirmation_button_face(choices[0], menu_text(failed ? 4003 : 54), !pad_focus_shown(), clicked == 0);
    if (pad_focus_shown()) focus_glow(choices[0], main_menu_texture ? BRASS_MENU : BRASS_NONE);
}

static bool prepare_local_map_for(const char* executable, const ModernMap* target)
{
    if (!enabled || !target) return true;
    SDL_Scancode closing_key = SDL_SCANCODE_UNKNOWN;
    pad_cursor_mode = false;
    int selection = 0, clicked = -1;
    SDL_Process* process = NULL;
    char launch_error[256] = "";
    ModernMapProgress progress = { 0 };
    bool failed = false, running = false, proceed = true, finished = false;
    int old_w, old_h, exit_code = 0;
    SDL_RendererLogicalPresentation old_mode;
    SDL_BlendMode old_blend;
    SDL_Texture* old_target = SDL_GetRenderTarget(renderer);
    SDL_SetRenderTarget(renderer, NULL);
    SDL_GetRenderLogicalPresentation(renderer, &old_w, &old_h, &old_mode);
    SDL_GetRenderDrawBlendMode(renderer, &old_blend);
    bool cursor_visible = SDL_CursorVisible();
    SDL_ShowCursor();
    modern_pad_barrier(&gamepad);
    while (!finished) {
        if (!process && !failed) {
            process = modern_map_start_local(executable, gamelib_current_module_name_get(), target->townmap);
            if (!process) SDL_strlcpy(launch_error, SDL_GetError(), sizeof(launch_error));
            running = process != NULL;
            failed = !running;
        }
        if (running) {
            modern_maps_progress(&progress);
            if (progress.stage != 1) SDL_zero(progress);
            if (SDL_WaitProcess(process, false, &exit_code)) {
                running = false;
                modern_maps_progress(&progress);
                map_cache_clear();
                failed = exit_code != 0 || !map_cache_prepare(target);
                if (!failed) break;
            }
        }
        update_geometry();
        SDL_SetRenderLogicalPresentation(renderer, (int)canvas_w, (int)canvas_h, SDL_LOGICAL_PRESENTATION_LETTERBOX);
        SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_BLEND);
        float fraction = progress.total ? SDL_clamp((float)progress.done / progress.total, 0, 1) : 0;
        char status[160];
        if (failed && !process)
            SDL_snprintf(status, sizeof(status), "%s", launch_error);
        else if (failed)
            SDL_snprintf(status, sizeof(status), tr("Code d’erreur : %d (0x%08X)", "Error code: %d (0x%08X)"), exit_code, (unsigned)exit_code);
        else if (progress.total)
            SDL_snprintf(status, sizeof(status), "%d%%  —  %llu / %llu", (int)(fraction * 100), progress.done, progress.total);
        else
            SDL_strlcpy(status, tr("Vérification et préparation…", "Checking and preparing…"), sizeof(status));
        SDL_FRect choices[1];
        modern_map_dialog_clear_frame(renderer);
        draw_local_map_dialog(failed, status, fraction, !progress.total, clicked, choices);

        tig_video_apply_gamma(renderer);
        hd_present();
        int count = 1;
        SDL_Event event;
        int choice = -1;
        modern_pad_sample(&gamepad, SDL_GetKeyboardFocus() == window);
        while (SDL_PollEvent(&event)) {
            if (event.type == SDL_EVENT_QUIT || event.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED) {
                proceed = false;
                finished = true;
                break;
            }
            if (event.type == SDL_EVENT_WINDOW_FOCUS_LOST) {
                clicked = -1;
                closing_key = SDL_SCANCODE_UNKNOWN;
            }
            if (modern_pad_event(&gamepad, &event)) {
                Uint32 pressed = gamepad.pressed;
                modern_pad_clear_edges(&gamepad);
                if (pressed & PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_UP)) selection = (selection + count - 1) % count;
                if (pressed & PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_DOWN)) selection = (selection + 1) % count;
                if (pressed & PAD_BUTTON(modern_pad_back(&gamepad)))
                    choice = 0;
                else if (pressed & PAD_BUTTON(modern_pad_confirm(&gamepad)))
                    choice = selection;
            }
            if (event.type == SDL_EVENT_KEY_DOWN && !event.key.repeat) {
                switch (event.key.scancode) {
                case SDL_SCANCODE_UP:
                    selection = (selection + count - 1) % count;
                    break;
                case SDL_SCANCODE_DOWN:
                case SDL_SCANCODE_TAB:
                    selection = (selection + 1) % count;
                    break;
                case SDL_SCANCODE_ESCAPE:
                case SDL_SCANCODE_RETURN:
                    closing_key = event.key.scancode;
                    break;
                default:
                    break;
                }
            }
            if (event.type == SDL_EVENT_KEY_UP && closing_key != SDL_SCANCODE_UNKNOWN
                && event.key.scancode == closing_key) {
                choice = closing_key == SDL_SCANCODE_ESCAPE ? 0 : selection;
                closing_key = SDL_SCANCODE_UNKNOWN;
            }
            if (event.type == SDL_EVENT_MOUSE_MOTION) {
                float x, y;
                SDL_RenderCoordinatesFromWindow(renderer, event.motion.x, event.motion.y, &x, &y);
                for (int i = 0; i < count; i++)
                    if (inside(choices[i], x, y)) selection = i;
            }
            if ((event.type == SDL_EVENT_MOUSE_BUTTON_DOWN || event.type == SDL_EVENT_MOUSE_BUTTON_UP)
                && event.button.button == SDL_BUTTON_LEFT) {
                float x, y;
                SDL_RenderCoordinatesFromWindow(renderer, event.button.x, event.button.y, &x, &y);
                int hit = -1;
                for (int i = 0; i < count; i++)
                    if (inside(choices[i], x, y)) hit = i;
                if (event.type == SDL_EVENT_MOUSE_BUTTON_DOWN) {
                    clicked = hit;
                    if (hit >= 0) selection = hit;
                } else {
                    if (clicked == hit) choice = hit;
                    clicked = -1;
                }
            }
            if (choice >= 0) break;
        }
        if (finished) break;
        if (choice >= 0) break;
        SDL_Delay(33);
    }
    if (running) {
        SDL_KillProcess(process, true);
        SDL_WaitProcess(process, true, &exit_code);
    }
    if (process) {
        SDL_DestroyProcess(process);
        modern_maps_cleanup();
    }
    modern_pad_barrier(&gamepad);
    if (!cursor_visible) SDL_HideCursor();
    SDL_SetRenderDrawBlendMode(renderer, old_blend);
    SDL_SetRenderLogicalPresentation(renderer, old_w, old_h, old_mode);
    SDL_SetRenderTarget(renderer, old_target);
    return proceed;
}

static void prepare_maps_manual(const ModernMap* target)
{
    char* executable = modern_maps_executable(NULL);
    bool proceed = prepare_local_map_for(executable, target);
    SDL_free(executable);
    pressed_action = -1;
    click_captured = false;
    button_count = 0;
    if (!proceed) {
        SDL_Event quit = { 0 };
        quit.type = SDL_EVENT_QUIT;
        SDL_PushEvent(&quit);
    }
}
