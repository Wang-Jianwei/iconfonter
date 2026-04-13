cmake_minimum_required(VERSION 3.16)

project(IconFonterCMakeQtExample LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(QT NAMES Qt6 Qt5 REQUIRED COMPONENTS Core Gui Widgets)
find_package(Qt${QT_VERSION_MAJOR} REQUIRED COMPONENTS Core Gui Widgets)
find_package(Python3 REQUIRED COMPONENTS Interpreter)

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/../../cmake")
include(IconFonter)

iconfonter_generate_font(
    NAME DemoIcons
    SVG_DIR "${CMAKE_CURRENT_SOURCE_DIR}/icons"
    OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated"
    CONFIG_FILE "${CMAKE_CURRENT_SOURCE_DIR}/icons.yaml"
    NAMESPACE Demo::Icons
    PYTHON_EXECUTABLE "${Python3_EXECUTABLE}"
)

add_executable(iconfonter_qt_example
    main.cpp
    ${ICONFONTER_DEMOICONS_QRC_FILE}
)
add_dependencies(iconfonter_qt_example ${ICONFONTER_DEMOICONS_TARGET})
target_link_libraries(iconfonter_qt_example PRIVATE
    Qt${QT_VERSION_MAJOR}::Core
    Qt${QT_VERSION_MAJOR}::Gui
    Qt${QT_VERSION_MAJOR}::Widgets
    ${ICONFONTER_DEMOICONS_INTERFACE_TARGET}
)
