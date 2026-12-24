# libpng requires ZLIB::ZLIB. Bind it to the existing vendored static target,
# never to a library discovered on the build host (especially a cross-build).
if(NOT TARGET zlibstatic OR TARGET ZLIB::ZLIB)
    message(FATAL_ERROR "libpng requires the project's vendored static zlib target")
endif()
add_library(ZLIB::ZLIB INTERFACE IMPORTED)
target_link_libraries(ZLIB::ZLIB INTERFACE zlibstatic)
set(ZLIB_FOUND TRUE)
