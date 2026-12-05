#include "internal.h"

#include <atomic>
#include <mutex>
#include <thread>

#include <dbt.h>
#include <devguid.h>
#include <initguid.h>
#include <mmdeviceapi.h>
#include <wiaintfc.h>
#include <wrl/client.h>

using Microsoft::WRL::ComPtr;

namespace {

std::mutex callback_mutex;
wm_device_event_callback event_callback = nullptr;
void* event_context = nullptr;
std::thread notification_thread;
std::atomic<DWORD> notification_thread_id{0};

const wchar_t* action_name(DWORD action) {
    switch (action) {
    case DBT_DEVICEARRIVAL: return L"connected";
    case DBT_DEVICEREMOVECOMPLETE: return L"disconnected";
    default: return L"changed";
    }
}

class AudioNotificationClient final : public IMMNotificationClient {
public:
    ULONG STDMETHODCALLTYPE AddRef() override { return ++references_; }
    ULONG STDMETHODCALLTYPE Release() override {
        const ULONG value = --references_;
        if (!value) delete this;
        return value;
    }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** object) override {
        if (!object) return E_POINTER;
        if (iid == __uuidof(IUnknown) || iid == __uuidof(IMMNotificationClient)) {
            *object = static_cast<IMMNotificationClient*>(this);
            AddRef();
            return S_OK;
        }
        *object = nullptr;
        return E_NOINTERFACE;
    }
    HRESULT STDMETHODCALLTYPE OnDeviceStateChanged(LPCWSTR id, DWORD) override {
        wm::notify(L"microphone", L"availability_changed", id); return S_OK;
    }
    HRESULT STDMETHODCALLTYPE OnDeviceAdded(LPCWSTR id) override {
        wm::notify(L"microphone", L"connected", id); return S_OK;
    }
    HRESULT STDMETHODCALLTYPE OnDeviceRemoved(LPCWSTR id) override {
        wm::notify(L"microphone", L"disconnected", id); return S_OK;
    }
    HRESULT STDMETHODCALLTYPE OnDefaultDeviceChanged(EDataFlow flow, ERole, LPCWSTR id) override {
        if (flow == eCapture) wm::notify(L"microphone", L"default_changed", id);
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE OnPropertyValueChanged(LPCWSTR id, const PROPERTYKEY) override {
        wm::notify(L"microphone", L"changed", id); return S_OK;
    }
private:
    std::atomic<ULONG> references_{1};
};

LRESULT CALLBACK notification_window_proc(HWND window, UINT message, WPARAM wparam, LPARAM lparam) {
    if (message == WM_DEVICECHANGE && lparam) {
        const auto* header = reinterpret_cast<DEV_BROADCAST_HDR*>(lparam);
        if (header->dbch_devicetype == DBT_DEVTYP_DEVICEINTERFACE) {
            const auto* info = reinterpret_cast<DEV_BROADCAST_DEVICEINTERFACE_W*>(lparam);
            wm::notify(L"camera", action_name(static_cast<DWORD>(wparam)), info->dbcc_name);
        }
    }
    if (message == WM_CLOSE) {
        DestroyWindow(window);
        return 0;
    }
    if (message == WM_DESTROY) {
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(window, message, wparam, lparam);
}

void notification_loop() {
    wm::ComApartment apartment;
    ComPtr<IMMDeviceEnumerator> audio_enumerator;
    AudioNotificationClient* audio_client = nullptr;
    if (SUCCEEDED(CoCreateInstance(
            __uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
            IID_PPV_ARGS(&audio_enumerator)))) {
        audio_client = new AudioNotificationClient();
        if (FAILED(audio_enumerator->RegisterEndpointNotificationCallback(audio_client))) {
            audio_client->Release();
            audio_client = nullptr;
        }
    }
    notification_thread_id = GetCurrentThreadId();
    const wchar_t* class_name = L"TeleprompterNativeDeviceNotifications";
    WNDCLASSW window_class{};
    window_class.lpfnWndProc = notification_window_proc;
    window_class.hInstance = GetModuleHandleW(nullptr);
    window_class.lpszClassName = class_name;
    RegisterClassW(&window_class);
    HWND window = CreateWindowExW(0, class_name, L"", 0, 0, 0, 0, 0,
                                  HWND_MESSAGE, nullptr, window_class.hInstance, nullptr);
    HDEVNOTIFY notification = nullptr;
    if (window) {
        DEV_BROADCAST_DEVICEINTERFACE_W filter{};
        filter.dbcc_size = sizeof(filter);
        filter.dbcc_devicetype = DBT_DEVTYP_DEVICEINTERFACE;
        filter.dbcc_classguid = GUID_DEVINTERFACE_IMAGE;
        notification = RegisterDeviceNotificationW(window, &filter, DEVICE_NOTIFY_WINDOW_HANDLE);
    }
    MSG message{};
    while (GetMessageW(&message, nullptr, 0, 0) > 0) {
        TranslateMessage(&message);
        DispatchMessageW(&message);
    }
    if (audio_enumerator && audio_client) {
        audio_enumerator->UnregisterEndpointNotificationCallback(audio_client);
        audio_client->Release();
    }
    if (notification) UnregisterDeviceNotification(notification);
    if (window && IsWindow(window)) DestroyWindow(window);
    UnregisterClassW(class_name, window_class.hInstance);
    notification_thread_id = 0;
}

}  // namespace

namespace wm {

void notify(const wchar_t* kind, const wchar_t* action, const wchar_t* id) noexcept {
    std::lock_guard lock(callback_mutex);
    if (event_callback) event_callback(kind, action, id ? id : L"", event_context);
}

int start_monitoring(wm_device_event_callback callback, void* context) {
    if (!callback) return E_INVALIDARG;
    stop_monitoring();
    {
        std::lock_guard lock(callback_mutex);
        event_callback = callback;
        event_context = context;
    }
    notification_thread = std::thread(notification_loop);
    return 0;
}

void stop_monitoring() noexcept {
    DWORD thread_id = notification_thread_id.load();
    for (int attempt = 0; !thread_id && notification_thread.joinable() && attempt < 100; ++attempt) {
        Sleep(1);
        thread_id = notification_thread_id.load();
    }
    if (thread_id) PostThreadMessageW(thread_id, WM_QUIT, 0, 0);
    if (notification_thread.joinable()) notification_thread.join();
    std::lock_guard lock(callback_mutex);
    event_callback = nullptr;
    event_context = nullptr;
}

}  // namespace wm
