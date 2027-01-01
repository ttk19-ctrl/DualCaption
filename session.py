"""A foreground-only story overlay with an optional, independent audio HUD."""
import ctypes as ct
from contextlib import suppress
import queue
import subprocess

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem

import bridge
from engine import ROOT, READER
from story_reader import NpcFocus, Story, omit_repeated_dialogue, painted_mask
import windows_game as win

win.u.SetWindowPos.argtypes = [win.P, win.P, ct.c_int, ct.c_int, ct.c_int, ct.c_int, win.U]


class Overlay:
    def __init__(self, scale=0., folder=None):
        self.engine = QQmlApplicationEngine()
        self.engine.load(QUrl.fromLocalFile(str(ROOT/"story.qml")))
        if not self.engine.rootObjects():
            raise RuntimeError("字幕窗口加载失败，请检查安装目录。")
        self.window = w = self.engine.rootObjects()[0]
        self.plate = w.findChild(QQuickItem, "storyPlate")
        w.setProperty("storyScale", scale)
        if folder:
            w.setProperty("hudSource", QUrl.fromLocalFile(str(folder/"ui/Hud.qml")))
            item = w.findChild(QQuickItem, "hud").property("item")
            if not item or item.property("hudApiVersion") != 1:
                raise RuntimeError("附加频道界面不兼容，请取消勾选后再试。")
        self.rect = None

    def place(self, rect):
        if rect == self.rect and self.window.isVisible() == bool(rect):
            return
        self.rect = rect
        if rect is None:
            self.window.hide()
            return
        handle = int(self.window.winId())
        if not self.window.isVisible():
            win.u.SetWindowPos(handle, win.P(-1), *rect, 0x10)
            self.window.show()
        if not win.u.SetWindowPos(handle, win.P(-1), *rect, 0x10):
            raise RuntimeError("窗口定位失败，请改用无边框或窗口模式。")

    def show_line(self, cue):
        slot = cue[7] if cue and len(cue) > 7 else ()
        self.window.setProperty("storyRows", slot[3] if len(slot) == 4 else "")
        if not cue:
            self.window.setProperty("storyText", "")
            return
        text, y, lang, bottom, _, center, matte = cue[:7]
        self.window.setProperty("storyUpperEnd", slot[0] if slot else 0.)
        self.window.setProperty("storyLowerStart", slot[1] if slot else 0.)
        self.window.setProperty("storyUpperOnly", len(slot) == 3 and bool(slot[2]))
        for name, val in (("Top", y), ("Bottom", bottom), ("Center", center),
                          ("Matte", matte), ("Chinese", lang == "e"), ("Text", text)):
            self.window.setProperty("story" + name, val)

    def close(self):
        self.window.hide()
        self.window.close()
        self.engine.deleteLater()


class Session(QObject):
    changed = Signal(str)
    ended = Signal(str)
    refresh = Signal()

    def __init__(self, exe, database, mode, scale, folder=None):
        super().__init__()
        self.exe, self.database, self.mode = exe, database, mode
        self.scale, self.folder = scale, folder
        self.game = self.story = self.overlay = self.audio = None
        self.signature = self.cue = None
        self.focus = NpcFocus()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.refresh.connect(self.tick, Qt.ConnectionType.QueuedConnection)
        self.closed = False
        self.label = ""
        self.audio_failed = False

    def status(self, text):
        if text != self.label:
            self.label = text
            self.changed.emit(text)

    def start(self):
        self.status("等待游戏窗口，请用原来的方式启动游戏。")
        self.timer.start(1000)
        self.tick()

    def attach(self):
        result = win.running(self.exe)
        if not result:
            return False
        self.game = win.Target(*result)
        self.overlay = Overlay(self.scale, self.folder)
        self.story = Story(self.game.pid, database=self.database, reader=READER)
        self.story.notify = self.refresh.emit
        # Qt may finalize text metrics after the first poll. Exclude the
        # actual painted band immediately, including after a DPI change.
        self.overlay.plate.yChanged.connect(self.update_mask)
        self.overlay.plate.heightChanged.connect(self.update_mask)
        self.overlay.window.heightChanged.connect(self.update_mask)
        if self.folder:
            self.state = bridge.HudState(self.folder)
            try:
                self.audio = bridge.Bridge(self.game, self.folder)
            except OSError:
                self.audio_failed = True
        self.timer.setInterval(65)
        return True

    @Slot()
    def update_mask(self):
        if not self.closed and self.story:
            self.story.mask = painted_mask(self.overlay.plate, self.overlay.window.height()) if self.cue else b""

    def pump_audio(self):
        if not self.audio:
            return
        self.audio.check()
        if self.audio.error:
            self.audio_failed = True
            self.audio.close()
            self.audio = None
            self.overlay.window.setProperty("hudState", {"active": False})
            return
        for _ in range(96):
            try:
                self.state.feed(self.audio.events.get_nowait())
            except queue.Empty:
                break

    def draw_channels(self, changed):
        view = self.state.snapshot()
        view["position"] = "top"
        now = view["timeSeconds"]
        sig = (self.state.revision, len(view["caption"]["channels"]) if view["caption"] else 0,
               bool(view["music"]), self.cue if view["caption"] else None)
        if sig != self.signature or self.state.police or (self.focus.due and now >= self.focus.due):
            self.focus.apply(view, self.cue, self.state.lines)
            omit_repeated_dialogue(view, self.cue)
            self.overlay.window.setProperty("hudState", view)
            self.signature = sig
        elif changed:
            self.focus.observe(now, self.cue)

    @Slot()
    def tick(self):
        if self.closed:
            return
        try:
            if not self.game and not self.attach():
                return
            if not self.game.alive():
                self.finish("")
                return
            self.pump_audio()
            if self.story.error:
                self.finish(self.story.status)
                return
            rect = win.foreground_rect(self.game.pid)
            self.story.set_mode(self.mode if rect else None, "auto")
            if not rect:
                if self.overlay.rect is not None:
                    self.cue = self.signature = None
                    self.focus = NpcFocus()
                    self.overlay.show_line(None)
                    self.overlay.place(None)
                    self.story.mask = b""
                    self.overlay.window.setProperty("hudState", {"active": False})
                self.status("游戏在后台，剧情识别已暂停。")
                return
            cue = self.story.current()
            changed = cue != self.cue
            if changed:
                self.cue = cue
                self.overlay.show_line(cue)
            if self.audio:
                self.draw_channels(changed)
            self.overlay.place(rect)
            self.update_mask()
            extra = " · 附加频道已暂停" if self.audio_failed else ""
            if self.audio:
                extra = f" · 附加频道 {self.audio.loaded}/4"
            self.status(f"剧情运行中 · 已显示 {self.story.count} 条" + extra)
        except (OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
            self.finish("字幕已暂停，请检查游戏窗口、OCR 和字幕库。" if not isinstance(exc, RuntimeError) else str(exc))

    def finish(self, reason):
        self.stop()
        self.ended.emit(reason)

    def stop(self):
        if self.closed:
            return
        self.closed = True
        self.timer.stop()
        if self.story:
            self.story.notify = None
        for resource in (self.overlay, self.story, self.audio, self.game):
            if resource:
                with suppress(OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
                    resource.close()
