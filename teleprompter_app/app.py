from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Slot, Signal
from PySide6.QtWidgets import QDialog, QMessageBox

from teleprompter_app.utils.config import ConfigManager, AppSettings
from teleprompter_app.ui.main_window import MainWindow
from teleprompter_app.speech.recognizer import RecognitionResult
from teleprompter_app.speech.vosk_engine import VoskSpeechRecognizer
from teleprompter_app.core.parser import ScriptParser, InputType
from teleprompter_app.core.tokenizer import ScriptTokenizer
from teleprompter_app.core.alignment import AlignmentEngine, RealtimeScriptMatcher
from teleprompter_app.audio.mic_manager import MicrophoneDevice, MicrophoneManager
from teleprompter_app.preview import PreviewController
from teleprompter_app.device_discovery.device_manager import DeviceManager
from teleprompter_app.system_profile import CameraProfile
from teleprompter_app.recording.session_controller import (
    RecordingSessionController,
    MODE_MAP,
    normalize_recording_mode,
)
from teleprompter_app.recording.session_paths import create_session_paths
from teleprompter_app.recording.script_subtitle_generator import ScriptSubtitleGenerator
from teleprompter_app.recording.subtitle_timeline import SubtitleTimeline
from teleprompter_app.utils.config import AppSettings, ConfigManager, SubtitleTimingMode
from teleprompter_app.recording.media_probe import media_description, probe_media, write_ffprobe_json
from teleprompter_app.recording.manifest import append_recording_manifest
from teleprompter_app.recording.ffmpeg_commands import bounded_preview_size
from teleprompter_app.system_probe import probe_recording_capabilities
from teleprompter_app.utils.media_tools import resolve_media_tool
from teleprompter_app.project_store import ProjectStore
from teleprompter_app.ui.project_browser import ProjectBrowserDialog

logger = logging.getLogger(__name__)

# PortAudio shared-mode inputs can accept resampled speech formats that the
# native WASAPI mix-format report intentionally omits. Probe these only for
# live highlighter input; recording continues to use native device profiles.
HIGHLIGHTER_SAMPLE_RATE_CANDIDATES = frozenset(
    {8000, 11025, 16000, 22050, 32000, 44100, 48000, 96000}
)


class RecognitionBridge(QObject):
    """Bridge between recognizer callbacks and Qt signals."""
    result_ready = Signal(RecognitionResult)
    status_changed = Signal(str)
    error_occurred = Signal(str)

    def on_result(self, result: RecognitionResult):
        self.result_ready.emit(result)

    def on_status(self, status: str):
        self.status_changed.emit(status)

    def on_error(self, message: str):
        self.error_occurred.emit(message)

