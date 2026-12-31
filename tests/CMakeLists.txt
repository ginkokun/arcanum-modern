cmake_minimum_required(VERSION 3.20)
project(ArcanumTests LANGUAGES NONE)
enable_testing()
find_package(Python3 REQUIRED COMPONENTS Interpreter)
get_filename_component(root "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)

# These are build outputs, never a game installation. Listing the inventory
# does not require SDL, Qt or a package. Missing inputs fail at test time.
set(ENGINE_DIR "${root}/build/linux-x64" CACHE PATH "Native engine checks and launcher")
set(HD_DIR "${root}/build/hd" CACHE PATH "ARC_HD_SLICE=ON build")
set(BENCH_DIR "${root}/build/bench" CACHE PATH "ARC_BENCH=ON build")
set(WORLDED_DIR "${root}/build/worlded" CACHE PATH "WorldED executables")
set(PLAN_DIR "${root}/build/source-plan" CACHE PATH "arc-hd and arc-hd.py")
set(LINUX_ZIP "${root}/dist/ArcanumModern-linux-x64.zip" CACHE FILEPATH "Linux package")
set(HD_MEDIA_HELPER "${root}/target/release/hd-media-helper" CACHE FILEPATH "HD movie download helper")
set(LAUNCHER_TESTS "${root}/build/launcher/launcher-tests-linux" CACHE FILEPATH "Linux launcher test binary")
set(UPDATE_DIST "${root}/dist" CACHE PATH "Release-validation archives and update index")
set(LINUX_SOURCES_ZIP "${root}/dist/ArcanumModern-dependency-sources-linux-x64.zip"
    CACHE FILEPATH "Matching dependency sources")
set(WINDOWS_ZIP "${root}/dist/ArcanumModern-windows-x64.zip" CACHE FILEPATH "Windows package")

function(register_test label path)
    add_test(NAME "${path}" COMMAND ${ARGN} WORKING_DIRECTORY "${root}")
    set_tests_properties("${path}" PROPERTIES LABELS "${label}")
endfunction()

function(python_test label path)
    register_test("${label}" "${path}" "${Python3_EXECUTABLE}" -B "${root}/${path}" ${ARGN})
endfunction()

# Deliberately explicit: a new file needs a runnable command, not just a
# matching glob. The inventory check enumerates files independently.
foreach(name IN ITEMS
    actor_walls aid_descriptions always_run_option auto_level_schemes autosave
    background_choices background_creation background_effects background_loadout
    background_name background_profile background_rules binding_drag camera_keys
    campaign_reward ce_animation_preview ce_portrait ce_quantity ce_reaction ce_running
    ce_spell_cost ce_stun ce_text ce_waiting combat_binding combat_defaults
    combat_diagnostics combat_exit combat_feedback combat_hover combat_music
    combat_resources companion_movement companion_traps crash_report creation_controls
    creation_draft creation_navigation critical_ui ctest_registry deck_check deck_copy_tree deck_fixture_build deck_ingress
    dependency_source_packages dialog_camera dialog_mouse_release dialog_shutdown display_config
    ffmpeg_download floating_health follow_camera follow_input follower_commands follower_lifetime
    follower_limit follower_pickup follower_references follower_roster footstep_range
    free_camera hd_catalogue_signing hd_media_manifest hd_movie_list hd_texture_signing hd_trial hotkey_assignment house_catalog hover_details hud_messages hud_transitions
    interaction_path inventory_filters inventory_middle_sort inventory_search_input
    inventory_transfer_all keyboard_capture language_pack_export line_clipping linux_package
    localization_baseline lock_states macos_package maintained_spells manual_companion
    map_archive map_cache_residency map_camera map_coordinates map_fog map_lighting map_local_input
    map_native_notes map_notes map_route map_travel menu_feedback mes_bounds modern_progression_file
    module_repositories movie_audio_sync native_layout nested_followers notebook_map_scope
    object_combat_exit options_controls panel_preferences party_combat party_distance party_grouping
    party_hotkeys party_transitions path_capacity pathfinding play_qol portrait_catalogue
    portrait_image positional_sound_pan positional_sound_range qol_preferences quest_filters
    quickslot_hints renderer_diagnostic
    save_delete save_diagnostics save_menu save_rename scheme_balance script_native_actions scroll_cast
    shared_turns sheet_labels sheet_navigation tactical_camera tactical_combat
    tactical_object_lifetime text_overlay townmap_fog_cache tutorial_content tutorial_start uap_compat
    uap_overlays uap_startup ui_catalogue ui_localization wall_union windows_full_package windows_setup
    world_bubbles world_route world_update_gui world_updates world_zoom
    worlded_windows_package written_books
    background_names
    background_audio gamepad_inventory startup_dialogs
    backstab ce_combat_parity ce_gameplay_parity dodge
    journal_search_utf8 party_reaction tactical_log_label textedit_utf8
    classic_utf8
    combat_click
    diagnostic_log_rotation
    dialogue_pages
    expert_ai
    floating_text_utf8
    gamepad_target
    inventory_icon_fallback
    item_direct_use
    journal_empty_text
    mainmenu_text_copy
    missing_art_cache
    missing_art_frame
    modern_paragraph graphics_pages
    edge_scroll_speed mouse_scroll
    pregen_names
    replacement_media
    sector_rect_bounds
    utf8_gamebook
    wmap_encounter_save
    brightness_presents
    charedit_long_names dialog_text_writers dialog_two_views equipped_throw
    gamepad_edge_pan general_stores house_install_repair inventory_requirements
    language_pack_catalogues map_note_editing native_weapons player_text
    release_preflight save_header_strings tactical_attack tactical_move_preview update_index
    art_stretch_bounds campaign_endings campaign_routes companion_grid find_file
    light_sector_lists local_map_tile_budget mainmenu_text_fit map_generation_target
    merchant_restock misc_art_id party_cycle save_retry_wallcheck script_vicinity
    sheet_skill_bar town_map_markers world_map_label_offsets world_map_tile_columns
    blackroot_guards combat_overlap controller_icons dialogue_keys inventory_equipment
    focus_glow frame_sides
    inventory_members map_exits map_places portrait_target sheet_members sheet_shoulders view_slide
    charged_ring combat_occupancy credits_panel empty_directory gamepad_item_menu
    injury_log inventory_give inventory_item_fit inventory_item_menu inventory_party_row
    inventory_refusal_cleared option_tabs subtitles
)
    python_test(standalone "tests/test_${name}.py")
endforeach()
python_test(format tests/test_changed_format.py)
register_test(standalone tests/test_save_editor.cjs node tests/test_save_editor.cjs)
register_test(standalone tests/test_deck_review_handoff.sh bash tests/test_deck_review_handoff.sh)
register_test(standalone tests/test_deck_bench_mounts.sh bash tests/test_deck_bench_mounts.sh)

# These scripts also have no-argument unit modes above. Verify the existing
# release-free CI outputs separately, without creating or installing anything.
register_test(package linux_archive "${Python3_EXECUTABLE}" -B
    tests/test_linux_package.py "${LINUX_ZIP}")
register_test(package linux_dependency_sources "${Python3_EXECUTABLE}" -B
    tests/test_dependency_source_packages.py "${LINUX_ZIP}" "${LINUX_SOURCES_ZIP}")
register_test(package linux_launcher_archive "${Python3_EXECUTABLE}" -B
    tests/check_launcher_archive.py "${LAUNCHER_TESTS}" "${LINUX_ZIP}")
python_test(package tests/test_uninstall.py "${LINUX_ZIP}")
python_test(package tests/test_windows_package.py "${WINDOWS_ZIP}")
register_test(package tests/test_legacy_updates.py "${Python3_EXECUTABLE}" -B -c
    "import json,pathlib,subprocess,sys
dist=pathlib.Path(sys.argv[2])
tag=json.loads((dist/'renaissance-update.json').read_text())['tag']
subprocess.run([sys.executable,'-B',sys.argv[1],str(dist),tag],check=True)"
    tests/test_legacy_updates.py "${UPDATE_DIST}")
python_test(worlded tests/test_worlded.py "${WORLDED_DIR}/worlded")
python_test(worlded tests/test_worlded_gui.py "${WORLDED_DIR}/worlded-gui-check")
python_test(worlded tests/test_house_export.py "${WORLDED_DIR}/worlded-house-export")
python_test(worlded tests/test_script_editor_cli.py "${WORLDED_DIR}/script-editor")

# Use the native tests' original commands and working directory from
# tools/worlded/CMakeLists.txt. The binaries need not exist to list the suite.
function(worlded_test name executable)
    register_test(worlded "${name}" "${CMAKE_COMMAND}" -E chdir "${WORLDED_DIR}"
        "${WORLDED_DIR}/${executable}" ${ARGN})
endfunction()
worlded_test(art_editor art-editor-check -platform offscreen)
if(UNIX)
    worlded_test(art_editor_hd art-editor-check -platform offscreen
        --hd-item "${Python3_EXECUTABLE}" "${WORLDED_DIR}/arc-hd.py")
endif()
worlded_test(art_editor_smoke art-editor --smoke-test -platform offscreen)
worlded_test(worlded_campaign worlded-campaign-check -platform offscreen)
worlded_test(worlded_inventory worlded-inventory-check -platform offscreen)
worlded_test(worlded_update_export worlded-update-export-check)
worlded_test(script_editor script-editor-check -platform offscreen)

python_test(engine tests/test_launcher_ui.py "${ENGINE_DIR}/renaissance-launcher-ui")
python_test(engine tests/test_ui_icon_cache.py "${ENGINE_DIR}/check-ui-icon-cache")
register_test(hd "tests/test_ui_icon_cache.py:hd" "${Python3_EXECUTABLE}" -B
    "${root}/tests/test_ui_icon_cache.py" "${HD_DIR}/check-ui-icon-cache")

# Save and trace checks require an empty disposable working directory, even
# on the second invocation. Use the same isolation for every native check.
function(native_test label name exe)
    register_test("${label}" "${name}" "${Python3_EXECUTABLE}" -c
        "import subprocess,sys,tempfile\nwith tempfile.TemporaryDirectory() as d: sys.exit(subprocess.call([sys.argv[1]], cwd=d))"
        "${exe}")
endfunction()
native_test(engine tests/test_gamepad.c "${ENGINE_DIR}/check-gamepad")
native_test(engine tests/test_brightness.c "${ENGINE_DIR}/check-brightness")
# Upstream native worker/actual replacement regression and process-exit check.
native_test(engine tests/test_movie_worker.c "${ENGINE_DIR}/check-movie-worker")
native_test(engine tests/test_movie_replacement.c "${ENGINE_DIR}/check-movie-replacement")
python_test(engine tests/test_movie_gamepad.py "${ENGINE_DIR}/check-movie")
python_test(engine tests/test_movie_worker_runtime.py --audit "${ENGINE_DIR}"
    --worker "${ENGINE_DIR}/check-movie-worker" --movies "${ENGINE_DIR}/check-movie-replacement")
native_test(engine tests/test_hd_slide.c "${ENGINE_DIR}/check-hd-slide")
native_test(engine tests/test_ui_images.c "${ENGINE_DIR}/check-ui-images")
native_test(engine tests/test_save_directory.c "${ENGINE_DIR}/check-save-directory")
native_test(engine check-name-input "${ENGINE_DIR}/check-name-input")
python_test(engine tests/hd_files/check.py "${ENGINE_DIR}/check-hd-files" "${HD_MEDIA_HELPER}")
native_test(bench tests/hd_slice/bench_trace_test.c "${BENCH_DIR}/check-bench-trace")

native_test(bench tests/bench_x11/probe.c "${BENCH_DIR}/first_party/tig/check-bench-x11")

# The HD group driver also invokes static_family.py and actor.py.
set(tig "${HD_DIR}/first_party/tig")
foreach(probe manifest provenance group set read)
    python_test(hd "tests/hd_slice/${probe}.py" "${tig}/check-hd-${probe}")
endforeach()
python_test(hd tests/hd_slice/store.py "${tig}/check-hd-read")
python_test(hd tests/hd_slice/part.py "${tig}/check-hd-read" "${tig}/check-hd-group")
python_test(hd tests/hd_slice/quarantine.py "${tig}/check-hd-read" "${tig}/check-hd-group")
python_test(hd tests/hd_slice/live.py "${tig}/check-hd-read" "${tig}/check-hd-group")
python_test(hd tests/hd_slice/set_scale.py "${tig}/check-hd-read" "${tig}/check-hd-group")
python_test(hd tests/hd_slice/built_set.py "${tig}/check-hd-read" "${tig}/check-hd-group" "${PLAN_DIR}/arc-hd.py"
    "${tig}/check-hd-manifest" "${CMAKE_CURRENT_SOURCE_DIR}/../tools/arc-hd/plan_prepared_shards.py")
python_test(hd tests/hd_slice/packed_set.py "${PLAN_DIR}/arc-hd.py")
python_test(hd tests/hd_slice/source_scan.py "${PLAN_DIR}/arc-hd" "${HD_DIR}/check-hd-source")
python_test(hd tests/hd_slice/build.py "${PLAN_DIR}/arc-hd.py" "${tig}/check-hd-manifest")
python_test(hd tests/hd_slice/export.py "${PLAN_DIR}/arc-hd-export.py" "${PLAN_DIR}/arc-hd")
python_test(hd tests/hd_slice/ambient.py "${tig}/check-hd-group")
python_test(hd tests/hd_slice/store_smoke.py "${PLAN_DIR}/arc-hd.py" "${tig}/check-hd-group")
foreach(mode ENGINE HD BENCH)
    string(TOLOWER "${mode}" label)
    register_test("${label}" "tests/hd_slice/classic_ref.py:${label}" "${Python3_EXECUTABLE}"
        -B tests/hd_slice/classic_ref.py "${${mode}_DIR}/check-classic-ref")
endforeach()
python_test(bench tests/hd_slice/work_trace.py "${BENCH_DIR}/check-classic-ref")
python_test(standalone tests/hd_slice/aa_compare.py)
python_test(standalone tests/hd_slice/json_scan.py)
python_test(standalone tests/hd_slice/make_set.py)
python_test(standalone tools/bench/slice_accept_test.py)
python_test(standalone tools/community-service/test_handler.py)
register_test(standalone tools/hd-production-kit/test_cuda.py "${Python3_EXECUTABLE}"
    -I -B tools/hd-production-kit/test_cuda.py)
register_test(hd tests/visual_panel/probe.c "${root}/tools/check-visual-panel"
    --build-dir "${HD_DIR}" --fixture synthetic --cases all --json)

# Keep optional installed-game and network integrations out of the Rust unit suites.
function(rust_test module package)
    register_test(rust "tools/${module}" "${CMAKE_COMMAND}" -E env
        --unset=UAP_TEST_DOWNLOAD --unset=UAP_TEST_GAME --unset=RENAISSANCE_LAUNCHER_PACKAGE
        --unset=RENAISSANCE_LAUNCHER_BINARY --unset=RENAISSANCE_ENGINE_BINARY
        --unset=RENAISSANCE_PACK_TEST --unset=RENAISSANCE_PACK_CANDIDATE
        cargo test --locked --release -p "${package}")
endfunction()
rust_test(launcher renaissance-launcher)
rust_test(uap uap-helper)
rust_test(hd-media hd-media-helper)
# Builds the launcher and two released updaters; needs no archive or game.
python_test(rust tests/test_first_install_legacy.py)

# Additional synthetic checks not covered by the original workflow steps.
# Preserve their standalone label and leave excluded tests runnable (README.md).
foreach(name IN ITEMS
    actor_walls always_run_option background_choices background_creation
    background_effects background_loadout background_name background_profile
    background_rules campaign_reward combat_defaults combat_hover combat_resources
    companion_movement companion_traps creation_draft creation_navigation
    dialog_mouse_release dialog_shutdown follower_commands follower_lifetime follower_limit
    follower_pickup follower_references footstep_range hd_media_manifest hd_movie_list hover_details inventory_filters
    inventory_middle_sort inventory_search_input lock_states manual_companion map_archive
    mes_bounds native_layout object_combat_exit options_controls portrait_catalogue
    portrait_image positional_sound_pan positional_sound_range quest_filters save_delete
    save_menu scheme_balance
    script_native_actions scroll_cast tactical_object_lifetime text_overlay townmap_fog_cache
    tutorial_start uap_overlays ui_catalogue wall_union world_bubbles
)
    set_property(TEST "tests/test_${name}.py" APPEND PROPERTY LABELS deck-extra)
endforeach()
set_property(TEST tools/community-service/test_handler.py APPEND PROPERTY LABELS deck-extra)

add_subdirectory(world_updates_codec)
add_subdirectory(world_updates_state)
