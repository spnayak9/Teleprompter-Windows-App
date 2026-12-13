#pragma once

#include "windows_media.h"

#include <functional>
#include <string>

#include <windows.h>
#include <mfapi.h>

namespace wm {

class ComApartment {
public:
    ComApartment() noexcept;
    ~ComApartment();
    HRESULT result() const noexcept { return result_; }
private:
    HRESULT result_;
    bool uninitialize_;
};

std::wstring json_escape(const std::wstring& value);
std::wstring guid_string(const GUID& value);
std::wstring video_subtype_name(const GUID& subtype);
std::wstring ratio_json(UINT32 numerator, UINT32 denominator);
std::wstring enumerate_cameras_json();
std::wstring enumerate_audio_json();
int start_camera_capture(const wchar_t* symbolic_link, UINT32 width, UINT32 height);
int read_camera_frame(std::uint8_t* buffer, UINT32 capacity, UINT32* bytes_written,
                      UINT32* width, UINT32* height);
void stop_camera_capture() noexcept;

void set_last_error(const std::wstring& message) noexcept;
std::wstring last_error() noexcept;

int start_monitoring(wm_device_event_callback callback, void* context);
void stop_monitoring() noexcept;
void notify(const wchar_t* kind, const wchar_t* action, const wchar_t* id) noexcept;

}  // namespace wm
