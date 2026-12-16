"""Illustrative film still made of vector shapes. No game images or external fonts."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QWidget


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.scale = 0.
        self.mode = "z"
        self.pair = True
        self.setFixedHeight(208)
        self.setAccessibleName("双语字幕排版示意图")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        mask = QPainterPath()
        mask.addRoundedRect(QRectF(0, 0, w, h), 14, 14)
        painter.setClipPath(mask)
        painter.save()
        painter.scale(w/720, h/208)

        def polygon(fill, *points):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            painter.drawPolygon(QPolygonF([QPointF(*p) for p in points]))

        def line(color, a, b, width=1):
            painter.setPen(QPen(QColor(color), width))
            painter.drawLine(QPointF(*a), QPointF(*b))

        sky = QLinearGradient(0, 0, 0, 132)
        for t, c in ((0, "#354f6b"), (.65, "#c48b80"), (1, "#ffca86")):
            sky.setColorAt(t, QColor(c))
        painter.fillRect(0, 0, 720, 132, sky)
        glow = QRadialGradient(537, 96, 146)
        glow.setColorAt(0, QColor("#fffad6"))
        glow.setColorAt(.35, QColor("#90ffa66b"))
        glow.setColorAt(1, QColor("#00fb8c6b"))
        painter.fillRect(0, 0, 720, 134, glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#fff0c1"))
        painter.drawEllipse(QPointF(537, 96), 22, 22)
        for x, y, size in [(158, 81, 60), (404, 58, 50), (42, 75, 143), (477, 84, 86), (174, 77, 100)]:
            line("#42ffe3c6", (x, y), (x+size, y), 1)
        polygon("#977773", (0, 94), (46, 90), (152, 108), (182, 102), (265, 122),
                (374, 128), (410, 122), (511, 125), (602, 99), (670, 94), (720, 70),
                (720, 135), (0, 135))
        sea = QLinearGradient(0, 123, 0, 206)
        sea.setColorAt(0, QColor("#ac8581"))
        sea.setColorAt(.35, QColor("#506678"))
        sea.setColorAt(1, QColor("#11263b"))
        painter.fillRect(0, 123, 720, 90, sea)
        for n in range(70):
            x, y = (n*83) % 689, 126+(n*7.11) % 48
            line("#42cedeeb", (x, y), (x+n%24+6, y))
        for n in range(20):
            x, y = 535+(n*13 % 27)-14, 124+n*1.7
            line("#aaffdb9e", (x-n%9, y), (x+8+n%16, y), 1.2)
        polygon("#183144", (0, 72), (35, 78), (78, 108), (106, 115), (129, 125),
                (172, 130), (191, 139), (0, 148))
        polygon("#172639", (720, 93), (675, 105), (625, 118), (612, 130),
                (585, 135), (561, 147), (720, 158))
        polygon("#f6bb8c", (621, 119), (626, 54), (636, 54), (641, 118))
        polygon("#493e49", (627, 119), (630, 54), (636, 54), (642, 118))
        painter.fillRect(623, 50, 16, 5, QColor("#202f40"))
        painter.fillRect(626, 39, 10, 11, QColor("#fff7b5"))
        polygon("#202f40", (621, 41), (631, 31), (641, 41))
        for x in (625, 636):
            line("#253346", (x, 41), (x, 51), 2)
        for y in (65, 83, 101):
            painter.fillRect(631, y, 3, 6, QColor("#f7c496"))
        polygon("#25ffedb0", (629, 43), (369, 11), (368, 64), (629, 47))
        for x, y, size in ((197, 49, 7), (218, 41, 5), (233, 51, 4)):
            line("#263c52", (x-size, y-2), (x, y+1), 1.4)
            line("#263c52", (x+size, y-3), (x, y+1), 1.4)
        shade = QLinearGradient(0, 60, 0, 205)
        shade.setColorAt(0, QColor("#00112035"))
        shade.setColorAt(1, QColor("#db06121f"))
        painter.fillRect(0, 60, 720, 150, shade)
        painter.restore()
        painter.setPen(QColor("#f3f4fa"))
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(18, 26, "排版预览   /   双人" if self.pair else "排版预览   /   单人")
        cn = ["你看见远处的灯塔了吗？", "就在那片云下面。"]
        en = ["Can you see the lighthouse?", "Just below that cloud."]
        rows = []
        count = 2 if self.pair else 1
        for lines, chinese in ((cn, True), (en, False)):
            added = chinese == (self.mode == "e")
            size = (self.scale or (1 if chinese else .61)) if added else 1
            font = QFont("Microsoft YaHei UI" if chinese else "Segoe UI")
            font.setPixelSize(round(23*size))
            font.setWeight(QFont.Weight.DemiBold)
            font.setItalic(added and not chinese)
            rows.extend((text, font, chinese) for text in lines[:count])
        if count == 2 and self.mode == "z" and not self.scale:
            rows = [rows[0], rows[2], rows[1], rows[3]]
        y = h-15
        for text, font, chinese in reversed(rows):
            metrics = QFontMetricsF(font)
            path = QPainterPath()
            path.addText(0, 0, font, text)
            box = path.boundingRect()
            path.translate(w/2-box.center().x(), y-box.bottom())
            painter.setPen(QPen(QColor("#dc09131d"), 3.2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            painter.fillPath(path, QColor("#ffffff" if chinese else "#e7e7df"))
            y -= max(box.height()+5, metrics.height()*.89)
        painter.end()