class TeleprompterController(QObject):
    def __init__(self, qt_app=None, device_manager: DeviceManager | None = None, system_profile=None):
        super().__init__()
        self.qt_app = qt_app
        self.settings_manager = ConfigManager()
        self.settings = self.settings_manager.load()
        
        self.device_manager = device_manager
        if system_profile is None:
            from teleprompter_app.system_probe import probe_system
            system_profile = probe_system()
        self.system_profile = system_profile
        
        # Controllers
        self.preview_controller = PreviewController()
        self.recording_session = RecordingSessionController(ffmpeg_path="ffmpeg")
        self.recording_session.stopped.connect(self._on_recording_stopped)
        
        # Hardware Managers
        self.mic_manager = MicrophoneManager()
        
        # Core Logic
        self.parser = ScriptParser()
        self.tokenizer = ScriptTokenizer()
        self.alignment_engine = AlignmentEngine()
        self.realtime_matcher: RealtimeScriptMatcher | None = None
        
        # Recognition
        self.recognition_bridge = RecognitionBridge()
        self.recognizer: VoskSpeechRecognizer | None = None
        
        # UI
        self.window = MainWindow(self.settings, self.system_profile)
        
        # Timers
        self.recording_timer = QTimer(self)
        self.recording_timer.timeout.connect(self._update_recording_status)
        self.recording_started_at = None
        self._restart_preview_after_recording = False
        self._recognition_started_by_recording = False
        self.subtitle_generator: ScriptSubtitleGenerator | None = None
        self.subtitle_timeline: SubtitleTimeline = SubtitleTimeline()
        self.current_script_text: str = ""
        self.current_script_tokens: list = []
        self.current_recording_paths = None
        self.current_recording_mode = None
        self._is_recording = False
        self._preview_restart_pending = False
        self._preview_initialized = False
        self._preview_retry_count = 0
        
        # Highlighter clock for deterministic progression during recording
        self.highlighter_timer = QTimer(self)
        self.highlighter_timer.timeout.connect(self._advance_highlighter)
        self.current_highlight_index = -1
        
        self._connect_signals()
        if self.device_manager is not None:
            self.device_manager.profile_refreshed.connect(self._on_profile_updated)
            self.device_manager.refresh_failed.connect(self._on_device_refresh_failed)
            self.device_manager.devices_changed.connect(self._on_device_event)
        
        # Initial state
        self.window.main_controls.populate_preview_cameras(self.system_profile.cameras)
        self._refresh_microphones()
        self.apply_settings(self.settings.to_dict())
        self._load_dummy_script()

    def _connect_signals(self):
        # UI -> Controller
        self.window.script_file_selected.connect(self.load_script)
        self.window.script_pasted.connect(self.on_script_pasted)
        self.window.projects_requested.connect(self._open_project_browser)
        self.window.start_requested.connect(self.start_listening)
        self.window.stop_requested.connect(self.stop_listening)
        self.window.rewind_requested.connect(self.rewind_script)
        self.window.settings_changed.connect(self.apply_settings)
        self.window.microphones_refresh_requested.connect(self._refresh_microphones)
        self.window.select_recording_dir_requested.connect(self._select_recording_directory)
        self.window.start_recording_requested.connect(self.start_recording)
        self.window.stop_recording_requested.connect(self.stop_recording)
        self.window.background_mode_changed.connect(self._on_background_mode_changed)
        self.window.preview_resolution_changed.connect(self._on_preview_resolution_changed)
        self.window.preview_camera_changed.connect(self._on_preview_camera_changed)
        self.window.background_color_changed.connect(self._on_background_color_changed)
        self.window.camera_transform_changed.connect(self._on_camera_transform_changed)
        self.window.config_saved.connect(self._on_config_saved)
        self.window.app_settings_changed.connect(self._on_app_settings_changed)
        # Config dialog → Controller: keep system_profile in sync after verification
        self.window.profile_updated.connect(self._on_profile_updated)
        
        # Preview -> UI
        self.preview_controller.frame_ready.connect(self._on_preview_frame)
        self.preview_controller.fps_ready.connect(self.window.preview_overlay.set_fps)
        self.preview_controller.error.connect(self._on_preview_error)
        
        # Recording -> UI
        self.recording_session.started.connect(self._on_recording_started)
        self.recording_session.stopped.connect(self._on_recording_stopped)
        self.recording_session.error.connect(self._on_recording_error)
        self.recording_session.performance_warning.connect(self._on_performance_warning)
        self.recording_session.preview_frame_ready.connect(self.window.preview_overlay.set_frame)
        
        # Recognition -> Controller/UI
        self.recognition_bridge.result_ready.connect(self._on_recognition_result)
        self.recognition_bridge.status_changed.connect(self.window.set_status)
        self.recognition_bridge.error_occurred.connect(self._on_recognition_error)
        
        # Highlighter -> Timeline
        self.window.teleprompter.word_highlighted.connect(self._on_word_highlighted)
        
        # Manual Navigation
        self.window.next_word_requested.connect(self._advance_to_next_word)
        self.window.prev_word_requested.connect(self._rewind_to_prev_word)
        self.window.next_phrase_requested.connect(self._advance_to_next_phrase)
        self.window.prev_phrase_requested.connect(self._rewind_to_prev_phrase)
        
        # Internal state for speech debouncing
        self._last_speech_highlight_time = 0.0
        # A matcher may advance while the UI debounce interval is active. Keep
        # that result so the next callback paints the latest stable word
        # instead of losing it between partial hypotheses.
        self._pending_speech_index: int | None = None

    @Slot(str)
    def _on_device_refresh_failed(self, message: str) -> None:
        logger.error("Device refresh failed: %s", message)
        self.window.set_status(f"Device refresh failed: {message}")

    @Slot(str, str, str)
    def _on_device_event(self, kind: str, action: str, device_id: str) -> None:
        self.window.set_status(f"{kind.title()} {action.replace('_', ' ')}")
        if action in {"disconnected", "availability_changed"}:
            logger.warning("Active hardware may be unavailable: %s", device_id)
            if kind == "camera":
                active = self.settings.recording_video_device
                profile = next((item for item in self.system_profile.cameras if item.device_id == device_id), None)
            else:
                active = self.settings.audio_device
                profile = next((item for item in self.system_profile.audio_inputs if item.device_id == device_id), None)
            if profile is not None and profile.ffmpeg_name == active:
                QMessageBox.warning(
                    self.window,
                    "Active device unavailable",
                    f"The selected {kind} “{profile.name}” is no longer available.",
                )

    def apply_settings(self, settings_dict: dict):
        previous = self.settings
        self.settings = self.settings.updated(settings_dict)
        mode = getattr(self.settings, "preview_background_mode", "color")
        self.settings = self.settings.updated({"use_camera_background": mode == "camera"})
        self.settings_manager.save(self.settings)
        
        # Update UI components
        self.window.apply_settings(self.settings)
        
        preview_fields = (
            "preview_background_mode",
            "preview_resolution",
            "preview_video_device",
            "recording_video_device",
            "background_color",
        )
        preview_changed = any(
            getattr(previous, field) != getattr(self.settings, field)
            for field in preview_fields
        )
        if not self._preview_initialized or preview_changed:
            self._preview_initialized = True
            self._update_preview_state()

    @Slot()
    def _select_recording_directory(self) -> None:
        """Choose and immediately apply the project output directory."""
        directory = self.window.choose_project_folder(self.settings.output_dir)
        if directory:
            self.apply_settings({"output_dir": directory})

    def _open_project_browser(self) -> None:
        """Close the editor window, choose a project, then reopen the editor."""
        # Create the dialog before closing the main window.  This keeps Qt's
        # quit-on-last-window-closed behavior from terminating the application
        # while the project chooser is being displayed.
        dialog = ProjectBrowserDialog(
            ProjectStore(), self.settings, self.settings_manager
        )
        self.window.close()
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_project_path:
            self.apply_settings({"output_dir": dialog.selected_project_path})
            self.window.set_project_name(dialog.selected_project_path)
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()
        else:
            # Keep the application usable if the project dialog is cancelled.
            self.window.show()

    def _update_preview_state(self):
        """Apply current preview mode from settings."""
        mode = getattr(self.settings, "preview_background_mode", "color")
        self._apply_background_mode(mode)

    def _apply_background_mode(self, mode: str) -> None:
        """Central handler for all preview background changes."""
        if mode == "none":
            self._stop_preview_and_clear()
            return

        if mode == "color":
            self._stop_preview_and_clear()
            self.window.preview_overlay.set_background_color(
                self.settings.background_color or "#000000"
            )
            return

        if mode == "camera":
            camera = self._resolve_preview_camera(self.settings)
            if camera is None:
                # No camera selected — fall back to color
                self._stop_preview_and_clear()
                return
            res_key = getattr(self.settings, "preview_resolution", "360p")
            width, height = self._preview_dimensions(camera, res_key)
            # Do not expose the configured solid-colour background while a
            # legacy capture device is warming up.  A camera preview should
            # never start as a misleading grey screen.
            self.window.preview_overlay.set_background_color("#000000")
            if camera.capability_source == "windows_media_foundation" and camera.symbolic_link:
                logger.info(
                    "Starting native Windows preview: camera=%s device_id=%s size=%sx%s",
                    camera.name,
                    camera.device_id or camera.symbolic_link,
                    width,
                    height,
                )
                self.preview_controller.start_native(camera.symbolic_link, width, height)
            elif camera.opencv_index >= 0:
                logger.info(
                    "Starting legacy OpenCV preview: camera=%s index=%s size=%sx%s",
                    camera.name,
                    camera.opencv_index,
                    width,
                    height,
                )
                self.preview_controller.start(camera.opencv_index, width, height)
            else:
                self._stop_preview_and_clear()
                self.window.set_status(
                    f"Preview unavailable for {camera.name}: no native capture identity"
                )
                return
            self.window.preview_overlay.enable_preview(True)

    def _stop_preview_and_clear(self) -> None:
        """Stop the preview worker and clear the preview frame."""
        self.preview_controller.stop(wait=False)
        self.window.preview_overlay.enable_preview(False)
        self.window.preview_overlay.clear_preview_frame()

    def _on_background_mode_changed(self, mode: str):
        # Use the same settings path as every other preview change.  This is
        # important after choosing a solid color: MainWindow.apply_settings()
        # must rebuild the teleprompter document with a transparent body before
        # the camera layer can be seen again.
        self.apply_settings(
            {
                "preview_background_mode": mode,
                "use_camera_background": mode == "camera",
            }
        )

    def _on_preview_resolution_changed(self, res: str):
        self.apply_settings({"preview_resolution": res})

    def _on_preview_camera_changed(self, cam_name: str):
        self.apply_settings({"preview_video_device": cam_name})

    def _on_background_color_changed(self, color: str) -> None:
        self.apply_settings({"background_color": color})

    def _on_camera_transform_changed(self, transform: str) -> None:
        self.apply_settings({"camera_transform": transform})

    def _on_config_saved(self):
        # Reload settings after config dialog closes
        loaded = self.settings_manager.load()
        self.apply_settings(loaded.to_dict())

    def _on_profile_updated(self, new_profile) -> None:
        """
        Called whenever the config dialog verifies encoders.
        Replaces the controller’s system_profile with the freshly-verified
        version so start_recording() never sees stale UNSUPPORTED states.
        """
        self.system_profile = new_profile
        self.window.system_profile = new_profile
        self.window.main_controls.populate_preview_cameras(new_profile.cameras)
        self._refresh_microphones()
        logger.info(
            "system_profile updated from config dialog — hw encoders: %s",
            [(e.name, e.state.value) for e in new_profile.hardware_encoders()],
        )

    def _ensure_recording_capabilities(self, required_encoder: str = "") -> None:
        """Attach FFmpeg data when the recording encoder profile is incomplete."""
        if self.system_profile.video_encoders and (
            not required_encoder
            or self.system_profile.encoder_by_name(required_encoder) is not None
        ):
            return
        recording = probe_recording_capabilities(resolve_media_tool("ffmpeg"))
        self.system_profile = self.system_profile.with_recording_capabilities(recording)
        self.window.system_profile = self.system_profile
        logger.info(
            "Loaded recording capabilities on demand: encoders=%d",
            len(self.system_profile.video_encoders),
        )

    def _refresh_microphones(self):
        if self.system_profile.discovery_backend == "windows_native":
            native_rates = {
                int(rate)
                for audio_input in self.system_profile.audio_inputs
                for _channels, _bits, rate in audio_input.formats
                if int(rate) > 0
            }
            devices = self.mic_manager.list_input_devices(
                HIGHLIGHTER_SAMPLE_RATE_CANDIDATES | native_rates
            )
            selected = self.settings.highlight_microphone_index
            if selected < 0:
                selected = self.settings.microphone_index
            self.window.set_microphones(devices, selected if selected >= 0 else None)
            return

        probed_rates = {
            rate
            for audio_input in self.system_profile.audio_inputs
            for _channels, _bits, rate in audio_input.formats
        }
        devices = self.mic_manager.list_input_devices(probed_rates)
        selected = self.settings.highlight_microphone_index
        if selected < 0:
            selected = self.settings.microphone_index
        self.window.set_microphones(devices, selected if selected >= 0 else None)

    @Slot(str, str)
    def load_script(self, file_path: str, input_mode: str = ""):
        try:
            path = Path(file_path)
            detected = self.parser.detect_input_type(path)
            # Known structured extensions are authoritative. The selector is
            # still useful for interpreting ambiguous plain-text files.
            mode = (
                detected
                if detected in {InputType.MARKDOWN, InputType.HTML}
                else (InputType(input_mode) if input_mode else detected)
            )
            parsed = self.parser.parse_file(path, mode)
            tokenized = self.tokenizer.tokenize_html(parsed.html)
            
            self.alignment_engine.set_tokens(tokenized.tokens)
            self.realtime_matcher = RealtimeScriptMatcher(tokenized.tokens)
            self._pending_speech_index = None
            self.current_script_text = parsed.plain_text
            self.current_script_tokens = tokenized.tokens
            self.window.set_document(
                tokenized.html, tokenized.tokens, parsed.plain_text
            )
            self.window.set_status(f"Loaded script: {path.name}")
        except Exception as e:
            logger.exception("Failed to load script")
            QMessageBox.critical(self.window, "Error", f"Failed to load script: {e}")

    @Slot(str)
    def on_script_pasted(self, text: str):
        """Handle raw text pasted from the editor."""
        if not text:
            return
            
        logger.info("Script updated via paste/editor.")
        parsed = self.parser.parse_text(text, InputType.PLAIN)
        tokenized = self.tokenizer.tokenize_html(parsed.html)
        
        self.current_script_text = parsed.plain_text
        self.current_script_tokens = tokenized.tokens
        
        # Load into UI
        self.window.set_document(tokenized.html, tokenized.tokens, text)
        
        # Load into alignment engine
        self.alignment_engine.set_tokens(tokenized.tokens)
        self.realtime_matcher = RealtimeScriptMatcher(tokenized.tokens)
        self._pending_speech_index = None
        
        self.current_highlight_index = -1
        self.window.set_status(f"Script loaded ({len(tokenized.tokens)} words)")

    def _load_dummy_script(self):
        dummy = (
            "Welcome to the AI Teleprompter. "
            "This application uses advanced speech recognition to track your voice. "
            "As you speak, the highlighter will follow your words automatically. "
            "You can also use manual keyboard navigation with the arrow keys. "
            "To edit this script, use the Script menu at the top."
        )
        self.on_script_pasted(dummy)

    @Slot()
    def start_listening(self, grammar: list[str] | None = None):
        if self.recognizer and self.recognizer.is_running:
            return
            
        if not self.alignment_engine.has_tokens:
            QMessageBox.warning(self.window, "No Script", "Please load a script first.")
            return

        try:
            if grammar is None and self.settings.speech_grammar_enabled:
                grammar = self._build_script_grammar()
            # Use the dedicated highlighting microphone if selected, otherwise fallback
            mic_index = self.settings.highlight_microphone_index
            if mic_index == -1:
                mic_index = self.settings.microphone_index
                
            self.recognizer = VoskSpeechRecognizer(
                model_path=self.settings.vosk_model_path,
                device_index=mic_index,
                sample_rate=self.settings.speech_sample_rate or self.settings.sample_rate,
                block_size=self.settings.speech_block_size or self.settings.audio_block_size,
                grammar=grammar,
                beam=self.settings.speech_beam,
                max_active=self.settings.speech_max_active,
            )
            self.recognizer.start(
                on_result=self.recognition_bridge.on_result,
                on_status=self.recognition_bridge.on_status,
                on_error=self.recognition_bridge.on_error,
            )
            self.window.set_listening(True)
        except Exception as e:
            logger.exception("Failed to start recognition")
            QMessageBox.critical(self.window, "Error", f"Could not start speech recognition: {e}")

    def _build_script_grammar(self) -> list[str]:
        """Build TalkPrompter-style bounded grammar from the current script."""
        import re

        words = re.findall(r"[a-z0-9']+", self.current_script_text.casefold())
        vocabulary = sorted(set(words))
        # Large grammars slow Vosk and can exceed its runtime grammar graph;
        # TalkPrompter falls back to open-vocabulary decoding above this size.
        if not vocabulary or len(vocabulary) > 1200:
            logger.info("Vosk grammar disabled for vocabulary size %d", len(vocabulary))
            return []
        vocabulary.extend(["[unk]", "[um]", "[uh]"])
        logger.info("Using script-constrained Vosk grammar (%d words)", len(vocabulary))
        return vocabulary

    @Slot()
    def stop_listening(self):
        if self.recognizer:
            self.recognizer.stop()
            self.recognizer = None
        self.window.set_listening(False)

    @Slot()
    def rewind_script(self):
        self.alignment_engine.reset()
        if self.realtime_matcher:
            self.realtime_matcher.reset()
        self.current_highlight_index = -1
        self._pending_speech_index = None
        self.window.highlight_word(-1)

    def _on_recognition_result(self, result: RecognitionResult):
        # Starting the recognizer explicitly enables live highlighting in every
        # subtitle timing mode. Timing mode still controls recording/subtitles.
        # Respect partial matching preference.
        if not self.settings.speech_partial_matching and not result.is_final:
            return

        # TalkPrompter-style stateful matching: each partial is the complete
        # current utterance, so match its tail against an anchored script
        # window instead of treating every callback as a new-word delta.
        now = time.monotonic()
        # Keep the visual debounce short. Recognition and matching continue
        # independently; a long repaint delay is perceived as speech lag.
        debounce_sec = max(0, self.settings.speech_debounce_ms or 30) / 1000.0

        if not hasattr(self, "realtime_matcher"):
            # Compatibility for lightweight controller tests and extensions
            # that inject the legacy alignment engine.
            self.realtime_matcher = None
        if self.realtime_matcher is None and not hasattr(self, "current_script_tokens"):
            matches = self.alignment_engine.align_in_window(
                result.words,
                start_index=max(0, self.current_highlight_index),
                window_size=self.settings.speech_lookahead or self.settings.speech_window_size or 20,
                fuzzy_threshold=90 - min(5, self.settings.speech_fuzzy_threshold) * 6,
            )
            if matches:
                self._last_speech_highlight_time = now
                self._move_highlight(matches[-1].token_index, source="speech")
            return
        if self.realtime_matcher is None:
            self.realtime_matcher = RealtimeScriptMatcher(getattr(self, "current_script_tokens", []))
        fuzzy = max(0.45, 0.78 - min(5, self.settings.speech_fuzzy_threshold) * 0.06)
        matched = self.realtime_matcher.process(
            result.words,
            forward_window=max(8, self.settings.speech_lookahead or self.settings.speech_window_size or 20),
            accept_threshold=fuzzy,
            reacquire_threshold=max(0.42, fuzzy - 0.08),
            min_words=self.settings.speech_phrase_match_min or 1,
        )
        if matched is not None and matched >= self.current_highlight_index:
            self._pending_speech_index = matched

        # Debounce only UI repainting, never matcher state. This preserves
        # TalkPrompter's streaming behavior while avoiding a flood of Qt
        # document updates for every partial hypothesis.
        pending = self._pending_speech_index
        if pending is not None and (
            self.settings.speech_instant_match
            or result.is_final
            or now - self._last_speech_highlight_time >= debounce_sec
        ):
            self._pending_speech_index = None
            self._last_speech_highlight_time = now
            self._move_highlight(pending, source="speech")

    def _move_highlight(self, index: int, source: str) -> None:
        """Central authoritative dispatcher for all highlight changes."""
        if index == self.current_highlight_index and index != -1:
            return
            
        # Permission logic:
        # 1. Manual/Keys are ALWAYS allowed for user control, unless in AUTO mode during recording
        #    (to prevent interference). Actually, let's allow it even in AUTO for emergency override.
        
        mode = self.settings.subtitle_timing_mode
        
        if source in ("keys", "manual"):
            # Always allowed
            self._pending_speech_index = None
            if self.realtime_matcher:
                self.realtime_matcher.seek(index)
        elif source == "timer":
            if mode != SubtitleTimingMode.AUTO:
                return
        elif source == "speech":
            # Speech is allowed whenever the user explicitly started listening.
            if not self.recognizer or not self.recognizer.is_running:
                return
        else:
            # Unknown source
            return

        # Update UI - this will trigger _on_word_highlighted via signal
        self.window.highlight_word(index)

    def _on_recognition_error(self, message: str):
        logger.error(f"Recognition Error: {message}")
        self.stop_listening()
        QMessageBox.critical(self.window, "Recognition Error", message)

    def _get_video_extension(self, settings: AppSettings) -> str:
        container = (getattr(settings, "container", "") or "").strip().lower().lstrip(".")
        if container in {"mkv", "mp4", "avi", "mov", "webm"}:
            return container
        return "mkv"

    def _get_audio_extension(self, settings: AppSettings) -> str:
        codec = (getattr(settings, "audio_codec", "") or "").strip().lower()
        mapping = {
            "flac": "flac",
            "libmp3lame": "mp3",
            "mp3": "mp3",
            "pcm_s16le": "wav",
            "aac": "m4a",
            "libopus": "opus",
            "opus": "opus",
        }
        return mapping.get(codec, "flac")

    def _resolve_recording_camera(self, settings: AppSettings):
        selected = (settings.recording_video_device or settings.video_device or "").strip()
        if selected:
            camera = self._find_camera(selected)
            if camera:
                return camera

        if len(self.system_profile.cameras) == 1:
            return self.system_profile.cameras[0]
        return None

    def _resolve_preview_camera(self, settings: AppSettings):
        selected = self.window.main_controls.current_preview_camera()

        # Explicit "no preview" selection
        if selected == "__none__":
            return None

        if selected == "__same_as_recording__":
            selected = (settings.recording_video_device or settings.video_device or "").strip()

        if selected:
            camera = self._find_camera(selected)
            if camera:
                return camera
        return None

    def _find_camera(self, selection: str) -> CameraProfile | None:
        """Resolve a camera by stable native identity with legacy fallbacks."""
        for camera in self.system_profile.cameras:
            if selection in {
                getattr(camera, "device_id", ""),
                getattr(camera, "symbolic_link", ""),
                getattr(camera, "ffmpeg_name", ""),
                getattr(camera, "name", ""),
            }:
                return camera
        return None

    @staticmethod
    def _preview_dimensions(camera: CameraProfile | None, requested: str) -> tuple[int, int]:
        """Resolve preview dimensions from discovered camera media types.

        Older settings stored labels such as ``360p``. Those values are
        migrated to the closest discovered height; new settings store the
        actual ``widthxheight`` capability value.
        """
        modes = [
            (mode.width, mode.height)
            for mode in (getattr(camera, "formats", ()) if camera else ())
            if mode.width > 0 and mode.height > 0
        ]
        if not modes:
            return (640, 360)
        requested_text = str(requested or "")
        for width, height in modes:
            if requested_text == f"{width}x{height}":
                return width, height
        digits = "".join(ch for ch in requested_text if ch.isdigit())
        if digits:
            target_height = int(digits)
            return min(modes, key=lambda size: abs(size[1] - target_height))
        return modes[0]

    def _same_camera(self, a: CameraProfile | None, b: CameraProfile | None) -> bool:
        if a is None or b is None:
            return False
        # Native discovery uses -1 for cameras that are not addressable through
        # OpenCV.  Treating two ``-1`` values as equal incorrectly classified
        # every pair of native cameras as the same device and paused the
        # independently selected preview camera during recording.
        for field in ("device_id", "symbolic_link"):
            left = str(getattr(a, field, "") or "")
            right = str(getattr(b, field, "") or "")
            if left and right:
                return left == right
        if a.ffmpeg_name and b.ffmpeg_name:
            return a.ffmpeg_name == b.ffmpeg_name
        left_index = getattr(a, "opencv_index", -1)
        right_index = getattr(b, "opencv_index", -1)
        return left_index >= 0 and right_index >= 0 and left_index == right_index

    def _cleanup_failed_recording_paths(self, paths):
        if not paths:
            return
        for path in (paths.video_path, paths.audio_path, paths.subtitle_path):
            try:
                if path.exists() and path.stat().st_size == 0:
                    path.unlink()
                    logger.info("Deleted empty failed recording file: %s", path)
            except Exception:
                logger.warning("Could not clean failed output: %s", path, exc_info=True)

    def _pause_preview_for_recording(self, message: str = "") -> None:
        self._restart_preview_after_recording = False
        try:
            if self.preview_controller and self.preview_controller.is_running():
                self._restart_preview_after_recording = True
                self.preview_controller.stop(wait=True)
            # Keep the last native frame visible while the recorder owns the
            # camera. Clearing it produces a misleading black/colour preview.
            # A second live native capture cannot safely open the same device;
            # the stream is restarted as soon as recording releases it.
            self.window.preview_overlay.set_preview_paused(False)
            if message:
                logger.info("%s; retaining the last native preview frame", message)
        except Exception:
            logger.exception("Could not pause preview before video recording")

    def _handoff_preview_to_recording(self) -> None:
        """Release the camera while retaining its last frame until FFmpeg takes over."""
        self._restart_preview_after_recording = False
        if self.preview_controller and self.preview_controller.is_running():
            self._restart_preview_after_recording = True
            self.preview_controller.stop(wait=True)
        self.window.preview_overlay.set_preview_paused(False)
        self.window.set_status("Switching live preview to the recording camera stream...")

    def _ensure_recognition_for_recording(self) -> None:
        if self.recognizer is None or not self.recognizer.is_running:
            self._recognition_started_by_recording = True
            
            grammar = self._build_script_grammar()
            self.start_listening(grammar=grammar)

    def _on_word_highlighted(self, index: int) -> None:
        self.current_highlight_index = index
        if self._is_recording and self.subtitle_timeline:
            self.subtitle_timeline.record_highlight(index)

    def _advance_highlighter(self) -> None:
        if not self._is_recording:
            return
        
        # Only auto-advance if we are in AUTO mode
        if self.settings.subtitle_timing_mode != SubtitleTimingMode.AUTO:
            self.highlighter_timer.stop()
            return

        self._advance_to_next_word()

    def _advance_to_next_word(self) -> None:
        next_index = self.current_highlight_index + 1
        if next_index < len(self.current_script_tokens):
            self._move_highlight(next_index, source="keys")
        else:
            self.highlighter_timer.stop()

    def _rewind_to_prev_word(self) -> None:
        prev_index = self.current_highlight_index - 1
        if prev_index >= -1:
            self._move_highlight(prev_index, source="keys")

    def _advance_to_next_phrase(self) -> None:
        if not self.subtitle_generator or not self.subtitle_generator.phrases:
            return
        
        # Find the first word of the next phrase
        for phrase_indices in self.subtitle_generator.phrases:
            if phrase_indices[0] > self.current_highlight_index:
                self._move_highlight(phrase_indices[0], source="keys")
                return

    def _rewind_to_prev_phrase(self) -> None:
        if not self.subtitle_generator or not self.subtitle_generator.phrases:
            return
            
        # Find the first word of the previous phrase
        for i in range(len(self.subtitle_generator.phrases) - 1, -1, -1):
            phrase_indices = self.subtitle_generator.phrases[i]
            if phrase_indices[0] < self.current_highlight_index:
                self._move_highlight(phrase_indices[0], source="keys")
                return
        
        # If none found, rewind to start
        self._move_highlight(-1, source="keys")

    @Slot()
    def start_recording(self):
        if not self._validate_recording_settings():
            return

        if self._is_recording:
            return

        paths = None
        try:
            # 1. Force settings mode from live UI data
            live_mode = self.window.main_controls.current_recording_mode()
            self.settings = self.settings.updated({"recording_mode": live_mode})

            logger.info("Start recording requested. live_mode=%r settings.recording_mode=%r", 
                        live_mode, self.settings.recording_mode)

            mode_key = normalize_recording_mode(self.settings.recording_mode)
            mode_spec = MODE_MAP.get(mode_key)
            if mode_spec is None:
                raise RuntimeError(f"Unsupported recording mode: {live_mode!r}")

            logger.info("Recording mode resolved before validation: mode=%r video=%s audio=%s srt=%s",
                        mode_key, mode_spec.video, mode_spec.audio, mode_spec.srt)

            # 2. Resolve recording camera only if video is needed
            recording_camera = None
            if mode_spec.video:
                recording_camera = self._resolve_recording_camera(self.settings)
                if recording_camera is None:
                    raise RuntimeError(
                        f"Video recording requested but no camera is selected. "
                        f"device={self.settings.recording_video_device or self.settings.video_device!r}"
                    )

                if self.settings.video_encoder_type == "hardware":
                    hw_enc = self.settings.hardware_encoder
                    if not hw_enc or hw_enc.lower() == "none":
                        raise RuntimeError("Hardware encoding selected but no hardware encoder is configured.")

                    from teleprompter_app.system_profile import EncoderState
                    from teleprompter_app.recording.encoder_probe import verify_encoder_usable

                    # Native discovery intentionally does not invoke FFmpeg.
                    # Load recording-only capabilities here when a persisted
                    # hardware selection reaches Start before Configure has
                    # published its encoder profile.
                    self._ensure_recording_capabilities(hw_enc)

                    enc_prof = self.system_profile.encoder_by_name(hw_enc)
                    if enc_prof is None:
                        raise RuntimeError(
                            f"Hardware encoder '{hw_enc}' is not known to this system. "
                            "Open Configure and re-select a hardware encoder."
                        )

                    # --------------------------------------------------------
                    # State machine:
                    #   AVAILABLE   → proceed immediately (no re-verify)
                    #   UNSUPPORTED → attempt lazy verification now
                    #   UNAVAILABLE → fail fast (already failed verification)
                    # --------------------------------------------------------
                    if enc_prof.state is EncoderState.UNAVAILABLE:
                        raise RuntimeError(
                            f"Hardware encoder '{hw_enc}' failed verification: {enc_prof.failure_reason}"
                        )

                    if enc_prof.state is EncoderState.UNSUPPORTED:
                        logger.info(
                            "Encoder '%s' is UNSUPPORTED — attempting lazy verification before recording.",
                            hw_enc,
                        )
                        from PySide6.QtWidgets import QApplication
                        from PySide6.QtCore import Qt
                        QApplication.setOverrideCursor(Qt.WaitCursor)
                        try:
                            usable, reason = verify_encoder_usable("ffmpeg", hw_enc)
                            if usable:
                                self.system_profile = self.system_profile.with_encoder_verification(
                                    hw_enc, EncoderState.AVAILABLE, ""
                                )
                                self.system_profile.save_encoder_cache()
                                enc_prof = self.system_profile.encoder_by_name(hw_enc)
                            else:
                                self.system_profile = self.system_profile.with_encoder_verification(
                                    hw_enc, EncoderState.UNAVAILABLE, reason
                                )
                                self.system_profile.save_encoder_cache()
                                raise RuntimeError(
                                    f"Hardware encoder '{hw_enc}' failed verification:\n{reason}"
                                )
                        finally:
                            QApplication.restoreOverrideCursor()

                    # At this point enc_prof.state must be AVAILABLE
                    if enc_prof is None or enc_prof.state is not EncoderState.AVAILABLE:
                        raise RuntimeError(
                            f"Hardware encoder '{hw_enc}' is not verified usable. "
                            "Open Configure to verify it first."
                        )

                    logger.info("Hardware encoder '%s' is AVAILABLE — proceeding.", hw_enc)

            # Resolve preview camera for conflict check
            preview_camera = self._resolve_preview_camera(self.settings)
            logger.info(
                "Camera routing: recording=%s (%s) preview=%s (%s)",
                recording_camera.name if recording_camera else None,
                recording_camera.device_id if recording_camera else None,
                preview_camera.name if preview_camera else None,
                preview_camera.device_id if preview_camera else None,
            )

            # 3. Handle Preview Conflict
            recording_preview_size = None
            if mode_spec.video:
                if self._same_camera(recording_camera, preview_camera):
                    # One camera cannot be opened by both the recorder and the
                    # legacy preview worker.  Hand the camera to the single
                    # recording stream and mirror its raw frame output to the
                    # viewfinder.  This is important for FFmpeg/DirectShow
                    # legacy profiles as well as Media Foundation profiles:
                    # stopping the preview worker and retaining its last frame
                    # makes the viewfinder appear frozen for the whole capture.
                    shared_preview = (
                        getattr(self.settings, "preview_enabled_during_recording", True)
                        and self.settings.preview_background_mode == "camera"
                    )
                    if shared_preview:
                        recording_preview_size = bounded_preview_size(
                            self._preview_dimensions(
                                recording_camera,
                                self.settings.preview_resolution,
                            )
                        )
                        self._handoff_preview_to_recording()
                    else:
                        self._pause_preview_for_recording(
                            "Preview paused: Recording uses the same camera"
                        )
                else:
                    # If preview is enabled, ensure it's running on its own camera
                    self._update_preview_state()
            
            # 4. Validate audio only if audio is needed
            if mode_spec.audio and not self.settings.audio_device:
                raise RuntimeError("Audio recording requested but no microphone is selected.")

            # 4. Prepare directory
            project_dir = self.settings.output_dir
            if not project_dir:
                project_dir = self.window.choose_project_folder()
                if not project_dir:
                    return
                self.apply_settings({"output_dir": project_dir})
                self.window.set_recording_directory(project_dir)

            output_root = Path(project_dir).expanduser().resolve()
            output_root.mkdir(parents=True, exist_ok=True)

            # 5. Create paths after validation
            paths = create_session_paths(
                output_root,
                video_ext=self._get_video_extension(self.settings),
                audio_ext=self._get_audio_extension(self.settings),
            )

            # 6. Store state
            self.current_recording_paths = paths
            self.current_recording_mode = mode_spec
            
            self._is_recording = True

            # 7. Start recognition if needed for highlighting
            if mode_spec.srt and self.settings.subtitle_timing_mode == SubtitleTimingMode.SPEECH:
                self._ensure_recognition_for_recording()

            # 8. Initialize script subtitle generator & timeline
            if mode_spec.srt:
                self.subtitle_generator = ScriptSubtitleGenerator(
                    self.current_script_text,
                    tokens=self.current_script_tokens
                )
                
                # Start at current position or 0
                start_idx = max(0, self.window.teleprompter.current_index)
                self.current_highlight_index = start_idx
                
                # In non-speech modes, we can highlight the start immediately.
                # In speech modes, we let the voice trigger the first highlight to keep T=0 accurate.
                if self.settings.subtitle_timing_mode not in (SubtitleTimingMode.SPEECH, SubtitleTimingMode.SPEECH_ASSISTED):
                    self.window.highlight_word(start_idx)

                
                # If in AUTO mode, start the highlighter clock
                if self.settings.subtitle_timing_mode == SubtitleTimingMode.AUTO:
                    wpm = self.settings.words_per_minute or 150
                    interval_ms = int(60000 / wpm)
                    self.highlighter_timer.start(interval_ms)
                
                # If in SPEECH or SPEECH_ASSISTED, ensure ASR is ready with grammar
                if self.settings.subtitle_timing_mode in (SubtitleTimingMode.SPEECH, SubtitleTimingMode.SPEECH_ASSISTED):
                    self._ensure_recognition_for_recording()
                
                logger.info("Script subtitle generator & timeline started (Mode: %s).", self.settings.subtitle_timing_mode)

            # 9. Start session
            self.recording_session.start(
                settings=self.settings,
                camera=recording_camera,
                paths=paths,
                preview_size=recording_preview_size,
            )
            
            self.window.main_controls.set_recording_state(True)
            self.window.set_status(f"Recording session {paths.session_id} in progress...")

        except Exception as e:
            logger.exception("Failed to start recording")
            self._is_recording = False
            self.window.set_recording(False)
            
            if self.subtitle_generator:
                try:
                    self.subtitle_generator.stop()
                except Exception:
                    pass
                self.subtitle_generator = None
            
            if paths:
                self._cleanup_failed_recording_paths(paths)

            if self._restart_preview_after_recording:
                self._schedule_preview_restart()

            QMessageBox.critical(self.window, "Recording Error", str(e))

    @Slot()
    def stop_recording(self):
        if not self._is_recording:
            return
        try:
            if self.recording_session:
                self.recording_session.stop()

            if self.subtitle_generator:
                try:
                    self.highlighter_timer.stop()
                    # recording_started_at is monotonic; mixing it with wall
                    # clock time produced an invalid subtitle duration.
                    duration = (
                        time.monotonic() - self.recording_started_at
                        if self.recording_started_at is not None
                        else None
                    )
                    # Write both SRT versions simultaneously using captured timeline
                    self.subtitle_generator.write_all(
                        self.current_recording_paths.subtitle_path,
                        timeline=self.subtitle_timeline,
                        mode=self.settings.subtitle_mode,
                        max_duration=duration
                    )
                finally:
                    self.subtitle_generator = None
                    self.subtitle_timeline = SubtitleTimeline()

            if self._recognition_started_by_recording:
                self.stop_listening()
                self._recognition_started_by_recording = False

            self.recording_timer.stop()
            self._is_recording = False
            self.window.set_recording(False)
        except Exception as e:
            logger.exception("Failed to stop recording")
            self._is_recording = False
            self.window.set_recording(False)
            QMessageBox.critical(self.window, "Recording Error", str(e))

    def _on_recording_started(self):
        self.recording_started_at = time.monotonic()
        if self.subtitle_timeline:
            self.subtitle_timeline.start()
            
        self.recording_timer.start(1000)
        self.window.set_recording(True, "Recording...")
        self.window.set_status("Recording in progress...")

    def _on_recording_stopped(self, return_code: int | None = None):
        if not self._is_recording:
            logger.debug("Ignoring duplicate recording stopped event")
            return

        logger.info("Recording stopped. return_code=%r", return_code)
        self._is_recording = False
        recording_duration = (
            time.monotonic() - self.recording_started_at
            if self.recording_started_at is not None
            else None
        )
        self.recording_started_at = None
        self.recording_timer.stop()
        
        generated_subtitle_paths = []
        if self.subtitle_generator:
            try:
                self.highlighter_timer.stop()
                # Use cached started_at if still available, or just save full script
                generated_subtitle_paths = self.subtitle_generator.write_all(
                    self.current_recording_paths.subtitle_path,
                    timeline=self.subtitle_timeline,
                    mode=self.settings.subtitle_mode,
                    max_duration=recording_duration
                )
            finally:
                self.subtitle_generator = None
                self.subtitle_timeline = SubtitleTimeline()

        self.window.set_recording(False)
        self.window.statusBar().showMessage("Recording stopped.")
        self.window.preview_overlay.set_preview_paused(False)
        
        summary = "Recording complete:\n"
        if self.current_recording_paths:
            for path in [self.current_recording_paths.video_path, self.current_recording_paths.audio_path]:
                if path.exists():
                    write_ffprobe_json(path)
                    summary += f"- {media_description(path, probe_media(path))} ({path.stat().st_size / 1024 / 1024:.1f} MB)\n"
            for path in generated_subtitle_paths:
                if path.exists():
                    summary += f"- {path.name} — subtitles (SRT, {path.stat().st_size / 1024:.1f} KB)\n"

        if self.current_recording_paths:
            try:
                manifest_files = [
                    self.current_recording_paths.video_path,
                    self.current_recording_paths.audio_path,
                    *generated_subtitle_paths,
                ]
                manifest = append_recording_manifest(
                    self.current_recording_paths.root,
                    self.current_recording_paths.session_id,
                    manifest_files,
                    mode=normalize_recording_mode(self.settings.recording_mode),
                    duration_seconds=recording_duration,
                    return_code=return_code,
                )
                logger.info("Recording manifest updated: %s", manifest)
            except OSError:
                logger.exception("Could not update project recording manifest")

        if return_code is None or return_code == 0:
            self.window.set_status("Recording saved successfully.")
            QMessageBox.information(self.window, "Recording Complete", summary)
        else:
            self.window.set_status(f"Recording finished with code {return_code}")
            
        # Restart preview only if background mode is camera and preview was running before
        current_mode = getattr(self.settings, "preview_background_mode", "color")
        if current_mode == "none":
            # User chose No Preview — do not restart
            logger.debug("Preview not restarted: background mode is 'none'")
        elif getattr(self, "_restart_preview_after_recording", False):
            self._schedule_preview_restart()

    def _schedule_preview_restart(self) -> None:
        if self._preview_restart_pending:
            return
        self._preview_restart_pending = True
        QTimer.singleShot(750, self._restart_preview_after_recording_safe)

    def _restart_preview_after_recording_safe(self) -> None:
        self._preview_restart_pending = False
        if self.preview_controller and self.preview_controller.is_running():
            return
        
        # Resolve latest preview camera and restart
        self._update_preview_state()

    def _on_recording_error(self, message: str):
        logger.error(f"Recording Error: {message}")
        QMessageBox.critical(self.window, "Recording Error", message)
        self._on_recording_stopped(-1)

    def _on_app_settings_changed(self, values: dict) -> None:
        """Persist JSON-backed app preferences alongside normal settings."""
        self.settings = self.settings.updated(values)
        self.settings_manager.save(self.settings)
        self.window.set_status("App settings saved. Restart to apply discovery changes.")

    def _on_preview_error(self, message: str):
        logger.error(f"Preview Error: {message}")
        self.window.set_status(f"Preview Error: {message}")
        # DirectShow devices (especially virtual cameras) can briefly reject
        # the first open while FFmpeg discovery releases its handle. Retry a
        # few times instead of leaving the viewfinder on a blank background.
        if (
            getattr(self.settings, "preview_background_mode", "color") == "camera"
            and not self.preview_controller.is_running()
            and self._preview_retry_count < 3
        ):
            self._preview_retry_count += 1
            QTimer.singleShot(500, self._update_preview_state)
        else:
            self._preview_retry_count = 0

    def _on_preview_frame(self, image):
        """Forward frames and mark the legacy camera as successfully opened."""
        self._preview_retry_count = 0
        self.window.preview_overlay.set_frame(image)

    def _on_performance_warning(self, message: str):
        now = time.time()
        if now - getattr(self, "_last_perf_warning_time", 0) > 10:
            logger.warning(f"Performance Warning: {message}")
            self.window.statusBar().showMessage(f"⚠ {message}", 5000)
            self._last_perf_warning_time = now

    def _update_recording_status(self):
        if self.recording_started_at:
            elapsed = int(time.time() - self.recording_started_at)
            m, s = divmod(elapsed, 60)
            h, m = divmod(m, 60)
            # Use property or method to update timer on UI if available
            try:
                # MainWindow main_controls has no direct timer text setter, but we can emit a status
                self.window.set_status(f"Recording... {h:02d}:{m:02d}:{s:02d}")
            except Exception:
                pass

    def shutdown(self):
        logger.info("Application shutdown started")
        try:
            if self.recording_session:
                self.recording_session.stop()
        except Exception:
            logger.exception("Could not stop recording session during shutdown")

        try:
            if self.subtitle_generator:
                # If shutdown happens during recording, we still try to save what we can
                if self.current_recording_paths:
                    self.highlighter_timer.stop()
                    duration = (
                        time.monotonic() - self.recording_started_at
                        if self.recording_started_at is not None
                        else None
                    )
                    self.subtitle_generator.write_all(
                        self.current_recording_paths.subtitle_path,
                        timeline=self.subtitle_timeline,
                        mode=self.settings.subtitle_mode,
                        max_duration=duration
                    )
                self.subtitle_generator = None
                self.subtitle_timeline = SubtitleTimeline()
        except Exception:
            logger.exception("Could not stop subtitle generator during shutdown")

        try:
            if self.preview_controller:
                self.preview_controller.shutdown()
        except Exception:
            logger.exception("Could not stop preview during shutdown")

        try:
            self.stop_listening()
        except Exception:
            logger.exception("Could not stop recognition during shutdown")

        try:
            if self.device_manager:
                self.device_manager.shutdown()
        except Exception:
            logger.exception("Could not shut down device discovery backend")

        logger.info("Application shutdown complete")

    def _validate_recording_settings(self) -> bool:
        mode_key = normalize_recording_mode(self.settings.recording_mode)
        mode_spec = MODE_MAP.get(mode_key)
        if not mode_spec:
            return False

        # If SRT only, we just need a script
        if mode_spec.srt and not mode_spec.video and not mode_spec.audio:
            if not self.current_script_text:
                QMessageBox.critical(self.window, "No Script", "Please load a script before recording subtitles.")
                return False
            return True

        # Standard A/V checks
        if mode_spec.video and not self.settings.recording_video_device:
            QMessageBox.critical(self.window, "No Camera", "Please select a camera in Configure.")
            return False
        if mode_spec.audio and not self.settings.audio_device:
            QMessageBox.critical(self.window, "No Microphone", "Please select a microphone in Configure.")
            return False

        risk = self._encoding_risk_level(self.settings)
        if risk != "high":
            return True

        msg = QMessageBox(self.window)
        msg.setWindowTitle("High Performance Risk")
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setText("The selected encoding mode may not keep up in real-time at this resolution/FPS.")
        msg.setInformativeText(
            f"Target: {self.settings.resolution} @ {self.settings.fps} FPS\n"
            f"Encoder: {self.settings.software_encoder}\n\n"
            "This can produce frozen, stuttered, or incomplete video files."
        )
        
        copy_btn = msg.addButton("Use Camera Stream Copy", QMessageBox.ButtonRole.ActionRole)
        hw_btn = None
        best_hw = self._best_hardware_encoder()
        if best_hw:
            hw_btn = msg.addButton("Use Best Hardware Encoder", QMessageBox.ButtonRole.ActionRole)
        
        continue_btn = msg.addButton("Continue Anyway", QMessageBox.ButtonRole.AcceptRole)
        cancel_btn = msg.addButton(QMessageBox.StandardButton.Cancel)
        
        msg.exec()
        clicked = msg.clickedButton()
        
        if clicked == cancel_btn:
            return False
        elif clicked == copy_btn:
            self.settings = self.settings.updated({
                "video_encoder_type": "copy",
                "video_codec_mode": "copy"
            })
            ConfigManager().save(self.settings)
            return True
        elif hw_btn and clicked == hw_btn:
            self.settings = self.settings.updated({
                "video_encoder_type": "hardware",
                "hardware_encoder": best_hw,
                "video_codec_mode": best_hw
            })
            ConfigManager().save(self.settings)
            return True
        
        return True

    def _encoding_risk_level(self, settings: AppSettings) -> str:
        if settings.video_encoder_type in ("copy", "hardware"):
            return "safe"

        try:
            w, h = map(int, settings.resolution.split("x"))
            fps = float(settings.fps)
            pixels_per_second = w * h * fps
        except (ValueError, TypeError):
            return "medium"

        codec = settings.software_encoder or settings.video_codec_mode or ""

        # Any lossless mode at 1080p60+ is high risk
        if codec in ("libx264_lossless", "lossless_h264", "ffv1", "lossless_ffv1"):
            if pixels_per_second >= 1920 * 1080 * 25:
                return "high"

        # High quality or standard at 4K25+ is high risk on low-end CPUs
        if pixels_per_second >= 3840 * 2160 * 25:
            return "high"

        return "medium"

    def _best_hardware_encoder(self) -> str | None:
        """Return the name of the best verified (AVAILABLE) hardware encoder."""
        from teleprompter_app.system_profile import EncoderState
        best = self.system_profile.best_hardware_encoder()
        if best and best.state == EncoderState.AVAILABLE:
            return best.name

        # If no AVAILABLE hardware encoder, see if there are any UNSUPPORTED ones we can verify
        unsupported = [e for e in self.system_profile.video_encoders if e.kind == "hardware" and e.state == EncoderState.UNSUPPORTED]
        if unsupported:
            logger.info("No verified hardware encoder found; attempting lazy verification on unverified encoders.")
            from teleprompter_app.recording.encoder_probe import verify_encoder_usable
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import Qt
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                for enc in unsupported:
                    usable, reason = verify_encoder_usable("ffmpeg", enc.name)
                    if usable:
                        self.system_profile = self.system_profile.with_encoder_verification(enc.name, EncoderState.AVAILABLE, "")
                        self.system_profile.save_encoder_cache()
                        return enc.name
                    else:
                        self.system_profile = self.system_profile.with_encoder_verification(enc.name, EncoderState.UNAVAILABLE, reason)
                        self.system_profile.save_encoder_cache()
            finally:
                QApplication.restoreOverrideCursor()
        return None

    def show(self):
        self.window.show()

    def run(self):
        self.show()
