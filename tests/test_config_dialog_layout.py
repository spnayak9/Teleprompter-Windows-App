"""Configure-dialog layout regressions."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QScrollArea

from teleprompter_app.system_profile import SystemProfile
from teleprompter_app.ui_config import ConfigDialog


class ConfigDialogLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_each_configuration_tab_is_scrollable(self):
        dialog = ConfigDialog(SystemProfile())

        self.assertEqual(dialog.tabs.count(), 4)
        for index in range(dialog.tabs.count()):
            scroll = dialog.tabs.widget(index)
            self.assertIsInstance(scroll, QScrollArea)
            self.assertTrue(scroll.widgetResizable())
            self.assertEqual(
                scroll.horizontalScrollBarPolicy(),
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            )
            self.assertIsNotNone(scroll.widget())

        dialog.close()

    def test_dialog_fits_available_screen_height(self):
        dialog = ConfigDialog(SystemProfile())

        self.assertLessEqual(dialog.height(), dialog.screen().availableGeometry().height())

        dialog.close()


if __name__ == "__main__":
    unittest.main()
