"""T023 版本功能介绍与已查看版本记录。"""

from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import config
from ui.settings_repo import SettingsRepository
from ui.welcome_dialog import FEATURES, WelcomeDialog


class TestT023Config(unittest.TestCase):
    def test_old_config_keeps_default_seen_versions(self):
        data = config._validated({"last_root": "D:/scan"})
        self.assertEqual(data["last_root"], "D:/scan")
        self.assertEqual(data["seen_intro_versions"], [])

    def test_seen_versions_are_persisted_in_existing_config(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {"APPDATA": td}):
            host = SimpleNamespace(
                _cfg=dict(config.DEFAULT),
                path_edit=SimpleNamespace(setText=lambda _value: None),
                time_combo=SimpleNamespace(findData=lambda _value: 0,
                                            setCurrentIndex=lambda _value: None),
                _timer=SimpleNamespace(setInterval=lambda _value: None),
                _notifications=SimpleNamespace(set_config=lambda _value: None),
            )
            repo = SettingsRepository(host)
            self.assertTrue(repo.mark_intro_seen("0.9.6"))
            self.assertEqual(config.load()["seen_intro_versions"], ["0.9.6"])


@unittest.skipUnless(WelcomeDialog is not None, "PySide2 不可用")
class TestT023Dialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide2.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_dialog_contains_four_features_and_confirm_button(self):
        from PySide2.QtWidgets import QFrame
        dialog = WelcomeDialog(None, "0.9.6")
        self.assertEqual(len(FEATURES), 4)
        self.assertEqual(len(dialog.findChildren(QFrame, "feature_card")), 4)
        self.assertEqual(dialog.start_button.text(), "开始使用")
        dialog.start_button.click()
        self.assertEqual(dialog.result(), dialog.Accepted)
        dialog.deleteLater()

    def test_closing_dialog_does_not_confirm(self):
        dialog = WelcomeDialog(None, "0.9.6")
        dialog.reject()
        self.assertEqual(dialog.result(), dialog.Rejected)
        dialog.deleteLater()
