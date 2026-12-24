/* ARCANUM_CHECK_BALANCE=MODE check-text-size SANDBOX . --party-fixture
 * Use roundtrip with an existing slot in place of --party-fixture.
 * The caller requires the .map-export-sandbox marker. */
#include "game/modern_world_updates.h"
#include "game/modern_autosave.h"
#include "game/modern_combat_ai.h"
#include "game/proto.h"
#include "game/script.h"

static int balance_proto(int64_t obj)
{
    return obj ? sub_407100(obj, OBJ_F_PROTOTYPE_HANDLE).d.a : 0;
}

typedef struct BalanceMember {
    int proto, weapon, skill, count, ammo;
} BalanceMember;

static int balance_snapshot(BalanceMember* state)
{
    int64_t allies[32] = { player_get_local_pc_obj() };
    int n = modern_followers_get(allies+1,31)+1;
    assert(n > 0 && n < 32);
    for (int i=0;i<n;i++) {
        int64_t actor=allies[i];
        state[i]=(BalanceMember){balance_proto(actor),balance_proto(item_wield_get(actor,ITEM_INV_LOC_WEAPON)),
            tech_skill_level(actor,TECH_SKILL_FIREARMS),obj_field_int32_get(actor,OBJ_F_CRITTER_INVENTORY_NUM),
            item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET)};
    }
    return n;
}

static int balance_audit(bool exercise)
{
    int64_t o,actors[500];
    int it, count=0, guns=0, blocked=0;
    if(obj_inst_first(&o,&it))do{
        if(obj_field_int32_get(o,OBJ_F_TYPE)!=OBJ_TYPE_NPC)continue;
        count++;
        int64_t w=item_wield_get(o,ITEM_INV_LOC_WEAPON);
        if(!w || item_weapon_skill(w)!=SKILL_FIREARMS) continue;
        guns++;
        int level=tech_skill_level(o,TECH_SKILL_FIREARMS);
        int minimum=modern_firearms_minimum(w);
        assert(modern_weapon_usable(o,w)==(level>=minimum));

        if(level<minimum && !critter_is_dead(o) && !critter_pc_leader_get(o)) {
            assert(blocked<500);
            actors[blocked++]=o;
        }
    }while(obj_inst_next(&o,&it));
    printf("audit %d %d %d\n",count,guns,blocked);
    if(exercise)for(int i=0;i<blocked;i++){
        int64_t actor=actors[i], old=item_wield_get(actor,ITEM_INV_LOC_WEAPON);
        assert(!anim_goal_attack(actor,player_get_local_pc_obj()));
        assert(item_wield_get(actor,ITEM_INV_LOC_WEAPON)==old);
        item_wield_best(actor,ITEM_INV_LOC_WEAPON,player_get_local_pc_obj());
        int64_t current=item_wield_get(actor,ITEM_INV_LOC_WEAPON),owner=0;
        printf("fallback %d %d %d\n",balance_proto(actor),balance_proto(old),balance_proto(current));
        assert(item_parent(old,&owner)&&owner==actor);
        assert(modern_weapon_usable(actor,current));
    }
    return blocked;
}

static int64_t balance_give(int64_t actor,int id)
{
    int64_t item;
    assert(object_create(sub_4685A0(id),obj_field_int64_get(actor,OBJ_F_LOCATION),&item));
    if(id==BP_BULLET)obj_field_int32_set(item,OBJ_F_AMMO_QUANTITY,40);
    assert(item_transfer(item,actor));
    item_flags_set(item,OIF_IDENTIFIED);
    return item;
}

