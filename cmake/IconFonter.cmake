include_guard(GLOBAL)

get_filename_component(_ICONFONTER_MODULE_ROOT "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)

function(iconfonter_generate_font)
    set(options)
    set(oneValueArgs NAME SVG_DIR OUTPUT_DIR CONFIG_FILE NAMESPACE PYTHON_EXECUTABLE OUTPUT_PREFIX PARALLEL_WORKERS FONT_CONTAINER)
    cmake_parse_arguments(ICONFONTER "${options}" "${oneValueArgs}" "" ${ARGN})

    if(NOT ICONFONTER_NAME)
        message(FATAL_ERROR "iconfonter_generate_font requires NAME")
    endif()
    if(NOT ICONFONTER_SVG_DIR)
        message(FATAL_ERROR "iconfonter_generate_font requires SVG_DIR")
    endif()
    if(NOT ICONFONTER_OUTPUT_DIR)
        message(FATAL_ERROR "iconfonter_generate_font requires OUTPUT_DIR")
    endif()

    if(NOT ICONFONTER_PYTHON_EXECUTABLE)
        find_package(Python3 REQUIRED COMPONENTS Interpreter)
        set(ICONFONTER_PYTHON_EXECUTABLE "${Python3_EXECUTABLE}")
    endif()

    string(REGEX REPLACE "[^A-Za-z0-9_]+" "_" _iconfonter_safe_name "${ICONFONTER_NAME}")
    if(_iconfonter_safe_name MATCHES "^[0-9]")
        set(_iconfonter_safe_name "ICON_${_iconfonter_safe_name}")
    endif()
    string(TOUPPER "${_iconfonter_safe_name}" _iconfonter_safe_name_upper)
    if(ICONFONTER_OUTPUT_PREFIX)
        set(_iconfonter_prefix "${ICONFONTER_OUTPUT_PREFIX}")
    else()
        set(_iconfonter_prefix "ICONFONTER_${_iconfonter_safe_name_upper}")
    endif()

    string(TOLOWER "${ICONFONTER_NAME}" _iconfonter_name_lower)
    set(_iconfonter_ttf "${ICONFONTER_OUTPUT_DIR}/${ICONFONTER_NAME}.ttf")
    set(_iconfonter_header "${ICONFONTER_OUTPUT_DIR}/${_iconfonter_name_lower}.h")
    set(_iconfonter_mapping "${ICONFONTER_OUTPUT_DIR}/icon-codepoints.json")
    set(_iconfonter_cmake "${ICONFONTER_OUTPUT_DIR}/${_iconfonter_name_lower}.cmake")
    set(_iconfonter_qrc "${ICONFONTER_OUTPUT_DIR}/${_iconfonter_name_lower}.qrc")

    file(GLOB_RECURSE _iconfonter_svg_files LIST_DIRECTORIES false "${ICONFONTER_SVG_DIR}/*.svg")

    set(_iconfonter_command
        "${ICONFONTER_PYTHON_EXECUTABLE}" -m iconfonter
        "${ICONFONTER_SVG_DIR}"
        -o "${ICONFONTER_OUTPUT_DIR}"
        -n "${ICONFONTER_NAME}"
    )
    if(ICONFONTER_CONFIG_FILE)
        list(APPEND _iconfonter_command --config "${ICONFONTER_CONFIG_FILE}")
    endif()
    if(ICONFONTER_NAMESPACE)
        list(APPEND _iconfonter_command --namespace "${ICONFONTER_NAMESPACE}")
    endif()
    if(ICONFONTER_FONT_CONTAINER)
        list(APPEND _iconfonter_command --font-container "${ICONFONTER_FONT_CONTAINER}")
    endif()
    if(DEFINED ICONFONTER_PARALLEL_WORKERS)
        list(APPEND _iconfonter_command --parallel-workers "${ICONFONTER_PARALLEL_WORKERS}")
    endif()

    add_custom_command(
        OUTPUT
            "${_iconfonter_ttf}"
            "${_iconfonter_header}"
            "${_iconfonter_mapping}"
            "${_iconfonter_cmake}"
            "${_iconfonter_qrc}"
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${ICONFONTER_OUTPUT_DIR}"
        COMMAND ${_iconfonter_command}
        DEPENDS ${_iconfonter_svg_files} ${ICONFONTER_CONFIG_FILE}
        WORKING_DIRECTORY "${_ICONFONTER_MODULE_ROOT}"
        VERBATIM
        COMMENT "Generating ${ICONFONTER_NAME} icon font"
    )

    set(_iconfonter_target "${_iconfonter_prefix}_generate")
    set(_iconfonter_interface_target "${_iconfonter_prefix}_interface")
    add_custom_target("${_iconfonter_target}" DEPENDS
        "${_iconfonter_ttf}"
        "${_iconfonter_header}"
        "${_iconfonter_mapping}"
        "${_iconfonter_cmake}"
        "${_iconfonter_qrc}"
    )

    if(NOT TARGET "${_iconfonter_interface_target}")
        add_library("${_iconfonter_interface_target}" INTERFACE)
    endif()
    add_dependencies("${_iconfonter_interface_target}" "${_iconfonter_target}")
    target_include_directories("${_iconfonter_interface_target}" INTERFACE "${ICONFONTER_OUTPUT_DIR}")

    set_source_files_properties("${_iconfonter_qrc}" PROPERTIES GENERATED TRUE)

    set(${_iconfonter_prefix}_TARGET "${_iconfonter_target}" PARENT_SCOPE)
    set(${_iconfonter_prefix}_INTERFACE_TARGET "${_iconfonter_interface_target}" PARENT_SCOPE)
    set(${_iconfonter_prefix}_FONT_FILE "${_iconfonter_ttf}" PARENT_SCOPE)
    set(${_iconfonter_prefix}_HEADER_FILE "${_iconfonter_header}" PARENT_SCOPE)
    set(${_iconfonter_prefix}_MAPPING_FILE "${_iconfonter_mapping}" PARENT_SCOPE)
    set(${_iconfonter_prefix}_CMAKE_FILE "${_iconfonter_cmake}" PARENT_SCOPE)
    set(${_iconfonter_prefix}_QRC_FILE "${_iconfonter_qrc}" PARENT_SCOPE)
endfunction()