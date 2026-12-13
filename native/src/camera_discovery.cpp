#include "internal.h"

#include <sstream>
#include <stdexcept>

#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <wrl/client.h>

using Microsoft::WRL::ComPtr;

namespace {

std::wstring allocated_attribute(IMFActivate* activate, REFGUID key) {
    wchar_t* value = nullptr;
    UINT32 length = 0;
    if (FAILED(activate->GetAllocatedString(key, &value, &length)) || !value) {
        return {};
    }
    std::wstring result(value, length);
    CoTaskMemFree(value);
    return result;
}

bool compressed_subtype(const GUID& subtype) {
    if (subtype == MFVideoFormat_MJPG || subtype == MFVideoFormat_H264) return true;
    if (subtype == MFVideoFormat_HEVC) return true;
    return false;
}

std::wstring media_types_json(IMFMediaSource* source) {
    ComPtr<IMFSourceReader> reader;
    HRESULT hr = MFCreateSourceReaderFromMediaSource(source, nullptr, &reader);
    if (FAILED(hr)) return L"[]";

    std::wostringstream out;
    out << L"[";
    bool first = true;
    for (DWORD index = 0;; ++index) {
        ComPtr<IMFMediaType> type;
        hr = reader->GetNativeMediaType(MF_SOURCE_READER_FIRST_VIDEO_STREAM, index, &type);
        if (hr == MF_E_NO_MORE_TYPES) break;
        if (FAILED(hr)) continue;

        GUID subtype{};
        UINT32 width = 0, height = 0, rate_num = 0, rate_den = 1;
        UINT32 min_num = 0, min_den = 1, max_num = 0, max_den = 1;
        if (FAILED(type->GetGUID(MF_MT_SUBTYPE, &subtype)) ||
            FAILED(MFGetAttributeSize(type.Get(), MF_MT_FRAME_SIZE, &width, &height))) {
            continue;
        }
        const bool has_min = SUCCEEDED(MFGetAttributeRatio(
            type.Get(), MF_MT_FRAME_RATE_RANGE_MIN, &min_num, &min_den));
        const bool has_max = SUCCEEDED(MFGetAttributeRatio(
            type.Get(), MF_MT_FRAME_RATE_RANGE_MAX, &max_num, &max_den));
        // Some virtual cameras (including Smart Connect-style devices) expose
        // only a frame-rate range. Use its upper bound as the advertised mode
        // (the normal camera capture rate) instead of dropping the capability
        // and forcing a UI fallback. The range is still retained in the native
        // capability object for callers that need to validate other rates.
        const bool has_rate = SUCCEEDED(MFGetAttributeRatio(
            type.Get(), MF_MT_FRAME_RATE, &rate_num, &rate_den));
        if (!has_rate) {
            if (has_max) {
                rate_num = max_num;
                rate_den = max_den;
            } else if (has_min) {
                rate_num = min_num;
                rate_den = min_den;
            } else {
                continue;
            }
        }

        if (!first) out << L",";
        first = false;
        out << L"{\"pixel_format\":\"" << wm::json_escape(wm::video_subtype_name(subtype))
            << L"\",\"width\":" << width
            << L",\"height\":" << height
            << L",\"frame_rate\":" << wm::ratio_json(rate_num, rate_den)
            << L",\"frame_rate_min\":"
            << (has_min ? wm::ratio_json(min_num, min_den) : L"null")
            << L",\"frame_rate_max\":"
            << (has_max ? wm::ratio_json(max_num, max_den) : L"null")
            << L",\"compressed\":" << (compressed_subtype(subtype) ? L"true" : L"false")
            << L",\"native_type_id\":\"" << wm::json_escape(wm::guid_string(subtype))
            << L"\",\"source\":\"media_foundation\",\"default\":"
            << (index == 0 ? L"true" : L"false") << L"}";
    }
    out << L"]";
    return out.str();
}

}  // namespace

namespace wm {

std::wstring enumerate_cameras_json() {
    ComApartment apartment;
    if (FAILED(apartment.result())) throw std::runtime_error("COM initialization failed");

    ComPtr<IMFAttributes> attributes;
    HRESULT hr = MFCreateAttributes(&attributes, 1);
    if (FAILED(hr)) throw std::runtime_error("MFCreateAttributes failed");
    hr = attributes->SetGUID(
        MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE,
        MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_GUID);
    if (FAILED(hr)) throw std::runtime_error("Media Foundation source filter failed");

    IMFActivate** devices = nullptr;
    UINT32 count = 0;
    hr = MFEnumDeviceSources(attributes.Get(), &devices, &count);
    if (FAILED(hr)) throw std::runtime_error("MFEnumDeviceSources failed");

    std::wostringstream out;
    out << L"[";
    for (UINT32 index = 0; index < count; ++index) {
        if (index) out << L",";
        const std::wstring name = allocated_attribute(
            devices[index], MF_DEVSOURCE_ATTRIBUTE_FRIENDLY_NAME);
        const std::wstring link = allocated_attribute(
            devices[index], MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_SYMBOLIC_LINK);
        ComPtr<IMFMediaSource> source;
        const HRESULT activate_hr = devices[index]->ActivateObject(IID_PPV_ARGS(&source));
        const bool available = SUCCEEDED(activate_hr);
        const std::wstring capabilities = available ? media_types_json(source.Get()) : L"[]";
        if (source) source->Shutdown();

        out << L"{\"name\":\"" << json_escape(name)
            << L"\",\"device_id\":\"" << json_escape(link)
            << L"\",\"symbolic_link\":\"" << json_escape(link)
            << L"\",\"recording_name\":\"" << json_escape(name)
            << L"\",\"available\":" << (available ? L"true" : L"false")
            << L",\"capabilities\":" << capabilities << L"}";
        devices[index]->Release();
    }
    CoTaskMemFree(devices);
    out << L"]";
    return out.str();
}

}  // namespace wm
