from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from teleprompter_app.utils.config import AppSettings
from teleprompter_app.system_profile import CameraProfile
from teleprompter_app.utils.media_tools import resolve_media_tool

logger = logging.getLogger(__name__)

VIDEO_SUFFIXES = {".mkv", ".mp4", ".avi", ".mov", ".webm"}
AUDIO_SUFFIXES = {".flac", ".mp3", ".wav", ".m4a", ".aac", ".opus"}


def bounded_preview_size(
    requested: tuple[int, int],
    maximum: tuple[int, int] = (640, 360),
) -> tuple[int, int]:
    """Limit live preview bandwidth while preserving aspect ratio and even sizes."""
    width, height = requested
    max_width, max_height = maximum
    scale = min(1.0, max_width / width, max_height / height)
    fitted_width = max(2, int(width * scale) // 2 * 2)
    fitted_height = max(2, int(height * scale) // 2 * 2)
    return fitted_width, fitted_height


# ---------------------------------------------------------------------------
# Encoder argument builders
# ---------------------------------------------------------------------------

def build_video_encoder_args(settings: AppSettings) -> list[str]:
    """
    Build the -c:v ... encoder arguments based on settings.

    Rules:
    - copy: always allowed, pass-through the camera stream unchanged
    - software: use libx264 / ffv1 / mjpeg depending on video_codec_mode
    - hardware: use hardware_encoder — NEVER allowed with empty hardware_encoder
    """
    enc_type = settings.video_encoder_type
    codec_mode = settings.video_codec_mode

    # --- Stream Copy (recommended for 4K) ---
    if (enc_type == "copy" or codec_mode == "copy") and settings.camera_transform == "none":
        return ["-c:v", "copy"]

    if enc_type == "copy" or codec_mode == "copy":
        # A transform requires decoded frames; stream copy cannot apply filters.
        return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p"]

    # --- Hardware Encoding ---
    if enc_type == "hardware":
        enc = (settings.hardware_encoder or "").strip()
        if not enc or enc.lower() == "none":
            raise RuntimeError(
                "Hardware encoding selected but hardware_encoder is empty or None. "
                "Select a hardware encoder or switch to Camera Stream Copy."
            )

        if "nvenc" in enc:
            return [
                "-c:v", enc,
                "-preset", "p4",
                "-rc", "vbr",
                "-cq", "19",
                "-b:v", "0",
                "-pix_fmt", "yuv420p",
            ]
        if "qsv" in enc:
            return [
                "-c:v", enc,
                "-global_quality", "20",
            ]
        if "amf" in enc:
            return [
                "-c:v", enc,
                "-quality", "speed",
                "-rc", "cqp",
                "-qp_i", "20",
                "-qp_p", "20",
                "-qp_b", "20",
                "-pix_fmt", "yuv420p",
            ]
        # Generic hardware fallback (e.g. future encoders)
        logger.warning("Unknown hardware encoder %r — using with no extra args", enc)
        return ["-c:v", enc]

    # --- Software Encoding ---
    # Resolve codec name from codec_mode or software_encoder field
    codec = settings.software_encoder or codec_mode or "libx264_hq"

    if codec in ("libx264_hq", "high_quality"):
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]

    if codec in ("libx264", "standard", "libx264_standard"):
        return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p"]

    if codec in ("libx264_lossless", "lossless_h264"):
        return ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "0"]

    if codec in ("ffv1", "lossless_ffv1"):
        return ["-c:v", "ffv1", "-level", "3", "-g", "1"]

    if codec == "mjpeg":
        return ["-c:v", "mjpeg", "-q:v", "2"]

    # Safe default
    logger.warning("Unrecognized codec_mode %r — falling back to libx264 ultrafast", codec)
    return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p"]


def _effective_encoder_metadata(settings: AppSettings) -> tuple[str, str, str]:
    """
    Return (encoder_type_label, codec_mode_label, hardware_encoder_name)
    that accurately describe what encoder will actually be used.

    Never returns "hardware" as encoder_type if hardware_encoder is empty.
    """
    enc_type = settings.video_encoder_type
    codec_mode = settings.video_codec_mode

    if (enc_type == "copy" or codec_mode == "copy") and settings.camera_transform == "none":
        return ("copy", "copy", "")

    if enc_type == "copy" or codec_mode == "copy":
        return ("software", "libx264", "")

    if enc_type == "hardware":
        enc = (settings.hardware_encoder or "").strip()
        if not enc or enc.lower() == "none":
            raise RuntimeError("Hardware encoding selected but no hardware encoder is configured")
        return ("hardware", codec_mode or enc, enc)

    # Software
    codec = settings.software_encoder or codec_mode or "libx264"
    return ("software", codec, "")


# ---------------------------------------------------------------------------
# Metadata helpers
# ---------------------------------------------------------------------------

