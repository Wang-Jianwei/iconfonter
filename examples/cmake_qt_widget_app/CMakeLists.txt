cmake_minimum_required(VERSION 3.12)

project(IconFonterCMakeQtExample LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 11)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(QT NAMES Qt6 Qt5 REQUIRED COMPONENTS Core Gui Widgets)
find_package(Qt${QT_VERSION_MAJOR} REQUIRED COMPONENTS Core Gui Widgets)
find_package(Python3 REQUIRED COMPONENTS Interpreter)

set(_iconfonter_example_python "${Python3_EXECUTABLE}")
if(WIN32)
    set(_iconfonter_repo_python "${CMAKE_CURRENT_SOURCE_DIR}/../../.venv/Scripts/python.exe")
else()
    set(_iconfonter_repo_python "${CMAKE_CURRENT_SOURCE_DIR}/../../.venv/bin/python")
endif()
if(EXISTS "${_iconfonter_repo_python}")
    set(_iconfonter_example_python "${_iconfonter_repo_python}")
endif()
set(
    ICONFONTER_EXAMPLE_PYTHON_EXECUTABLE
    "${_iconfonter_example_python}"
    CACHE FILEPATH
    "Python interpreter used to run IconFonter during the example build"
)

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/../../cmake")
include(IconFonter)

iconfonter_generate_font(
    NAME DemoIcons
    SVG_DIR "${CMAKE_CURRENT_SOURCE_DIR}/icons"
    OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated"
    CONFIG_FILE "${CMAKE_CURRENT_SOURCE_DIR}/icons.yaml"
    NAMESPACE Demo::Icons
    FONT_CONTAINER "ttc"
    PYTHON_EXECUTABLE "${ICONFONTER_EXAMPLE_PYTHON_EXECUTABLE}"
)

add_executable(iconfonter_qt_example
    main.cpp
    ${ICONFONTER_DEMOICONS_QRC_FILE}
)
set_source_files_properties(main.cpp PROPERTIES OBJECT_DEPENDS "${ICONFONTER_DEMOICONS_HEADER_FILE}")
target_include_directories(iconfonter_qt_example PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/generated")
target_link_libraries(iconfonter_qt_example PRIVATE
    Qt${QT_VERSION_MAJOR}::Core
    Qt${QT_VERSION_MAJOR}::Gui
    Qt${QT_VERSION_MAJOR}::Widgets
)
