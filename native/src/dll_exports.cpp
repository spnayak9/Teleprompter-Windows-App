#include "internal.h"

#include <algorithm>
#include <cwchar>
#include <mutex>
#include <stdexcept>

#include <combaseapi.h>
#include <mfapi.h>
#include <mferror.h>

namespace {
std::mutex state_mutex;
std::mutex error_mutex;
std::wstring error_message;
bool media_foundation_started = false;

int copy_json(const std::wstring& json, wchar_t** output) {
    if (!output) return E_POINTER;
    *output = nullptr;
    const std::size_t bytes = (json.size() + 1) * sizeof(wchar_t);
    auto* allocation = static_cast<wchar_t*>(CoTaskMemAlloc(bytes));
    if (!allocation) return E_OUTOFMEMORY;
    wcscpy_s(allocation, json.size() + 1, json.c_str());
    *output = allocation;
    return 0;
}

template <typename Function>
int guarded(const wchar_t* operation, Function&& function) noexcept {
    try {
        return function();
    } catch (const std::exception& exception) {
        std::wstring message(operation);
        message += L": ";
        const std::string narrow(exception.what());
        message.append(narrow.begin(), narrow.end());
        wm::set_last_error(message);
        return E_FAIL;
    } catch (...) {
        wm::set_last_error(std::wstring(operation) + L": unknown native exception");
        return E_UNEXPECTED;
    }
}
}  // namespace

namespace wm {
void set_last_error(const std::wstring& message) noexcept {
    std::lock_guard lock(error_mutex);
    error_message = message;
}
std::wstring last_error() noexcept {
    std::lock_guard lock(error_mutex);
    return error_message;
}
}  // namespace wm

int WM_CALL wm_initialize() noexcept {
    return guarded(L"Initialization", [] {
        std::lock_guard lock(state_mutex);
        if (media_foundation_started) return 0;
        const HRESULT hr = MFStartup(MF_VERSION, MFSTARTUP_LITE);
        if (FAILED(hr)) {
            wm::set_last_error(L"MFStartup failed with HRESULT " + std::to_wstring(hr));
            return static_cast<int>(hr);
        }
        media_foundation_started = true;
        return 0;
    });
}

void WM_CALL wm_shutdown() noexcept {
    wm::stop_monitoring();
    std::lock_guard lock(state_mutex);
    if (media_foundation_started) {
        MFShutdown();
        media_foundation_started = false;
    }
}

int WM_CALL wm_get_version(wchar_t* buffer, std::uint32_t capacity) noexcept {
    if (!buffer || !capacity) return E_INVALIDARG;
    return wcscpy_s(buffer, capacity, L"1.0.0") == 0 ? 0 : E_INVALIDARG;
}

int WM_CALL wm_get_last_error(wchar_t* buffer, std::uint32_t capacity) noexcept {
    if (!buffer || !capacity) return E_INVALIDARG;
    const std::wstring message = wm::last_error();
    wcsncpy_s(buffer, capacity, message.c_str(), _TRUNCATE);
    return 0;
}

int WM_CALL wm_enumerate_cameras_json(wchar_t** json) noexcept {
    return guarded(L"Camera enumeration", [json] {
        if (!media_foundation_started) return static_cast<int>(MF_E_NOT_INITIALIZED);
        return copy_json(wm::enumerate_cameras_json(), json);
    });
}

int WM_CALL wm_enumerate_audio_json(wchar_t** json) noexcept {
    return guarded(L"Audio enumeration", [json] {
        return copy_json(wm::enumerate_audio_json(), json);
    });
}

int WM_CALL wm_start_camera_capture(
    const wchar_t* symbolic_link, std::uint32_t width, std::uint32_t height) noexcept {
    return guarded(L"Camera capture start", [symbolic_link, width, height] {
        const int code = wm::start_camera_capture(symbolic_link, width, height);
        if (code != 0) {
            wm::set_last_error(
                std::wstring(L"Camera capture start returned HRESULT ") +
                std::to_wstring(static_cast<std::uint32_t>(code)));
        }
        return code;
    });
}

int WM_CALL wm_read_camera_frame(
    std::uint8_t* buffer,
    std::uint32_t capacity,
    std::uint32_t* bytes_written,
    std::uint32_t* width,
    std::uint32_t* height) noexcept {
    return guarded(L"Camera frame read", [=] {
        return wm::read_camera_frame(buffer, capacity, bytes_written, width, height);
    });
}

void WM_CALL wm_stop_camera_capture() noexcept {
    wm::stop_camera_capture();
}

void WM_CALL wm_free_string(wchar_t* value) noexcept {
    CoTaskMemFree(value);
}

int WM_CALL wm_start_monitoring(wm_device_event_callback callback, void* context) noexcept {
    return guarded(L"Device monitoring", [callback, context] {
        return wm::start_monitoring(callback, context);
    });
}

void WM_CALL wm_stop_monitoring() noexcept {
    wm::stop_monitoring();
}
