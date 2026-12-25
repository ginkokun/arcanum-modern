# Keep alphabetically sorted.
set(HDRS
    "include/tig/art.h"
    "include/tig/bmp.h"
    "include/tig/bsearch.h"
    "include/tig/button.h"
    "include/tig/color.h"
    "include/tig/compat.h"
    "include/tig/core.h"
    "include/tig/database.h"
    "include/tig/debug.h"
    "include/tig/draw.h"
    "include/tig/file_cache.h"
    "include/tig/file.h"
    "include/tig/find_file.h"
    "include/tig/font.h"
    "include/tig/guid.h"
    "include/tig/idxtable.h"
    "include/tig/kb.h"
    "include/tig/memory.h"
    "include/tig/message.h"
    "include/tig/mouse.h"
    "include/tig/movie.h"
    "include/tig/palette.h"
    "include/tig/rect.h"
    "include/tig/sound.h"
    "include/tig/str_parse.h"
    "include/tig/text_encoding.h"
    "include/tig/tig.h"
    "include/tig/timer.h"
    "include/tig/video.h"
    "include/tig/window.h"
)

# Keep alphabetically sorted.
set(SRCS
    "src/art.c"
    "src/bmp.c"
    "src/bsearch.c"
    "src/button.c"
    "src/color.c"
    "src/compat.c"
    "src/core.c"
    "src/database.c"
    "src/debug.c"
    "src/draw.c"
    "src/file_cache.c"
    "src/file.c"
    "src/find_file.c"
    "src/font.c"
    "src/guid.c"
    "src/idxtable.c"
    "src/kb.c"
    "src/memory.c"
    "src/message.c"
    "src/mouse.c"
    "src/movie.c"
    "src/palette.c"
    "src/rect.c"
    "src/sound.c"
    "src/str_parse.c"
    "src/timer.c"
    "src/video.c"
    "src/window.c"
)

add_library(tig_common INTERFACE)

target_include_directories(tig_common INTERFACE
    ${ZLIB_INCLUDE_DIRS}
    ${BINK_COMPAT_INCLUDE_DIR}
    ${MSS_COMPAT_INCLUDE_DIR}
    "${CMAKE_CURRENT_SOURCE_DIR}/include"
)

target_link_libraries(tig_common INTERFACE
    fpattern::fpattern
    SDL3::SDL3
    SDL3_mixer::SDL3_mixer
    ${ZLIB_LIBRARIES}
    ${BINK_COMPAT_LIBRARY}
    ${MSS_COMPAT_LIBRARY}
)

if(WIN32)
    target_compile_definitions(tig_common INTERFACE
        _CRT_NONSTDC_NO_WARNINGS
        _CRT_SECURE_NO_WARNINGS
    )
endif()

add_library(tig STATIC
    ${HDRS}
    ${SRCS}
)

# Derive settings from common library.
target_link_libraries(tig PUBLIC tig_common)

option(ARC_BENCH "Build the opt-in frame trace recorder" OFF)
if(ARC_BENCH)
    execute_process(COMMAND git describe --always --dirty --abbrev=12 --exclude "*" WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        OUTPUT_VARIABLE revision OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    if(NOT revision)
        set(revision unknown)
    endif()
    target_sources(tig PRIVATE src/bench_trace.c)
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
        target_compile_definitions(tig PUBLIC ARC_BENCH_SCENARIO_LINUX)
    endif()
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND SDL_X11)
        find_package(X11 REQUIRED)
        target_sources(tig PRIVATE src/bench_x11.c)
        target_include_directories(tig PRIVATE "${X11_X11_INCLUDE_PATH}")
        target_compile_definitions(tig PRIVATE ARC_BENCH_X11)

        set(escape_tests "${CMAKE_SOURCE_DIR}/../tests/bench_x11")
        set(escape_ui "${CMAKE_SOURCE_DIR}/src/ui")
        add_custom_command(OUTPUT welcome.inc
            COMMAND python3 "${escape_tests}/extract.py" welcome.inc
            DEPENDS "${escape_tests}/extract.py" "${escape_ui}/modern_ui.c" "${escape_ui}/modern_tutorial.inc"
                "${escape_ui}/modern_startup.inc"
            VERBATIM)
        add_executable(check-bench-x11 EXCLUDE_FROM_ALL "${escape_tests}/probe.c" welcome.inc)
        target_include_directories(check-bench-x11 PRIVATE src "${CMAKE_CURRENT_BINARY_DIR}")
        target_compile_definitions(check-bench-x11 PRIVATE ARC_BENCH ARC_BENCH_X11)
        target_link_libraries(check-bench-x11 PRIVATE SDL3::SDL3 X11::X11)
    endif()
    target_compile_definitions(tig PUBLIC ARC_BENCH PRIVATE "ARC_BENCH_BUILD=\"${revision}/$<CONFIG>\"")
