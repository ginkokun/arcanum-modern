cmake_minimum_required(VERSION 3.13)

project(arcanum LANGUAGES C)

set(CMAKE_C_STANDARD 17)
set(CMAKE_C_STANDARD_REQUIRED YES)
find_package(Threads REQUIRED)

# ------------------------------------------------------------------------------
# DEPENDENCIES
# ------------------------------------------------------------------------------

add_subdirectory("third_party/fpattern" EXCLUDE_FROM_ALL)
add_subdirectory("third_party/sdl3" EXCLUDE_FROM_ALL)
add_subdirectory("third_party/sdl3_mixer" EXCLUDE_FROM_ALL)
add_subdirectory("third_party/zlib" EXCLUDE_FROM_ALL)

add_subdirectory("first_party/bink_compat" EXCLUDE_FROM_ALL)
add_subdirectory("first_party/mss_compat" EXCLUDE_FROM_ALL)
add_subdirectory("first_party/tig" EXCLUDE_FROM_ALL)
include("../tools/cmake/ffmpeg.cmake")
find_package(Threads REQUIRED)

option(ARC_MOVIE_REPLACEMENT_LAYER "Build the fork replacement-movie layer and movie present accounting" ON)
if(ARC_MOVIE_REPLACEMENT_LAYER)
    add_compile_definitions(ARC_MOVIE_REPLACEMENT_LAYER)
endif()

# ------------------------------------------------------------------------------
# ARCANUM
# ------------------------------------------------------------------------------

set(ui_images
    "${CMAKE_CURRENT_SOURCE_DIR}/../game/modern-ui/character-sheet.png"
    "${CMAKE_CURRENT_SOURCE_DIR}/../game/modern-ui/character-panels.png"
    "${CMAKE_CURRENT_SOURCE_DIR}/../game/modern-ui/confirmation.png"
    "${CMAKE_CURRENT_SOURCE_DIR}/../game/modern-ui/gamepad-buttons.png"
    "${CMAKE_CURRENT_SOURCE_DIR}/../game/modern-ui/gamepad-wheel.png"
    "${CMAKE_CURRENT_SOURCE_DIR}/../game/modern-ui/inventory-actions.png"
    "${CMAKE_CURRENT_SOURCE_DIR}/../game/modern-ui/inventory-rack.png")
set(ui_data "${CMAKE_CURRENT_BINARY_DIR}/modern_ui_images.c")
add_custom_command(OUTPUT "${ui_data}"
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../tools/embed-ui.py" "${ui_data}" ${ui_images}
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/../tools/embed-ui.py" ${ui_images}
    VERBATIM)
add_library(modern-ui-images OBJECT "${ui_data}")
set_target_properties(modern-ui-images PROPERTIES POSITION_INDEPENDENT_CODE ON)
add_executable(check-ui-images EXCLUDE_FROM_ALL "../tests/test_ui_images.c" $<TARGET_OBJECTS:modern-ui-images>)
target_include_directories(check-ui-images PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-ui-images PRIVATE SDL3::SDL3)

