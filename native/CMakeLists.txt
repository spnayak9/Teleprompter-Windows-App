cmake_minimum_required(VERSION 3.21)
project(windows_media VERSION 1.0.0 LANGUAGES CXX)

if(NOT WIN32)
    message(FATAL_ERROR "windows_media.dll can only be built on Windows")
endif()
if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "Build the native backend for x64 to match 64-bit Python")
endif()

add_library(windows_media SHARED
    src/audio_discovery.cpp
    src/camera_discovery.cpp
    src/device_notifications.cpp
    src/dll_exports.cpp
    src/media_capabilities.cpp
)
target_compile_features(windows_media PRIVATE cxx_std_17)
target_compile_options(windows_media PRIVATE /EHsc)
target_compile_definitions(windows_media PRIVATE
    WINDOWS_MEDIA_EXPORTS
    UNICODE
    _UNICODE
    WIN32_LEAN_AND_MEAN
    NOMINMAX
)
target_include_directories(windows_media PUBLIC include PRIVATE src)
target_link_libraries(windows_media PRIVATE
    mfplat
    mf
    mfreadwrite
    mfuuid
    ole32
    propsys
    uuid
)
set_target_properties(windows_media PROPERTIES
    OUTPUT_NAME "windows_media"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/bin"
    RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_CURRENT_SOURCE_DIR}/bin"
    RUNTIME_OUTPUT_DIRECTORY_DEBUG "${CMAKE_CURRENT_SOURCE_DIR}/bin"
)

install(TARGETS windows_media RUNTIME DESTINATION native/bin)
