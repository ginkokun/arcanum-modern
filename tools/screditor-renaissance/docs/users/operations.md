# Script events, conditions and actions

See [the language guide](language.md) for expressions, control flow and examples.
These tables use the same operation names and operand masks as the editors.
Choose an [event](#events) on the object in WorldEd. Use [conditions](#conditions)
in a test and [actions](#actions) as statements. The numeric codes belong to separate tables.

In signatures, `object` is an object focus and `number` is a numeric operand.
Arguments follow the occupied native slots from left to right. The last column
names them in that order. Replace placeholders with actual arguments.

- For `out` and `out_…` positions, use writable operands. For example, declare
  `let hour = 0;` before calling `get_current_hour(hour);`.
- An `item_name` refers to an internal name ID. A `prototype` creates an instance.
- For `encoded_map`, add 4999 to the destination map ID. WorldEd jump points
  take the plain map ID. Coordinates use tiles unless stated otherwise.
- An `event` is an index in the table below. Script instruction numbers can
  change after compilation. Check them before using a timed call.

## Events

| Index | Attachment |
| ---: | --- |
| 0 | `SAP_EXAMINE` |
| 1 | `SAP_USE` |
| 2 | `SAP_DESTROY` |
| 3 | `SAP_UNLOCK` |
| 4 | `SAP_GET` |
| 5 | `SAP_DROP` |
| 6 | `SAP_THROW` |
| 7 | `SAP_HIT` |
| 8 | `SAP_MISS` |
| 9 | `SAP_DIALOG` |
| 10 | `SAP_FIRST_HEARTBEAT` |
| 11 | `SAP_CATCHING_THIEF_PC` |
| 12 | `SAP_DYING` |
| 13 | `SAP_ENTER_COMBAT` |
| 14 | `SAP_EXIT_COMBAT` |
| 15 | `SAP_START_COMBAT` |
| 16 | `SAP_END_COMBAT` |
| 17 | `SAP_BUY_OBJECT` |
| 18 | `SAP_RESURRECT` |
| 19 | `SAP_HEARTBEAT` |
| 20 | `SAP_LEADER_KILLING` |
| 21 | `SAP_INSERT_ITEM` |
| 22 | `SAP_WILL_KOS` |
| 23 | `SAP_TAKING_DAMAGE` |
| 24 | `SAP_WIELD_ON` |
| 25 | `SAP_WIELD_OFF` |
| 26 | `SAP_CRITTER_HITS` |
| 27 | `SAP_NEW_SECTOR` |
| 28 | `SAP_REMOVE_ITEM` |
| 29 | `SAP_LEADER_SLEEPING` |
| 30 | `SAP_BUST` |
| 31 | `SAP_DIALOG_OVERRIDE` |
| 32 | `SAP_TRANSFER` |
| 33 | `SAP_CAUGHT_THIEF` |
| 34 | `SAP_CRITICAL_HIT` |
| 35 | `SAP_CRITICAL_MISS` |

## Conditions

| Code | Native operation | Structured call | Argument roles |
| ---: | --- | --- | --- |
| 0 | `SCT_TRUE` | `true` | — |
| 1 | `SCT_DAYTIME` | `daytime()` | — |
| 2 | `SCT_HAS_GOLD` | `has_gold(object, number)` | owner, minimum |
| 3 | `SCT_LOCAL_FLAG` | `local_flag(number)` | flag |
| 4 | `SCT_EQ` | `eq(number, number)` | left, right |
| 5 | `SCT_LE` | `le(number, number)` | left, right |
| 6 | `SCT_PC_QUEST_STATE` | `pc_quest_state(object, number, number)` | player, quest, state |
| 7 | `SCT_GLOBAL_QUEST_STATE` | `global_quest_state(number, number)` | quest, state |
| 8 | `SCT_OBJ_HAS_BLESS` | `obj_has_bless(object, number)` | character, blessing |
| 9 | `SCT_OBJ_HAS_CURSE` | `obj_has_curse(object, number)` | character, curse |
| 10 | `SCT_OBJ_MET_PC_BEFORE` | `obj_met_pc_before(object, object)` | npc, player |
| 11 | `SCT_OBJ_HAS_BAD_ASSOCIATES` | `obj_has_bad_associates(object)` | — |
| 12 | `SCT_OBJ_IS_POLYMORPHED` | `obj_is_polymorphed(object)` | — |
| 13 | `SCT_OBJ_IS_SHRUNK` | `obj_is_shrunk(object)` | — |
| 14 | `SCT_OBJ_HAS_BODY_SPELL` | `obj_has_body_spell(object)` | — |
| 15 | `SCT_OBJ_IS_INVISIBLE` | `obj_is_invisible(object)` | — |
| 16 | `SCT_OBJ_HAS_MIRROR_IMAGE` | `obj_has_mirror_image(object)` | — |
| 17 | `SCT_OBJ_HAS_ITEM_NAMED` | `obj_has_item_named(object, number)` | owner, item_name |
| 18 | `SCT_OBJ_FOLLOWING_PC` | `obj_following_pc(object, object)` | npc, player |
| 19 | `SCT_OBJ_IS_MONSTER_OF_TYPE` | `obj_is_monster_of_type(object, number)` | creature, monster_type |
| 20 | `SCT_OBJ_IS_NAMED` | `obj_is_named(object, number)` | object, name_id |
| 21 | `SCT_OBJ_IS_WIELDING_ITEM` | `obj_is_wielding_item(object, number)` | character, item_name |
| 22 | `SCT_OBJ_IS_DEAD` | `obj_is_dead(object)` | — |
| 23 | `SCT_OBJ_HAS_MAX_FOLLOWERS` | `obj_has_max_followers(object)` | — |
| 24 | `SCT_OBJ_CAN_OPEN_CONTAINER` | `obj_can_open_container(object, object)` | character, container |
| 25 | `SCT_OBJ_HAS_SURRENDERED` | `obj_has_surrendered(object)` | — |
| 26 | `SCT_OBJ_IS_IN_DIALOG` | `obj_is_in_dialog(object)` | — |
| 27 | `SCT_OBJ_IS_SWITCHED_OFF` | `obj_is_switched_off(object)` | — |
| 28 | `SCT_OBJ_CAN_SEE_OBJ` | `obj_can_see_obj(object, object)` | observer, target |
| 29 | `SCT_OBJ_CAN_HEAR_OBJ` | `obj_can_hear_obj(object, object)` | listener, target |
| 30 | `SCT_OBJ_IS_INVULNERABLE` | `obj_is_invulnerable(object)` | — |
| 31 | `SCT_OBJ_IS_IN_COMBAT` | `obj_is_in_combat(object)` | — |
| 32 | `SCT_OBJ_IS_AT_LOCATION` | `obj_is_at_location(object, number, number)` | object, x, y |
| 33 | `SCT_OBJ_HAS_REPUTATION` | `obj_has_reputation(object, number)` | character, reputation |
| 34 | `SCT_OBJ_WITHIN_RANGE` | `obj_within_range(object, number, number, number)` | object, radius, x, y |
| 35 | `SCT_OBJ_IS_INFLUENCED_BY_SPELL` | `obj_is_influenced_by_spell(object, number)` | target, spell |
| 36 | `SCT_OBJ_IS_OPEN` | `obj_is_open(object)` | — |
| 37 | `SCT_OBJ_IS_ANIMAL` | `obj_is_animal(object)` | — |
| 38 | `SCT_OBJ_IS_UNDEAD` | `obj_is_undead(object)` | — |
| 39 | `SCT_OBJ_JILTED` | `obj_jilted(object)` | — |
| 40 | `SCT_RUMOR_KNOWN` | `rumor_known(object, number)` | character, rumor |
| 41 | `SCT_RUMOR_QUELLED` | `rumor_quelled(number)` | rumor |
| 42 | `SCT_OBJ_IS_BUSTED` | `obj_is_busted(object)` | — |
| 43 | `SCT_GLOBAL_FLAG` | `global_flag(number)` | flag |
| 44 | `SCT_CAN_OPEN_PORTAL` | `can_open_portal(object, object, number)` | character, portal, direction |
| 45 | `SCT_SECTOR_IS_BLOCKED` | `sector_is_blocked(number, number)` | tile_x, tile_y |
| 46 | `SCT_MONSTERGEN_DISABLED` | `monstergen_disabled(number)` | generator |
| 47 | `SCT_IDENTIFIED` | `identified(object)` | — |
| 48 | `SCT_KNOWS_SPELL` | `knows_spell(object, number)` | character, spell |
| 49 | `SCT_MASTERED_SPELL_COLLEGE` | `mastered_spell_college(object, number)` | character, college |
| 50 | `SCT_ITEMS_ARE_BEING_REWIELDED` | `items_are_being_rewielded()` | — |
| 51 | `SCT_PROWLING` | `prowling(object)` | — |
| 52 | `SCT_WAITING_FOR_LEADER` | `waiting_for_leader(object)` | — |

## Actions

| Code | Native operation | Structured call | Argument roles |
| ---: | --- | --- | --- |
| 0 | `SAT_DO_NOTHING` | `do_nothing()` | — |
| 1 | `SAT_RETURN_AND_SKIP_DEFAULT` | `return_and_skip_default()` | — |
| 2 | `SAT_RETURN_AND_RUN_DEFAULT` | `return_and_run_default()` | — |
| 3 | `SAT_GOTO` | Use `goto name;` with `label name:` | — |
| 4 | `SAT_DIALOG` | `dialog(number)` | line |
| 5 | `SAT_REMOVE_THIS_SCRIPT` | `remove_this_script()` | — |
| 6 | `SAT_CHANGE_THIS_SCRIPT_TO_SCRIPT` | `change_this_script_to_script(number)` | script |
| 7 | `SAT_CALL_SCRIPT` | `call_script(number, number, object, object)` | script, line, triggerer, attachee |
| 8 | `SAT_SET_LOCAL_FLAG` | `set_local_flag(number)` | flag |
| 9 | `SAT_CLEAR_LOCAL_FLAG` | `clear_local_flag(number)` | flag |
| 10 | `SAT_ASSIGN_NUM` | `assign_num(number, number)` | out, value |
| 11 | `SAT_ADD` | `add(number, number, number)` | out, left, right |
| 12 | `SAT_SUBTRACT` | `subtract(number, number, number)` | out, left, right |
| 13 | `SAT_MULTIPLY` | `multiply(number, number, number)` | out, left, right |
| 14 | `SAT_DIVIDE` | Unavailable in the original runtime | — |
| 15 | `SAT_ASSIGN_OBJ` | `assign_obj(object, object)` | out_object, source |
| 16 | `SAT_SET_PC_QUEST_STATE` | `set_pc_quest_state(object, number, number)` | player, quest, state |
| 17 | `SAT_SET_QUEST_GLOBAL_STATE` | `set_quest_global_state(number, number)` | quest, state |
| 18 | `SAT_LOOP_FOR` | Use structured loops and `break;` | — |
| 19 | `SAT_LOOP_END` | Use structured loops and `break;` | — |
| 20 | `SAT_LOOP_BREAK` | Use structured loops and `break;` | — |
| 21 | `SAT_CRITTER_FOLLOW` | `critter_follow(object, object)` | follower, leader |
| 22 | `SAT_CRITTER_DISBAND` | `critter_disband(object)` | — |
| 23 | `SAT_FLOAT_LINE` | `float_line(number, object)` | line, speaker |
| 24 | `SAT_PRINT_LINE` | `print_line(number, number)` | line, message_type |
| 25 | `SAT_ADD_BLESSING` | `add_blessing(number, object)` | blessing, recipient |
| 26 | `SAT_REMOVE_BLESSING` | `remove_blessing(number, object)` | blessing, recipient |
| 27 | `SAT_ADD_CURSE` | `add_curse(number, object)` | curse, recipient |
| 28 | `SAT_REMOVE_CURSE` | `remove_curse(number, object)` | curse, recipient |
| 29 | `SAT_GET_REACTION` | `get_reaction(object, object, number)` | npc, player, out |
| 30 | `SAT_SET_REACTION` | `set_reaction(object, object, number)` | npc, player, reaction |
| 31 | `SAT_ADJUST_REACTION` | `adjust_reaction(object, object, number)` | npc, player, delta |
| 32 | `SAT_GET_ARMOR` | `get_armor(object, number)` | object, out |
| 33 | `SAT_GET_STAT` | `get_stat(number, object, number)` | stat, character, out |
| 34 | `SAT_GET_OBJECT_TYPE` | `get_object_type(object, number)` | object, out |
| 35 | `SAT_ADJUST_GOLD` | `adjust_gold(object, number)` | owner, delta |
| 36 | `SAT_ATTACK` | `attack(object, object)` | target, attacker |
| 37 | `SAT_RANDOM` | `random(number, number, number)` | lower, upper, out |
| 38 | `SAT_GET_SOCIAL_CLASS` | `get_social_class(object, number)` | character, out |
| 39 | `SAT_GET_ORIGIN` | `get_origin(object, number)` | character, out |
| 40 | `SAT_TRANSFORM_ATTACHEE_INTO_BASIC_PROTOTYPE` | `transform_attachee_into_basic_prototype(number)` | prototype |
| 41 | `SAT_TRANSFER_ITEM` | `transfer_item(number, object, object)` | item_name, source, recipient |
| 42 | `SAT_GET_STORY_STATE` | `get_story_state(number)` | out |
| 43 | `SAT_SET_STORY_STATE` | `set_story_state(number)` | state |
| 44 | `SAT_TELEPORT` | `teleport(object, number, number, number)` | traveler, encoded_map, x, y |
| 45 | `SAT_SET_DAY_STANDPOINT` | `set_day_standpoint(object, number, number)` | npc, x, y |
| 46 | `SAT_SET_NIGHT_STANDPOINT` | `set_night_standpoint(object, number, number)` | npc, x, y |
| 47 | `SAT_GET_SKILL` | `get_skill(number, object, number)` | skill, character, out |
| 48 | `SAT_CAST_SPELL` | `cast_spell(object, number, object)` | caster, spell, target |
| 49 | `SAT_MARK_MAP_LOCATION` | `mark_map_location(number, object)` | area, player |
| 50 | `SAT_SET_RUMOR` | `set_rumor(number, object)` | rumor, character |
| 51 | `SAT_QUELL_RUMOR` | `quell_rumor(number, object)` | rumor, character |
| 52 | `SAT_CREATE_OBJECT` | `create_object(number, object)` | prototype, near_object |
| 53 | `SAT_SET_LOCK_STATE` | `set_lock_state(object, number)` | object, locked |
| 54 | `SAT_CALL_SCRIPT_IN` | `call_script_in(number, number, object, object, number)` | script, line, triggerer, attachee, delay_seconds |
| 55 | `SAT_CALL_SCRIPT_AT` | `call_script_at(number, number, object, object, number)` | script, line, triggerer, attachee, time_seconds |
| 56 | `SAT_TOGGLE_STATE` | `toggle_state(object)` | — |
| 57 | `SAT_TOGGLE_INVULNERABILITY` | `toggle_invulnerability(object)` | — |
| 58 | `SAT_KILL` | `kill(object)` | — |
| 59 | `SAT_CHANGE_ART_NUM` | `change_art_num(object, number)` | object, art |
| 60 | `SAT_DAMAGE` | `damage(object, number, number)` | target, amount, damage_type |
| 61 | `SAT_CAST_SPELL_ON` | `cast_spell_on(number, object)` | spell, target |
| 62 | `SAT_ACTION_PERFORM_ANIMATION` | `action_perform_animation(object, number)` | object, animation |
| 63 | `SAT_GIVE_QUEST_XP` | `give_quest_xp(object, number)` | character, quest_level |
| 64 | `SAT_WRITTEN_UI_START_BOOK` | `written_ui_start_book(number, object)` | book, object |
| 65 | `SAT_WRITTEN_UI_START_IMAGE` | `written_ui_start_image(number, object)` | image, object |
| 66 | `SAT_CREATE_ITEM` | `create_item(number, object)` | prototype, owner |
| 67 | `SAT_ACTION_WAIT_FOR_LEADER` | `action_wait_for_leader(object)` | — |
| 68 | `SAT_DESTROY` | `destroy(object)` | — |
| 69 | `SAT_ACTION_WALK_TO` | `action_walk_to(object, number, number)` | character, x, y |
| 70 | `SAT_GET_WEAPON_TYPE` | `get_weapon_type(object, number)` | object, out |
| 71 | `SAT_DISTANCE_BETWEEN` | `distance_between(object, object, number)` | first, second, out |
| 72 | `SAT_ADD_REPUTATION` | `add_reputation(object, number)` | character, reputation |
| 73 | `SAT_REMOVE_REPUTATION` | `remove_reputation(object, number)` | character, reputation |
| 74 | `SAT_ACTION_RUN_TO` | `action_run_to(object, number, number)` | character, x, y |
| 75 | `SAT_HEAL_HP` | `heal_hp(object, number)` | character, amount |
| 76 | `SAT_HEAL_FATIGUE` | `heal_fatigue(object, number)` | character, amount |
| 77 | `SAT_ADD_EFFECT` | `add_effect(object, number, number)` | target, effect, cause |
| 78 | `SAT_REMOVE_EFFECT` | `remove_effect(object, number)` | target, effect |
| 79 | `SAT_ACTION_USE_ITEM` | `action_use_item(object, object, object, number, number)` | source, item, target, skill, modifier |
| 80 | `SAT_GET_MAGICTECH_ADJUSTMENT` | `get_magictech_adjustment(number, object, object, object, number)` | value, item, source, target, out |
| 81 | `SAT_CALL_SCRIPT_EX` | `call_script_ex(object, number, number, object)` | attachee, event, line, triggerer |
| 82 | `SAT_PLAY_SOUND` | `play_sound(number)` | sound |
| 83 | `SAT_PLAY_SOUND_ON` | `play_sound_on(number, object)` | sound, object |
| 84 | `SAT_GET_AREA` | `get_area(object, number)` | object, out |
| 85 | `SAT_QUEUE_NEWSPAPER` | `queue_newspaper(number, number)` | newspaper, priority |
| 86 | `SAT_FLOAT_NEWSPAPER_HEADLINE` | `float_newspaper_headline(object)` | — |
| 87 | `SAT_PLAY_SOUND_SCHEME` | `play_sound_scheme(number, number)` | music, ambient |
| 88 | `SAT_TOGGLE_OPEN_CLOSED` | `toggle_open_closed(object)` | — |
| 89 | `SAT_GET_FACTION` | `get_faction(object, number)` | object, out |
| 90 | `SAT_GET_SCROLL_DISTANCE` | `get_scroll_distance(number)` | out |
| 91 | `SAT_GET_MAGICTECH_ADJUSTMENT_EX` | `get_magictech_adjustment_ex(number, object, object, number)` | value, item, source, out |
| 92 | `SAT_RENAME` | `rename(object, number)` | object, name_id |
| 93 | `SAT_ACTION_BECOME_PRONE` | `action_become_prone(object)` | — |
| 94 | `SAT_SET_WRITTEN_START` | `set_written_start(object, number)` | object, start |
| 95 | `SAT_GET_LOCATION` | `get_location(object, number, number)` | object, out_x, out_y |
| 96 | `SAT_GET_DAY_SINCE_STARTUP` | `get_day_since_startup(number)` | out |
| 97 | `SAT_GET_CURRENT_HOUR` | `get_current_hour(number)` | out |
| 98 | `SAT_GET_CURRENT_MINUTE` | `get_current_minute(number)` | out |
| 99 | `SAT_CHANGE_SCRIPT` | `change_script(object, number, number)` | object, event, script |
| 100 | `SAT_SET_GLOBAL_FLAG` | `set_global_flag(number)` | flag |
| 101 | `SAT_CLEAR_GLOBAL_FLAG` | `clear_global_flag(number)` | flag |
| 102 | `SAT_FADE_AND_TELEPORT` | `fade_and_teleport(number, number, number, object, number, number, number)` | time, sound, movie, traveler, encoded_map, x, y |
| 103 | `SAT_FADE` | `fade(number, number, number, number)` | time, sound, movie, delay |
| 104 | `SAT_PLAY_SPELL_EYE_CANDY` | `play_spell_eye_candy(number, object)` | effect, object |
| 105 | `SAT_GET_HOURS_SINCE_STARTUP` | `get_hours_since_startup(number)` | out |
| 106 | `SAT_TOGGLE_SECTOR_BLOCKED` | `toggle_sector_blocked(number, number)` | tile_x, tile_y |
| 107 | `SAT_GET_HIT_POINTS` | `get_hit_points(object, number, number)` | character, out_current, out_max |
| 108 | `SAT_GET_FATIGUE_POINTS` | `get_fatigue_points(object, number, number)` | character, out_current, out_max |
| 109 | `SAT_ACTION_STOP_ATTACKING` | `action_stop_attacking(object)` | — |
| 110 | `SAT_TOGGLE_MONSTER_GENERATOR` | `toggle_monster_generator(number)` | generator |
| 111 | `SAT_GET_ARMOR_COVERAGE` | `get_armor_coverage(object, number)` | object, out |
| 112 | `SAT_GIVE_SPELL_MASTERY_IN_COLLEGE` | `give_spell_mastery_in_college(object, number)` | character, college |
| 113 | `SAT_UNFOG_TOWNMAP` | `unfog_townmap(number)` | map |
| 114 | `SAT_START_WRITTEN_UI` | `start_written_ui(number, object)` | text, object |
| 115 | `SAT_ACTION_TRY_TO_STEAL_100_COINS` | `action_try_to_steal_100_coins(object, object)` | thief, victim |
| 116 | `SAT_STOP_SPELL_EYE_CANDY` | `stop_spell_eye_candy(number, object)` | effect, object |
| 117 | `SAT_GRANT_ONE_FATE_POINT` | `grant_one_fate_point(object)` | — |
| 118 | `SAT_CAST_FREE_SPELL` | `cast_free_spell(object, number, object)` | caster, spell, target |
| 119 | `SAT_SET_PC_QUEST_UNBOTCHED` | `set_pc_quest_unbotched(object, number)` | character, quest |
| 120 | `SAT_PLAY_SCRIPT_EYE_CANDY` | `play_script_eye_candy(number, object)` | effect, object |
| 121 | `SAT_ACTION_CAST_UNRESISTABLE_SPELL` | `action_cast_unresistable_spell(object, number, object)` | caster, spell, target |
| 122 | `SAT_ACTION_CAST_FREE_UNRESISTABLE_SPELL` | `action_cast_free_unresistable_spell(object, number, object)` | caster, spell, target |
| 123 | `SAT_TOUCH_ART` | `touch_art(number)` | art |
| 124 | `SAT_STOP_SCRIPT_EYE_CANDY` | `stop_script_eye_candy(number, object)` | effect, object |
| 125 | `SAT_REMOVE_SCRIPT_CALL` | `remove_script_call(number, object)` | script, attachee |
| 126 | `SAT_DESTROY_ITEM_NAMED` | `destroy_item_named(number, object)` | item_name, owner |
| 127 | `SAT_TOGGLE_ITEM_INVENTORY_DISPLAY` | `toggle_item_inventory_display(object)` | — |
| 128 | `SAT_HEAL_POISON` | `heal_poison(object, number)` | character, amount |
| 129 | `SAT_START_SCHEMATIC_UI` | `start_schematic_ui(object)` | — |
| 130 | `SAT_STOP_SPELL` | `stop_spell(number, object)` | spell, object |
| 131 | `SAT_QUEUE_SLIDE` | `queue_slide(number)` | slide |
| 132 | `SAT_END_GAME_AND_PLAY_SLIDES` | `end_game_and_play_slides()` | — |
| 133 | `SAT_SET_ROTATION` | `set_rotation(object, number)` | object, rotation |
| 134 | `SAT_SET_FACTION` | `set_faction(object, number)` | object, faction |
| 135 | `SAT_DRAIN_CHARGES` | `drain_charges(number, object)` | quantity, object |
| 136 | `SAT_CAST_UNRESISTABLE_SPELL` | `cast_unresistable_spell(number, object)` | spell, target |
| 137 | `SAT_ADJUST_STAT` | `adjust_stat(number, object, number)` | stat, character, delta |
| 138 | `SAT_APPLY_UNRESISTABLE_DAMAGE` | `apply_unresistable_damage(object, number, number)` | target, amount, damage_type |
| 139 | `SAT_SET_AUTOLEVEL_SCHEME` | `set_autolevel_scheme(object, number)` | character, scheme |
| 140 | `SAT_SET_DAY_STANDPOINT_EX` | `set_day_standpoint_ex(object, number, number, number)` | npc, x, y, encoded_map |
| 141 | `SAT_SET_NIGHT_STANDPOINT_EX` | `set_night_standpoint_ex(object, number, number, number)` | npc, x, y, encoded_map |
