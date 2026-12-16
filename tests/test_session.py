"""Integration test of the GUI lifecycle. No foreground window or audio is captured."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import dualcaption as ui
import session

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="1", QT_QUICK_BACKEND="software")
from PySide6.QtCore import QCoreApplication
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


class FakeTarget:
    def __init__(self, pid, handle):
        self.closed = False
        self.pid = pid
        self.exists = True

    def alive(self):
        return self.exists

    def close(self):
        self.closed = True


class FakeStory:
    def __init__(self, *args, **kwargs):
        self.error = self.closed = False
        self.mask = b""
        self.mode = self.notify = None
        self.count = 1

    def current(self):
        return "Just below that cloud.", .881, "z", .9098, "", .49, 0.

    def set_mode(self, mode, rate):
        self.mode = mode

    def close(self):
        self.closed = True


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QQuickWindow.setDefaultAlphaBuffer(True)
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_wait_focus_background_reentry_exit(self):
        rect = (0, 0, 1280, 720)
        with (patch.object(session.win, "running", side_effect=[None, (10, 12)]),
              patch.object(session.win, "Target", FakeTarget),
              patch.object(session, "Story", FakeStory),
              patch.object(session.win, "foreground_rect", side_effect=[rect, None, rect]),
              patch.object(session.Overlay, "place", autospec=True,
                           side_effect=lambda overlay, xy: setattr(overlay, "rect", xy))):
            current = session.Session(ROOT/"unused.exe", None, "z", 0.)
            results = []
            current.ended.connect(results.append)
            current.start()
            self.assertIsNone(current.game)
            current.tick()
            current.timer.stop()
            current.overlay.window.show()
            for _ in range(80):
                QTest.qWait(10)
                if current.story.mask:
                    break
            self.assertTrue(current.story.mask)
            self.assertEqual(current.story.mode, "z")
            current.tick()
            self.assertIsNone(current.overlay.rect)
            self.assertIsNone(current.cue)
            self.assertIsNone(current.story.mode)
            self.assertFalse(current.story.mask)
            current.tick()
            self.assertEqual(current.overlay.rect, rect)
            current.timer.start(65)
            current.game.exists = False
            current.tick()
            self.assertEqual(results, [""])
            self.assertTrue(current.story.closed and current.game.closed)
            self.assertFalse(current.timer.isActive())
            current.stop()
            current.tick()

    def test_wait_stop_and_save_in_isolated_directory(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(ui, "SETTINGS", Path(tmp)/"settings.json"),
              patch.object(ui.engine, "probe", return_value="ze"),
              patch.object(session.win, "running", return_value=None)):
            window = ui.Window(probe=False)
            window.toggle()
            self.assertIsNone(window.session)
            idx = ui.catalog.build(ROOT/"examples/harbor.tsv", tmp)
            window.show_path("exe", sys.executable)
            window.imported(idx)
            window.toggle()
            for _ in range(200):
                QTest.qWait(10)
                if not window.task:
                    break
            self.assertIsNotNone(window.session, window.status.text())
            self.assertEqual(ui.settings()["database"], str(idx))
            window.toggle()
            self.assertIsNone(window.session)
            self.assertTrue(window.controls.isEnabled())
            window.deleteLater()
            QCoreApplication.processEvents()


if __name__ == "__main__":
    unittest.main()
