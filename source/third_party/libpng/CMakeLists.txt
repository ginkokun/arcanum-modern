include(FetchContent)

# Keep the HD decoder and the game's existing zlib on the same static linkage.
# Limit the replacement FindZLIB module to this dependency's subtree.
set(CMAKE_POLICY_DEFAULT_CMP0077 NEW)
set(CMAKE_FIND_PACKAGE_PREFER_CONFIG OFF)
list(INSERT CMAKE_MODULE_PATH 0 "${CMAKE_CURRENT_SOURCE_DIR}")
set(PNG_SHARED OFF)
set(PNG_STATIC ON)
set(PNG_FRAMEWORK OFF)
set(PNG_TESTS OFF)
set(PNG_TOOLS OFF)
set(SKIP_INSTALL_ALL ON)

FetchContent_Declare(libpng
    URL https://codeload.github.com/pnggroup/libpng/tar.gz/refs/tags/v1.6.50
    URL_HASH SHA256=71158e53cfdf2877bc99bcab33641d78df3f48e6e0daad030afe9cb8c031aa46
)
FetchContent_MakeAvailable(libpng)
