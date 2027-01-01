"""Offscreen smoke tests. No desktop capture, selected game, personal settings or media."""
import base64
import os
from pathlib import Path
import subprocess
import tempfile
import time

from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

import catalog
import engine
from dialogue import norm
from session import Overlay
from story_reader import Story, painted_mask


def fonts(app):
    directory = Path(os.environ["SystemRoot"]) / "Fonts"
    for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "segoeuib.ttf", "seguisbi.ttf",
                 "seguisb.ttf", "segoeuii.ttf", "simsun.ttc"):
        if (directory / name).is_file():
            QFontDatabase.addApplicationFont(str(directory / name))
    app.setFont(QFont("Microsoft YaHei UI", 10))
    for glyph, family in (("灯", "Microsoft YaHei UI"), ("W", "Segoe UI")):
        if not QFontMetrics(QFont(family, 14)).inFontUcs4(ord(glyph)):
            raise RuntimeError(f"Check missing font: {family}")


def render():
    overlay = Overlay()
    plate, w = overlay.plate, overlay.window
    face = w.findChild(QQuickItem, "storyCaption")
    try:
        w.show()
        for width, height in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160), (5120, 2880)):
            w.resize(width, height)
            previous = None
            for edge in (.8528, .9098, .9112, .916):
                overlay.show_line(("Can you see the lighthouse?\nJust below that cloud.",
                                   .825, "z", edge, "", .493, 0.))
                QTest.qWait(20)
                assert abs(plate.x()+plate.width()/2-width/2) < .05
                assert edge*height < plate.y() < plate.y()+plate.height() < height
                assert face.property("lineCount") == 2 and not face.property("truncated")
                assert face.property("font").italic()
                assert abs(plate.property("opticalShift") + 2.25*height/1080) <= .51
                if previous is not None and edge <= .9112:
                    assert plate.y() == previous
                previous = plate.y()
            upper = w.findChild(QQuickItem, "upperCaption")
            parts = ("Still here?", "Yes.")
            paired = ("\n".join(parts), .825, "z", .9098, "", .5, 0., (.8532, .8815))
            overlay.show_line(paired)
            QTest.qWait(12)
            if height >= 1080:
                assert plate.property("interleaved") and upper.isVisible()
                assert (upper.property("text"), face.property("text")) == parts
                y = plate.property("firstBaseline")
                overlay.show_line((parts[0], .825, "z", .8532, "", .5, 0., (.8532, .879, True)))
                QTest.qWait(12)
                assert upper.isVisible() and plate.property("firstBaseline") == y
                assert not face.isVisible()
            middle = w.findChild(QQuickItem, "middleCaption")
            for rows in (("Still here?", "Yes.", "Hurry!"), ("Still here?", "", "Hurry!"),
                         ("Watch the boats! " * 13 + "Look!", "Yes.", "Hurry!"),
                         ("", "Yes.", "Hurry!"), ("Still here?", "Yes.", "")):
                packet = "\n".join(rows)
                text = "\n".join(filter(None, rows))
                overlay.show_line((text, .767, "z", .9102, "", .5, 0., (.7945, .824, False, packet)))
                QTest.qWait(12)
                shown = [item for item in (upper, middle, face) if item.isVisible()]
                assert "\n".join(item.property("text") for item in shown) == text, (width, rows)
                assert all(not item.property("truncated") for item in shown)
                spans = list(map(int, painted_mask(plate, height).split()))
                assert len(spans) == 2*len(shown)
                end = 10001
                for a,b in zip(spans[::2], spans[1::2]):
                    assert 0 <= a < b < end, (height, spans)
                    end = a
            overlay.show_line((paired[0], .868, "z", .9323, "", .5, 0.))
            QTest.qWait(12)
            assert not upper.isVisible() and face.property("lineCount") == 2
            base = plate.y(), face.implicitHeight()
            for edge in (.9306, .9327, .9344, .9358):
                overlay.show_line((parts[1], .911, "z", edge, "", .5, 0.))
                QTest.qWait(12)
                assert plate.property("reserveLower") and base == (plate.y(), face.implicitHeight())
                assert face.property("text").strip() == parts[1] and plate.y()+plate.height() < height
                assert plate.y() > edge*height
            overlay.show_line(("就在那片云下面。", .82, "e", .85, "", .5, 0.))
            QTest.qWait(20)
            assert 0 < plate.y() < plate.y()+plate.height() < .82*height
            assert not face.property("font").italic()
            overlay.show_line(None)
            assert not plate.isVisible()
    finally:
        overlay.close()


