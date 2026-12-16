"""Vosk-based offline streaming speech recognition."""

from __future__ import annotations

import os
os.environ["VOSK_LOG_LEVEL"] = "-1"

import audioop
import gc
import json
import logging
import re
import time
from collections import deque
from pathlib import Path
from threading import Condition, Event, Lock, Thread

from teleprompter_app.audio.audio_stream import AudioStream
from teleprompter_app.speech.recognizer import (
    ErrorCallback,
    RecognizedWord,
    RecognitionResult,
    ResultCallback,
    SpeechRecognizer,
    StatusCallback,
)
from teleprompter_app.core.tokenizer import normalize_word

logger = logging.getLogger(__name__)

DEFAULT_VOSK_SAMPLE_RATE = 16000
_SAMPLE_FREQUENCY_PATTERN = re.compile(
    r"^\s*--sample-frequency\s*=\s*(\d+)\s*$",
    re.MULTILINE,
)
_MODEL_CACHE_LOCK = Lock()
_CACHED_MODEL_PATH: Path | None = None
_CACHED_MODEL = None


class _ResultDispatcher:
    """Deliver recognition results without letting stale partials build up.

    Vosk runs on the capture thread.  A bounded queue and a single ordered
    dispatcher keep callback/UI work off that hot loop; partial hypotheses are
    coalesced so only the newest one is rendered.
    """

    def __init__(self, callback: ResultCallback, max_pending: int = 4) -> None:
        self._callback = callback
        self._max_pending = max(2, max_pending)
        self._pending: deque[RecognitionResult] = deque()
        self._condition = Condition()
        self._closing = False
        self.dropped_partials = 0
        self._thread = Thread(target=self._run, name="SpeechResultDispatcher", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def submit(self, result: RecognitionResult) -> None:
        with self._condition:
            if self._closing:
                return
            if not result.is_final:
                # Replace the newest queued partial rather than delaying it.
                if self._pending and not self._pending[-1].is_final:
                    self._pending[-1] = result
                    self.dropped_partials += 1
                else:
                    self._pending.append(result)
            else:
                # Final results are never discarded; remove stale partials to
                # make room and preserve the utterance boundary.
                self._pending = deque(item for item in self._pending if item.is_final)
                self._pending.append(result)
            while len(self._pending) > self._max_pending:
                item = self._pending.popleft()
                if not item.is_final:
                    self.dropped_partials += 1
            self._condition.notify()

    def close(self) -> None:
        with self._condition:
            self._closing = True
            self._condition.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._pending and not self._closing:
                    self._condition.wait(timeout=0.25)
                if not self._pending and self._closing:
                    return
                result = self._pending.popleft()
            try:
                self._callback(result)
            except Exception:
                logger.exception("Speech result callback failed")

try:
    from vosk import SetLogLevel
    SetLogLevel(-1) # Globally suppress noisy Vosk/Kaldi internal logs
except ImportError:
    pass


def detect_model_sample_rate(
    model_path: str | Path,
    fallback: int = DEFAULT_VOSK_SAMPLE_RATE,
) -> int:
    """Read the model's required waveform rate from its Kaldi configuration."""
    model_directory = Path(model_path).expanduser()
    for config_path in (
        model_directory / "conf" / "mfcc.conf",
        model_directory / "conf" / "model.conf",
    ):
        try:
            contents = config_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = _SAMPLE_FREQUENCY_PATTERN.search(contents)
        if match:
            sample_rate = int(match.group(1))
            if sample_rate > 0:
                return sample_rate
    return fallback


def load_cached_model(model_path: str | Path, model_class):  # noqa: ANN001, ANN201
    """Load one Vosk model per process and reuse it for later listening sessions."""
    global _CACHED_MODEL_PATH, _CACHED_MODEL

    resolved = Path(model_path).expanduser().resolve()
    with _MODEL_CACHE_LOCK:
        if _CACHED_MODEL is not None and _CACHED_MODEL_PATH == resolved:
            return _CACHED_MODEL
        model = model_class(str(resolved))
        # Retain only the current model so switching away from a large model
        # does not keep multiple multi-gigabyte graphs resident in memory.
        _CACHED_MODEL_PATH = resolved
        _CACHED_MODEL = model
        return model


class Pcm16Resampler:
    """Small stateful PCM16 mono resampler for device rates that are not 16 kHz."""

    def __init__(self, source_rate: int, target_rate: int) -> None:
        self.source_rate = source_rate
        self.target_rate = target_rate
        self._state = None

    @property
    def is_needed(self) -> bool:
        return self.source_rate != self.target_rate

    def convert(self, chunk: bytes) -> bytes:
        if not self.is_needed:
            return chunk
        converted, self._state = audioop.ratecv(
            chunk,
            2,
            1,
            self.source_rate,
            self.target_rate,
            self._state,
        )
        return converted


class VoskSpeechRecognizer(SpeechRecognizer):
    """Offline-first streaming recognizer using Vosk and microphone audio."""

    def __init__(
        self,
        model_path: str | Path,
        device_index: int | None,
        sample_rate: int = 16000,
        block_size: int = 4000,
        grammar: list[str] | None = None,
        beam: float = 13.0,
        max_active: int = 7000,
    ) -> None:
        self.model_path = Path(model_path).expanduser().resolve()
        self.device_index = device_index
        self.capture_sample_rate = sample_rate
        self.model_sample_rate = detect_model_sample_rate(self.model_path)
        # Retain this public attribute for callers that treat it as the Vosk rate.
        self.sample_rate = self.model_sample_rate
        min_block = 128
        max_block = max(min_block, self.capture_sample_rate // 10)
        self.block_size = max(min_block, min(block_size, max_block))
        self.grammar = grammar or []
        self.beam = beam
        self.max_active = max_active
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._stream: AudioStream | None = None
        self._running = False
        self.audio_started_at: float | None = None
        self._result_dispatcher: _ResultDispatcher | None = None

    @property
    def is_running(self) -> bool:
        return self._running

    def start(
        self,
        on_result: ResultCallback,
        on_status: StatusCallback | None = None,
        on_error: ErrorCallback | None = None,
    ) -> None:
        if self._running:
            return

        self._stop_event.clear()
        self._running = True
        self._result_dispatcher = _ResultDispatcher(on_result)
        self._result_dispatcher.start()
        self._thread = Thread(
            target=self._run,
            args=(on_status, on_error),
            name="VoskRecognitionThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._stream is not None:
            self._stream.stop()
            self._stream = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        self._running = False
        self.audio_started_at = None
        # Release temporary decoder/audio buffers promptly after a session.
        gc.collect()

    def _run(
        self,
        on_status: StatusCallback | None,
        on_error: ErrorCallback | None,
    ) -> None:
        try:
            model_path = Path(self.model_path).expanduser().resolve()

            if not model_path.exists():
                raise FileNotFoundError(f"Vosk model path does not exist: {model_path}")

            try:
                from vosk import KaldiRecognizer, Model
            except ImportError as exc:
                raise RuntimeError("Speech recognition requires the 'vosk' package.") from exc

            if on_status:
                on_status(self._model_status_message())

            # Large models can take several seconds to initialize.  Load (or
            # reuse) the model before opening the microphone so stale audio is
            # never queued and replayed after initialization.
            model = load_cached_model(model_path, Model)
            recognizer = self._create_recognizer(KaldiRecognizer, model)
            recognizer.SetWords(True)
            if hasattr(recognizer, "SetPartialWords"):
                recognizer.SetPartialWords(True)

            self._stream = AudioStream(
                device_index=self.device_index,
                sample_rate=self.capture_sample_rate,
                block_size=self.block_size,
            )
            opened_device = self._stream.start()
            self.audio_started_at = time.monotonic()
            resampler = Pcm16Resampler(opened_device.sample_rate, self.model_sample_rate)

            if on_status:
                fallback_note = f" {self._stream.last_status}" if self._stream.last_status else ""
                resample_note = (
                    f" Resampling {opened_device.sample_rate} Hz to {self.model_sample_rate} Hz for Vosk."
                    if resampler.is_needed
                    else ""
                )
                on_status(
                    f"Microphone ready: {opened_device.name} ({opened_device.host_api}), "
                    f"{opened_device.sample_rate} Hz.{resample_note}{fallback_note}"
                )

            if on_status:
                mode = "script grammar" if self._uses_runtime_grammar() else "full model"
                chunk_label = (
                    "PortAudio-selected buffer"
                    if opened_device.block_size == 0
                    else f"{opened_device.block_size} sample chunks"
                )
                on_status(f"Listening with {chunk_label} ({mode})...")

            stream = self._stream
            if stream is None:
                return

            for chunk in stream.chunks(self._stop_event):
                chunk = resampler.convert(chunk)
                if not chunk:
                    continue
                try:
                    accepted = recognizer.AcceptWaveform(chunk)
                except Exception as exc:
                    raise RuntimeError(
                        "Vosk rejected microphone audio after conversion to "
                        f"{self.model_sample_rate} Hz PCM16 mono. "
                        "Verify that the selected folder is a complete Vosk model."
                    ) from exc
                if accepted:
                    payload = json.loads(recognizer.Result())
                    result = self._payload_to_result(payload, is_final=True)
                    # TalkPrompter feeds the complete utterance hypothesis to
                    # its stateful matcher. Do the same so partial revisions
                    # can correct earlier words instead of being lost.
                    if result.words:
                        self._publish_result(result)
                else:
                    payload = json.loads(recognizer.PartialResult())
                    result = self._payload_to_result(payload, is_final=False)
                    if result.words:
                        self._publish_result(result)

            # Vosk keeps the final fragment in its decoder until Result() is
            # requested. Flush it on stop so the last spoken words are not
            # missing from highlighting or generated subtitles.
            try:
                payload = json.loads(recognizer.FinalResult())
            except Exception:
                payload = {}
            result = self._payload_to_result(payload, is_final=True)
            if result.words:
                self._publish_result(result)
            if on_status and self._stream is not None and self._stream.dropped_chunks:
                on_status(
                    f"Audio overload: {self._stream.dropped_chunks} capture chunks were dropped; "
                    "reduce microphone sample rate or model workload."
                )

        except Exception as exc:
            logger.exception("Vosk recognition failed")
            if on_error:
                on_error(str(exc))
        finally:
            if self._stream is not None:
                self._stream.stop()
                self._stream = None
            self._running = False
            self.audio_started_at = None
            dispatcher = self._result_dispatcher
            self._result_dispatcher = None
            if dispatcher is not None:
                if dispatcher.dropped_partials and on_status:
                    on_status(
                        f"Speech updates coalesced: {dispatcher.dropped_partials} stale partials skipped."
                    )
                dispatcher.close()
            if on_status and not self._stop_event.is_set():
                on_status("Recognition stopped")

    def _publish_result(self, result: RecognitionResult) -> None:
        dispatcher = self._result_dispatcher
        if dispatcher is not None:
            dispatcher.submit(result)

    def _payload_to_result(self, payload: dict, is_final: bool) -> RecognitionResult:
        text = payload.get("text") or payload.get("partial") or ""
        raw_words = payload.get("result") or payload.get("partial_result") or []

        if raw_words:
            words = [
                RecognizedWord(
                    word=str(item.get("word", "")),
                    start=item.get("start"),
                    end=item.get("end"),
                    confidence=item.get("conf"),
                    is_final=is_final,
                )
                for item in raw_words
                if item.get("word")
            ]
        else:
            words = [RecognizedWord(word=word, is_final=is_final) for word in text.split()]

        return RecognitionResult(text=text, words=words, is_final=is_final)

    def _create_recognizer(self, recognizer_class, model):  # noqa: ANN001
        # Vosk KaldiRecognizer constructor is sensitive to the 3rd argument.
        # If the model has HCLr.fst (small models), it MUST be a JSON list of words or None.
        
        if self._uses_runtime_grammar():
            try:
                return recognizer_class(model, self.model_sample_rate, json.dumps(self.grammar))
            except Exception:
                logger.exception("Could not create Vosk grammar recognizer; falling back to full model")

        # Standard creation for full models or fallback
        rec = recognizer_class(model, self.model_sample_rate)
        
        # Try to apply performance parameters if the recognizer supports it (post-init)
        # This is safer than the constructor and prevents crashes on small models
        try:
            if hasattr(rec, "SetParams"):
                config = {"config": {"beam": self.beam, "max_active": self.max_active}}
                rec.SetParams(json.dumps(config))
        except Exception:
            pass
            
        return rec

    def _model_status_message(self) -> str:
        size_mb = self._model_size_mb()
        model_name = self.model_path.name
        grammar_message = "Using script grammar to reduce latency." if self._uses_runtime_grammar() else "Using full model graph."
        if "lgraph" in model_name.lower() or size_mb >= 150:
            return (
                f"Loading large Vosk model ({model_name}, {size_mb:.0f} MB). "
                f"{grammar_message}"
            )
        return f"Loading Vosk model ({model_name}, {size_mb:.0f} MB). {grammar_message}"

    def _model_size_mb(self) -> float:
        try:
            size = sum(path.stat().st_size for path in self.model_path.rglob("*") if path.is_file())
        except OSError:
            return 0.0
        return size / (1024 * 1024)

    def _new_words_after_partial(
        self,
        final_words: list[RecognizedWord],
        emitted_partial_words: list[str],
    ) -> list[RecognizedWord]:
        final_normalized = [normalize_word(word.word) for word in final_words]
        if self._starts_with(final_normalized, emitted_partial_words):
            return final_words[len(emitted_partial_words) :]
        return final_words

    def _starts_with(self, words: list[str], prefix: list[str]) -> bool:
        if len(prefix) > len(words):
            return False
        return words[: len(prefix)] == prefix

    def _uses_runtime_grammar(self) -> bool:
        return bool(self.grammar and self._model_supports_runtime_grammar())

    def _model_supports_runtime_grammar(self) -> bool:
        graph_dir = self.model_path / "graph"
        return (graph_dir / "HCLr.fst").exists() and (graph_dir / "Gr.fst").exists()