static void balance_trial(const char* mode)
{
    expert_checked=true;expert_invite=false;
    bool ally=strstr(mode,"ally")!=NULL, automatic=strstr(mode,"-ai")!=NULL||!strncmp(mode,"ai",2);
    bool expert=strstr(mode,"expert")!=NULL, realtime=strstr(mode,"rt-")!=NULL;
    bool dagger=strstr(mode,"dagger")!=NULL;
    int64_t pc=player_get_local_pc_obj(),members[8],enemy;
    assert(modern_followers_get(members,8)==1);
    int64_t loc=obj_field_int64_get(pc,OBJ_F_LOCATION);
    assert(object_create(sub_4685A0(BP_BASIC_MALE_NPC),location_make(LOCATION_GET_X(loc)+4,LOCATION_GET_Y(loc)),&enemy));
    if (!strcmp(mode,"weapons")) {
        static const int expected[][5] = {
            // Description, minimum skill, low, high, apprentice AP.
            {BP_REVOLVER,0,3,10,4}, {BP_FLINTLOCK_PISTOL,0,4,12,5},
            {BP_FINE_REVOLVER,12,0,0,3}, {BP_QUALITY_REVOLVER,12,0,0,3},
            {BP_RIFLE,12,6,19,4}, {BP_HUNTING_RIFLE,12,7,17,4},
            {BP_REPEATER_RIFLE,16,6,14,2}, {BP_CLARINGTON_RIFLE,16,10,20,3},
            {BP_MARKSMAN_RIFLE,16,12,32,4}, {BP_LONG_RANGE_PISTOL,16,14,36,5},
            {BP_LOOKING_GLASS_RIFLE,20,18,48,4}, {BP_HAND_CANNON,20,12,38,3},
            {BP_ELEPHANT_GUN,16,30,64,5}, {BP_MECHANIZED_GUN,20,4,32,2},
        };
        stat_base_set(pc,STAT_PERCEPTION,18);
        assert(tech_skill_points_set(pc,TECH_SKILL_FIREARMS,5)==5);
        assert(tech_skill_training_set(pc,TECH_SKILL_FIREARMS,TRAINING_APPRENTICE)==TRAINING_APPRENTICE);
        for (size_t i=0;i<SDL_arraysize(expected);i++) {
            const int* row=expected[i];
            int64_t w=sub_4685A0(row[0]);
            assert(modern_firearms_minimum(w)==row[1] && modern_weapon_usable(pc,w));
            assert(combat_weapon_cost(pc,w)==row[4]);
            int low,high;
            item_weapon_damage(w,pc,DAMAGE_TYPE_NORMAL,SKILL_FIREARMS,false,&low,&high);
            if(row[3])assert(low==row[2] && high==row[3]);
        }
        puts("PASS weapon damage and AP");
        return;
    }
    if (!strcmp(mode,"mastery")) {
        int college=COLLEGE_FROM_SPELL(SPELL_HARM);
        spell_college_level_set(pc,college,5);
        spell_mastery_set(pc,college);
        assert(spell_mastery_get(pc)==college && spell_is_known(pc,SPELL_HARM));
        magictech_spells[SPELL_HARM].cost=50;
        stat_base_set(pc,STAT_CONSTITUTION,18);
        for (int ft=30;ft<=36;ft++) {
            critter_fatigue_damage_set(pc,critter_fatigue_max(pc)-ft);
            int cost;
            assert(magictech_can_charge_spell_fatigue(pc,SPELL_HARM));
            assert(modern_spell_resources(pc,SPELL_HARM,&cost) && cost==25);
            assert(critter_fatigue_current(pc)==ft);
            sub_4507B0(pc,SPELL_HARM);
            assert(critter_fatigue_current(pc)==ft-25);
        }
        puts("PASS mastery");
        return;
    }
    int64_t actor=ally?members[0]:automatic?enemy:pc;
    int64_t target=automatic&&!ally?pc:enemy;
    settings_set_value(&settings,MODERN_ENEMY_AI_KEY,expert);
    settings_set_value(&settings,MODERN_ALLY_AI_KEY,expert);
    settings_set_value(&settings,MODERN_AUTOSAVE_KEY,0);
    stat_base_set(actor,STAT_INTELLIGENCE,14);
    stat_base_set(actor,STAT_DEXTERITY,16);
    stat_base_set(actor,STAT_PERCEPTION,15);
    stat_base_set(actor,STAT_STRENGTH,14);
    object_set_current_aid(actor,tig_art_id_rotation_set(obj_field_int32_get(pc,OBJ_F_CURRENT_AID),object_rot(actor,target)));
    balance_give(actor,BP_BULLET);
    int64_t rifle=balance_give(actor,BP_MARKSMAN_RIFLE);
    int64_t spare=strstr(mode,"unarmed")?0:balance_give(actor,BP_REVOLVER);
    assert(tech_skill_points_set(actor,TECH_SKILL_FIREARMS,4)==4);
    assert(modern_firearms_minimum(rifle)==16 && modern_weapon_usable(actor,rifle));
    assert(item_wield_set(rifle,ITEM_INV_LOC_WEAPON));
    obj_arrayfield_int32_set(actor,OBJ_F_CRITTER_STAT_BASE_IDX,STAT_PERCEPTION,14);

    assert(!modern_weapon_usable(actor,rifle) && modern_weapon_usable(actor,spare));
    char text[256];
    assert(intgame_firearms_requirement(actor,rifle,text,sizeof(text)));
    assert(strstr(text,"3.75/5 < 4/5"));
    if (!automatic) {
        ModernDetails details;
        enabled=!strstr(mode,"classic");
        modern_inventory_details(actor,rifle,0,&details);
        bool has_skill=false,has_damage=false;
        for (int i=0;i<details.count;i++) {

            has_skill |= strstr(details.lines[i],"3.75/5 < 4/5")!=NULL;
            has_damage |= strstr(details.lines[i],"12-32")!=NULL;
        }
        assert(has_skill && has_damage);
        if (strstr(mode,"save")) {
            BalanceMember before[32]={0},after[32]={0};
            int n=balance_snapshot(before);
            assert(gamelib_save("SlotCheck118","Native tests"));
            assert(gamelib_load("SlotCheck118"));sub_5412D0();intgame_mode_set(INTGAME_MODE_MAIN);
            assert(balance_snapshot(after)==n&&!memcmp(before,after,sizeof(before)));
            assert(modern_followers_get(members,8)==1);
            actor=ally?members[0]:player_get_local_pc_obj();
            assert(!modern_weapon_usable(actor,item_wield_get(actor,ITEM_INV_LOC_WEAPON)));
            puts("PASS saved equipment");
            return;
        }
    }
    assert(!anim_goal_attack_aimed(actor,target,-1,HIT_LOC_HEAD,false));
    assert(item_wield_get(actor,ITEM_INV_LOC_WEAPON)==rifle);
    stat_base_set(pc,STAT_DEXTERITY,19);
    if(realtime)assert(sub_4B6C90(false));
    combat_critter_activate_combat_mode(pc);
    if(realtime){
        assert(combat_realtime_active());
        ai_timeevent_clear(enemy);
        ai_timeevent_clear(members[0]);
    }else{
        assert(combat_turn_based_is_active());
        combat_companion_ai_set(automatic);combat_companion_ai_sync();
    }
    if(!automatic && !realtime && combat_turn_based_whos_turn_get()!=actor)combat_turn_based_whos_turn_set(actor);
    if(automatic && item_wield_get(actor,ITEM_INV_LOC_WEAPON)!=rifle){
        int64_t owner;
        assert(item_parent(rifle,&owner) && owner==actor);
        assert(item_wield_get(actor,ITEM_INV_LOC_WEAPON)==spare);
        puts("PASS actor switched at combat start");return;
    }
    int ap=combat_action_points_get(),ft=critter_fatigue_current(actor);
    int bullets=item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET);
    assert(!anim_goal_attack_aimed(actor,target,-1,HIT_LOC_HEAD,false));
    assert(item_wield_get(actor,ITEM_INV_LOC_WEAPON)==rifle && ap==combat_action_points_get());
    assert(ft==critter_fatigue_current(actor)&&item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET)==bullets);
    if(!automatic && !realtime){
        for(int i=0;i<100 && !combat_input_ready(actor);i++){
            modern_ui_tick();tig_ping();gamelib_ping();SDL_Delay(16);
        }
        assert(combat_input_ready(actor));
        ModernCombatPreview preview;
        assert(modern_combat_preview_at(&preview,0,0,target));
        assert(preview.actor==actor && preview.skill_blocked && !preview.affordable);
    }
    if(!strcmp(mode,"transition")){
        assert(sub_4B6C90(false) && combat_realtime_active());
        assert(!anim_goal_attack(actor,target));
        assert(sub_4B6C90(true) && combat_turn_based_is_active());
        assert(!anim_goal_attack(actor,target));
        assert(item_wield_get(actor,ITEM_INV_LOC_WEAPON)==rifle);
        assert(item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET)==bullets);
        puts("PASS combat transitions");
        return;
    }
    if(automatic){
        ai_target_lock(actor,target);
        if(realtime)sub_4AD790(actor,0);
        else combat_turn_based_whos_turn_set(actor);
    }else if(dagger){
        int64_t knife=balance_give(actor,BP_THROWING_DAGGER);
        assert(item_wield_set(knife,ITEM_INV_LOC_WEAPON));
        assert(item_weapon_skill(knife)==SKILL_THROWING);
        int64_t thrown=strstr(mode,"pair")?balance_give(actor,BP_THROWING_DAGGER):knife;
        int cost=combat_attack_cost(actor);
        assert(anim_goal_attack_aimed(actor,target,-1,HIT_LOC_HEAD,false));
        assert(item_wield_get(actor,ITEM_INV_LOC_WEAPON)==knife);
        bool cancel=strstr(mode,"cancel")!=NULL;
        if(cancel)object_flags_set(target,OF_OFF);
        bool launched=false;
        for(int i=0;i<130;i++){
            modern_ui_tick();tig_ping();gamelib_ping();SDL_Delay(16);
            if(!launched && combat_action_points_get()!=ap){
                int64_t projectile;
                int iterator;
                if(obj_inst_first(&projectile,&iterator))do{
                    if(obj_field_int32_get(projectile,OBJ_F_TYPE)==OBJ_TYPE_PROJECTILE
                        && obj_field_handle_get(projectile,OBJ_F_PROJECTILE_PARENT_WEAPON)==thrown){
                        assert(obj_field_int32_get(projectile,OBJ_F_PROJECTILE_HIT_LOC)==HIT_LOC_HEAD);
                        launched=true;
                        break;
                    }
                }while(obj_inst_next(&projectile,&iterator));
            }
        }
        if(!realtime)assert(launched==!cancel);
        int current=combat_action_points_get();
        printf("dagger ap=%d cost=%d current=%d held=%d\n",ap,cost,current,item_wield_get(actor,ITEM_INV_LOC_WEAPON)==knife);
        bool kept=cancel || strstr(mode,"pair")!=NULL;
        assert((item_wield_get(actor,ITEM_INV_LOC_WEAPON)==knife)==kept);
        if(!realtime)assert(current==ap-(cancel?0:cost));
        puts("PASS dagger");
        return;
    }else{
        if (strstr(mode,"mechanized")) {
            stat_base_set(actor,STAT_PERCEPTION,18);
            assert(tech_skill_points_set(actor,TECH_SKILL_FIREARMS,5)==5);
            assert(tech_skill_training_set(actor,TECH_SKILL_FIREARMS,TRAINING_APPRENTICE)==TRAINING_APPRENTICE);
            assert(item_wield_set(balance_give(actor,BP_MECHANIZED_GUN),ITEM_INV_LOC_WEAPON));
            assert(combat_attack_cost(actor)==2);
        } else if (strstr(mode,"novice")) {
            int64_t starter=strstr(mode,"flintlock")?balance_give(actor,BP_FLINTLOCK_PISTOL):spare;
            assert(tech_skill_points_set(actor,TECH_SKILL_FIREARMS,0)==0);
            assert(item_wield_set(starter,ITEM_INV_LOC_WEAPON));
            assert(modern_weapon_usable(actor,starter));
        } else {
            stat_base_set(actor,STAT_PERCEPTION,15);
            assert(modern_weapon_usable(actor,rifle));
        }
        assert(anim_goal_attack_aimed(actor,target,-1,HIT_LOC_ARM,false));
        if(strstr(mode,"cancel"))obj_arrayfield_int32_set(actor,OBJ_F_CRITTER_STAT_BASE_IDX,STAT_PERCEPTION,14);
    }
    for(int i=0;i<180;i++){
        modern_ui_tick();tig_ping();gamelib_ping();SDL_Delay(16);
        if(automatic&&item_wield_get(actor,ITEM_INV_LOC_WEAPON)!=rifle)break;
        if(!automatic&&item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET)<bullets)break;
    }
    int64_t owner=0,current=item_wield_get(actor,ITEM_INV_LOC_WEAPON);
    printf("attack %s held=%d ap=%d->%d bullets=%d->%d\n",mode,balance_proto(current),ap,combat_action_points_get(),bullets,item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET));
    assert(item_parent(rifle,&owner)&&owner==actor);
    if(automatic)assert(current==spare && modern_weapon_usable(actor,current));
    else if(strstr(mode,"cancel"))assert(bullets==item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET)&&ap==combat_action_points_get());
    else {
        int rounds=obj_field_int32_get(current,OBJ_F_WEAPON_AMMO_CONSUMPTION);
        assert(rounds>0 && bullets-item_ammo_quantity_get(actor,TIG_ART_AMMO_TYPE_BULLET)==rounds);
        if(!realtime)assert(ap-combat_action_points_get()==combat_attack_cost(actor));
    }
    puts("PASS attack");
}