endif()

# Turn on strict mode (but only for the library itself, hence PRIVATE).
if(MSVC)
    target_compile_options(tig PRIVATE /W4)
else()
    target_compile_options(tig PRIVATE -Wall -Wextra)
endif()

set(TIG_LIBRARY "tig" PARENT_SCOPE)
set(TIG_INCLUDE_DIR "${tig_SOURCE_DIR}/include" PARENT_SCOPE)

option(ARC_HD_SLICE "Build experimental HD slice (Classic remains the default)" OFF)
unset(ARC_HD_JANSSON_NOTICE CACHE)
if(ARC_HD_SLICE AND NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
    message(FATAL_ERROR "The HD manifest reader requires Linux openat2 for root-bounded file access")
elseif(ARC_HD_SLICE)
    include(FetchContent)
    set(CMAKE_POLICY_DEFAULT_CMP0077 NEW)
    foreach(unused JANSSON_BUILD_DOCS JANSSON_EXAMPLES JANSSON_INSTALL)
        set(${unused} OFF)
    endforeach()
    set(JANSSON_WITHOUT_TESTS ON)
    # hd_json.c relies on what this version allocates first; a new pin needs its tests again.
    FetchContent_Declare(jansson URL https://codeload.github.com/akheron/jansson/tar.gz/refs/tags/v2.15.1
        URL_HASH SHA256=dbf95cb0af903f4fb8b61507d96b45b67db7d1479688ede352e1d571394d06f7)
    FetchContent_MakeAvailable(jansson)
    set(ARC_HD_JANSSON_NOTICE "${jansson_SOURCE_DIR}/LICENSE" CACHE INTERNAL "Required notice in this HD build")
    target_sources(tig PRIVATE src/hd_manifest.c src/hd_target.c src/hd_ops.c)
    target_sources(tig PRIVATE src/hd_json.c)
    target_sources(tig PRIVATE src/hd_set.c src/hd_store.c src/hd_part.c) # not wired in: the game reads no set yet
    find_package(PNG REQUIRED) # opt-in, system libpng (libpng license)
    target_sources(tig PRIVATE src/hd_group.c "${CMAKE_SOURCE_DIR}/../shared/world_updates_codec.c")
    target_include_directories(tig PRIVATE "${CMAKE_SOURCE_DIR}/../shared")
    target_link_libraries(tig PRIVATE PNG::PNG)
    add_executable(check-hd-group EXCLUDE_FROM_ALL "${CMAKE_SOURCE_DIR}/../tests/hd_slice/group_probe.c")
    target_link_options(check-hd-group PRIVATE -Wl,--wrap=rw_sha256,--wrap=calloc)
    target_include_directories(check-hd-group PRIVATE src)
    target_link_libraries(check-hd-group PRIVATE tig jansson)
    target_link_libraries(tig PRIVATE jansson)
    target_compile_definitions(tig PUBLIC ARC_HD_SLICE)
    add_executable(check-hd-manifest EXCLUDE_FROM_ALL "${CMAKE_SOURCE_DIR}/../tests/hd_slice/manifest_probe.c")
    add_executable(check-hd-provenance EXCLUDE_FROM_ALL "${CMAKE_SOURCE_DIR}/../tests/hd_slice/provenance.c")
    target_include_directories(check-hd-provenance PRIVATE src)
    target_link_libraries(check-hd-provenance PRIVATE tig)
    target_include_directories(check-hd-manifest PRIVATE src)
    target_link_libraries(check-hd-manifest PRIVATE tig jansson)
    add_executable(check-hd-set EXCLUDE_FROM_ALL "${CMAKE_SOURCE_DIR}/../tests/hd_slice/set_probe.c")
    target_link_options(check-hd-set PRIVATE -Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc,--wrap=free,--wrap=jsonp_malloc)
    target_include_directories(check-hd-set PRIVATE src)
    target_link_libraries(check-hd-set PRIVATE tig jansson)
    add_executable(check-hd-read EXCLUDE_FROM_ALL "${CMAKE_SOURCE_DIR}/../tests/hd_slice/read_probe.c")
    foreach(call open openat syscall fdopendir readdir fstat fdopen fread __fread_chk fgetc close closedir malloc calloc realloc free)
        target_link_options(check-hd-read PRIVATE "-Wl,--wrap=${call}")
    endforeach()
    target_include_directories(check-hd-read PRIVATE src)
    target_link_libraries(check-hd-read PRIVATE tig jansson)
endif()
