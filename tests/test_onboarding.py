"""Offline first-run tests. All dialogue in these tests is original."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import dualcaption as ui
import checks

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="1", QT_QUICK_BACKEND="software")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


class Welcome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ui.QQuickWindow.setDefaultAlphaBuffer(True)
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def wait(self, window):
        for _ in range(200):
            if window.task is None:
                return
            QTest.qWait(10)
        self.fail("background task did not complete")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        settings = patch.object(ui, "SETTINGS", self.data/"settings.json")
        settings.start()
        self.addCleanup(settings.stop)

    def test_first_visit_demo_and_return(self):
        with patch.object(ui.engine, "probe", return_value="ze"), \
                patch.object(checks, "demo", return_value=("海边", "Seaside")) as sample:
            w = ui.Window()
            self.wait(w)
            self.assertTrue(w.in_guide)
            self.assertIs(w.pages.currentWidget(), w.welcome)
            w.try_button.click()
            self.wait(w)
            sample.assert_called_once_with("z")
            self.assertIn("Seaside", w.status.text())
            self.assertFalse(ui.SETTINGS.exists())
            with patch.object(ui.game_finder, "discover", return_value=[]):
                w.go.click()
                self.wait(w)
            self.assertIs(w.pages.currentWidget(), w.controls)
            w.help.click()
            self.assertTrue(w.in_guide)
            self.assertIsNone(w.session)
            w.deleteLater()

    def test_existing_choices_not_replaced(self):
        ui.save({"exe": "demo.exe", "database": "demo.db", "mode": "z"})
        with patch.object(ui.engine, "probe", return_value="e"), \
                patch.object(checks, "demo", return_value=("Seaside", "海边")) as sample:
            w = ui.Window()
            self.wait(w)
            self.assertFalse(w.in_guide)
            w.help.click()
            w.try_button.click()
            self.wait(w)
            sample.assert_called_once_with("e")
            self.assertEqual(w.mode.currentData(), "z")
            self.assertEqual(w.paths["database"].text(), "demo.db")
            self.assertEqual(ui.settings()["exe"], "demo.exe")
            w.deleteLater()

    def test_export_example_and_cancel(self):
        w = ui.Window(probe=False)
        target = self.data/"港口 表.tsv"
        with patch.object(ui.QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            w.export_example()
        self.assertEqual(target.read_bytes(), (ROOT/"examples/harbor.tsv").read_bytes())
        with patch.object(ui.QFileDialog, "getSaveFileName", return_value=("", "")):
            w.export_example()
        self.assertEqual(w.paths["database"].text(), "")
        w.deleteLater()

    def test_no_language_pack(self):
        with patch.object(ui.engine, "probe", return_value=""):
            with self.assertRaisesRegex(RuntimeError, "语言设置"):
                checks.demo("z")
            w = ui.Window()
            self.wait(w)
            w.try_button.click()
            self.wait(w)
            self.assertIn("语言设置", w.status.text())
            self.assertTrue(w.go.isEnabled())
            self.assertIsNone(w.session)
            w.deleteLater()

    def test_local_guide_only_opens_on_request(self):
        manual = (ROOT/"docs/start.html").resolve()
        self.assertTrue(manual.is_file())
        with patch.object(ui.QDesktopServices, "openUrl", return_value=True) as open_url:
            w = ui.Window(probe=False, intro=True)
            w.show()
            open_url.assert_not_called()
            self.assertTrue(w.manual.isVisible())
            w.manual.click()
            url = open_url.call_args.args[0]
            self.assertTrue(url.isLocalFile())
            self.assertEqual(Path(url.toLocalFile()), manual)
            w.go.click()
            self.assertTrue(w.help.isVisible())
            self.assertFalse(w.manual.isVisible())
            w.deleteLater()

    def test_find_folder_variants_ignores_backups(self):
        paths = ["游戏/GTA 6/VODKA-1.2.3/vodka.exe", "GTA/LarpCity-1.2.3/Larp/bin/larp.exe",
                 "Games/Grand Theft Auto VI/GTAVI.exe", "Games/GTA6/Backup/vodka.exe",
                 "GTA/SettingsBackup-0001/VODKA-1.0/vodka.exe", "GTA/VODKA-1.2/vodka-launcher.exe",
                 "GTA/setup.exe", "Games/Other/GTAVI.exe"]
        for rel in paths:
            file = self.data/rel
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        with patch.object(ui.game_finder, "visible_programs", return_value=[]), \
                patch.object(ui.game_finder, "fixed_drives", return_value=[self.data]), \
                patch("subprocess.Popen", side_effect=AssertionError):
            self.assertEqual(set(ui.game_finder.discover()), {self.data/p for p in paths[:3]})

    def test_only_active_game_preferred(self):
        active = self.data/"VODKA.exe"
        with patch.object(ui.game_finder, "visible_programs", return_value=[
                self.data/"setup.exe", active, self.data/"vodka-launcher.exe"]), \
                patch.object(ui.game_finder, "fixed_drives", side_effect=AssertionError):
            self.assertEqual(ui.game_finder.discover(), [active])

    def test_first_auto_fill_and_manual_preference(self):
        game = self.data/"gta6.exe"
        with patch.object(ui.engine, "probe", return_value="ze"), \
                patch.object(ui.game_finder, "discover", return_value=[game]) as search:
            w = ui.Window()
            self.wait(w)
            w.go.click()
            self.wait(w)
            self.assertEqual(w.paths["exe"].text(), str(game))
            self.assertIsNone(w.session)
            self.assertFalse(ui.SETTINGS.exists())
            w.show_path("exe", "my-choice.exe")
            w.guide(True)
            w.go.click()
            self.assertEqual(w.paths["exe"].text(), "my-choice.exe")
            search.assert_called_once()
            w.deleteLater()

    def test_multiple_candidates_require_selection(self):
        w = ui.Window(probe=False)
        games = [self.data/"vodka.exe", self.data/"larp.exe"]
        w.game_results(games, automatic=True)
        self.assertFalse(w.paths["exe"].text())
        with patch.object(ui.QInputDialog, "getItem", return_value=("", False)):
            w.game_results(games)
            self.assertFalse(w.paths["exe"].text())
        with patch.object(ui.QInputDialog, "getItem", return_value=(str(games[1]), True)):
            w.game_results(games)
            self.assertEqual(w.paths["exe"].text(), str(games[1]))
        w.deleteLater()

    def test_custom_folder_with_unusual_name(self):
        w = ui.Window(probe=False)
        custom = self.data/"任意目录 77"/"bin"
        custom.mkdir(parents=True)
        (custom/"GTA_VI.exe").touch()
        with patch.object(ui.QFileDialog, "getExistingDirectory", return_value=str(custom.parent)):
            w.game_results([])
            self.wait(w)
            self.assertEqual(w.paths["exe"].text(), str(custom/"GTA_VI.exe"))
            self.assertFalse(ui.SETTINGS.exists())
        w.deleteLater()

    def test_confirmation_required_and_cancel_safe(self):
        ui.save({"exe": "demo.exe", "database": "before.db"})
        with patch.object(ui.engine, "probe", return_value="ze"):
            w = ui.Window(intro=False)
            self.wait(w)
        with patch.object(ui.game_text, "suggest", return_value=self.data), \
                patch.object(w, "confirm_game_root", return_value="cancel") as confirm, \
                patch.object(ui.game_text, "build") as extract:
            w.generate.click()
            confirm.assert_called_once_with(self.data)
            extract.assert_not_called()
        with patch.object(ui.game_text, "suggest", return_value=None), \
                patch.object(ui.QFileDialog, "getExistingDirectory", return_value=""), \
                patch.object(ui.game_text, "build") as extract:
            w.generate.click()
            extract.assert_not_called()
        self.assertEqual(w.paths["database"].text(), "before.db")
        self.assertEqual(ui.settings()["database"], "before.db")
        w.deleteLater()

    def test_build_from_changed_directory_and_remember(self):
        ui.save({"exe": "demo.exe", "mode": "e", "database": "before.db"})
        with patch.object(ui.engine, "probe", return_value="ze"):
            w = ui.Window(intro=False)
            self.wait(w)
        new = self.data/"新目录"
        result = self.data/"story.db"
        with patch.object(ui.game_text, "suggest", return_value=self.data), \
                patch.object(w, "confirm_game_root", side_effect=["change", "accept"]) as confirm, \
                patch.object(ui.QFileDialog, "getExistingDirectory", return_value=str(new)), \
                patch.object(ui.game_text, "build", return_value=(result, 4211, False)) as extract:
            w.generate.click()
            self.wait(w)
            self.assertEqual([c.args[0] for c in confirm.call_args_list], [self.data, new])
            self.assertEqual(extract.call_args.args[0], new)
        self.assertEqual(ui.settings(), {"exe": "demo.exe", "mode": "e", "database": str(result)})
        self.assertEqual(w.paths["database"].text(), str(result))
        self.assertIn("4,211", w.status.text())
        self.assertIsNone(w.session)
        w.deleteLater()

    def test_unsupported_game_keeps_import_available(self):
        ui.save({"database": "prior.db"})
        with patch.object(ui.engine, "probe", return_value="ze"):
            w = ui.Window(intro=False)
            self.wait(w)
        with patch.object(ui.game_text, "suggest", return_value=self.data), \
                patch.object(w, "confirm_game_root", return_value="accept"), \
                patch.object(ui.game_text, "build", side_effect=ValueError(ui.game_text.UNSUPPORTED)):
            w.generate.click()
            self.wait(w)
        self.assertIn("导入字幕", w.status.text())
        self.assertTrue(w.chooser["database"].isEnabled())
        self.assertEqual(w.paths["database"].text(), "prior.db")
        self.assertEqual(ui.settings()["database"], "prior.db")
        w.deleteLater()

    def test_select_window_by_path_only(self):
        w = ui.Window(probe=False)
        remote = self.data/"RemotePlay.exe"
        with patch.object(ui.win, "visible_programs", return_value=[remote]), \
                patch.object(ui.QInputDialog, "getItem", return_value=("RemotePlay.exe", True)):
            w.from_window.click()
            self.assertEqual(w.paths["exe"].text(), str(remote))
            self.assertFalse(w.optional.isChecked())
            self.assertIsNone(w.session)
        with patch.object(ui.win, "visible_programs", return_value=[]):
            w.pick_visible()
            self.assertEqual(w.paths["exe"].text(), str(remote))
            self.assertIn("手动指定", w.status.text())
        w.deleteLater()


if __name__ == "__main__":
    unittest.main()
