# Builds a C++17 native addon with the same architecture as its server.
function(legacy_plugin NAME)
    if(NOT CMAKE_SIZEOF_VOID_P EQUAL 4)
        message(FATAL_ERROR "Legacy Server addons require a 32-bit toolchain (Windows: -A Win32; Linux: an i686/multilib toolchain)")
    endif()
    add_library(${NAME} SHARED ${ARGN})
    target_compile_features(${NAME} PRIVATE cxx_std_17)
    target_link_libraries(${NAME} PRIVATE Legacy::SDK)
    set_target_properties(${NAME} PROPERTIES PREFIX "" CXX_EXTENSIONS OFF)
    if(MSVC)
        target_compile_options(${NAME} PRIVATE /W4 /utf-8 /permissive-)
        target_compile_definitions(${NAME} PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX _CRT_SECURE_NO_WARNINGS)
    else()
        target_compile_options(${NAME} PRIVATE -Wall -Wextra -fvisibility=hidden)
    endif()

    option(SDK_GENERATE_LUA "Generate LuaLS definitions for addon targets" ON)
    set(codegen_dir "${CMAKE_CURRENT_BINARY_DIR}/lua/$<CONFIG>")
    set(sdk_tools "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../tools")
    set(sources "")
    foreach(source IN LISTS ARGN)
        if(source MATCHES "\\.(cpp|cc|cxx)$")
            get_filename_component(absolute_source "${source}" ABSOLUTE BASE_DIR "${CMAKE_CURRENT_SOURCE_DIR}")
            string(APPEND sources "${absolute_source}\n")
        endif()
    endforeach()
    file(GENERATE OUTPUT "${codegen_dir}/${NAME}.sources" CONTENT "${sources}")
    file(GENERATE OUTPUT "${codegen_dir}/${NAME}.arguments" CONTENT "-I$<JOIN:$<TARGET_PROPERTY:${NAME},INCLUDE_DIRECTORIES>,\n-I>\n-D$<JOIN:$<TARGET_PROPERTY:${NAME},COMPILE_DEFINITIONS>,\n-D>\n")
    if(SDK_GENERATE_LUA)
        set(Python3_FIND_STRATEGY LOCATION)
        set(Python3_FIND_REGISTRY LAST)
        set(Python3_FIND_UNVERSIONED_NAMES FIRST)
        find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
        add_custom_target(${NAME}-lua ALL
            COMMAND "${Python3_EXECUTABLE}" "${sdk_tools}/generate_lua.py"
                --target "${NAME}" --sources "${codegen_dir}/${NAME}.sources"
                --arguments "${codegen_dir}/${NAME}.arguments"
                --metadata "${CMAKE_CURRENT_SOURCE_DIR}/lua-api.json" --output "${codegen_dir}"
            DEPENDS ${NAME}
            VERBATIM COMMENT "Generating ${NAME} Lua signatures")
    endif()
endfunction()
