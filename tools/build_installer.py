"""Build a per-user web installer only from the public, verified source archive."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from package import ROOT, VERSION, package
from engine import check_platform, digest, worker_env

DIST = ROOT/"dist"
PAYLOAD = """
LICENSE README.md CHANGELOG.md SECURITY.md CONTRIBUTING.md requirements.txt
docs/guide.md docs/validation.md docs/references.md docs/preview.png docs/first-run.png docs/start.html
tools/windows.iss .github/ISSUE_TEMPLATE/bug.md
examples/harbor.tsv CaptionReader.cs dualcaption.py engine.py game_finder.py game_text.py catalog.py checks.py
preview.py session.py windows_game.py bridge.py loopback.py dialogue.py story_reader.py story.qml
""".split()


def draw_icon(target):
    from PySide6.QtGui import QColor, QImage, QPainter, QPolygon
    from PySide6.QtCore import Qt, QRect, QPoint
    img = QImage(256, 256, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    paint = QPainter(img)
    paint.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint.setPen(Qt.PenStyle.NoPen)
    paint.setBrush(QColor("#0d665e"))
    paint.drawRoundedRect(QRect(4, 4, 248, 248), 58, 58)
    paint.setBrush(QColor("#f7faf7"))
    paint.drawRoundedRect(QRect(36, 50, 184, 126), 30, 30)
    paint.drawPolygon(QPolygon([QPoint(78, 161), QPoint(78, 210), QPoint(131, 161)]))
    for x, y, w, shade in ((64, 85, 128, "#143044"), (79, 123, 98, "#c67122")):
        paint.setBrush(QColor(shade))
        paint.drawRoundedRect(QRect(x, y, w, 17), 8, 8)
    paint.end()
    if not img.save(str(target), "ICO"):
        raise RuntimeError("Cannot write the program icon")


def build(iscc):
    check_platform()
    package(DIST)
    with tempfile.TemporaryDirectory(prefix="dc-build-", dir=DIST) as tmp:
        work = Path(tmp)
        payload = work/"payload"
        with zipfile.ZipFile(DIST/f"DualCaption-v{VERSION}-source.zip") as archive:
            for name in PAYLOAD:
                dest = payload/name
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(archive.read("DualCaption/"+name))
            script = archive.read("DualCaption/tools/windows.iss").decode("utf-8")
        if set(re.findall(r"--hash=sha256:([0-9a-f]{64})",
                          (payload/"requirements.txt").read_text("utf-8"))) != set(
                re.findall(r'\.whl";[^;\n]*;[^;\n]*; Hash: "([0-9a-f]{64})"', script)):
            raise RuntimeError("Installer pins must match requirements.txt")
        (work/"windows.iss").write_text(script, encoding="utf-8-sig")
        draw_icon(payload/"DualCaption.ico")
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "dualcaption.py", "--build"],
                       cwd=payload, env=worker_env(), check=True)
        expected = set(PAYLOAD) | {"local/build.json", "local/CaptionReader.exe", "DualCaption.ico"}
        if {p.relative_to(payload).as_posix() for p in payload.rglob("*") if p.is_file()} != expected:
            raise RuntimeError("Unexpected files in installer payload")
        subprocess.run([str(iscc), "/Qp", f"/DAppVersion={VERSION}", f"/O{work}",
                        str(work/"windows.iss")], cwd=work, check=True)
        name = f"DualCaption-v{VERSION}-win-x64-Setup.exe"
        target = DIST/name
        (work/name).replace(target)
        line = f"{digest(target)}  {name}\n"
        target.with_suffix(".exe.sha256").write_bytes(line.encode("ascii"))
        print(line, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iscc", type=Path, help="Path to Inno Setup 7.1.1 ISCC.exe")
    args = parser.parse_args()
    build(args.iscc.resolve(strict=True))
