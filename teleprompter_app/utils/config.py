from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any

from teleprompter_app.utils.app_resources import (
    DEFAULT_APP_SETTINGS_FILE,
    USER_APP_SETTINGS_FILE,
    load_default_settings,
)


class SubtitleTimingMode(str, Enum):
    MANUAL = "manual"   # human-driven (keys)
    AUTO = "auto"       # timer-driven (WPM)
    SPEECH = "speech"   # voice-driven (alignment)
    SPEECH_ASSISTED = "speech_assisted" # voice + keys combined


class HighlightPreset(Enum):
    TURBO = "turbo"
    BALANCED = "balanced"
    STABLE = "stable"
    CUSTOM = "custom"


@dataclass(frozen=True, slots=True)
class AppSettings:
    """User-configurable application settings (Unified UI & Recorder)."""

    # UI / Teleprompter
    font_family: str = "Arial"
    font_size: int = 42
    text_color: str = "#f3f4f6"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    highlight_color: str = "#ffd166"
    highlight_text_color: str = "#101114"
    scroll_speed: int = 65
    input_mode: str = ""
    background_color: str = "#000000"
    device_discovery_backend: str = "windows_native"
    app_language: str = "en"
    prompt_discovery_on_launch: bool = True

    # Recognition
    # Recognition (Highlighter)
    microphone_index: int = -1  # Legacy: used for default speech if highlight_microphone_index is -1
    vosk_model_path: str = os.environ.get("VOSK_MODEL_PATH", "models/vosk-model-small-en-us-0.15")
    sample_rate: int = 16000
    audio_block_size: int = 1024
    
    # Speech-Driven Highlighting
    highlight_microphone_index: int = -1
    speech_debounce_ms: int = 100
    speech_window_size: int = 2
    speech_fuzzy_threshold: int = 2
    speech_partial_matching: bool = True
    speech_grammar_enabled: bool = True
    speech_filler_words: str = "[um], [uh], the, a, and, or, of, an"
    speech_sample_rate: int = 8000
    speech_block_size: int = 128
    
    # High-Performance Recognition Controls
    speech_preset: str = HighlightPreset.TURBO.value
    speech_model_type: str = "small" # small, large
    speech_language: str = "en-in" # en-us, hi, en-in, etc.
    
    speech_beam: float = 3.0
    speech_max_active: int = 300
    speech_instant_match: bool = True
    speech_lookahead: int = 5
    speech_phrase_match_min: int = 2 # Number of words for a match
    
    # Shortcuts
    shortcut_next_word: str = "Right,Space"
    shortcut_prev_word: str = "Left"
    shortcut_next_phrase: str = "PageDown"
    shortcut_prev_phrase: str = "PageUp"

    # Recorder - Devices
    video_device: str = ""
    audio_device: str = ""

    # Recorder - Video
    resolution: str = "1280x720"
    # Preserve fractional camera rates such as 29.97 (30000/1001).
    fps: float = 30.0
    pixel_format: str = "yuv420p"
    input_format_kind: str = "pixel_format"
    video_codec: str = "copy"  # Backward compatibility
    video_codec_mode: str = "copy"
    video_encoder_type: str = "copy"  # copy | software | hardware
    video_acceleration: str = "auto"  # auto | software | hardware
    hardware_encoder: str = ""
    software_encoder: str = "libx264"
    quality_preset: str = "camera_copy"
    hardware_preset: str = "balanced"
    allow_high_risk_lossless: bool = False
    auto_fallback_to_copy: bool = True
    lossless: bool = False  # Backward compatibility

    # Recorder - Audio
    recording_sample_rate: int = 48000
    recording_bit_depth: int = 16
    recording_channels: int = 1
    audio_codec: str = "flac"
    audio_bitrate: str = ""

    # Recorder - Global
    recording_mode: str = "audio + video + srt"
    recording_format: str = "both"
    output_dir: str = ""
    container: str = "mkv"
    recording_video_device: str = ""
    preview_video_device: str = "__same_as_recording__"
    preview_enabled_during_recording: bool = True
    
    # Subtitles
    subtitle_preset: str = "effective_detection"
    subtitle_source: str = "script"  # script | voice
    subtitle_mode: str = "word"     # phrase | word | both
    subtitle_timing_mode: SubtitleTimingMode = SubtitleTimingMode.SPEECH_ASSISTED
    words_per_minute: int = 150
    
    # Recorder - Performance
    rtbufsize: str = "200M"
    thread_queue_size: int = 512
    hw_accel: bool = False
    
    # Recorder - Advanced
    extra_ffmpeg_args: str = ""
    naming_pattern: str = "%d"

    # Preview
    use_camera_background: bool = False
    preview_resolution: str = "360p"
    preview_background_mode: str = "color"   # "none" | "color" | "camera"
    camera_transform: str = "none"  # none | hflip | vflip | rotate_180 | rotate_90_cw | rotate_90_ccw

    def updated(self, values: dict[str, Any]) -> "AppSettings":
        valid = {key: value for key, value in values.items() if hasattr(self, key)}
        return replace(self, **valid)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> "AppSettings":
        defaults = cls()
        clean = {key: values.get(key, getattr(defaults, key)) for key in defaults.to_dict()}
        
        # Migration logic
        if "video_codec" in values and "video_encoder_type" not in values:
            old_codec = values["video_codec"]
            if old_codec == "copy":
                clean["video_encoder_type"] = "copy"
                clean["video_codec_mode"] = "copy"
            elif old_codec in {"libx264_hq", "libx264_lossless", "ffv1"}:
                clean["video_encoder_type"] = "software"
                clean["video_codec_mode"] = old_codec
            elif old_codec in {"h264_nvenc", "h264_qsv", "h264_amf"}:
                clean["video_encoder_type"] = "hardware"
                clean["hardware_encoder"] = old_codec
                clean["video_codec_mode"] = old_codec
                
        return cls(**clean)


class ConfigManager:
    """Load tracked defaults and overlay ignored per-user JSON settings."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or USER_APP_SETTINGS_FILE
        self.default_path = DEFAULT_APP_SETTINGS_FILE
        self.legacy_path = Path.home() / ".ai_teleprompter" / "settings.json"

    def load(self) -> AppSettings:
        data: dict[str, Any] = load_default_settings()
        user_path = self.path
        # Read the old profile only when the new ignored file has not been
        # created, so existing installations keep their preferences once.
        if not user_path.exists() and self.path == USER_APP_SETTINGS_FILE and self.legacy_path.exists():
            user_path = self.legacy_path
        try:
            if user_path.exists():
                overrides = json.loads(user_path.read_text(encoding="utf-8"))
                if isinstance(overrides, dict):
                    data.update(overrides)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
        return AppSettings.from_dict(data)

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(settings.to_dict(), indent=2), encoding="utf-8")
