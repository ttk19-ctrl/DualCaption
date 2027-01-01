"""Deterministic Windows source archive. Never package directories recursively."""
import hashlib
from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import VERSION

FILES = """
.gitattributes .gitignore .github/workflows/windows.yml .github/ISSUE_TEMPLATE/bug.md
README.md CHANGELOG.md LICENSE SECURITY.md CONTRIBUTING.md
docs/preview.png docs/first-run.png docs/start.html docs/guide.md docs/validation.md docs/references.md examples/harbor.tsv
requirements.txt Check.cmd Setup.cmd Start.cmd
dualcaption.py engine.py game_finder.py game_text.py catalog.py preview.py checks.py
session.py windows_game.py bridge.py loopback.py dialogue.py story_reader.py story.qml
CaptionReader.cs tests/test_dualcaption.py tests/test_session.py tests/test_onboarding.py tests/test_game_text.py
tests/test_responsive.py
tools/package.py tools/build_installer.py tools/windows.iss
""".split()
PRIVATE = re.compile(r"(?i)(?:\b[A-Z]:[/\\]|-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[a-z0-9]{20,}|github_pat_[a-z0-9_]{20,})")


def public_bytes(name):
    file = ROOT/name
    if (file.is_symlink() or file.resolve() != file or not file.is_file()
            or file.stat().st_size > 1_000_000):
        raise ValueError(f"Invalid public file {name}")
    if name in ("docs/preview.png", "docs/first-run.png"):
        data = file.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or any(k in data for k in (b"eXIf", b"iTXt", b"tEXt", b"zTXt")):
            raise ValueError("Regenerate the synthetic preview without metadata")
        return data
    source = file.read_text(encoding="utf-8")
    if not source or "\0" in source or PRIVATE.search(source):
        raise ValueError(f"Inspect for private data in {name}")
    if file.suffix == ".cmd":
        source = source.replace("\n", "\r\n")
    return source.encode("utf-8")


def package(directory):
    if len(set(FILES)) != len(FILES):
        raise ValueError("Duplicate package path")
    content = {f"DualCaption/{name}": public_bytes(name) for name in sorted(FILES)}
    directory.mkdir(exist_ok=True)
    output = directory/f"DualCaption-v{VERSION}-source.zip"
    with zipfile.ZipFile(output, "w") as archive:
        for name, data in content.items():
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() or archive.namelist() != list(content):
            raise ValueError("Archive validation failed")
        for name, data in content.items():
            if archive.read(name) != data:
                raise ValueError(name)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".zip.sha256").write_bytes(f"{digest}  {output.name}\n".encode("ascii"))
    print(f"{len(content)} public files, {output.stat().st_size} bytes")
    print(digest, output.name)


if __name__ == "__main__":
    package(ROOT/"dist")