# Keep alphabetically sorted.
set(SRCS
    $<TARGET_OBJECTS:modern-ui-images>
    "../shared/world_updates_codec.c"
    "src/game/modern_world_updates.c"
    "src/game/modern_world_state.c"
    "src/game/modern_world_operations.c"
    "src/game/modern_uap.c"
    "src/game/modern_uap.h"
    "src/game/modern_house.c"
    "src/game/modern_house.h"
    "src/game/modern_compat.c"
    "src/game/modern_progression.c"
    "src/game/modern_compat.h"
    "src/game/modern_autosave.c"
    "src/game/modern_autosave.h"
    "src/game/modern_save_directory.c"
    "src/game/modern_save_directory.h"
    "src/ui/modern_hd_slide.c"
    "src/ui/modern_media.c"
    "src/ui/modern_media.h"
    "src/ui/modern_hd_files.c"
    "src/ui/modern_hd_files.h"
    "src/ui/modern_subtitle_cues.c"
    "src/ui/modern_subtitle_cues.h"
    "src/ui/modern_subtitles.c"
    "src/ui/modern_subtitles.h"
    "src/ui/modern_movie.c"
    "src/ui/modern_movie.h"
    "src/ui/modern_movie_file.c"
    "src/ui/modern_movie_file.h"
    "src/ui/modern_movie_worker.c"
    "src/ui/modern_movie_worker.h"
    "src/ui/modern_graphics.c"
    "src/ui/modern_graphics.h"
    "src/ui/modern_map_generator.c"
    "src/ui/modern_map_generator.h"
    "src/ui/modern_gamepad.c"
    "src/ui/modern_gamepad.h"
    "src/ui/modern_ui.c"
    "src/ui/modern_ui.h"
    "src/game/a_name.c"
    "src/game/a_name.h"
    "src/game/ai.c"
    "src/game/modern_combat_ai.c"
    "src/game/modern_weapons.c"
    "src/game/modern_combat_ai.h"
    "src/game/ai.h"
    "src/game/anim_private.c"
    "src/game/anim_private.h"
    "src/game/anim.c"
    "src/game/anim.h"
    "src/game/animfx.c"
    "src/game/animfx.h"
    "src/game/antiteleport.c"
    "src/game/antiteleport.h"
    "src/game/area.c"
    "src/game/area.h"
    "src/game/background.c"
    "src/game/background.h"
    "src/game/bless.c"
    "src/game/bless.h"
    "src/game/brightness.c"
    "src/game/brightness.h"
    "src/game/broadcast.c"
    "src/game/broadcast.h"
    "src/game/campaign/campaign_dialogs.c"
    "src/game/campaign/campaign_endings.c"
    "src/game/campaign/campaign_repairs.c"
    "src/game/campaign/campaign_repairs.h"
    "src/game/campaign/campaign_resources.c"
    "src/game/campaign/campaign_resources.h"
    "src/game/campaign/campaign_scripts.c"
    "src/game/ci.c"
    "src/game/ci.h"
    "src/game/combat.c"
    "src/game/combat.h"
    "src/game/context.h"
    "src/game/criticals.h"
    "src/game/critter.c"
    "src/game/critter.h"
    "src/game/curse.c"
    "src/game/curse.h"
    "src/game/damage_type.h"
    "src/game/description.c"
    "src/game/description.h"
    "src/game/descriptions.h"
    "src/game/dialog.c"
    "src/game/dialog.h"
    "src/game/dialog_internal.h"
    "src/game/effect.c"
    "src/game/effect.h"
    "src/game/facade.c"
    "src/game/facade.h"
    "src/game/fate.c"
    "src/game/fate.h"
    "src/game/gameinit.c"
    "src/game/gameinit.h"
    "src/game/gamelib.c"
    "src/game/gamelib.h"
    "src/game/gfade.c"
    "src/game/gfade.h"
    "src/game/gmovie.c"
    "src/game/gmovie.h"
    "src/game/gsound.c"
    "src/game/gsound.h"
    "src/game/highres_config.c"
    "src/game/highres_config.h"
    "src/game/hrp.c"
    "src/game/hrp.h"
    "src/game/invensource.c"
    "src/game/invensource.h"
    "src/game/item_effect.c"
    "src/game/item_effect.h"
    "src/game/item.c"
    "src/game/item.h"
    "src/game/jumppoint.c"
    "src/game/jumppoint.h"
    "src/game/level.c"
    "src/game/level.h"
    "src/game/li.c"
    "src/game/li.h"
    "src/game/light_scheme.c"
    "src/game/light_scheme.h"
    "src/game/light.c"
    "src/game/light.h"
    "src/game/location.c"
    "src/game/location.h"
    "src/game/logbook.c"
    "src/game/logbook.h"
    "src/game/magictech.c"
    "src/game/magictech.h"
    "src/game/map.c"
    "src/game/map.h"
    "src/game/material.h"
    "src/game/mes.c"
    "src/game/mes.h"
    "src/game/monstergen.c"
    "src/game/monstergen.h"
    "src/game/mp_utils.c"
    "src/game/mp_utils.h"
    "src/game/mt_ai.c"
    "src/game/mt_ai.h"
    "src/game/mt_item.c"
    "src/game/mt_item.h"
    "src/game/mt_obj_node.c"
    "src/game/mt_obj_node.h"
    "src/game/multiplayer.c"
    "src/game/multiplayer.h"
    "src/game/name.c"
    "src/game/name.h"
    "src/game/newspaper.c"
    "src/game/newspaper.h"
    "src/game/obj_file.c"
    "src/game/obj_file.h"
    "src/game/obj_find.c"
    "src/game/obj_find.h"
    "src/game/obj_flags.c"
    "src/game/obj_flags.h"
    "src/game/obj_id.c"
    "src/game/obj_id.h"
    "src/game/obj_pool.c"
    "src/game/obj_pool.h"
    "src/game/obj_private.c"
    "src/game/obj_private.h"
    "src/game/obj.c"
    "src/game/obj.h"
    "src/game/object_node.c"
    "src/game/object_node.h"
    "src/game/object.c"
    "src/game/object.h"
    "src/game/oname.c"
    "src/game/oname.h"
    "src/game/party.c"
    "src/game/party.h"
    "src/game/path.c"
    "src/game/path.h"
    "src/game/player.c"
    "src/game/player.h"
    "src/game/portal.c"
    "src/game/portal.h"
    "src/game/portrait.c"
    "src/game/portrait.h"
    "src/game/proto.c"
    "src/game/proto.h"
    "src/game/quest.c"
    "src/game/quest.h"
    "src/game/random.c"
    "src/game/random.h"
    "src/game/reaction.c"
    "src/game/reaction.h"
    "src/game/reputation.c"
    "src/game/reputation.h"
    "src/game/resistance.c"
    "src/game/resistance.h"
    "src/game/roof.c"
    "src/game/roof.h"
    "src/game/rumor.c"
    "src/game/rumor.h"
    "src/game/sa.c"
    "src/game/sa.h"
    "src/game/schematic.h"
    "src/game/script_name.c"
    "src/game/script_name.h"
    "src/game/script.c"
    "src/game/script.h"
    "src/game/script_internal.h"
    "src/game/scroll.c"
    "src/game/scroll.h"
    "src/game/sector_block_list.c"
    "src/game/sector_block_list.h"
    "src/game/sector_light_list.c"
    "src/game/sector_light_list.h"
    "src/game/sector_object_list.c"
    "src/game/sector_object_list.h"
    "src/game/sector_roof_list.c"
    "src/game/sector_roof_list.h"
    "src/game/sector_script_list.c"
    "src/game/sector_script_list.h"
    "src/game/sector_script.c"
    "src/game/sector_script.h"
    "src/game/sector_sound_list.c"
    "src/game/sector_sound_list.h"
    "src/game/sector_tile_list.c"
    "src/game/sector_tile_list.h"
    "src/game/sector.c"
    "src/game/sector.h"
    "src/game/settings.c"
    "src/game/settings.h"
    "src/game/sfx.c"
    "src/game/sfx.h"
    "src/game/skill.c"
    "src/game/skill.h"
    "src/game/snd.h"
    "src/game/spell.c"
    "src/game/spell.h"
    "src/game/stat.c"
    "src/game/stat.h"
    "src/game/target.c"
    "src/game/target.h"
    "src/game/tb.c"
    "src/game/tb.h"
    "src/game/tc.c"
    "src/game/tc.h"
    "src/game/tech.c"
    "src/game/tech.h"
    "src/game/teleport.c"
    "src/game/teleport.h"
    "src/game/terrain.c"
    "src/game/terrain.h"
    "src/game/text_filter.c"
    "src/game/text_filter.h"
    "src/game/tf.c"
    "src/game/tf.h"
    "src/game/tile_block.c"
    "src/game/tile_block.h"
    "src/game/tile_script_list.c"
    "src/game/tile_script_list.h"
    "src/game/tile_script.c"
    "src/game/tile_script.h"
    "src/game/tile.c"
    "src/game/tile.h"
    "src/game/timeevent.c"
    "src/game/timeevent.h"
    "src/game/townmap.c"
    "src/game/townmap.h"
    "src/game/trap.c"
    "src/game/trap.h"
    "src/game/ui.c"
    "src/game/ui.h"
    "src/game/walkmask.c"
    "src/game/walkmask.h"
    "src/game/wall.c"
    "src/game/wall.h"
    "src/game/wallcheck.c"
    "src/game/wallcheck.h"
    "src/game/wp.c"
    "src/game/wp.h"
    "src/game/written.h"
    "src/ui/anim_ui.c"
    "src/ui/anim_ui.h"
    "src/ui/broadcast_ui.c"
    "src/ui/broadcast_ui.h"
    "src/ui/charedit_ui.c"
    "src/ui/charedit_ui.h"
    "src/ui/combat_ui.c"
    "src/ui/combat_ui.h"
    "src/ui/compact_ui.c"
    "src/ui/compact_ui.h"
    "src/ui/cyclic_ui.c"
    "src/ui/cyclic_ui.h"
    "src/ui/dialog_ui.c"
    "src/ui/dialog_ui.h"
    "src/ui/fate_ui.c"
    "src/ui/fate_ui.h"
    "src/ui/follower_ui.c"
    "src/ui/follower_ui.h"
    "src/ui/gameuilib.c"
    "src/ui/gameuilib.h"
    "src/ui/hotkey_ui.c"
    "src/ui/hotkey_ui.h"
    "src/ui/intgame.c"
    "src/ui/intgame.h"
    "src/ui/inven_ui.c"
    "src/ui/inven_ui.h"
    "src/ui/iso.c"
    "src/ui/iso.h"
    "src/ui/item_ui.c"
    "src/ui/item_ui.h"
    "src/ui/logbook_ui.c"
    "src/ui/logbook_ui.h"
    "src/ui/mainmenu_ui.c"
    "src/ui/mainmenu_ui.h"
    "src/ui/options_ui.c"
    "src/ui/options_ui.h"
    "src/ui/roller_ui.c"
    "src/ui/roller_ui.h"
    "src/ui/schematic_ui.c"
    "src/ui/schematic_ui.h"
    "src/ui/scrollbar_ui.c"
    "src/ui/scrollbar_ui.h"
    "src/ui/skill_ui.c"
    "src/ui/skill_ui.h"
    "src/ui/sleep_ui.c"
    "src/ui/sleep_ui.h"
    "src/ui/slide_ui.c"
    "src/ui/slide_ui.h"
    "src/ui/spell_ui.c"
    "src/ui/spell_ui.h"
    "src/ui/tb_ui.c"
    "src/ui/tb_ui.h"
    "src/ui/tech_ui.c"
    "src/ui/tech_ui.h"
    "src/ui/textedit_ui.c"
    "src/ui/textedit_ui.h"
    "src/ui/types.h"
    "src/ui/wmap_rnd.c"
    "src/ui/wmap_rnd.h"
    "src/ui/wmap_ui.c"
    "src/ui/wmap_ui.h"
    "src/ui/written_ui.c"
    "src/ui/written_ui.h"
    "src/net_compat.h"
    "src/main.c"
)

