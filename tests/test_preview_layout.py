"""Camera preview must remain a layout-neutral background layer."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget

from teleprompter_app.ui_main import PreviewOverlay


class PreviewLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_camera_frame_does_not_change_overlay_dimensions(self):
        overlay = PreviewOverlay(QWidget())
        overlay.resize(800, 600)
        original_size = overlay.size()

        overlay.enable_preview(True)
        overlay.set_frame(QImage(1920, 1080, QImage.Format.Format_RGB888))
        self.app.processEvents()

        self.assertEqual(overlay.size(), original_size)
        self.assertEqual(overlay.preview_label.sizeHint(), QSize(0, 0))
        self.assertEqual(overlay.preview_label.minimumSizeHint(), QSize(0, 0))
        self.assertEqual(
            overlay.preview_label.sizePolicy().horizontalPolicy(),
            QSizePolicy.Policy.Ignored,
        )
        self.assertEqual(
            overlay.preview_label.sizePolicy().verticalPolicy(),
            QSizePolicy.Policy.Ignored,
        )

        overlay.close()


if __name__ == "__main__":
    unittest.main()
