cmake_minimum_required(VERSION 3.21)
project(HugWorkshop LANGUAGES C)

# The final Runner links its own matching Python and Rust static libraries.
# Never search the build machine for Python headers when cross-compiling.
set(HUG_PYTHON_HEADERS "" CACHE PATH "Target CPython headers including pyconfig.h")
foreach(header Python.h pyconfig.h)
    if(NOT EXISTS "${HUG_PYTHON_HEADERS}/${header}")
        message(FATAL_ERROR "Set HUG_PYTHON_HEADERS to target headers containing ${header}")
    endif()
endforeach()

add_library(hug_workshop STATIC workshop.c workshop.h)
target_compile_features(hug_workshop PRIVATE c_std_11)
target_include_directories(hug_workshop PRIVATE "${HUG_PYTHON_HEADERS}")
set_target_properties(hug_workshop PROPERTIES PUBLIC_HEADER workshop.h)
install(TARGETS hug_workshop ARCHIVE DESTINATION lib PUBLIC_HEADER DESTINATION include)
