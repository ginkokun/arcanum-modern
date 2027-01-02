/* The native bullseye for an attack on this character: the same figure and
   symbols, with every condition kept and the size of each one. */
static void modern_hit_details(int64_t viewer,int64_t target,ModernDetails* details)
{
    struct ModernHit* hit=&details->hit;
    int64_t actor=combat_input_actor();if(!actor)actor=viewer;
    int mode=intgame_mode_get();
    if(actor==target || critter_is_dead(target)
        || mode==INTGAME_MODE_SPELL || mode==INTGAME_MODE_SKILL || mode==INTGAME_MODE_ITEM)return;
    /* A click never attacks the party unless the attack is forced. */
    if(!tig_kb_get_modifier(SDL_KMOD_ALT)
        && (player_is_local_pc_obj(target) || player_is_local_pc_obj(critter_pc_leader_get(target))))return;
    int64_t weapon=item_wield_get(actor,ITEM_INV_LOC_WEAPON);
    if(!modern_weapon_usable(actor,weapon)) {
        if(details->count<20 && intgame_firearms_requirement(actor,weapon,details->lines[details->count],sizeof(details->lines[0])))
            details->count++;
        return;
    }
    SkillInvocation shot;int interference;
    hit->chance=intgame_hit_chance(actor,target,weapon,&shot,&interference);
    hit->shown=true;hit->actor=actor;hit->location=shot.hit_loc;
    hit->armor=shot.result_armor_penalty;hit->aims=intgame_weapon_aims(weapon);
    if(shot.flags & SKILL_INVOCATION_AIM) {
        hit->aim=-combat_hit_loc_penalty(shot.hit_loc);
        if(shot.skill==SKILL_FIREARMS && tech_skill_training_get(actor,TECH_SKILL_FIREARMS)>=TRAINING_EXPERT)hit->aim=2*hit->aim/3;
    }
    hit->strength=stat_level_get(actor,STAT_STRENGTH);
    hit->minimum_strength=item_weapon_min_strength(weapon,actor);
    hit->distance=(int)SDL_min(location_dist(obj_field_int64_get(actor,OBJ_F_LOCATION),obj_field_int64_get(target,OBJ_F_LOCATION)),9999);
    hit->range=!weapon?1:shot.skill==SKILL_THROWING?item_throwing_distance(weapon,actor):item_weapon_range(weapon,actor);
    /* Heavy cover refuses the attack as an obstacle does, whatever the roll could be. With Shift nobody
     * walks up during turns, so out of reach there is no blow either. Nothing refuses a grenade. */
    bool stays=tig_kb_get_modifier(SDL_KMOD_SHIFT) && combat_turn_based_is_active();
    if(hit->aims && (stays || hit->distance<=hit->range) && !attack_in_range(actor,target))hit->chance=0;
    hit->clear_distance=stat_level_get(actor,STAT_PERCEPTION)/2;
    hit->dark_sight=critter_has_dark_sight(actor);
    hit->injuries=obj_field_int32_get(actor,OBJ_F_CRITTER_FLAGS) & (OCF_BLINDED|OCF_CRIPPLED_ARMS_ONE|OCF_CRIPPLED_ARMS_BOTH);
    hit->magic_weapon=item_magic_tech_complexity(weapon)>0;
    hit->interference=weapon?sub_461620(weapon,actor,target):0;
    /* Zero means that the condition alone rules out a hit, or costs nothing more. */
    const int amounts[MODERN_HIT_COUNT]={shot.strength_penalty,0,shot.distance_penalty,shot.cover_penalty,
        shot.light_penalty,shot.injury_penalty,0,interference};
    for(int kind=0;kind<MODERN_HIT_COUNT;kind++)if(shot.flags & intgame_penalty_flags[kind]) {
        hit->penalties[hit->count].kind=kind;
        hit->penalties[hit->count].icon=intgame_penalty_icons[kind];
        hit->penalties[hit->count++].amount=SDL_max(0,amounts[kind]);
    }
}
