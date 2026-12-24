#include "game/modern_weapons.h"

#include "game/critter.h"
#include "game/descriptions.h"
#include "game/obj_pool.h"
#include "game/gamelib.h"
#include "game/item.h"
#include "game/obj.h"
#include "game/skill.h"
#include "game/stat.h"

typedef struct WeaponBase {
    int low, high, speed, ammo, range, flags;
} WeaponBase;

typedef struct WeaponRule {
    int minimum;
    WeaponBase stock;
    WeaponBase localized;
    int low, high, speed;
} WeaponRule;

// Native description IDs are 20 below the corresponding weapon prototype IDs.
// Match each verified base independently. Never add a delta to installed data.
#define FIRST BP_REVOLVER
static const WeaponRule rules[] = {
    [BP_REVOLVER - FIRST] = { 0, { 2, 9, 8, 1, 10, 1 }, { 2, 10, 8, 1, 15, 1 }, 3, 10, 8 },
    [BP_FLINTLOCK_PISTOL - FIRST] = { 0, { 1, 6, 4, 1, 8, 1 }, { 1, 6, 4, 1, 12, 1 }, 4, 12, 4 },
    [BP_HIGH_VELOCITY_PISTOL - FIRST] = { 8, { 5, 12, 8, 1, 15, 1 }, { 6, 22, 8, 2, 25, 1 }, 0, 0, 0 },
    [BP_SCHRECKS_PISTOL - FIRST] = { 8, { 1, 6, 15, 1, 10, 1 }, { 5, 25, 15, 6, 10, 1 }, 0, 0, 0 },
    [BP_FINE_REVOLVER - FIRST] = { 12, { 3, 12, 12, 1, 15, 1 }, { 3, 14, 12, 1, 20, 1 }, 0, 0, 0 },
    [BP_QUALITY_REVOLVER - FIRST] = { 12, { 3, 12, 10, 1, 12, 1 }, { 3, 12, 10, 1, 12, 1 }, 0, 0, 0 },
    [BP_RIFLE - FIRST] = { 12, { 2, 10, 6, 1, 15, 13 }, { 2, 20, 6, 2, 25, 13 }, 6, 19, 7 },
    [BP_HUNTING_RIFLE - FIRST] = { 12, { 2, 14, 6, 1, 15, 13 }, { 2, 24, 6, 2, 25, 13 }, 7, 17, 7 },
    [BP_REPEATER_RIFLE_VARIANT_1 - FIRST] = { 12, { 1, 15, 10, 1, 15, 13 }, { 1, 15, 10, 1, 15, 13 }, 0, 0, 0 },
    [BP_REPEATER_RIFLE_VARIANT_2 - FIRST] = { 12, { 1, 15, 10, 1, 15, 13 }, { 1, 15, 10, 1, 15, 13 }, 0, 0, 0 },
    [BP_LEVERED_MACHINE_GUN - FIRST] = { 12, { 1, 15, 15, 1, 15, 13 }, { 10, 40, 20, 6, 15, 13 }, 0, 0, 0 },
    [BP_RIFLED_CANNON - FIRST] = { 12, { 10, 30, 2, 5, 15, 141 }, { 10, 36, 2, 4, 20, 141 }, 0, 0, 0 },
    [BP_LARGE_BORE_VENDIGROTHIAN_RIFLE - FIRST] = { 12, { 5, 25, 5, 1, 15, 13 }, { 5, 25, 5, 2, 25, 13 }, 0, 0, 0 },
    [BP_BRONWYCKS_GUN - FIRST] = { 12, { 1, 4, 6, 2, 10, 32 }, { 1, 4, 6, 2, 10, 32 }, 0, 0, 0 },
    [BP_REPEATER_RIFLE - FIRST] = { 16, { 5, 12, 14, 2, 15, 13 }, { 4, 16, 14, 1, 25, 13 }, 6, 14, 14 },
    [BP_CLARINGTON_RIFLE - FIRST] = { 16, { 1, 15, 8, 1, 15, 13 }, { 2, 14, 12, 1, 25, 13 }, 10, 20, 10 },
    [BP_MARKSMAN_RIFLE - FIRST] = { 16, { 4, 14, 4, 1, 20, 13 }, { 4, 24, 4, 2, 30, 13 }, 12, 32, 7 },
    [BP_LONG_RANGE_PISTOL - FIRST] = { 16, { 10, 30, 5, 1, 20, 1 }, { 10, 36, 5, 2, 30, 1 }, 14, 36, 5 },
    [BP_ELEPHANT_GUN - FIRST] = { 16, { 20, 50, 4, 2, 15, 13 }, { 20, 60, 4, 3, 25, 13 }, 30, 64, 4 },
    [BP_TESLA_ROD - FIRST] = { 16, { 1, 4, 5, 1, 15, 45 }, { 1, 4, 5, 1, 15, 45 }, 0, 0, 0 },
    [BP_TESLA_GUN - FIRST] = { 16, { 1, 4, 1, 4, 15, 44 }, { 1, 4, 1, 4, 15, 44 }, 0, 0, 0 },
    [BP_CHARGED_ACCELERATOR_GUN - FIRST] = { 16, { 1, 15, 8, 3, 15, 13 }, { 4, 20, 8, 2, 25, 13 }, 0, 0, 0 },
    [BP_PYROTECHNIC_GUN - FIRST] = { 16, { 1, 15, 5, 1, 15, 13 }, { 4, 16, 5, 2, 25, 13 }, 0, 0, 0 },
    [BP_BLADE_LAUNCHER - FIRST] = { 16, { 30, 60, 1, 6, 15, 13 }, { 30, 70, 1, 4, 20, 13 }, 0, 0, 0 },
    [BP_LOOKING_GLASS_RIFLE - FIRST] = { 20, { 10, 30, 1, 1, 25, 13 }, { 10, 38, 1, 2, 35, 13 }, 18, 48, 7 },
    [BP_HAND_CANNON - FIRST] = { 20, { 5, 35, 8, 1, 12, 1 }, { 5, 40, 8, 2, 15, 1 }, 12, 38, 10 },
    [BP_MECHANIZED_GUN - FIRST] = { 20, { 1, 30, 20, 6, 15, 13 }, { 5, 30, 20, 2, 25, 13 }, 4, 32, 19 },
    [BP_DROCHS_WARBRINGER - FIRST] = { 20, { 20, 40, 8, 1, 15, 1 }, { 20, 40, 8, 2, 20, 1 }, 0, 0, 0 },
};

