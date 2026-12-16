"""DualCaption • Windows desktop entry point. Run with Python 3.12 -I -B."""
import argparse
import csv
import json
import os
from pathlib import Path
import sqlite3
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
for key in tuple(os.environ):
    if key.upper().startswith(("QT_", "QML_", "QSG_")):
        os.environ.pop(key)
os.environ.update(QML_DISABLE_DISK_CACHE="1", QSG_RHI_BACKEND="d3d11")

import catalog
import engine

SETTINGS = engine.LOCAL / "settings.json"


def settings():
    try:
        saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            return {k: v for k, v in saved.items() if isinstance(v, str)}
    except (OSError, ValueError):
        pass
    return {}


def save(options):
    SETTINGS.parent.mkdir(exist_ok=True)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(options, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SETTINGS)


def hint(exc):
    if isinstance(exc, (UnicodeError, csv.Error, json.JSONDecodeError, zipfile.BadZipFile, KeyError, TypeError)):
        return "对照表格式有误，请参考 examples 中的 UTF-8 示例。"
    if isinstance(exc, (sqlite3.Error, FileNotFoundError)):
        return "找不到所选文件或配套索引，请检查路径或重新导入。"
    if isinstance(exc, (ValueError, RuntimeError)):
        return str(exc)[:180]
    return "操作没有完成，请检查文件权限、格式和可用空间。"


from PySide6.QtCore import QThread, Qt, Signal, QUrl, QSaveFile, QIODevice
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QIcon, QDesktopServices
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget, QMessageBox,
                               QInputDialog, QStackedWidget)

from preview import Preview
from session import Session
import bridge
import windows_game as win
import game_finder
import game_text


class Task(QThread):
    message = Signal(str)

    def __init__(self, action):
        super().__init__()
        self.action, self.value, self.error = action, None, ""

    def run(self):
        try:
            self.value = self.action(self.message.emit)
        except Exception as exc:
            self.error = hint(exc)


STYLE = """
QWidget { background: #f4f6f9; color: #1b2c40; font-size: 14px; }
QLabel#brand { font: 700 26px 'Segoe UI'; letter-spacing: -0.7px; }
QLabel#step { color: #105c53; font-size: 15px; font-weight: bold; }
QLabel#tag { color: #596b80; font-size: 13px; }
QLabel#status { color: #53647b; font-size: 13px; }
QLabel#health { color: #146356; background: #def3e9; border-radius: 12px; padding: 5px 12px; font-size: 12px; }
QPushButton, QComboBox, QLineEdit { padding: 7px 12px; border-radius: 7px; border: 1px solid #cfd8e3; background: #ffffff; }
QComboBox { padding-right: 24px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: none; }
QLineEdit { color: #23364a; selection-background-color: #225c5c; }
QPushButton:hover, QComboBox:hover { background: #e9f1f4; border-color: #97abbf; }
QPushButton:pressed { background: #d7e6ed; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus { border: 1px solid #137765; }
QPushButton:disabled, QComboBox:disabled, QLineEdit:disabled { color: #798a9d; background: #edf1f5; }
QPushButton#go { background: #11675c; color: white; border: none; font-weight: bold; border-radius: 9px; padding: 12px 26px; }
QPushButton#go:hover { background: #0b554e; }
QPushButton#go:disabled { background: #9cafbd; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 17px; height: 17px; }
"""


