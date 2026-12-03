#include "internal.h"

#include <iomanip>
#include <iterator>
#include <objbase.h>
#include <sstream>

#include <mfapi.h>
#include <mfidl.h>

namespace wm {

ComApartment::ComApartment() noexcept
    : result_(CoInitializeEx(nullptr, COINIT_MULTITHREADED)),
      uninitialize_(SUCCEEDED(result_)) {
    if (result_ == RPC_E_CHANGED_MODE) {
        result_ = S_OK;
        uninitialize_ = false;
    }
}

ComApartment::~ComApartment() {
    if (uninitialize_) {
        CoUninitialize();
    }
}

std::wstring json_escape(const std::wstring& value) {
    std::wostringstream out;
    for (const wchar_t character : value) {
        switch (character) {
        case L'"': out << L"\\\""; break;
        case L'\\': out << L"\\\\"; break;
        case L'\b': out << L"\\b"; break;
        case L'\f': out << L"\\f"; break;
        case L'\n': out << L"\\n"; break;
        case L'\r': out << L"\\r"; break;
        case L'\t': out << L"\\t"; break;
        default:
            if (character < 0x20) {
                out << L"\\u" << std::hex << std::setw(4) << std::setfill(L'0')
                    << static_cast<unsigned int>(character) << std::dec;
            } else {
                out << character;
            }
        }
    }
    return out.str();
}

std::wstring guid_string(const GUID& value) {
    wchar_t buffer[64]{};
    StringFromGUID2(value, buffer, static_cast<int>(std::size(buffer)));
    return buffer;
}

std::wstring video_subtype_name(const GUID& subtype) {
    if (subtype == MFVideoFormat_MJPG) return L"mjpeg";
    if (subtype == MFVideoFormat_YUY2) return L"yuyv422";
    if (subtype == MFVideoFormat_NV12) return L"nv12";
    if (subtype == MFVideoFormat_RGB24) return L"rgb24";
    if (subtype == MFVideoFormat_RGB32) return L"rgb32";
    if (subtype == MFVideoFormat_H264) return L"h264";
    if (subtype == MFVideoFormat_HEVC) return L"hevc";
    return guid_string(subtype);
}

std::wstring ratio_json(UINT32 numerator, UINT32 denominator) {
    std::wostringstream out;
    out << L"{\"numerator\":" << numerator
        << L",\"denominator\":" << (denominator ? denominator : 1) << L"}";
    return out.str();
}

}  // namespace wm