// Join actions, temporary escorts and separate campaign incarnations.
// Vollinger occurs on two maps. Virgil has separate dialogue IDs.
static void check_balance_roster(const char* slot)
{
    static const int dialogues[] = {
        1013,1046,1066,1074,1077,1113,1114,1115,1116,1166,1270,1280,
        1324,1352,1358,1375,1381,1605,1644,1645,1646,1647,1649,1650,
        1661,1677,1680,1712,1758,2630,2834,2886,2911
    };
    int seen[SDL_arraysize(dialogues)]={0};
    int maps=0, npcs=0, recruits=0, corrected=0, followers=0;
    if(slot)assert(gamelib_load(slot));
    int current=slot?map_current_map():0;
    for(int index=0;;index++){
        // Scan the loaded party before leaving the current map. Use the
        // actual saved map overlays on every subsequent map.
        if(!index && !slot)continue;
        if(index && index==current)continue;
        int m=index?index:current;
        char* name;
        if(!map_get_name(m,&name))break;
        if(index){
            char path[512],save[512];
            snprintf(path,sizeof(path),"maps\\%s",name);
            snprintf(save,sizeof(save),"Save\\Current\\maps\\%s",name);
            if(!tig_file_is_directory(path) &&
                (!strcmp(name,"Network Test") || !strcmp(name,"Multi2")))continue;
            assert(map_preprocess_mobile(name));
            assert(map_open(path,slot?save:"Save\\Current\\roster-fixture",slot!=NULL));
        }
        maps++;
        int it, count=0;
        int64_t actor,owners[6],weapons[6];
        if(obj_inst_first(&actor,&it))do{
            if(obj_field_int32_get(actor,OBJ_F_TYPE)!=OBJ_TYPE_NPC)continue;
            npcs++;
            Script dialog={0};
            obj_arrayfield_script_get(actor,OBJ_F_SCRIPTS_IDX,SAP_DIALOG,&dialog);
            bool recruit=false;
            for(size_t i=0;i<SDL_arraysize(dialogues);i++){
                if(dialog.num==dialogues[i]){
                    seen[i]++;
                    recruits++;
                    recruit=true;
                    break;
                }
            }
            if(critter_pc_leader_get(actor))followers++;
            int n=obj_field_int32_get(actor,OBJ_F_CRITTER_INVENTORY_NUM);
            for(int j=0;j<n;j++){
                int64_t gun=obj_arrayfield_handle_get(actor,OBJ_F_CRITTER_INVENTORY_LIST_IDX,j);
                int minimum=modern_firearms_minimum(gun);
                if(!minimum)continue;
                int level=tech_skill_level_for_weapon(actor,TECH_SKILL_FIREARMS,gun);
                assert(modern_weapon_usable(actor,gun)==(level>=minimum));
                if(recruit){
                    // Player-given guns in an existing save grant no ranks.
                    assert(!modern_native_firearms_floor(actor,gun,20));
                    if(!slot)assert(level>=minimum);
                }
                if(!modern_native_firearms_floor(actor,gun,stat_level_get(actor,STAT_PERCEPTION)))continue;
                assert(level>=minimum && count<6);
                owners[count]=actor;
                weapons[count++]=gun;
                corrected++;
            }
        }while(obj_inst_next(&actor,&it));
        // Re-evaluate the original firearm from the bag as well as in hand.
        // Never run equipment changes on the player's party or save this map.
        for(int i=0;i<count;i++){
            int64_t npc=owners[i],gun=weapons[i];
            if(critter_pc_leader_get(npc) || critter_is_dead(npc))continue;
            int base=tech_skill_base(npc,TECH_SKILL_FIREARMS);
            int pe=stat_base_get(npc,STAT_PERCEPTION);
            item_wield_best(npc,ITEM_INV_LOC_WEAPON,OBJ_HANDLE_NULL);
            assert(item_wield_get(npc,ITEM_INV_LOC_WEAPON)==gun);
            assert(tech_skill_level(npc,TECH_SKILL_FIREARMS)>=modern_firearms_minimum(gun));
            assert(tech_skill_base(npc,TECH_SKILL_FIREARMS)==base && stat_base_get(npc,STAT_PERCEPTION)==pe);
        }
    }
    printf("Roster maps=%d NPCs=%d recruit/escort records=%d followers=%d original guns=%d\n",
        maps,npcs,recruits,followers,corrected);
    // Reference campaign fixtures. Story changes can remove NPCs or gear.
    if(!slot){
        assert(corrected==6 && recruits==34);
        for(size_t i=0;i<SDL_arraysize(dialogues);i++)assert(seen[i]==(dialogues[i]==1650?2:1));
    }
    puts("PASS roster");
}

static void check_native_balance(const char* mode)
{
    int matched=0;
    for(int id=6029;id<6175;id++){
        ObjectID oid={.type=OID_TYPE_A,.d.a=id+20};
        int64_t w=obj_pool_perm_lookup(oid);
        if(w && modern_weapon_known(w)) matched++;
    }

    assert(matched==28);
    int64_t rifle=sub_4685A0(BP_HUNTING_RIFLE);
    assert(modern_firearms_minimum(rifle)==12);
    if(strcmp(mode,"roundtrip")) {
        balance_trial(mode);
        return;
    }
    BalanceMember before[32]={0},after[32]={0};
    int n=balance_snapshot(before);
    int blocked=balance_audit(false);
    assert(gamelib_save("SlotCheck118","Native tests"));
    assert(gamelib_load("SlotCheck118"));sub_5412D0();intgame_mode_set(INTGAME_MODE_MAIN);
    assert(balance_snapshot(after)==n&&!memcmp(before,after,sizeof(before)));
    assert(balance_audit(true)==blocked);
    puts("PASS roundtrip");
}
