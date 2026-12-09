# PySide6 to WinUI 3 Migration Reference and Bulk Plan

This document records the behavior that must be preserved while replacing the visible PySide6 desktop UI with WinUI 3. It is based on the current Python implementation, not on mock screens. Python remains the service/backend during the migration; WinUI becomes the user-facing shell.

## 1. Application entry and lifecycle

`teleprompter_app/main.py` creates the Qt application, loads `AppSettings` through `ConfigManager`, selects a discovery backend, initializes `DeviceManager`, constructs `TeleprompterController`, starts the IPC server on `127.0.0.1:8765`, starts device monitoring, and enters the Qt event loop. Normal launches show the PySide6 window. `--bridge-only` hides the Qt window and leaves Python running as a headless service for WinUI. Shutdown closes IPC, stops monitoring, stops preview/recognition/recording, and releases resources.

Startup backend selection is implemented by `ui/backend_selection_dialog.py`. It presents Windows-native discovery and FFmpeg legacy discovery, reports availability, performs discovery on a worker, supports retry/switch/exit, and persists `device_discovery_backend`. The WinUI migration must provide the equivalent selection and error recovery rather than silently forcing one backend.

## 2. Controller responsibilities and runtime state

`TeleprompterController` in `app.py` is the current application service. It owns:

- `AppSettings` persistence and settings application.
- `PreviewController` for camera capture and preview state.
- `RecordingSessionController` for FFmpeg processes.
- `MicrophoneManager` and `VoskSpeechRecognizer` for live recognition.
- `ScriptParser`, `ScriptTokenizer`, and `AlignmentEngine` for script processing.
- `SubtitleTimeline` and `ScriptSubtitleGenerator` for recorded subtitles.
- Current script text, token list, highlight index, recording paths, mode, and lifecycle flags.

The controller exposes a JSON-safe `ipc_snapshot()` containing status (`ready`/`recording`), backend identity, selected preview settings, speech sample rate, Vosk path, script text, cameras, and microphones. The snapshot must grow to include tokens/highlight position, device capabilities, model guidance, preview FPS/error, recording progress, completed files, and structured errors before the WinUI shell can reach feature parity.

## 3. Script import, normalization, and highlighting

`core/parser.py` supports plain text (`.txt`, `.text`), Markdown (`.md`, `.markdown`), and HTML (`.html`, `.htm`). It detects type from the extension, reads UTF-8, removes unsafe HTML nodes/comments, converts Markdown through the installed Markdown renderer, extracts readable HTML text, and produces normalized HTML plus plain text. HTML is intentionally treated as script content, so tags must never appear in the editor or teleprompter.

`core/tokenizer.py` uses `WORD_PATTERN` to wrap words in stable `span` elements with IDs such as `word-12` and `data-index`. Each `Token` retains source character offsets and optional rendered-document offsets. `normalize_word()` case-folds text, removes apostrophes/periods, and strips non-alphanumeric characters for matching. Script paragraphs and punctuation remain in the rendered document.

`core/alignment.py` performs exact, fuzzy, phrase, lookahead, duplicate-repeat, and confidence-aware matching. It maintains a pending phrase and accepts matches according to `speech_fuzzy_threshold`, `speech_window_size`, `speech_phrase_match_min`, `speech_lookahead`, and the configured recognition preset. WinUI must render the same current-word, completed-progress, and automatic-scroll states as `ui/teleprompter_view.py`.

`ui/script_editor.py` provides Apply/Close/Clear, Qt undo/redo, remove-special-characters, remove-line-breaks, and lowercase operations. The special-character operation replaces non-word characters and underscores with spaces while preserving whitespace; line-break removal collapses whitespace. The WinUI editor must preserve text until the user explicitly applies a transformation or clicks Apply.

## 4. Speech recognition and model behavior

`speech/vosk_engine.py` is an offline streaming recognizer. It detects the model's required rate from `conf/mfcc.conf` or `conf/model.conf`, caches only the active model, supports runtime grammar when `graph/HCLr.fst` and `graph/Gr.fst` exist, and applies optional Vosk beam/max-active parameters. It loads the model before opening the microphone so stale audio is not queued.

The recognizer opens `audio/audio_stream.py`, reads PCM16 mono chunks, resamples from the selected capture rate to the model rate with a stateful `audioop.ratecv` resampler, and emits partial/final `RecognitionResult` objects. It reports model size, grammar/full-model mode, selected host API, actual opened rate, resampling, and buffer size. Errors explicitly identify missing models, missing Vosk, invalid audio, and incomplete model folders.

`audio/mic_manager.py` queries sounddevice/PortAudio, filters input-capable devices, probes candidate rates using `check_input_settings`, removes system aliases, collapses host-API duplicates into one logical microphone, and stores a rate-to-device-index map. The highlighter rate list is therefore probe-derived; 8 kHz is preferred only when verified. Recording microphone settings are separate and must not be replaced by highlighter probing.