def _base_metadata_args(kind: str, settings: AppSettings) -> list[str]:
    created = datetime.now(timezone.utc).isoformat()
    args = [
        "-metadata", "title=Teleprompter Recording",
        "-metadata", f"comment=Recorded by Teleprompter App ({kind})",
        "-metadata", f"creation_time={created}",
        "-metadata", "encoder=Teleprompter App + FFmpeg",
    ]
    device = getattr(settings, "video_device", "")
    if device:
        args.extend(["-metadata", f"camera={device}"])
    mic = getattr(settings, "audio_device", "")
    if mic:
        args.extend(["-metadata", f"microphone={mic}"])
    return args


def _video_metadata_args(settings: AppSettings) -> list[str]:
    args = _base_metadata_args("video", settings)
    encoder_type, codec_mode, hw_enc = _effective_encoder_metadata(settings)
    args.extend([
        "-metadata", f"video_encoder_type={encoder_type}",
        "-metadata", f"video_codec_mode={codec_mode}",
        "-metadata", f"hardware_encoder={hw_enc}",
    ])
    return args


# ---------------------------------------------------------------------------
# Input format helper
# ---------------------------------------------------------------------------

def _input_format_args(settings: AppSettings) -> list[str]:
    fmt = (settings.pixel_format or "").strip()
    kind = getattr(settings, "input_format_kind", "pixel_format")
    if not fmt:
        return []
    if kind == "vcodec":
        return ["-vcodec", fmt]
    return ["-pixel_format", fmt]


def _is_virtual_camera(camera: CameraProfile) -> bool:
    """Return whether a native camera identity belongs to a virtual endpoint.

    Windows exposes software cameras below ``root#camera#``.  Their DirectShow
    pins often reject an otherwise valid ``-video_size``/``-framerate`` request
    even though Media Foundation reports the mode.  Physical cameras continue
    to use explicit negotiated modes.
    """
    identity = " ".join(
        str(value or "")
        for value in (camera.symbolic_link, camera.device_id, camera.name)
    ).lower()
    return "root#camera#" in identity or "virtual" in identity


def camera_transform_filter(settings: AppSettings) -> str:
    """Return the FFmpeg filter matching the live-preview orientation."""
    return {
        "none": "",
        "hflip": "hflip",
        "vflip": "vflip",
        "rotate_180": "hflip,vflip",
        "rotate_90_cw": "transpose=clock",
        "rotate_90_ccw": "transpose=cclock",
    }.get(settings.camera_transform, "")


# ---------------------------------------------------------------------------
# Public command builders
# ---------------------------------------------------------------------------