bool modern_campaign_combat(void)
{
    const char* module = gamelib_current_module_name_get();
    return module && SDL_strcasecmp(module, "Arcanum") == 0 && !tig_net_is_active();
}

static bool matches_prototype(int64_t weapon, int description)
{
    ObjectID id = obj_is_proto(weapon) ? obj_get_id(weapon) : sub_407100(weapon, OBJ_F_PROTOTYPE_HANDLE);
    return id.type == OID_TYPE_A && id.d.a == description + 20;
}

bool modern_equipped_throw(int64_t weapon)
{
    return weapon && obj_field_int32_get(weapon, OBJ_F_TYPE) == OBJ_TYPE_WEAPON
        && (obj_field_int32_get(weapon, OBJ_F_WEAPON_FLAGS) & OWF_DEFAULT_THROWS)
        && obj_field_int32_get(weapon, OBJ_F_DESCRIPTION) == BP_THROWING_DAGGER
        && matches_prototype(weapon, BP_THROWING_DAGGER) && modern_campaign_combat();
}

static bool matches_base(const WeaponBase* base, const WeaponBase* actual)
{
    return base->low == actual->low && base->high == actual->high
        && base->speed == actual->speed && base->ammo == actual->ammo
        && base->range == actual->range && base->flags == actual->flags;
}

static const WeaponRule* weapon_rule(int64_t weapon)
{
    if (!weapon || obj_field_int32_get(weapon, OBJ_F_TYPE) != OBJ_TYPE_WEAPON) return NULL;
    int description = obj_field_int32_get(weapon, OBJ_F_DESCRIPTION);
    if (description < FIRST || description >= FIRST + (int)SDL_arraysize(rules)) return NULL;
    const WeaponRule* rule = &rules[description - FIRST];
    if (!rule->stock.speed || obj_field_int32_get(weapon, OBJ_F_ITEM_DESCRIPTION_EFFECTS) >= 30000
        || !matches_prototype(weapon, description)
        || !modern_campaign_combat() || item_weapon_skill(weapon) != SKILL_FIREARMS) return NULL;

    WeaponBase actual = {
        obj_arrayfield_int32_get(weapon, OBJ_F_WEAPON_DAMAGE_LOWER_IDX, 0),
        obj_arrayfield_int32_get(weapon, OBJ_F_WEAPON_DAMAGE_UPPER_IDX, 0),
        obj_field_int32_get(weapon, OBJ_F_WEAPON_SPEED_FACTOR),
        obj_field_int32_get(weapon, OBJ_F_WEAPON_AMMO_CONSUMPTION),
        obj_field_int32_get(weapon, OBJ_F_WEAPON_RANGE),
        obj_field_int32_get(weapon, OBJ_F_WEAPON_FLAGS),
    };
    return matches_base(&rule->stock, &actual) || matches_base(&rule->localized, &actual) ? rule : NULL;
}

