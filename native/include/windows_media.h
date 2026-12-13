#pragma once

#include <cstdint>

#ifdef WINDOWS_MEDIA_EXPORTS
#define WM_API extern "C" __declspec(dllexport)
#else
#define WM_API extern "C" __declspec(dllimport)
#endif

#define WM_CALL __cdecl

using wm_device_event_callback = void(WM_CALL*)(
    const wchar_t* device_kind,
    const wchar_t* action,
    const wchar_t* device_id,
    void* context);

// Returned JSON strings are allocated by the DLL and must be released with
// wm_free_string. Callbacks are valid only until wm_stop_monitoring returns.
WM_API int WM_CALL wm_initialize() noexcept;
WM_API void WM_CALL wm_shutdown() noexcept;
WM_API int WM_CALL wm_get_version(wchar_t* buffer, std::uint32_t capacity) noexcept;
WM_API int WM_CALL wm_get_last_error(wchar_t* buffer, std::uint32_t capacity) noexcept;
WM_API int WM_CALL wm_enumerate_cameras_json(wchar_t** json) noexcept;
WM_API int WM_CALL wm_enumerate_audio_json(wchar_t** json) noexcept;
// Synchronous Media Foundation camera capture. The caller owns the buffer;
// frames are returned as packed BGRA pixels from the native Source Reader.
WM_API int WM_CALL wm_start_camera_capture(
    const wchar_t* symbolic_link,
    std::uint32_t width,
    std::uint32_t height) noexcept;
WM_API int WM_CALL wm_read_camera_frame(
    std::uint8_t* buffer,
    std::uint32_t capacity,
    std::uint32_t* bytes_written,
    std::uint32_t* width,
    std::uint32_t* height) noexcept;
WM_API void WM_CALL wm_stop_camera_capture() noexcept;
WM_API void WM_CALL wm_free_string(wchar_t* value) noexcept;
WM_API int WM_CALL wm_start_monitoring(wm_device_event_callback callback, void* context) noexcept;
WM_API void WM_CALL wm_stop_monitoring() noexcept;
