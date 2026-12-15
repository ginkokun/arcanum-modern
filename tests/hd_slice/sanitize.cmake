# GCC ASan roots the otherwise unused gamelib_modules callback table from
# source_probe.c's private gamelib.c include. Eliminate dead code before
# instrumentation instead of disabling global checks or stubbing gameplay.
cmake_language(DEFER CALL set_property TARGET check-hd-source PROPERTY INTERPROCEDURAL_OPTIMIZATION TRUE)
cmake_language(DEFER CALL target_compile_options check-hd-source PRIVATE -O1)
cmake_language(DEFER CALL target_link_options check-hd-source PRIVATE -O1)
