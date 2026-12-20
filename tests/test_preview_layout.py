"""Camera preview must remain a layout-neutral background layer."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget, QToolBar

from teleprompter_app.system_profile import CameraMode, CameraProfile, SystemProfile
from teleprompter_app.ui.main_window import MainWindow
from teleprompter_app.ui.teleprompter_view import TeleprompterView
from teleprompter_app.ui_main import MainToolbarControls, PreviewOverlay
from teleprompter_app.utils.config import AppSettings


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
        overlay.show()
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
        self.assertFalse(overlay.preview_label.hasScaledContents())
        displayed = overlay.preview_label.pixmap().size()
        self.assertEqual(displayed.width() * 9, displayed.height() * 16)

        overlay.close()

    def test_stale_frame_cannot_reopen_disabled_preview(self):
        overlay = PreviewOverlay(QWidget())
        overlay.enable_preview(False)

        overlay.set_frame(QImage(640, 360, QImage.Format.Format_RGB888))

        self.assertTrue(overlay.preview_label.isHidden())
        overlay.close()

    def test_color_mode_exposes_background_color_control(self):
        controls = MainToolbarControls()
        color_index = controls.background_selector.findData("color")
        controls.background_selector.setCurrentIndex(color_index)

        self.assertFalse(controls.background_color_button.isHidden())

        camera_index = controls.background_selector.findData("camera")
        controls.background_selector.setCurrentIndex(camera_index)
        self.assertTrue(controls.background_color_button.isHidden())
        controls.close()

    def test_main_window_starts_within_available_screen(self):
        window = MainWindow(AppSettings(), SystemProfile())
        window.show()
        self.app.processEvents()
        available = QGuiApplication.primaryScreen().availableGeometry()

        self.assertLessEqual(window.width(), available.width())
        self.assertLessEqual(window.height(), available.height())
        window.close()

    def test_persisted_preview_controls_are_applied_at_startup(self):
        settings = AppSettings(
            preview_background_mode="camera",
            preview_resolution="720p",
            background_color="#123456",
            camera_transform="hflip",
        )
        window = MainWindow(settings, SystemProfile())

        window.apply_settings(settings)

        self.assertEqual(window.main_controls.background_selector.currentData(), "camera")
        self.assertEqual(window.main_controls.preview_res_selector.currentData(), "720p")
        self.assertEqual(window.main_controls._background_color, "#123456")
        self.assertEqual(window.main_controls.camera_transform_selector.currentData(), "hflip")
        window.close()

    def test_preview_resolutions_follow_discovered_camera_modes(self):
        controls = MainToolbarControls()
        camera = CameraProfile(
            name="Smart Connect Camera",
            ffmpeg_name="smart-connect",
            opencv_index=0,
            capability_source="windows_native",
            formats=(
                CameraMode(1280, 720, 29.97, "yuyv422", "pixel_format"),
                CameraMode(640, 480, 30.0, "yuyv422", "pixel_format"),
            ),
        )

        controls.populate_preview_cameras((camera,))
        controls.preview_camera_selector.setCurrentIndex(
            controls.preview_camera_selector.findData("smart-connect")
        )

        self.assertEqual(
            [controls.preview_res_selector.itemData(i) for i in range(controls.preview_res_selector.count())],
            ["640x480", "1280x720"],
        )
        controls.close()

    def test_closed_settings_dock_can_be_restored_from_settings_action(self):
        window = MainWindow(AppSettings(), SystemProfile())
        window.show()
        self.app.processEvents()
        window.settings_dock.close()
        self.app.processEvents()
        self.assertFalse(window.settings_dock.isVisible())

        window.settings_action.trigger()
        self.app.processEvents()

        self.assertTrue(window.settings_dock.isVisible())
        self.assertFalse(window.settings_dock.isFloating())
        window.close()

    def test_view_action_is_next_to_edit_without_a_menu_bar(self):
        window = MainWindow(AppSettings(), SystemProfile())
        actions = window.findChildren(QToolBar)[0].actions()

        self.assertEqual(
            [action.text() for action in actions[:4]],
            ["Go to Projects", "Open Script", "Edit Script / Paste", "View Settings"],
        )
        self.assertIsNone(window.menuWidget())
        self.assertEqual(len(window.findChildren(QToolBar)), 2)
        window.close()

    def test_settings_dock_has_close_without_extra_refit_button(self):
        window = MainWindow(AppSettings(), SystemProfile())
        features = window.settings_dock.features()

        self.assertTrue(
            features & window.settings_dock.DockWidgetFeature.DockWidgetClosable
        )
        self.assertFalse(
            features & window.settings_dock.DockWidgetFeature.DockWidgetFloatable
        )
        self.assertFalse(window.settings_dock.isFloating())
        window.close()

    def test_recording_controls_are_on_one_row(self):
        controls = MainToolbarControls()
        controls.show()
        self.app.processEvents()

        self.assertEqual(
            controls.preview_res_selector.geometry().center().y(),
            controls.preview_camera_selector.geometry().center().y(),
        )
        self.assertEqual(
            controls.preview_camera_selector.geometry().center().y(),
            controls.start_btn.geometry().center().y(),
        )
        controls.close()

    def test_camera_transparency_is_applied_before_script_load(self):
        view = TeleprompterView(
            AppSettings(
                preview_background_mode="camera",
                use_camera_background=True,
            )
        )

        self.assertIn("transparent", view.viewport().styleSheet())
        self.assertFalse(view.viewport().autoFillBackground())
        view.close()

    def test_recording_controls_remain_visible_in_smaller_window(self):
        window = MainWindow(AppSettings(), SystemProfile())
        window.resize(1000, 700)
        window.show()
        self.app.processEvents()

        self.assertTrue(window.recording_toolbar.isVisible())
        self.assertTrue(window.main_controls.isVisible())
        window.close()


if __name__ == "__main__":
    unittest.main()