class Picker(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#53647b"), 1.5))
        x, y = self.width()-16, self.height()//2
        painter.drawLine(x-4, y-2, x, y+2)
        painter.drawLine(x, y+2, x+4, y-2)
        painter.end()


class Window(QWidget):
    def __init__(self, probe=True, intro=None):
        super().__init__()
        self.session = self.task = None
        self.options = settings() if probe else {}
        self.languages = None
        self.auto_find = probe and not self.options.get("exe")
        self.in_guide = False
        self.setWindowTitle("DualCaption  ·  " + engine.VERSION)
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(690)
        self.resize(776, 535)
        body = QVBoxLayout(self)
        body.setContentsMargins(28, 20, 28, 22)
        body.setSpacing(13)

        head = QHBoxLayout()
        head.addWidget(QLabel("DualCaption", objectName="brand"))
        head.addSpacing(6)
        head.addWidget(QLabel("剧情双语字幕", objectName="tag"))
        head.addStretch()
        self.health = QLabel("正在检查 OCR", objectName="health")
        head.addWidget(self.health)
        self.help = QPushButton("使用指南")
        self.help.clicked.connect(lambda: self.guide(not self.in_guide))
        head.addWidget(self.help)
        self.manual = QPushButton("图文教程")
        self.manual.clicked.connect(self.open_manual)
        head.addWidget(self.manual)
        body.addLayout(head)
        self.preview = Preview()
        body.addWidget(self.preview)

        self.controls = QWidget()
        box = QVBoxLayout(self.controls)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(13)
        row = QHBoxLayout()
        row.setSpacing(9)
        row.addWidget(QLabel("游戏字幕"))
        self.mode = Picker()
        self.mode.addItem("简中  →  补英文", "z")
        self.mode.addItem("英文  →  补简中", "e")
        self.mode.setCurrentIndex(int(self.options.get("mode") == "e"))
        self.mode.setAccessibleName("游戏字幕语言")
        row.addWidget(self.mode)
        row.addSpacing(9)
        row.addWidget(QLabel("补充字号"))
        self.size_pick = Picker()
        for title, key in (("电影", "0"), ("标准", "0.85"), ("大字", "1")):
            self.size_pick.addItem(title, key)
        self.size_pick.setCurrentIndex(max(0, self.size_pick.findData(self.options.get("scale", "0"))))
        self.size_pick.setAccessibleName("补充字幕字号")
        row.addWidget(self.size_pick)
        row.addStretch()
        self.find_game = QPushButton("查找 GTA6")
        self.find_game.setToolTip("查找运行中的窗口和常用游戏目录，也可以指定自己的安装文件夹")
        self.find_game.clicked.connect(lambda: self.locate_game(False))
        row.addWidget(self.find_game)
        self.swap = QPushButton("切换单人预览")
        self.swap.clicked.connect(self.switch)
        row.addWidget(self.swap)
        box.addLayout(row)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.paths = {}
        self.chooser = {}
        for i, (k, label, button, tip) in enumerate((
            ("exe", "游戏程序", "选择程序", "选择实际显示游戏窗口的 .exe，仅用来识别进程"),
            ("database", "字幕对照", "导入字幕", "可从本机游戏生成，或导入 TSV、ZIP、story.db"),
            ("folder", "附加频道", "选择目录", "选择本机可信的 GameSub 文件夹"),
        )):
            edit = QLineEdit()
            edit.setReadOnly(True)
            edit.setAccessibleName(label)
            edit.setPlaceholderText(tip)
            self.paths[k] = edit
            self.show_path(k, self.options.get(k, ""))
            pick = QPushButton(button)
            self.chooser[k] = pick
            pick.clicked.connect(lambda checked=False, key=k: self.choose(key))
            if k == "folder":
                self.optional = QCheckBox("接入 VEYRA 附加频道（可选，使用所选进程的音频）")
                self.optional.toggled.connect(self.show_folder)
                grid.addWidget(self.optional, i, 0, 1, 4)
                i += 1
            tag = QLabel(label)
            if k == "folder":
                self.folder_tag = tag
            grid.addWidget(tag, i, 0)
            grid.addWidget(edit, i, 1, 1, 2 if k == "folder" else 1)
            grid.addWidget(pick, i, 3 if k == "folder" else 2)
        self.from_window = QPushButton("从窗口选")
        self.from_window.clicked.connect(self.pick_visible)
        self.generate = QPushButton("从游戏生成")
        self.generate.setToolTip("确认 GTA6 本体目录后，在本机生成中英对照。仅支持已验证的资源版本。")
        self.generate.clicked.connect(self.generate_game)
        grid.addWidget(self.from_window, 0, 3)
        grid.addWidget(self.generate, 1, 3)
        self.show_folder(False)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.controls)
        self.welcome = QWidget()
        steps = QGridLayout(self.welcome)
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setHorizontalSpacing(14)
        steps.setVerticalSpacing(8)
        steps.setColumnStretch(1, 1)
        for i, (title, detail, button, click) in enumerate((
            ("01   检查语言", "看右上角的识别状态。缺少简中或英文时，在 Windows 补装。", "语言设置", self.language_settings),
            ("02   试读字幕", "用上方的灯塔对白测试识别，不需要打开游戏。", "试一条字幕", self.try_demo),
            ("03   准备对照", "兼容的 GTA6 可在设置中点「从游戏生成」。也可以导入自己的表。", "保存示例表", self.export_example),
            ("04   进入游戏", "确认程序和字幕语言，等对照表就绪后点「开始监听」，切回游戏。", "PS5 说明", self.remote_help),
        )):
            steps.addWidget(QLabel(title, objectName="step"), i, 0)
            desc = QLabel(detail)
            desc.setWordWrap(True)
            steps.addWidget(desc, i, 1)
            btn = QPushButton(button)
            btn.clicked.connect(click)
            steps.addWidget(btn, i, 2)
            if i == 1:
                self.try_button = btn
        self.pages.addWidget(self.welcome)
        body.addWidget(self.pages)
        body.addStretch()
        foot = QHBoxLayout()
        foot.setSpacing(20)
        self.status = QLabel("按原来的方式启动游戏即可。", objectName="status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(42)
        foot.addWidget(self.status, 1)
        self.go = QPushButton("开始监听", objectName="go")
        self.go.clicked.connect(self.primary)
        foot.addWidget(self.go)
        body.addLayout(foot)
        self.mode.currentIndexChanged.connect(self.update_preview)
        self.size_pick.currentIndexChanged.connect(self.update_preview)
        self.update_preview()
        self.guide((probe and not self.options.get("exe")) if intro is None else intro)
        if probe:
            self.work(lambda _: engine.probe(), self.health_result)

    def guide(self, show):
        if self.task or self.session:
            return
        self.in_guide = show
        self.pages.setCurrentWidget(self.welcome if show else self.controls)
        self.help.setVisible(not show)
        self.manual.setVisible(show)
        self.go.setText("进入设置" if show else "开始监听")
        if show:
            self.status.setText("第一次使用？先点「试一条字幕」。示例不会读取桌面或改动你的字幕表。")
        elif self.languages is not None and self.mode.currentData() not in self.languages:
            self.status.setText("缺少所选语言的文字识别。请在「使用指南」里打开「语言设置」。")
        elif self.paths["exe"].text() and self.paths["database"].text():
            self.status.setText("已记住上次的选择。开始监听后切回游戏即可。")
        else:
            self.status.setText("选好游戏程序和原字幕语言，再点「从游戏生成」或「导入字幕」。")

    def primary(self):
        if self.in_guide:
            self.guide(False)
            if self.auto_find and not self.paths["exe"].text():
                self.auto_find = False
                self.locate_game(True)
        else:
            self.toggle()

    def locate_game(self, automatic):
        self.status.setText("正在查找 GTA6 窗口和常用安装目录…")
        self.work(lambda _: game_finder.discover(),
                  lambda choices: self.game_results(choices, automatic))

    def game_results(self, choices, automatic=False, custom=False):
        if automatic and len(choices) != 1:
            if choices:
                self.status.setText("找到多个可能的游戏程序。点「查找 GTA6」选择要使用的版本。")
            else:
                self.status.setText("未找到 GTA6。点「查找 GTA6」指定目录，或用「从窗口选」选择前台程序。")
            return
        if not choices and custom:
            self.status.setText("此目录未找到匹配的程序。请用「选择程序」或「从窗口选」。")
            return
        if len(choices) == 1 and (automatic or custom):
            path = choices[0]
        else:
            items = [str(p) for p in choices]
            if not custom:
                items.append("另选游戏或启动器目录…")
            if choices:
                label, ok = QInputDialog.getItem(self, "查找 GTA6", "确认实际显示游戏画面的程序或指定目录。",
                                                 items, 0, False)
                if not ok or label not in items:
                    self.status.setText("保留当前选择。")
                    return
            else:
                label = items[-1]
            if not custom and label == items[-1]:
                folder = QFileDialog.getExistingDirectory(self, "选择 GTA6 或显示游戏画面的程序所在目录")
                if not folder:
                    self.status.setText("保留当前选择。")
                    return
                self.status.setText("正在查找所选文件夹…")
                self.work(lambda _: game_finder.in_folders([Path(folder)]),
                          lambda found: self.game_results(found, custom=True))
                return
            path = choices[items.index(label)]
        self.show_path("exe", str(path))
        self.status.setText("已填入 " + path.name + "。请核对程序和字幕语言，再点「从游戏生成」或「导入字幕」。")

    def confirm_game_root(self, folder):
        box = QMessageBox(self)
        box.setWindowTitle("从本机 GTA6 生成中英对照")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"确认游戏本体目录\n{folder}")
        box.setInformativeText(
            "仅使用你有权读取的本地副本。确认后只读剧情包中的中英文资源，"
            "不会联网或修改游戏。\n\n首次建议预留 300 MB。生成的对照表只保存在本机，"
            "通过检查后将选为当前字幕库。")
        yes = box.addButton("确认生成", QMessageBox.ButtonRole.AcceptRole)
        change = box.addButton("另选目录", QMessageBox.ButtonRole.ActionRole)
        cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() is yes:
            return "accept"
        return "change" if box.clickedButton() is change else "cancel"

    def generate_game(self):
        folder = game_text.suggest(self.paths["exe"].text())
        while True:
            if folder is None:
                choice = QFileDialog.getExistingDirectory(self, "选择含 pack 文件夹的 GTA6 本体目录")
                if not choice:
                    break
                folder = Path(choice)
            answer = self.confirm_game_root(folder)
            if answer == "accept":
                self.work(lambda progress: game_text.build(folder, engine.LOCAL/"library", progress),
                          self.generated)
                return
            if answer != "change":
                break
            folder = None
        self.status.setText("已取消生成，保留原有字幕选择。")

    def generated(self, result):
        path, count, reused = result
        options = settings()
        options["database"] = str(path)
        save(options)
        self.show_path("database", str(path))
        action = "已复用" if reused else "已生成"
        step = "点击「开始监听」后切回游戏。" if self.paths["exe"].text() else "请先选择游戏程序。"
        self.status.setText(f"{action} {count:,} 组本地中英对照。{step}")

    def try_demo(self):
        from checks import demo
        mode = self.mode.currentData()
        # Let first-time users with only English OCR try the preview too.
        if self.languages and mode not in self.languages:
            mode = self.languages[0]
        self.status.setText("正在识别自制示例，不读取桌面…")
        self.work(lambda _: demo(mode), self.demo_done)

    def demo_done(self, result):
        self.status.setText("识别成功    " + result[0] + "   →   " + result[1])

    def save_example(self, path):
        data = (engine.ROOT/"examples/harbor.tsv").read_bytes()
        dest = QSaveFile(str(path))
        if (not dest.open(QIODevice.OpenModeFlag.WriteOnly) or dest.write(data) != len(data)
                or not dest.commit()):
            raise OSError("无法保存示例表")

    def export_example(self):
        filename = QFileDialog.getSaveFileName(self, "另存为自制示例表", "DualCaption-示例.tsv",
                                               "制表符分隔文本 (*.tsv)")[0]
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".tsv":
            self.status.setText("请保留 .tsv 扩展名，另存为新文件。")
            return
        try:
            self.save_example(path)
            self.status.setText("示例已保存。用电子表格编辑 zh 和 en 两列，以 UTF-8 制表符格式保存后导入。")
        except OSError:
            self.status.setText("保存失败，请检查写入权限或选择其他目录。")

    def language_settings(self):
        if not QDesktopServices.openUrl(QUrl("ms-settings:regionlanguage")):
            self.status.setText("请打开 Windows 设置 → 时间和语言 → 语言和区域。")
            return
        self.status.setText("打开对应语言的「语言选项」安装文字识别，完成后重开助手。")

    def open_manual(self):
        path = engine.ROOT/"docs/start.html"
        if not path.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.status.setText("请在安装目录打开 docs 文件夹中的 start.html。")

    def remote_help(self):
        QMessageBox.information(self, "PS5 串流 · 实验性用法",
            "助手运行在 Windows 电脑上。字幕只显示在电脑端。\n\n"
            "1. 在 PS5 的「设定 → 系统 → 远程游玩」中启用该功能。\n"
            "2. 在电脑上用官方 PS Remote Play 连上主机，开启游戏字幕。\n"
            "3. 回到本助手，进入设置，从窗口选串流程序，再导入对应字幕表。\n"
            "4. 开始监听，切回串流窗口。建议用 16∶9 并保持前台。\n\n"
            "尚无 PS5 真机验证。串流压缩、黑屏或画面受限时可能无法识别。"
            "请勿绕过保护。主机和直连电视不会显示本助手的字幕。")

    def pick_visible(self):
        try:
            paths = win.visible_programs()
        except OSError:
            paths = []
        if not paths:
            self.status.setText("没找到可选窗口，请先打开游戏或用「选择程序」手动指定。")
            return
        names = [p.name for p in paths]
        labels = [p.name if names.count(p.name) == 1 else str(p) for p in paths]
        chosen, ok = QInputDialog.getItem(self, "选择正在运行的程序",
            "选择实际显示画面的程序。PS5 串流请选 PS Remote Play 对应进程。", labels, 0, False)
        if ok and chosen in labels:
            self.show_path("exe", str(paths[labels.index(chosen)]))
            self.status.setText("已选择窗口。请核对程序路径和原字幕语言，开始监听后切回该窗口。")

    def show_folder(self, show):
        for w in (self.paths["folder"], self.chooser["folder"], self.folder_tag):
            w.setVisible(show)

    def show_path(self, key, val):
        box = self.paths[key]
        box.setText(val)
        box.setToolTip(val)
        box.setCursorPosition(len(val))

    def update_preview(self):
        self.preview.mode = self.mode.currentData()
        self.preview.scale = float(self.size_pick.currentData())
        self.preview.update()

    def switch(self):
        self.preview.pair = not self.preview.pair
        self.swap.setText("切换单人预览" if self.preview.pair else "切换双人预览")
        self.preview.update()

    def health_result(self, languages):
        self.languages = languages
        if not languages:
            self.health.setStyleSheet("color: #794726; background: #fff0d9;")
        self.health.setText({"ze": "●  中英文识别就绪", "z": "●  简中识别就绪",
                             "e": "●  英文识别就绪"}.get(languages, "缺少 OCR"))
        if not languages:
            self.status.setText("未检测到文字识别。请在「使用指南」打开「语言设置」，补装后重启助手。")
        elif self.mode.currentData() not in languages:
            self.status.setText("只检测到一种识别语言。可以先试用，正式使用前请检查游戏的字幕语言。")

    def work(self, action, callback):
        if self.task or self.session:
            return
        self.task = Task(action)
        self.callback = callback
        self.task.message.connect(self.status.setText)
        self.task.finished.connect(self.complete)
        self.pages.setEnabled(False)
        self.help.setEnabled(False)
        self.go.setEnabled(False)
        self.task.start()

    def complete(self):
        task, self.task = self.task, None
        self.pages.setEnabled(True)
        self.help.setEnabled(True)
        self.go.setEnabled(True)
        task.deleteLater()
        if task.error:
            if self.callback == self.health_result:
                self.health.setText("检查未通过")
            self.status.setText(task.error)
            return
        try:
            self.callback(task.value)
        except Exception as exc:
            self.status.setText(hint(exc))

    def choose(self, key):
        if key == "folder":
            path = QFileDialog.getExistingDirectory(self, "选择本机可信的 GameSub 目录")
        else:
            formats = "游戏程序 (*.exe)" if key == "exe" else "字幕对照 (*.tsv *.zip *.db)"
            path = QFileDialog.getOpenFileName(self, "选择本地文件", "", formats)[0]
        if not path:
            return
        if key == "database":
            self.work(lambda progress: catalog.build(path, engine.LOCAL/"library", progress), self.imported)
        else:
            self.show_path(key, str(Path(path)))

    def imported(self, path):
        self.show_path("database", str(path))
        self.status.setText("字幕对照已就绪。点击「开始监听」后保存本次选择。")

    def toggle(self):
        if self.session:
            self.session.stop()
            self.reset("已停止监听。游戏仍可独立运行。")
            return
        options = {k: edit.text() for k, edit in self.paths.items()}
        options.update(mode=self.mode.currentData(), scale=self.size_pick.currentData())
        use_audio = self.optional.isChecked()
        for field, message in (("exe", "请选择实际显示游戏窗口的程序。"),
                               ("database", "请先点「从游戏生成」或「导入字幕」准备本地对照表。"),
                               ("folder", "请指定本机可信的 GameSub 文件夹，或取消勾选附加频道。")):
            if not options[field] and (field != "folder" or use_audio):
                self.status.setText(message)
                self.chooser[field].setFocus()
                return

        def prepare(progress):
            progress("正在检查本机识别组件和字幕库")
            exe = Path(options["exe"]).resolve(strict=True)
            if not exe.is_file() or exe.suffix.lower() != ".exe":
                raise ValueError("请选择游戏窗口对应的可执行文件。")
            if options["mode"] not in engine.probe():
                raise ValueError("缺少所选语言的 Windows OCR，请先在语言选项中补装。")
            database = catalog.validate(options["database"])
            folder = None
            if use_audio:
                progress("正在检查 GameSub 版本")
                folder = bridge.verify(options["folder"])
            return options, exe, database, folder

        self.work(prepare, self.listen)

    def listen(self, result):
        options, exe, database, folder = result
        save(options)
        self.session = Session(exe, database, options["mode"], float(options["scale"]), folder)
        self.session.changed.connect(self.status.setText)
        self.session.ended.connect(self.ended)
        self.go.setText("停止监听")
        self.controls.setEnabled(False)
        self.help.setEnabled(False)
        self.session.start()

    def reset(self, message):
        self.session.deleteLater()
        self.session = None
        self.controls.setEnabled(True)
        self.help.setEnabled(True)
        self.go.setText("开始监听")
        self.status.setText(message)

    def ended(self, error):
        self.reset(error)
        if error:
            self.showNormal()
        else:
            self.close()

    def closeEvent(self, event):
        if self.task:
            self.status.setText("正在处理本地文件，请完成后再关闭。")
            event.ignore()
            return
        if self.session:
            self.session.stop()
        event.accept()
        QApplication.instance().quit()


def main():
    parser = argparse.ArgumentParser(description="DualCaption " + engine.VERSION)
    actions = parser.add_mutually_exclusive_group()
    for key in ("build", "check", "preview"):
        actions.add_argument("--" + key, action="store_true")
    args = parser.parse_args()
    engine.check_platform()
    if args.build:
        engine.compile_reader()
        print("Local OCR engines:", engine.probe() or "none (install Windows OCR first)")
        return 0
    if args.check or args.preview:
        os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_SCALE_FACTOR="1")
    QQuickWindow.setDefaultAlphaBuffer(True)
    app = QApplication([])
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setApplicationName("DualCaption")
    if (engine.ROOT/"DualCaption.ico").is_file():
        app.setWindowIcon(QIcon(str(engine.ROOT/"DualCaption.ico")))
    if args.check or args.preview:
        from checks import check
        check(app, Window, preview=args.preview)
        return 0
    lock = win.single_instance()
    if not lock:
        QMessageBox.information(None, "DualCaption", "已有一个窗口在运行。")
        return 0
    try:
        app.setQuitOnLastWindowClosed(False)
        window = Window()
        window.show()
        return app.exec()
    finally:
        win.k.CloseHandle(lock)


if __name__ == "__main__":
    sys.exit(main())
