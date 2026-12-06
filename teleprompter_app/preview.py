from __future__ import annotations

import logging
import time

import cv2
from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage

logger = logging.getLogger(__name__)


def release_capture_safely(capture: cv2.VideoCapture) -> None:
    """Release a camera without letting driver shutdown errors escape the thread."""
    try:
        capture.release()
    except cv2.error as exc:
        logger.warning("OpenCV camera release failed during shutdown: %s", exc)
    except Exception:
        logger.warning("Camera release failed during shutdown", exc_info=True)


class PreviewWorker(QThread):
    frame_ready = Signal(QImage)
    fps_ready = Signal(float)
    error = Signal(str)

    def __init__(self, camera_index: int, width: int | None = None, height: int | None = None):
        super().__init__()
        self.camera_index = camera_index
        self.width = width
        self.height = height
        self._running = False

    def run(self) -> None:
        cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)

        try:
            if not cap.isOpened():
                self.error.emit(f"Could not open camera index {self.camera_index}")
                return

            if self.width and self.height:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)

            self._running = True
            frame_count = 0
            started_at = time.time()

            logger.info("Starting preview worker for camera index %s", self.camera_index)

            while self._running:
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.01)
                    continue

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w, ch = rgb.shape

                image = QImage(
                    rgb.data,
                    w,
                    h,
                    ch * w,
                    QImage.Format.Format_RGB888,
                ).copy()

                self.frame_ready.emit(image)

                frame_count += 1
                elapsed = time.time() - started_at
                if elapsed >= 1.0:
                    self.fps_ready.emit(frame_count / elapsed)
                    frame_count = 0
                    started_at = time.time()

        except Exception as exc:
            logger.exception("Preview worker failed")
            self.error.emit(str(exc))
        finally:
            self._running = False
            release_capture_safely(cap)
            logger.info("Preview worker stopped and camera released")

    def request_stop(self) -> None:
        self._running = False


class PreviewController(QObject):
    frame_ready = Signal(QImage)
    fps_ready = Signal(float)
    error = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._worker: PreviewWorker | None = None
        self._worker_config: tuple[int, int | None, int | None] | None = None
        self._pending_start: tuple[int, int | None, int | None] | None = None
        self._accept_frames = False
        # A DirectShow read can remain blocked briefly after request_stop().
        # Keep ownership until QThread has actually emitted finished.
        self._retired_workers: set[PreviewWorker] = set()

    def start(
        self,
        camera_index: int,
        width: int | None = None,
        height: int | None = None,
    ) -> None:
        requested = (camera_index, width, height)
        if self._worker is not None and self._worker.isRunning():
            if (
                self._worker_config == requested
                and self._pending_start is None
                and self._accept_frames
            ):
                self._accept_frames = True
                return
            self._pending_start = requested
            self._accept_frames = False
            self._worker.request_stop()
            return

        self._pending_start = None
        self._start_worker(requested)

    def _start_worker(
        self, config: tuple[int, int | None, int | None]
    ) -> None:
        camera_index, width, height = config

        worker = PreviewWorker(camera_index, width, height)
        worker.frame_ready.connect(
            lambda image, current=worker: self._forward_frame(current, image)
        )
        worker.fps_ready.connect(
            lambda fps, current=worker: self._forward_fps(current, fps)
        )
        worker.error.connect(
            lambda message, current=worker: self._forward_error(current, message)
        )
        worker.finished.connect(lambda current=worker: self._on_worker_finished(current))

        self._worker = worker
        self._worker_config = config
        self._accept_frames = True
        worker.start()

    def _forward_frame(self, worker: PreviewWorker, image: QImage) -> None:
        if worker is self._worker and self._accept_frames and self._pending_start is None:
            self.frame_ready.emit(image)

    def _forward_fps(self, worker: PreviewWorker, fps: float) -> None:
        if worker is self._worker and self._accept_frames and self._pending_start is None:
            self.fps_ready.emit(fps)

    def _forward_error(self, worker: PreviewWorker, message: str) -> None:
        if worker is self._worker and self._accept_frames and self._pending_start is None:
            self.error.emit(message)

    def stop(self, wait: bool = True) -> None:
        self._pending_start = None
        self._accept_frames = False
        worker = self._worker
        if worker is None:
            return

        worker.request_stop()

        if wait and worker.isRunning():
            worker.wait(3000)

        if worker.isRunning():
            return
        self._worker = None
        self._worker_config = None
        worker.deleteLater()

    def _on_worker_finished(self, worker: PreviewWorker) -> None:
        """Release a worker only after its native thread has fully exited."""
        if self._worker is worker:
            self._worker = None
            self._worker_config = None
            self._accept_frames = False
        self._retired_workers.discard(worker)
        worker.deleteLater()
        if self._worker is None and self._pending_start is not None:
            pending = self._pending_start
            self._pending_start = None
            self._start_worker(pending)

    def shutdown(self) -> None:
        """Stop and join every preview thread before application teardown."""
        workers = set(self._retired_workers)
        if self._worker is not None:
            workers.add(self._worker)
        self._worker = None
        self._worker_config = None
        self._pending_start = None
        self._accept_frames = False
        for worker in workers:
            worker.request_stop()
        for worker in workers:
            if worker.isRunning():
                worker.wait()
            worker.deleteLater()
        self._retired_workers.clear()

    def is_running(self) -> bool:
        return (
            self._accept_frames
            and self._pending_start is None
            and self._worker is not None
            and self._worker.isRunning()
        )


__all__ = ["PreviewWorker", "PreviewController", "release_capture_safely"]