The settings panel also profiles a Vosk model: required input rate, model size, runtime grammar support, and guidance that lowercase, punctuation, and newlines are accepted because matching is normalized by the app. It discovers local language presets under Vosk model roots and offers browsing plus the official download page.

## 5. Device discovery backends

`device_discovery/base_backend.py` defines the backend contract: availability, initialization, camera/audio enumeration, capability queries, refresh, profile construction, monitoring, and shutdown. `BackendFactory` creates `windows_native` or `ffmpeg_legacy` implementations.

`windows_native_backend.py` loads the native Windows Media Foundation/MMDevice bridge from `native/bin`, enumerates cameras and WASAPI/MMDevice audio, reports native identifiers and capabilities, and supports device notifications. It must not call FFmpeg. `legacy_ffmpeg_backend.py` retains DirectShow/FFmpeg probing and compatibility diagnostics, but does not provide real-time native monitoring.

`device_models.py` defines backend-neutral `CameraDevice` and `AudioDevice`. `capability_models.py` defines camera pixel format/size/frame-rate and audio rate/bit-depth/channel/representation/mode metadata, plus backend capability flags. `DeviceManager` owns initialization, refresh coordination, monitoring callbacks, and shutdown.

## 6. Camera preview and visual behavior

`preview.py` runs `PreviewWorker` in a `QThread`. It tries DirectShow, Media Foundation, then OpenCV default capture; optionally requests a width/height; converts BGR to RGB; copies frames into `QImage`; emits FPS once per second; and retries if no frame arrives within two seconds. `PreviewController` serializes worker replacement, suppresses stale frames during camera changes, waits for native thread termination, and supports safe shutdown.

`ui_main.py` and `ui/main_window.py` display the preview behind teleprompter text. Background modes are no preview, solid color, and camera. Preview sizing must be bounded and aspect-preserving; the app must not resize the main window to the camera resolution. Camera transforms are `none`, horizontal flip, vertical flip, 180-degree rotation, and 90-degree rotations. The same transform must be represented consistently in the preview and recording command.

## 7. Recording pipeline

`recording/session_controller.py` normalizes the recording mode and coordinates independent audio/video FFmpeg workers. Supported modes are `srt only`, `audio only`, `video only`, `audio + srt`, `video + srt`, `audio + video`, and `audio + video + srt`. Video requires a selected camera; audio requires a selected microphone. Start/stop/error/performance-warning signals drive UI state.

`recording/ffmpeg_commands.py` builds DirectShow commands. Video supports stream copy, software codecs (`libx264`, lossless H.264, FFV1, MJPEG), and verified hardware encoders (NVENC, QSV, AMF). A transform disables stream copy and forces decoding. Commands set resolution, FPS, pixel format, RT buffer size, thread queue size, CFR output, metadata, and optional raw BGR preview output through `pipe:1`. Audio supports FLAC, WAV PCM, MP3/AAC/Opus, sample rate, bit depth, channels, bitrate, and metadata.

`recording/ffmpeg_process.py` runs FFmpeg in worker threads, parses progress, reads raw preview frames, emits performance warnings, and normalizes process return codes. `session_paths.py` creates unique session directories and sanitized extensions. `file_manager.py` tracks expected output files. `media_probe.py` uses ffprobe to validate files and produce descriptions/metadata JSON.

## 8. Subtitle generation and output reporting

`SubtitleTimeline` records token highlight timestamps. `ScriptSubtitleGenerator` groups tokens into punctuation/8-word phrases for v1 subtitles and emits one block per word for v2. Missing timestamps between matched tokens are interpolated; phrase and word blocks are bounded by recording duration and written as SRT. The completion UI must list every generated video, audio, and SRT file and show media properties such as container/type, resolution, FPS, duration, audio codec, channels, sample rate, and size.

## 9. Complete settings model

`utils/config.py` stores immutable `AppSettings` and migrates older codec fields. Settings include font family/size/color/style, highlight color/text color, scroll speed, input mode, background color, discovery backend, highlighter microphone/rate/block size, Vosk path/language/model size/preset, debounce/window/fuzzy/grammar/beam/max-active/lookahead/instant-match, keyboard shortcuts, recording devices, resolution/FPS/pixel format, copy/software/hardware encoding, codecs/presets/fallbacks, recording sample rate/bit depth/channels, recording mode/container/output directory, subtitle source/mode/timing/preset, queue/buffer settings, preview mode/resolution/camera/transform, and camera-during-recording behavior.

