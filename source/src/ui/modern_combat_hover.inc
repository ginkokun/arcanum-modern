/* Inspection works for anyone, whoever's turn it is, but an opponent an attack
   click would hit comes first. Never execute examine scripts from this polling
   path or change the attack target. */
static const ModernDetails* modern_combat_hover_details(int64_t viewer)
{
    static ModernDetails details;
    static int64_t previous_object,previous_viewer;
    static Uint64 refreshed;
    TigMouseState mouse;
    if(modern_details_capture || map_is_clearing_objects() || intgame_mode_get()==INTGAME_MODE_DIALOG) {
        modern_hover_hold(OBJ_HANDLE_NULL);
        previous_object=OBJ_HANDLE_NULL;
        return NULL;
    }
    /* An opponent pointed at in the initiative bar, or locked with the controller, is the
     * subject, not the world behind it. */
    TargetDescriptor target={.obj=modern_combat_subject(),.is_loc=false};
    if((!target.obj && (tig_mouse_get_state(&mouse)!=TIG_OK || !sub_5518C0(mouse.x,mouse.y)
            || !intgame_combat_pick(mouse.x,mouse.y,&target,TGT_OBJECT | TGT_OBJ_NO_T_WALL)))
        || target.is_loc || !target.obj || !obj_handle_is_valid(target.obj))target.obj=OBJ_HANDLE_NULL;
    int64_t object=target.obj;
    bool critter=object && obj_type_is_critter(obj_field_int32_get(object,OBJ_F_TYPE));
    /* Scenery on the way to the panel does not replace the character described there. */
    int64_t held=modern_hover_hold(critter?object:OBJ_HANDLE_NULL);
    if(!held) {
        previous_object=OBJ_HANDLE_NULL;
        /* Keep script-provided descriptions of items and scenery, but never
           show a cached description belonging to a different hovered object. */
        return object && !critter && object==modern_hover_object && modern_hover_snapshot.count?&modern_hover_snapshot:NULL;
    }
    object=held;
    Uint64 now=SDL_GetTicks();
    if(object!=previous_object || viewer!=previous_viewer || now-refreshed>=100) {
        details=(ModernDetails){.icon=-1,.portrait=-1};
        char name[MAX_STRING];object_examine_display(object,viewer,name,sizeof(name));
        snprintf(details.title,sizeof(details.title),"%s",name);
        bool passthrough=modern_details_passthrough;
        modern_details_capture=&details;modern_details_passthrough=false;
        intgame_examine_critter(viewer,object,name);
        modern_details_capture=NULL;modern_details_passthrough=passthrough;
        if(modern_combat_panel())modern_hit_details(viewer,object,&details);
        previous_object=object;previous_viewer=viewer;refreshed=now;
    }
    return details.count?&details:NULL;
}