bool modern_weapon_known(int64_t weapon)
{
    return weapon_rule(weapon) != NULL;
}

int modern_firearms_minimum(int64_t weapon)
{
    const WeaponRule* rule = weapon_rule(weapon);
    return rule ? rule->minimum : 0;
}

// These six authored NPCs have no usable fallback in either campaign data set.
// Match both persistent IDs. Sharing a prototype, looting the original or
// giving its owner a second gun must never grant the same proficiency.
typedef struct NativeShooter {
    int description, weapon, perception;
    const char* actor_id;
    const char* weapon_id;
} NativeShooter;

static const NativeShooter shooters[] = {
    // William Thorndop, Tarant officer, two nobles, poacher, Willenbecker gunman.
    { 30446, BP_LOOKING_GLASS_RIFLE, 3, "G_8B789DCD_726B_DD40_8981_568F7D7E3F09", "G_15B14341_B118_3944_BC75_90B93589B047" },
    { 30642, BP_MECHANIZED_GUN, 16, "G_15082A94_2D3A_FB4A_B1CF_AD761680470D", "G_4765CB52_9A3B_4E44_8D48_90749283D436" },
    { 17068, BP_FINE_REVOLVER, 8, "G_5522BE79_AE6C_D411_9734_00A0D2188310", "G_1D50717A_399F_5448_B98B_BB1A7342A345" },
    { 17068, BP_FINE_REVOLVER, 8, "G_5322BE79_AE6C_D411_9734_00A0D2188310", "G_ED3AF3C8_69D7_A648_86E1_8ED3F34ADD7C" },
    { 30195, BP_HUNTING_RIFLE, 9, "G_CF088416_0074_EA4F_AD04_9C0BEBCC82CB", "G_9FD0476E_4071_CC4E_B725_0D662A191AB5" },
    { 30453, BP_MARKSMAN_RIFLE, 15, "G_3BD55606_2E04_0341_9C88_259E1C8AB2EB", "G_8093914D_25B6_7C4F_9F5D_C55AF077365F" },
};

static bool matches_id(int64_t obj, const char* guid)
{
    ObjectID id;
    return objid_id_from_str(&id, guid) && obj_pool_perm_lookup(id) == obj;
}

int modern_native_firearms_floor(int64_t actor, int64_t weapon, int perception)
{
    if (!actor || obj_field_int32_get(actor, OBJ_F_TYPE) != OBJ_TYPE_NPC) return 0;
    int description = obj_field_int32_get(actor, OBJ_F_DESCRIPTION);
    for (size_t i = 0; i < SDL_arraysize(shooters); i++) {
        const NativeShooter* s = &shooters[i];
        if (description != s->description || perception < s->perception
            || !modern_campaign_combat() || !matches_id(actor, s->actor_id)) continue;

        // The character sheet asks about the equipped weapon. AI and item
        // previews pass their candidate explicitly, before an equipment swap.
        if (!weapon) weapon = item_wield_get(actor, ITEM_INV_LOC_WEAPON);
        if (!weapon || obj_field_int32_get(weapon, OBJ_F_DESCRIPTION) != s->weapon
            || !matches_id(weapon, s->weapon_id)) return 0;
        return modern_firearms_minimum(weapon);
    }
    return 0;
}

bool modern_npc_intrinsic_ammo(int64_t actor, int64_t weapon)
{
    // Thorndop's hidden rifle has no bullet stack. combat_consume_ammo already
    // exempts non-party NPCs. Both planners must agree for this one loadout.
    return actor && weapon && obj_field_int32_get(weapon, OBJ_F_DESCRIPTION) == BP_LOOKING_GLASS_RIFLE
        && modern_native_firearms_floor(actor, weapon, stat_level_get(actor, STAT_PERCEPTION)) != 0
        && !critter_pc_leader_get(actor);
}

bool modern_weapon_usable(int64_t actor, int64_t weapon)
{
    int minimum = modern_firearms_minimum(weapon);
    return !minimum || (actor && tech_skill_level_for_weapon(actor, TECH_SKILL_FIREARMS, weapon) >= minimum);
}

int modern_weapon_speed(int64_t weapon)
{
    const WeaponRule* rule = weapon_rule(weapon);
    return rule && rule->speed ? rule->speed : obj_field_int32_get(weapon, OBJ_F_WEAPON_SPEED_FACTOR);
}

void modern_weapon_damage(int64_t weapon, int* low, int* high)
{
    const WeaponRule* rule = weapon_rule(weapon);
    if (rule && rule->high) {
        *low = rule->low;
        *high = rule->high;
    }
}