if(ARC_HD_SLICE)
    add_library(panel-skin OBJECT src/ui/modern_panel.c)
    target_include_directories(panel-skin PRIVATE first_party/tig/src ../shared)
    target_link_libraries(panel-skin PRIVATE tig jansson)
    list(APPEND SRCS $<TARGET_OBJECTS:panel-skin>)
endif()

if(ANDROID)
    add_library(arcanum-ce SHARED)
else()
    add_executable(arcanum-ce WIN32 MACOSX_BUNDLE)
endif()

target_sources(arcanum-ce PUBLIC
    ${SRCS}
)

if(ARC_BENCH AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    execute_process(COMMAND git rev-parse --verify HEAD
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        OUTPUT_VARIABLE scenario_sha OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    if(NOT scenario_sha MATCHES "^[0-9a-f]+$")
        set(scenario_sha unknown)
    endif()
    set_property(SOURCE src/main.c APPEND PROPERTY COMPILE_DEFINITIONS "ARC_BENCH_SCENARIO_SHA=\"${scenario_sha}\"")
endif()

target_include_directories(arcanum-ce PUBLIC
    "${CMAKE_CURRENT_SOURCE_DIR}/src"
)

target_link_libraries(arcanum-ce PUBLIC
    ${TIG_LIBRARY}
    ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads
)
add_dependencies(arcanum-ce arcanum-ffmpeg)
include("../tools/cmake/map-tiles.cmake")
if(APPLE)
    set_target_properties(arcanum-ce PROPERTIES BUILD_WITH_INSTALL_RPATH TRUE INSTALL_RPATH "@executable_path/../Frameworks")
    set(movie_library_directory "$<TARGET_FILE_DIR:arcanum-ce>/../Frameworks")
elseif(UNIX)
    set_target_properties(arcanum-ce PROPERTIES BUILD_WITH_INSTALL_RPATH TRUE INSTALL_RPATH "$ORIGIN/ArcanumModern/lib")
    set(movie_library_directory "$<TARGET_FILE_DIR:arcanum-ce>/ArcanumModern/lib")
else()
    set(movie_library_directory "$<TARGET_FILE_DIR:arcanum-ce>")
endif()
add_custom_command(TARGET arcanum-ce POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E make_directory "${movie_library_directory}"
    COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ffmpeg_outputs} "${movie_library_directory}"
    VERBATIM)

add_executable(check-utf8-files EXCLUDE_FROM_ALL "../tools/check-utf8-files.c")
target_link_libraries(check-utf8-files PRIVATE ${TIG_LIBRARY})
find_package(Python3 QUIET COMPONENTS Interpreter)
if(Python3_Interpreter_FOUND AND ARC_MOVIE_REPLACEMENT_LAYER)
    set(media_includes "${CMAKE_CURRENT_BINARY_DIR}/replacement_paths.inc")
    set(movie_request "${CMAKE_CURRENT_BINARY_DIR}/replacement_movie_request.inc")
    add_custom_command(OUTPUT "${media_includes}" "${movie_request}"
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../tests/replacement_media/extract.py" "${media_includes}" "${movie_request}"
        DEPENDS "../tests/replacement_media/extract.py" "src/ui/modern_ui.c" "src/game/gmovie.c"
        VERBATIM)
    add_executable(check-replacement-media EXCLUDE_FROM_ALL
        "../tests/replacement_media/probe.c" "src/ui/modern_media.c" "${media_includes}")
    target_include_directories(check-replacement-media PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}")
    target_link_libraries(check-replacement-media PRIVATE SDL3::SDL3)
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
        add_executable(check-replacement-movie EXCLUDE_FROM_ALL
            "../tests/replacement_media/movie_probe.c" "src/ui/modern_media.c" "${movie_request}")
        target_include_directories(check-replacement-movie PRIVATE
            "${CMAKE_CURRENT_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}")
        target_link_libraries(check-replacement-movie PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
        add_dependencies(check-replacement-movie arcanum-ffmpeg)
    endif()
    set(stills_include "${CMAKE_CURRENT_BINARY_DIR}/replacement_stills.inc")
    add_custom_command(OUTPUT "${stills_include}"
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../tests/replacement_media/stills_extract.py" "${stills_include}"
        DEPENDS "../tests/replacement_media/stills_extract.py" "src/ui/slide_ui.c" "src/ui/modern_ui.c"
            "src/ui/modern_map_cache.inc" "src/ui/modern_hd_slide.c" "src/ui/modern_credits.inc" "src/ui/wmap_ui.c"
            "src/ui/modern_media.h" "src/ui/modern_media.c" "src/ui/modern_panels.inc"
        VERBATIM)
    add_executable(check-replacement-stills EXCLUDE_FROM_ALL
        "../tests/replacement_media/stills_probe.c" "src/ui/modern_media.c" "${stills_include}")
    target_include_directories(check-replacement-stills PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}")
    target_link_libraries(check-replacement-stills PRIVATE SDL3::SDL3)
    if(UNIX)
        target_link_libraries(check-replacement-media PRIVATE m)
        target_link_libraries(check-replacement-stills PRIVATE m)
    endif()
endif()



if(Python3_Interpreter_FOUND)
    # Production icon cache and top-bar clock on the pinned SDL3 (MRV-848).
    set(icon_cache_include "${CMAKE_CURRENT_BINARY_DIR}/ui_icon_cache.inc")
    add_custom_command(OUTPUT "${icon_cache_include}"
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../tests/ui_icon_cache/extract.py" "${icon_cache_include}"
        DEPENDS "../tests/ui_icon_cache/extract.py" "src/ui/modern_ui.c" "src/ui/modern_top_bar.inc"
        VERBATIM)
    add_executable(check-ui-icon-cache EXCLUDE_FROM_ALL "../tests/ui_icon_cache/probe.c" "${icon_cache_include}")
    target_include_directories(check-ui-icon-cache PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src" "${CMAKE_CURRENT_BINARY_DIR}")
    target_link_libraries(check-ui-icon-cache PRIVATE SDL3::SDL3)
    if(UNIX)
        target_link_libraries(check-ui-icon-cache PRIVATE m)
    endif()
endif()

add_executable(check-name-input EXCLUDE_FROM_ALL "../tools/check-name-input.c")
target_include_directories(check-name-input PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-name-input PRIVATE ${TIG_LIBRARY})
# Native housing checks operate only on a marked disposable game copy.
set(HOUSE_CHECK_SRCS ${SRCS})
list(REMOVE_ITEM HOUSE_CHECK_SRCS "src/main.c")
# WorldED test copies need native inventory generation for authored NPCs.
add_executable(worlded-native-inventory EXCLUDE_FROM_ALL "../tools/worlded/prepare_inventory.c" ${HOUSE_CHECK_SRCS})
target_include_directories(worlded-native-inventory PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(worlded-native-inventory PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
if(WIN32)
    target_link_libraries(worlded-native-inventory PRIVATE shell32)
endif()
if(WIN32)
    add_custom_command(TARGET worlded-native-inventory POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ffmpeg_outputs} "$<TARGET_FILE_DIR:worlded-native-inventory>"
        VERBATIM)
endif()
add_executable(check-house EXCLUDE_FROM_ALL "../tools/house/check-house.c" ${HOUSE_CHECK_SRCS})
target_include_directories(check-house PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-house PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
if(WIN32)
    add_custom_command(TARGET check-house POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ffmpeg_outputs} "$<TARGET_FILE_DIR:check-house>"
        VERBATIM)
endif()

add_executable(probe-world-updates EXCLUDE_FROM_ALL "../tools/world-updates/check-world-updates.c" ${HOUSE_CHECK_SRCS})
target_include_directories(probe-world-updates PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(probe-world-updates PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
if(WIN32)
    add_custom_command(TARGET probe-world-updates POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ffmpeg_outputs} "$<TARGET_FILE_DIR:probe-world-updates>" VERBATIM)
endif()

add_executable(check-campaign EXCLUDE_FROM_ALL "../tools/check-campaign.c" ${HOUSE_CHECK_SRCS})
target_include_directories(check-campaign PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-campaign PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
add_dependencies(check-campaign arcanum-ffmpeg)
if(WIN32)
    add_custom_command(TARGET check-campaign POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ffmpeg_outputs} "$<TARGET_FILE_DIR:check-campaign>" VERBATIM)
endif()

# Typography captures use an isolated game and the real native renderer.
set(TEXT_CHECK_SRCS ${HOUSE_CHECK_SRCS})
list(REMOVE_ITEM TEXT_CHECK_SRCS "src/ui/modern_ui.c")
add_executable(check-text-size EXCLUDE_FROM_ALL "../tools/check-button-text.c" ${TEXT_CHECK_SRCS})
target_include_directories(check-text-size PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-text-size PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
add_dependencies(check-text-size arcanum-ffmpeg)
if(WIN32)
    add_custom_command(TARGET check-text-size POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ffmpeg_outputs} "$<TARGET_FILE_DIR:check-text-size>" VERBATIM)
endif()

# Asset-free test executable; no change to default build or game linkage.
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set(oracle "${CMAKE_CURRENT_SOURCE_DIR}/../tests/hd_slice")
    add_executable(check-hd-source EXCLUDE_FROM_ALL "${oracle}/source_probe.c" "${oracle}/source_header.c"
        src/game/modern_uap.c ../shared/world_updates_codec.c)
    target_include_directories(check-hd-source PRIVATE src first_party/tig/src ../shared)
    target_compile_options(check-hd-source PRIVATE -ffunction-sections -fdata-sections)
    target_link_options(check-hd-source PRIVATE -Wl,--gc-sections -Wl,--wrap=compat_fopen)
    target_link_libraries(check-hd-source PRIVATE tig)
    set(oracle_inc "${CMAKE_CURRENT_BINARY_DIR}/classic_types.inc" "${CMAKE_CURRENT_BINARY_DIR}/classic_steps.inc"
        "${CMAKE_CURRENT_BINARY_DIR}/classic_zoom.inc")
    add_custom_command(OUTPUT ${oracle_inc}
        COMMAND python3 "${oracle}/classic_ref.py" --generate "${CMAKE_CURRENT_BINARY_DIR}"
        DEPENDS "${oracle}/classic_ref.py" src/game/combat.c src/game/anim.c src/game/gamelib.c src/game/object.c
            src/ui/modern_ui.c first_party/tig/src/art.c first_party/tig/src/video.c first_party/tig/src/window.c
        VERBATIM)
    add_executable(check-classic-ref EXCLUDE_FROM_ALL "${oracle}/classic_ref.c" ${oracle_inc})
    target_include_directories(check-classic-ref PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
        src first_party/tig/src first_party/tig/include)
    target_link_libraries(check-classic-ref PRIVATE SDL3::SDL3 m)
    if(ARC_HD_SLICE)
        set(panel_tests "${CMAKE_SOURCE_DIR}/../tests/visual_panel")
        add_custom_command(OUTPUT panel_dispatch.inc
            COMMAND "${Python3_EXECUTABLE}" "${panel_tests}/extract.py" panel_dispatch.inc
            DEPENDS src/ui/modern_ui.c "${panel_tests}/extract.py" VERBATIM)
        foreach(mode stock theme)
            add_executable(panel-${mode}-probe EXCLUDE_FROM_ALL "${panel_tests}/probe.c" panel_dispatch.inc)
            target_include_directories(panel-${mode}-probe PRIVATE src "${CMAKE_CURRENT_BINARY_DIR}")
            target_link_libraries(panel-${mode}-probe PRIVATE tig)
        endforeach()
        target_compile_definitions(panel-stock-probe PRIVATE STOCK_ONLY)
        target_include_directories(panel-theme-probe PRIVATE first_party/tig/src)
        target_link_libraries(panel-theme-probe PRIVATE jansson)
        target_sources(panel-theme-probe PRIVATE $<TARGET_OBJECTS:panel-skin>)
        target_link_options(panel-theme-probe PRIVATE -Wl,--wrap=tig_video_publication -Wl,--wrap=hd_decode_rgba -Wl,--wrap=SDL_RenderTexture)
        target_link_libraries(check-hd-source PRIVATE jansson)
        target_link_libraries(check-classic-ref PRIVATE tig jansson)
        target_link_options(check-classic-ref PRIVATE -Wl,--wrap=SDL_malloc)
    endif()
    if(ARC_BENCH)
        target_link_libraries(check-classic-ref PRIVATE tig)
        add_executable(check-bench-trace EXCLUDE_FROM_ALL "${oracle}/bench_trace_test.c"
            first_party/tig/src/core.c src/ui/iso.c)
        target_compile_definitions(check-bench-trace PRIVATE ARC_BENCH)
        target_include_directories(check-bench-trace PRIVATE src first_party/tig/include first_party/tig/src)
        # Link the two production owners, not unrelated engine initialization or game data.
        target_compile_options(check-bench-trace PRIVATE -ffunction-sections -fdata-sections)
        target_link_options(check-bench-trace PRIVATE -Wl,--gc-sections)
        target_link_libraries(check-bench-trace PRIVATE SDL3::SDL3)
    endif()
endif()

add_executable(check-gamepad EXCLUDE_FROM_ALL "../tests/test_gamepad.c" "src/ui/modern_gamepad.c")
add_executable(check-save-directory EXCLUDE_FROM_ALL "../tests/test_save_directory.c" "src/game/modern_save_directory.c")
target_include_directories(check-save-directory PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-save-directory PRIVATE ${TIG_LIBRARY})
target_include_directories(check-gamepad PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-gamepad PRIVATE SDL3::SDL3)
if(NOT MSVC)
    target_link_libraries(check-gamepad PRIVATE m)
endif()

add_executable(check-brightness EXCLUDE_FROM_ALL "../tests/test_brightness.c" "src/game/brightness.c" "src/game/settings.c")
target_include_directories(check-brightness PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-brightness PRIVATE ${TIG_LIBRARY})
if(ARC_HD_SLICE)
    target_link_libraries(check-brightness PRIVATE jansson)
endif()

add_executable(check-hd-slide EXCLUDE_FROM_ALL "../tests/test_hd_slide.c" "src/ui/modern_hd_slide.c" "src/ui/modern_media.c")
target_include_directories(check-hd-slide PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-hd-slide PRIVATE ${TIG_LIBRARY})

add_executable(check-movie EXCLUDE_FROM_ALL "../tools/check-movie.c" "src/ui/modern_gamepad.c" "src/ui/modern_media.c" "src/ui/modern_movie_file.c" "src/ui/modern_movie_worker.c")
target_include_directories(check-movie PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-movie PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
add_dependencies(check-movie arcanum-ffmpeg)

# Device measurement of an installed replacement movie (MRV-946).
if(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND ARC_MOVIE_REPLACEMENT_LAYER)
    add_executable(measure-movie EXCLUDE_FROM_ALL "../tools/measure-movie.c" "src/ui/modern_media.c" "src/ui/modern_movie_file.c" "src/ui/modern_movie_worker.c")
    add_executable(check-measure-movie EXCLUDE_FROM_ALL
        "../tests/replacement_media/measure_probe.c" "src/ui/modern_media.c" "src/ui/modern_movie_file.c" "src/ui/modern_movie_worker.c")
    foreach(measure_target measure-movie check-measure-movie)
        target_include_directories(${measure_target} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
        target_link_libraries(${measure_target} PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
        add_dependencies(${measure_target} arcanum-ffmpeg)
    endforeach()
endif()

add_executable(check-movie-replacement EXCLUDE_FROM_ALL "../tests/test_movie_replacement.c" "src/ui/modern_gamepad.c" "src/ui/modern_media.c")
target_include_directories(check-movie-replacement PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-movie-replacement PRIVATE ${TIG_LIBRARY} ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
add_dependencies(check-movie-replacement arcanum-ffmpeg)
set_target_properties(check-movie-replacement PROPERTIES BUILD_RPATH "${ARCANUM_FFMPEG_ROOT}/lib")

if(UNIX)
    # The start-up HD dialog without game data. Unreachable engine code is discarded.
    add_executable(check-hd-files EXCLUDE_FROM_ALL "../tests/hd_files/probe.c"
        "src/ui/modern_hd_files.c" "src/ui/modern_gamepad.c" "src/ui/modern_media.c" $<TARGET_OBJECTS:modern-ui-images>)
    target_include_directories(check-hd-files PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
    target_compile_options(check-hd-files PRIVATE -ffunction-sections -fdata-sections)
    if(APPLE)
        target_link_options(check-hd-files PRIVATE -Wl,-dead_strip)
    else()
        target_link_options(check-hd-files PRIVATE -Wl,--gc-sections)
    endif()
    target_link_libraries(check-hd-files PRIVATE ${TIG_LIBRARY} SDL3::SDL3 m)
endif()

# No SDL headers or symbols may enter the detached file worker.
add_library(movie-worker-audit OBJECT EXCLUDE_FROM_ALL "src/ui/modern_movie_worker.c")
target_include_directories(movie-worker-audit PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(movie-worker-audit PRIVATE ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
add_dependencies(movie-worker-audit arcanum-ffmpeg)
add_executable(check-movie-worker EXCLUDE_FROM_ALL "../tests/test_movie_worker.c")
target_include_directories(check-movie-worker PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(check-movie-worker PRIVATE ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
add_dependencies(check-movie-worker arcanum-ffmpeg)
set_target_properties(check-movie-worker PROPERTIES BUILD_RPATH "${ARCANUM_FFMPEG_ROOT}/lib")
function(add_movie_worker_sanitizer target sanitizer)
    add_executable(${target} EXCLUDE_FROM_ALL "../tests/test_movie_worker.c")
    target_include_directories(${target} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
    target_link_libraries(${target} PRIVATE ffmpeg_avformat ffmpeg_avcodec ffmpeg_avutil Threads::Threads)
    add_dependencies(${target} arcanum-ffmpeg)
    set_target_properties(${target} PROPERTIES BUILD_RPATH "${ARCANUM_FFMPEG_ROOT}/lib")
    target_compile_options(${target} PRIVATE "-fsanitize=${sanitizer}" -fno-sanitize-recover=all)
    target_link_options(${target} PRIVATE "-fsanitize=${sanitizer}")
endfunction()
if(NOT WIN32 AND NOT ANDROID AND NOT IOS)
    add_movie_worker_sanitizer(check-movie-worker-asan address,undefined)
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
        add_movie_worker_sanitizer(check-movie-worker-tsan thread)
    endif()
endif()

# SDL HID on Android requires C++ linker.
if(ANDROID)
    enable_language(CXX)
endif()

if(APPLE)
    if(IOS)
        set(RESOURCES
            "ios/AppIcon.xcassets"
            "ios/LaunchScreen.storyboard"
        )

        target_sources(arcanum-ce PUBLIC ${RESOURCES})
        set_source_files_properties(${RESOURCES} PROPERTIES MACOSX_PACKAGE_LOCATION "Resources")

        set_target_properties(arcanum-ce PROPERTIES
            MACOSX_BUNDLE_INFO_PLIST "${CMAKE_SOURCE_DIR}/ios/Info.plist"
            XCODE_ATTRIBUTE_ASSETCATALOG_COMPILER_APPICON_NAME "AppIcon"
            XCODE_ATTRIBUTE_PRODUCT_BUNDLE_IDENTIFIER "com.alexbatalov.arcanum-ce"
            XCODE_ATTRIBUTE_TARGETED_DEVICE_FAMILY "1,2"
        )

        set(MACOSX_BUNDLE_BUNDLE_NAME arcanum-ce)
        set(MACOSX_BUNDLE_DISPLAY_NAME "Arcanum")
    else()
        set(RESOURCES
            "macos/arcanum-ce.icns"
        )

        target_sources(arcanum-ce PUBLIC ${RESOURCES})
        set_source_files_properties(${RESOURCES} PROPERTIES MACOSX_PACKAGE_LOCATION "Resources")

        set_target_properties(arcanum-ce PROPERTIES
            OUTPUT_NAME "Arcanum Community Edition"
            MACOSX_BUNDLE_INFO_PLIST "${CMAKE_SOURCE_DIR}/macos/Info.plist"
            XCODE_ATTRIBUTE_EXECUTABLE_NAME "arcanum-ce"
            XCODE_ATTRIBUTE_PRODUCT_BUNDLE_IDENTIFIER "com.alexbatalov.arcanum-ce"
        )

        set(MACOSX_BUNDLE_BUNDLE_NAME "Arcanum: Community Edition")
        set(MACOSX_BUNDLE_ICON_FILE "arcanum-ce.icns")
    endif()

    set(MACOSX_BUNDLE_GUI_IDENTIFIER "com.alexbatalov.arcanum-ce")
    set(MACOSX_BUNDLE_SHORT_VERSION_STRING "1.0.0")
    set(MACOSX_BUNDLE_BUNDLE_VERSION "1")
endif()

if(APPLE)
    if(IOS)
        install(TARGETS arcanum-ce DESTINATION "Payload")

        set(CPACK_GENERATOR "ZIP")
        set(CPACK_INCLUDE_TOPLEVEL_DIRECTORY OFF)
        set(CPACK_PACKAGE_FILE_NAME "arcanum-ce")
        set(CPACK_ARCHIVE_FILE_EXTENSION "ipa")
    else()
        install(TARGETS arcanum-ce DESTINATION .)

        set(CPACK_GENERATOR "DragNDrop")
        set(CPACK_DMG_DISABLE_APPLICATIONS_SYMLINK ON)
        set(CPACK_PACKAGE_FILE_NAME "Arcanum Community Edition")
    endif()

    include(CPack)
endif()

if((UNIX OR WIN32) AND NOT ANDROID)
    set(launcher_icons
        "${CMAKE_CURRENT_SOURCE_DIR}/../tools/launcher/assets/website.png"
        "${CMAKE_CURRENT_SOURCE_DIR}/../tools/launcher/assets/discord.png")
    set(launcher_data "${CMAKE_CURRENT_BINARY_DIR}/launcher_images.c")
    add_custom_command(OUTPUT "${launcher_data}"
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../tools/embed-ui.py" "${launcher_data}" ${launcher_icons}
        DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/../tools/embed-ui.py" ${launcher_icons}
        VERBATIM)
    add_executable(renaissance-launcher-ui "../tools/launcher-ui/main.c" "${launcher_data}")
    target_include_directories(renaissance-launcher-ui PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/third_party/stb")
    target_link_libraries(renaissance-launcher-ui PRIVATE SDL3::SDL3)
    if(WIN32)
        set_target_properties(renaissance-launcher-ui PROPERTIES WIN32_EXECUTABLE TRUE)
    else()
        target_link_libraries(renaissance-launcher-ui PRIVATE m)
    endif()
endif()
