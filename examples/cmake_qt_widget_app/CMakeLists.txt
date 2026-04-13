cmake_minimum_required(VERSION 3.24)

project(IconFonterCMakeQtExample LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 REQUIRED COMPONENTS Core Gui Widgets)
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
target_link_libraries(iconfonter_qt_example PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets ${ICONFONTER_DEMOICONS_INTERFACE_TARGET})