`ui_config.py` exposes these settings in scrollable Device, Video, Output, and Subtitles tabs. It validates selected camera/audio profiles, refreshes capability-driven choices, applies subtitle presets such as `effective_detection` and large-model smooth highlighting, warns when hardware encoding is unavailable, and saves only after validation.

## 10. IPC contract for WinUI

`bridge/ipc_server.py` is a threaded localhost HTTP server with protocol version `1`. `GET /health` returns service readiness; `GET /state` returns the controller snapshot; `POST /command` accepts `{name, args, request_id?}`, dispatches on the Qt thread, and returns an accepted request ID. Invalid payloads return 400; backend exceptions return structured 500 responses.

Existing command names are `start_listening`, `stop_listening`, `start_recording`, `stop_recording`, `rewind`, `set_preview`, `set_settings`, `update_script`, and `load_script`. Migration additions should include `refresh_devices`, `set_backend`, `open_config`, `apply_config`, `get_model_profile`, `refresh_recording_files`, and `shutdown`. Commands must be idempotent where practical, never block the WinUI UI thread, and include operation status/errors in subsequent state snapshots.

## 11. WinUI migration phases

## Current migration status (December 2026)

The shell and IPC foundation are operational: WinUI launches, polls `/state`, sends commands, opens scripts, edits text with undo/redo and transformations, selects project folders, applies text/highlight settings, and displays probed device/model capabilities. The latest slices also carry Python tokenizer spans and completed recording artifacts (video, audio, and generated SRT metadata) across IPC; the WinUI preview renders the active token in a distinct style, reports output files in its status bar, exposes real camera selection plus camera transform controls through `set_preview`, and receives Python preview frames through `/preview.jpg`.

Remaining parity work is explicit rather than hidden:

- Replace the text-only WinUI preview with a bounded camera frame surface and fitted transforms; Python still owns the mature preview controller.
- Port recording configuration tabs, subtitle presets, encoder validation/fallback, and all seven recording modes.
- Implement backend selection (Windows Native versus FFmpeg), Vosk preset/download UI, and model-load progress/error reporting.
- Add WinUI integration tests for every command/state transition and hardware-free preview/recording simulations.
- Complete packaging of the Python runtime, native DLL, FFmpeg tools, and optional models into a tested MSIX/MSI.

### Phase A: service contract and shell

Keep Python headless, add typed C# IPC models, health polling, reconnect handling, command correlation, and a shell status banner. Do not duplicate backend logic in C#.

### Phase B: script and teleprompter parity

Finish native file picking, editor transformations, tokenized preview markup, highlight updates, manual navigation, rewind, scroll speed, text style, colors, and input-mode selection.

### Phase C: settings and discovery parity

Port the complete `AppSettings` form, model guidance, microphone/rate probing results, Vosk presets, project folder selection, backend selection, native capability lists, refresh events, and retry/switch behavior.

### Phase D: preview parity

Implement a bounded WinUI preview surface, fitted aspect ratio, color/no-preview/camera backgrounds, transform control, camera selection, FPS/status reporting, stale-frame suppression, and safe camera handoff during recording.

### Phase E: recording and subtitles

Port configuration tabs and presets, start/stop progress, encoder validation/fallback, all seven recording modes, raw preview frames, subtitle timeline output, media probing, completion file lists, and metadata displays. Python remains the owner of FFmpeg command construction until parity tests pass.

### Phase F: packaging and retirement

Package WinUI, the Python runtime, dependencies, native discovery DLL, FFmpeg tools, and optional Vosk models. Test MSIX/MSI installation on a clean Windows machine, then remove the hidden Qt window only after all acceptance gates pass.

## 12. Test and acceptance matrix

Preserve the existing `tests/` coverage for config layout, device discovery, IPC, live highlighting, media metadata/tools, microphone rates, preview lifecycle/layout, project/Vosk settings, script import/editor, subtitle presets, and Vosk rates. Add WinUI integration tests for every IPC command and state transition. Manual tests must cover missing FFmpeg, missing native DLL, unsupported encoder, device unplug/replug, camera switching, preview-to-recording handoff, model-rate mismatch, large-model startup, HTML/Markdown paragraphs, all recording modes, generated SRT files, minimized-window layouts, and restart after an unclean shutdown.

Required verification commands remain:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q teleprompter_app
.\tools\test_winui_bridge.ps1
& "$env:ProgramFiles(x86)\Microsoft Visual Studio\18\BuildTools\MSBuild\Current\Bin\amd64\MSBuild.exe" .\winui\Teleprompter.WinUI\Teleprompter.WinUI.csproj /t:Build /p:Configuration=Debug /p:Platform=x64
```

The migration is complete only when the WinUI shell can perform every user-visible workflow listed above while the Python service remains behaviorally equivalent and no hardware/model/FFmpeg assumption is hidden in the C# layer.
