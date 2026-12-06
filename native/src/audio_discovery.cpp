#include "internal.h"

#include <sstream>
#include <stdexcept>

#include <audioclient.h>
#include <functiondiscoverykeys_devpkey.h>
#include <ksmedia.h>
#include <mmdeviceapi.h>
#include <propvarutil.h>
#include <wrl/client.h>

using Microsoft::WRL::ComPtr;

namespace {

std::wstring device_id(IMMDevice* device) {
    wchar_t* value = nullptr;
    if (FAILED(device->GetId(&value)) || !value) return {};
    std::wstring result(value);
    CoTaskMemFree(value);
    return result;
}

std::wstring friendly_name(IMMDevice* device) {
    ComPtr<IPropertyStore> store;
    if (FAILED(device->OpenPropertyStore(STGM_READ, &store))) return {};
    PROPVARIANT value;
    PropVariantInit(&value);
    std::wstring result;
    if (SUCCEEDED(store->GetValue(PKEY_Device_FriendlyName, &value)) && value.vt == VT_LPWSTR) {
        result = value.pwszVal;
    }
    PropVariantClear(&value);
    return result;
}

std::wstring representation(const WAVEFORMATEX* format) {
    if (format->wFormatTag == WAVE_FORMAT_IEEE_FLOAT) return L"float";
    if (format->wFormatTag == WAVE_FORMAT_EXTENSIBLE) {
        const auto* extended = reinterpret_cast<const WAVEFORMATEXTENSIBLE*>(format);
        if (extended->SubFormat == KSDATAFORMAT_SUBTYPE_IEEE_FLOAT) return L"float";
    }
    return L"pcm";
}

void append_format(
    std::wostringstream& out,
    bool& first,
    int rate,
    int bits,
    int channels,
    const std::wstring& repr,
    const wchar_t* mode,
    bool native,
    bool conversion) {
    if (!first) out << L",";
    first = false;
    out << L"{\"sample_rate\":" << rate
        << L",\"bits_per_sample\":" << bits
        << L",\"channels\":" << channels
        << L",\"representation\":\"" << repr
        << L"\",\"mode\":\"" << mode
        << L"\",\"native\":" << (native ? L"true" : L"false")
        << L",\"conversion_required\":" << (conversion ? L"true" : L"false") << L"}";
}

std::wstring formats_json(IAudioClient* client) {
    std::wostringstream out;
    out << L"[";
    bool first = true;
    WAVEFORMATEX* mix = nullptr;
    if (SUCCEEDED(client->GetMixFormat(&mix)) && mix) {
        append_format(out, first, mix->nSamplesPerSec, mix->wBitsPerSample,
                      mix->nChannels, representation(mix), L"shared_mix", true, false);
    }
    if (mix) CoTaskMemFree(mix);
    out << L"]";
    return out.str();
}

}  // namespace

namespace wm {

std::wstring enumerate_audio_json() {
    ComApartment apartment;
    if (FAILED(apartment.result())) throw std::runtime_error("COM initialization failed");

    ComPtr<IMMDeviceEnumerator> enumerator;
    HRESULT hr = CoCreateInstance(
        __uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL, IID_PPV_ARGS(&enumerator));
    if (FAILED(hr)) throw std::runtime_error("MMDeviceEnumerator creation failed");

    std::wstring default_id;
    std::wstring communications_id;
    ComPtr<IMMDevice> default_device;
    if (SUCCEEDED(enumerator->GetDefaultAudioEndpoint(eCapture, eConsole, &default_device))) {
        default_id = device_id(default_device.Get());
    }
    default_device.Reset();
    if (SUCCEEDED(enumerator->GetDefaultAudioEndpoint(eCapture, eCommunications, &default_device))) {
        communications_id = device_id(default_device.Get());
    }

    ComPtr<IMMDeviceCollection> collection;
    hr = enumerator->EnumAudioEndpoints(
        eCapture, DEVICE_STATE_ACTIVE | DEVICE_STATE_DISABLED | DEVICE_STATE_UNPLUGGED, &collection);
    if (FAILED(hr)) throw std::runtime_error("Audio endpoint enumeration failed");
    UINT count = 0;
    collection->GetCount(&count);

    std::wostringstream out;
    out << L"[";
    for (UINT index = 0; index < count; ++index) {
        ComPtr<IMMDevice> device;
        if (FAILED(collection->Item(index, &device))) continue;
        DWORD state = 0;
        device->GetState(&state);
        const std::wstring id = device_id(device.Get());
        const std::wstring name = friendly_name(device.Get());
        ComPtr<IAudioClient> client;
        const HRESULT activate_hr = device->Activate(
            __uuidof(IAudioClient), CLSCTX_ALL, nullptr, &client);
        const std::wstring capabilities = SUCCEEDED(activate_hr) ? formats_json(client.Get()) : L"[]";

        if (index) out << L",";
        out << L"{\"name\":\"" << json_escape(name)
            << L"\",\"device_id\":\"" << json_escape(id)
            << L"\",\"recording_name\":\"" << json_escape(name)
            << L"\",\"available\":" << (state == DEVICE_STATE_ACTIVE ? L"true" : L"false")
            << L",\"default\":" << (id == default_id ? L"true" : L"false")
            << L",\"default_communications\":"
            << (id == communications_id ? L"true" : L"false")
            << L",\"capabilities\":" << capabilities << L"}";
    }
    out << L"]";
    return out.str();
}

}  // namespace wm
