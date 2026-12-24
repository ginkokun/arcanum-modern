#ifndef ARCANUM_GAME_MODERN_WEAPONS_H_
#define ARCANUM_GAME_MODERN_WEAPONS_H_

#include <stdbool.h>
#include <stdint.h>

bool modern_campaign_combat(void);
bool modern_equipped_throw(int64_t weapon);
bool modern_weapon_known(int64_t weapon);
int modern_firearms_minimum(int64_t weapon);
int modern_native_firearms_floor(int64_t actor, int64_t weapon, int perception);
bool modern_npc_intrinsic_ammo(int64_t actor, int64_t weapon);
bool modern_weapon_usable(int64_t actor, int64_t weapon);
int modern_weapon_speed(int64_t weapon);
void modern_weapon_damage(int64_t weapon, int* low, int* high);

#endif