def build_video_command(
    ffmpeg_path: str,
    settings: AppSettings,
    camera: CameraProfile,
    output_path: Path,
    preview_size: tuple[int, int] | None = None,
) -> list[str]:
    output_path = Path(output_path)
    if output_path.suffix.lower() not in VIDEO_SUFFIXES:
        raise RuntimeError(f"Invalid video output path: {output_path}")

    effective_settings = settings
    # Virtual cameras may advertise capabilities that differ from stale
    # persisted DirectShow defaults. Select a discovered mode before building
    # the command so FFmpeg receives a supported resolution and pixel format.
    camera_modes = tuple(getattr(camera, "formats", ()) or ())
    if camera_modes:
        requested = str(settings.resolution or "")
        matching = [
            mode for mode in camera_modes
            if mode.resolution == requested
            and mode.format_name == settings.pixel_format
            and mode.format_kind == settings.input_format_kind
        ]
        if not matching:
            matching = [mode for mode in camera_modes if mode.resolution == requested]
        if not matching:
            try:
                requested_height = int(requested.split("x", 1)[1])
            except (ValueError, IndexError):
                requested_height = 720
            matching = sorted(camera_modes, key=lambda mode: abs(mode.height - requested_height))[:1]
        if matching:
            try:
                requested_fps = float(settings.fps)
            except (TypeError, ValueError):
                requested_fps = 30.0
            mode = min(matching, key=lambda item: abs(float(item.fps) - requested_fps))
            if (
                mode.resolution != requested
                or mode.format_name != settings.pixel_format
                or mode.format_kind != settings.input_format_kind
                or abs(float(mode.fps) - requested_fps) > 0.01
            ):
                logger.warning(
                    "Camera %s does not advertise requested mode %s @ %.3g (%s/%s); using %s @ %.3g (%s/%s)",
                    camera.name,
                    requested or "(unset)",
                    requested_fps,
                    settings.pixel_format,
                    settings.input_format_kind,
                    mode.resolution,
                    mode.fps,
                    mode.format_name,
                    mode.format_kind,
                )
                effective_settings = replace(
                    settings,
                    resolution=mode.resolution,
                    fps=float(mode.fps),
                    pixel_format=mode.format_name,
                    input_format_kind=mode.format_kind,
                )

    res = effective_settings.resolution or "1280x720"
    try:
        width_str, height_str = res.split("x", 1)
        width, height = int(width_str), int(height_str)
    except (ValueError, AttributeError):
        width, height = 1280, 720

    # Scale buffers for high-res
    rtbuf = "1G" if width >= 3840 else str(settings.rtbufsize)
    queue = 2048 if width >= 3840 else int(settings.thread_queue_size)

    virtual_camera = _is_virtual_camera(camera)
    cmd = [
        resolve_media_tool("ffmpeg", ffmpeg_path),
        "-hide_banner",
        "-y",
        "-fflags", "+genpts",
        "-f", "dshow",
        "-rtbufsize", rtbuf,
        "-thread_queue_size", str(queue),
    ]

    if virtual_camera:
        # Do not force DirectShow options for virtual cameras.  Smart Connect
        # and similar software devices negotiate their pin format only when
        # FFmpeg is allowed to select the default advertised mode.
        logger.info(
            "Virtual camera %s detected; leaving DirectShow video mode unset for negotiation",
            camera.name,
        )
    else:
        cmd.extend([
            "-video_size", f"{width}x{height}",
            "-framerate", str(effective_settings.fps),
        ])

    # Media Foundation's subtype names do not always map to the DirectShow
    # pixel-format negotiation exposed by virtual cameras.  Let FFmpeg choose
    # the bridge format for native-discovered devices; forcing (for example)
    # yuyv422 is what causes Smart Connect to fail with "Could not set video
    # options" even though the mode is valid in Media Foundation.
    if camera.capability_source != "windows_media_foundation":
        cmd.extend(_input_format_args(effective_settings))
    cmd.extend([
        "-i", f"video={camera.ffmpeg_name}",
        "-map", "0:v:0",
        "-an",
    ])

    transform_filter = camera_transform_filter(effective_settings)
    if transform_filter:
        cmd.extend(["-vf", transform_filter])

    # Encoder args (raises RuntimeError if hardware type with no encoder)
    cmd.extend(build_video_encoder_args(effective_settings))

    # Sync and metadata
    # DirectShow sources can deliver repeated or irregular timestamps under
    # load. Rebuild a stable output timeline instead of preserving those gaps.
    cmd.extend(["-r", str(effective_settings.fps), "-fps_mode", "cfr"])
    cmd.extend(_video_metadata_args(effective_settings))

    cmd.append(str(output_path))

    # A second output from the same DirectShow input keeps the viewfinder live
    # without opening the physical camera a second time. Raw BGR frames are
    # consumed by FFmpegProcessWorker and never written to disk.
    if preview_size is not None:
        preview_width, preview_height = preview_size
        # Keep the pipe in camera orientation. PreviewOverlay applies the UI
        # transform once, while the recording output uses transform_filter.
        preview_filters = [
            f"scale={preview_width}:{preview_height}:force_original_aspect_ratio=decrease,"
            f"pad={preview_width}:{preview_height}:(ow-iw)/2:(oh-ih)/2"
        ]
        cmd.extend([
            "-map", "0:v:0",
            "-an",
            "-vf", ",".join(preview_filters),
            "-pix_fmt", "bgr24",
            "-f", "rawvideo",
            "pipe:1",
        ])
    logger.debug("Video command: %s", " ".join(cmd))
    return cmd


def build_audio_command(
    ffmpeg_path: str,
    settings: AppSettings,
    output_path: Path,
) -> list[str]:
    output_path = Path(output_path)
    if output_path.suffix.lower() not in AUDIO_SUFFIXES:
        raise RuntimeError(f"Invalid audio output path: {output_path}")

    if not settings.audio_device:
        raise RuntimeError("No audio device selected")

    codec = settings.audio_codec
    if codec == "wav_pcm":
        depth = getattr(settings, "recording_bit_depth", 16)
        codec = f"pcm_s{depth}le"

    cmd = [
        resolve_media_tool("ffmpeg", ffmpeg_path),
        "-hide_banner",
        "-y",
        "-f", "dshow",
        "-thread_queue_size", str(settings.thread_queue_size),
        "-i", f"audio={settings.audio_device}",
        "-vn",
        "-c:a", codec,
    ]

    if getattr(settings, "audio_bitrate", "") and settings.audio_codec in {"libmp3lame", "aac", "libopus"}:
        cmd.extend(["-b:a", settings.audio_bitrate])

    if getattr(settings, "recording_sample_rate", 0):
        cmd.extend(["-ar", str(settings.recording_sample_rate)])

    if getattr(settings, "recording_channels", 0):
        cmd.extend(["-ac", str(settings.recording_channels)])

    cmd.extend(_base_metadata_args("audio", settings))
    cmd.append(str(output_path))
    logger.debug("Audio command: %s", " ".join(cmd))
    return cmd
