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


from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from preview import Preview
from session import Session
import bridge
import windows_game as win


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
    def __init__(self, probe=True):
        super().__init__()
        self.session = self.task = None
        self.options = settings()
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
            ("database", "字幕对照", "导入字幕", "导入本地 TSV、ZIP 或已有的 story.db"),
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
                grid.addWidget(self.optional, i, 0, 1, 3)
                i += 1
            tag = QLabel(label)
            if k == "folder":
                self.folder_tag = tag
            grid.addWidget(tag, i, 0)
            grid.addWidget(edit, i, 1)
            grid.addWidget(pick, i, 2)
        self.show_folder(False)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        body.addWidget(self.controls)
        body.addStretch()
        foot = QHBoxLayout()
        foot.setSpacing(20)
        self.status = QLabel("按原来的方式启动游戏即可。", objectName="status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(42)
        foot.addWidget(self.status, 1)
        self.go = QPushButton("开始监听", objectName="go")
        self.go.clicked.connect(self.toggle)
        foot.addWidget(self.go)
        body.addLayout(foot)
        self.mode.currentIndexChanged.connect(self.update_preview)
        self.size_pick.currentIndexChanged.connect(self.update_preview)
        self.update_preview()
        if probe:
            self.work(lambda _: engine.probe(), self.health_result)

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
        self.health.setText({"ze": "●  中英文识别就绪", "z": "●  简中识别就绪",
                             "e": "●  英文识别就绪"}.get(languages, "缺少 OCR"))
        if not languages:
            self.status.setText("请先安装 Windows 对应语言的光学字符识别功能。")

    def work(self, action, callback):
        if self.task or self.session:
            return
        self.task = Task(action)
        self.callback = callback
        self.task.message.connect(self.status.setText)
        self.task.finished.connect(self.complete)
        self.controls.setEnabled(False)
        self.go.setEnabled(False)
        self.task.start()

    def complete(self):
        task, self.task = self.task, None
        self.controls.setEnabled(True)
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
                               ("database", "请先导入本地对照表，可用 examples 里的 TSV 试用。"),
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
        self.session.start()

    def reset(self, message):
        self.session.deleteLater()
        self.session = None
        self.controls.setEnabled(True)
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
    if args.check or args.preview:
        from checks import check
        check(app, Window, preview=args.preview)
        return 0
    lock = win.single_instance()
    if not lock:
        from PySide6.QtWidgets import QMessageBox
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
