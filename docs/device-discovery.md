# Device Discovery Backends

The application asks for a discovery engine before querying hardware on every normal launch. The last selection is only used as the next dialog's preselection; a backend is never changed silently.

## Windows native backend

Build the x64 DLL with Visual Studio 2022 Build Tools (Desktop development with C++), a Windows 10/11 SDK, and CMake 3.21 or newer:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build_native.ps1
```

The helper locates the Visual Studio toolchain, configures an x64 CMake build, and places `windows_media.dll` in `native/bin/`. Media Foundation enumerates device-advertised camera media types and exact rational frame rates. MMDevice identifies endpoints and defaults; WASAPI reports the shared mix format and validates exclusive PCM combinations. Notification callbacks trigger a background refresh.

## FFmpeg legacy backend

The legacy option runs the original DirectShow/FFmpeg probing code. Executables are resolved from `Driver/` or `binaries/ffmpeg/`, then configured paths and `PATH`. Recording and post-processing still require FFmpeg even when native discovery is selected.

## Manual hardware validation

For each backend, record discovery duration, device count, valid media combinations, process CPU/memory, and hot-plug latency; do not compare unmeasured values. Verify an integrated camera, USB camera, virtual camera, microphone defaults, connect/disconnect events, preview interruption, and application shutdown. Test both a missing DLL and missing FFmpeg binaries.

Known limitations: this environment has no Visual C++ toolchain, so the DLL was not compiled here. Camera-to-OpenCV and endpoint-to-PortAudio mapping uses normalized names/order where those APIs do not expose the Media Foundation/MMDevice identifier; duplicate friendly names require hardware validation. DirectShow supplementary symbolic-link mapping is not yet implemented.
