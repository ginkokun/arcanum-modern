cmake_minimum_required(VERSION 3.14)
project(hd_png_static_probe C)

# Standalone dependency proof: do not configure the engine or its HD reader.
set(wrappers "${CMAKE_CURRENT_SOURCE_DIR}/../../../source/third_party")
add_subdirectory("${wrappers}/zlib" zlib-wrapper EXCLUDE_FROM_ALL)
add_subdirectory("${wrappers}/libpng" libpng-wrapper EXCLUDE_FROM_ALL)
add_executable(hd-png-static-probe probe.c)
target_link_libraries(hd-png-static-probe PRIVATE png_static)