def check_speaker_rows():
    """Exercise the compiled reader on invented adjacent and separated replies."""
    first, second = "你看见远处的灯塔了吗？", "就在那片云下面。"
    third = "今天还要去书店吗？"
    cases = [(height, style) for height in (1440, 2880) for style in (4, 5, 6)]
    cases.extend((height, style) for height in (1440, 2160, 2880) for style in (7, 8, 9))
    lines = []
    for height, style in cases:
        text = "\n".join([first, second, third] if style >= 7 else [first, second])
        encoded = base64.b64encode(text.encode()).decode("ascii")
        lines.append(f"z\t{height}\t{style}\t{encoded}")
    output = subprocess.run(
        [str(engine.READER), "--test"], input=("\nclear\n".join(lines) + "\nquit\n").encode(),
        capture_output=True, timeout=20, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        env=engine.worker_env())
    readings = [row.split(b"\t") for row in output.stdout.splitlines() if row.startswith(b"new\t")]
    assert len(readings) == len(cases), "Missing synthetic speaker rows"
    for (height, style), row in zip(cases, readings):
        top, bottom = map(int, row[1].split(b",")[:2])
        actual = base64.b64decode(row[2]).decode("utf-8").splitlines()
        expected = [second] if style == 5 else [first, second]
        if style >= 7:
            expected.append(third)
            _, _, _, _, a, b, c, d = map(int, row[1].split(b","))
            assert top < a < b < c < d < bottom
            assert (b-a < 250, d-c < 250) == (style == 8, style == 9)
        assert [norm(t) for t in actual] == [norm(t) for t in expected], (height, style)
        if style == 5:
            assert 8480 <= bottom <= 8580
        else:
            assert 9030 <= bottom <= 9150 and (top < 8000) == (style >= 6)
    print("PASS  Native OCR row selection at 1440p, 2160p and 2880p")


def recognize(path, languages):
    mode = "z" if "z" in languages else "e"
    cn, en = "就在那片云下面。", "Just below that cloud."
    text, target = (cn, en) if mode == "z" else (en, cn)
    story = Story(os.getpid(), True, database=path, reader=engine.READER)
    try:
        story.pending_sample = (mode + "\t1440\t0\t").encode() + base64.b64encode(text.encode())
        story.set_mode(mode, "auto")
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and not story.error:
            cue = story.current()
            if cue and cue[0] == target:
                return text, target
            time.sleep(.02)
        raise RuntimeError("示例未能识别。请检查 Windows 语言包与字体，或改用另一种字幕语言。")
    finally:
        story.close()


def demo(mode):
    if mode not in engine.probe():
        raise RuntimeError("缺少所选语言的文字识别，请点「语言设置」安装后再试。")
    with tempfile.TemporaryDirectory() as tmp:
        index = catalog.build(engine.ROOT/"examples/harbor.tsv", tmp)
        return recognize(index, mode)


def check(app, window_type, preview=False):
    if not __debug__:
        raise RuntimeError("Run without -O.")
    fonts(app)
    langs = engine.probe()
    print("Windows OCR:", langs or "missing")
    window = window_type(probe=False)
    window.health_result(langs)
    for box in window.paths.values():
        box.clear()
    window.show()
    QTest.qWait(60)
    if preview:
        path = engine.ROOT / "docs" / "preview.png"
        path.parent.mkdir(exist_ok=True)
        assert window.grab().save(str(path))
        window.guide(True)
        QTest.qWait(60)
        assert window.grab().save(str(path.with_name("first-run.png")))
        window.guide(False)
        print("Created docs/preview.png and docs/first-run.png")
    window.switch()
    window.mode.setCurrentIndex(1)
    window.size_pick.setCurrentIndex(2)
    assert not window.preview.pair and window.preview.mode == "e" and window.preview.scale == 1
    window.hide()
    print("PASS  Local fonts, preview, direction and size controls")
    render()
    print("PASS  Layout at 720p, 1080p, 1440p, 2160p and 2880p")
    with tempfile.TemporaryDirectory() as tmp:
        path = catalog.build(engine.ROOT/"examples/harbor.tsv", tmp)
        if not langs:
            raise RuntimeError("Install a supported Windows OCR language before starting.")
        recognize(path, langs)
        if "z" in langs:
            check_speaker_rows()
    print("PASS  Local import, OCR, matching and worker shutdown")
