#ifndef ARCANUM_UI_WMAP_UI_H_
#define ARCANUM_UI_WMAP_UI_H_

#include "game/context.h"
#include "game/timeevent.h"

bool wmap_ui_init(GameInitInfo* init_info);
void wmap_ui_exit(void);
void wmap_ui_reset(void);
bool wmap_ui_save(TigFile* stream);
bool wmap_ui_load(GameLoadInfo* load_info);
void wmap_ui_encounter_start(void);
bool wmap_ui_is_encounter(void);
void wmap_ui_encounter_end(void);
void wmap_ui_open(void);
void wmap_ui_select(int64_t obj, int spell);
void wmap_ui_close(void);
int wmap_ui_is_created(void);
void wmap_ui_scroll(int direction);
void sub_564000(int a1);
void wmap_ui_mark_townmap(int64_t obj);
bool wmap_ui_bkg_process_callback(TimeEvent* timeevent);
void wmap_ui_notify_sector_changed(int64_t pc_obj, int64_t sec);
void wmap_ui_get_current_location(int64_t* loc_ptr);

typedef struct ModernLocalMap {
    int width,height,columns,rows,count;
} ModernLocalMap;
bool modern_map_local_state(ModernLocalMap* state);
bool modern_map_local_point(int index,int* x,int* y);
typedef struct ModernMapExits ModernMapExits;
typedef enum { MAP_UNKNOWN, MAP_TOWN, MAP_EXIT } ModernMapZone;
ModernMapExits* modern_map_exits_create(void);
ModernMapZone modern_map_zone(ModernMapExits* exits,int x,int y);
bool modern_map_route_exits(ModernMapExits* exits);
typedef struct ModernMapEdge { float x,y,dx,dy; uint64_t open; } ModernMapEdge;
bool modern_map_exit_edge(ModernMapExits* exits,int* cursor,ModernMapEdge* edge);
const char* modern_map_local_note(int x,int y);
/* Absolute pixels in the active modern map, independent of pan and zoom. */
bool modern_map_point_coords(int x,int y,int* west,int* south);
bool modern_map_coords_point(int west,int south,int* x,int* y);
bool modern_map_position_coords(int* west,int* south);
void modern_map_local_mouse(int x,int y,int event,int radius);
void* modern_map_local_tile(int index);
void modern_map_local_tile_release(int index);
void modern_map_route_clear(void);
void modern_map_route_tick(void);
void modern_map_route_cancel_tracking(void);

typedef struct ModernTravelMap {
    int width,height,x,y;
} ModernTravelMap;
bool modern_map_travel_state(ModernTravelMap* state);
/* File prefix and size of the world map, or NULL without one. */
const char* modern_map_world_name(ModernTravelMap* state);
/* Off: the buffers below keep magenta where the terrain would be. */
void modern_map_world_terrain(bool draw);
void* modern_map_travel_buffer(int x,int y,int width,int height);
void modern_map_travel_mouse(int x,int y,int event);
void* modern_map_continent_buffer(int* width,int* height);
typedef struct ModernMapLabel {
    int x,y,offset_x,offset_y;
    const char* text;
    bool typed; /* By the player, not an area name. */
} ModernMapLabel;
/* Labels and markers of the world map or the open town map. */
int modern_map_travel_labels(ModernMapLabel* labels,int capacity);
void modern_world_map_log(const char* line);
typedef struct ModernMapMarker {
    int x,y;
    tig_art_id_t art_id;
    bool selectable;
    int width,height;
} ModernMapMarker;
int modern_map_travel_markers(ModernMapMarker* markers,int capacity);
int modern_map_local_markers(ModernMapMarker* markers,int capacity);

#endif /* ARCANUM_UI_WMAP_UI_H_ */
