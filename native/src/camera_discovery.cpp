#include "internal.h"

#include <sstream>
#include <stdexcept>
#include <mutex>
#include <cstring>

#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <wrl/client.h>

using Microsoft::WRL::ComPtr;

namespace {

std::mutex capture_mutex;
ComPtr<IMFSourceReader> capture_reader;
UINT32 capture_width = 0;
UINT32 capture_height = 0;
bool capture_com_initialized = false;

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

int start_camera_capture(const wchar_t* symbolic_link, UINT32 width, UINT32 height) {
    if (!symbolic_link || !*symbolic_link || width == 0 || height == 0) {
        return E_INVALIDARG;
    }
    std::lock_guard lock(capture_mutex);
    capture_reader.Reset();

    const HRESULT com_hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    if (FAILED(com_hr) && com_hr != RPC_E_CHANGED_MODE) return com_hr;
    capture_com_initialized = SUCCEEDED(com_hr);
    ComPtr<IMFAttributes> attributes;
    HRESULT hr = MFCreateAttributes(&attributes, 2);
    if (FAILED(hr)) {
        if (capture_com_initialized) CoUninitialize();
        capture_com_initialized = false;
        return hr;
    }
    hr = attributes->SetGUID(
        MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE,
        MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_GUID);
    if (FAILED(hr)) return hr;
    IMFActivate** devices = nullptr;
    UINT32 count = 0;
    hr = MFEnumDeviceSources(attributes.Get(), &devices, &count);
    if (FAILED(hr)) return hr;

    ComPtr<IMFMediaSource> source;
    for (UINT32 index = 0; index < count; ++index) {
        const std::wstring link = allocated_attribute(
            devices[index], MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_SYMBOLIC_LINK);
        if (link == symbolic_link) {
            devices[index]->ActivateObject(IID_PPV_ARGS(&source));
            break;
        }
    }
    for (UINT32 index = 0; index < count; ++index) devices[index]->Release();
    CoTaskMemFree(devices);
    if (!source) return MF_E_NOT_FOUND;

    ComPtr<IMFAttributes> reader_attributes;
    hr = MFCreateAttributes(&reader_attributes, 3);
    if (SUCCEEDED(hr)) {
        // Ask Media Foundation to insert the camera decoder/color converter.
        // This is required for MJPEG/H264/HEVC camera types that do not expose
        // RGB32 directly, and allows a hardware decoder when available.
        reader_attributes->SetUINT32(MF_SOURCE_READER_ENABLE_VIDEO_PROCESSING, TRUE);
        reader_attributes->SetUINT32(MF_READWRITE_ENABLE_HARDWARE_TRANSFORMS, TRUE);
    }
    hr = MFCreateSourceReaderFromMediaSource(
        source.Get(), reader_attributes.Get(), &capture_reader);
    if (FAILED(hr)) return hr;
    ComPtr<IMFMediaType> output_type;
    hr = MFCreateMediaType(&output_type);
    if (FAILED(hr)) return hr;
    output_type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    output_type->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_RGB32);
    hr = capture_reader->SetCurrentMediaType(
        MF_SOURCE_READER_FIRST_VIDEO_STREAM, nullptr, output_type.Get());
    if (FAILED(hr)) {
        capture_reader.Reset();
        return hr;
    }
    ComPtr<IMFMediaType> negotiated;
    hr = capture_reader->GetCurrentMediaType(
        MF_SOURCE_READER_FIRST_VIDEO_STREAM, &negotiated);
    if (FAILED(hr) || FAILED(MFGetAttributeSize(
        negotiated.Get(), MF_MT_FRAME_SIZE, &capture_width, &capture_height))) {
        capture_reader.Reset();
        if (capture_com_initialized) CoUninitialize();
        capture_com_initialized = false;
        return MF_E_INVALIDMEDIATYPE;
    }
    return 0;
}

int read_camera_frame(
    std::uint8_t* buffer,
    UINT32 capacity,
    UINT32* bytes_written,
    UINT32* width,
    UINT32* height) {
    if (!buffer || !bytes_written || !width || !height) return E_INVALIDARG;
    std::lock_guard lock(capture_mutex);
    if (!capture_reader) return MF_E_NOT_INITIALIZED;
    DWORD stream_flags = 0;
    ComPtr<IMFSample> sample;
    HRESULT hr = capture_reader->ReadSample(
        MF_SOURCE_READER_FIRST_VIDEO_STREAM, 0, nullptr, &stream_flags, nullptr, &sample);
    if (FAILED(hr)) return hr;
    if (stream_flags & MF_SOURCE_READERF_ENDOFSTREAM) return MF_E_END_OF_STREAM;
    if (!sample) return S_FALSE;
    ComPtr<IMFMediaBuffer> media_buffer;
    hr = sample->ConvertToContiguousBuffer(&media_buffer);
    if (FAILED(hr)) return hr;
    BYTE* data = nullptr;
    DWORD max_length = 0;
    DWORD current_length = 0;
    hr = media_buffer->Lock(&data, &max_length, &current_length);
    if (FAILED(hr)) return hr;
    const UINT32 required = capture_width * capture_height * 4;
    if (capacity < required || current_length < required) {
        media_buffer->Unlock();
        return HRESULT_FROM_WIN32(ERROR_INSUFFICIENT_BUFFER);
    }
    std::memcpy(buffer, data, required);
    media_buffer->Unlock();
    *bytes_written = required;
    *width = capture_width;
    *height = capture_height;
    return 0;
}

void stop_camera_capture() noexcept {
    std::lock_guard lock(capture_mutex);
    capture_reader.Reset();
    capture_width = 0;
    capture_height = 0;
    if (capture_com_initialized) CoUninitialize();
    capture_com_initialized = false;
}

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
