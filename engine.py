"""Local build and health check for the Windows OCR worker."""
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / "local"
READER = LOCAL / "CaptionReader.exe"
MANIFEST = LOCAL / "build.json"
SOURCE = ROOT / "CaptionReader.cs"
VERSION = "1.10.0"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_platform():
    if (sys.platform != "win32" or sys.version_info[:2] != (3, 12)
            or struct.calcsize("P") != 8 or platform.machine().lower() not in ("amd64", "x86_64")):
        raise RuntimeError("请使用 Windows x64 和 64 位 Python 3.12。")


def worker_env():
    return {k: v for k, v in os.environ.items()
            if not k.upper().startswith(("COR_", "CORECLR_", "COMPLUS_", "DOTNET_"))}


def compile_reader():
    check_platform()
    LOCAL.mkdir(exist_ok=True)
    windows = Path(os.environ["SystemRoot"])
    fx = windows / "Microsoft.NET/Framework64/v4.0.30319"
    metadata = windows / "System32/WinMetadata"
    refs = [fx / "System.Runtime.WindowsRuntime.dll", fx / "System.Runtime.dll"]
    refs += [metadata / ("Windows." + lib + ".winmd")
             for lib in ("Foundation", "Media", "Graphics", "Globalization", "Storage")]
    for path in [fx / "csc.exe", *refs]:
        if not path.is_file():
            raise RuntimeError(f"缺少 Windows 组件 {path.name}，请检查 .NET Framework 4.x 和 WinMetadata。")
    tmp = LOCAL / (uuid4().hex + ".exe")
    try:
        args = [str(fx / "csc.exe"), "/nologo", "/target:exe", "/platform:x64", "/optimize+",
                "/unsafe+", "/utf8output", "/out:" + str(tmp), "/r:System.Drawing.dll",
                *("/reference:" + str(p) for p in refs), str(SOURCE)]
        subprocess.run(args, cwd=fx, env=worker_env(), check=True, timeout=90,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        tmp.replace(READER)
        manifest = {"source": digest(SOURCE), "reader": digest(READER)}
        MANIFEST.write_text(json.dumps(manifest), encoding="utf-8")
    finally:
        tmp.unlink(missing_ok=True)


def probe():
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if manifest != {"source": digest(SOURCE), "reader": digest(READER)}:
            raise ValueError()
    except (OSError, ValueError) as exc:
        raise RuntimeError("识别组件缺失或已变更。请重新运行安装程序，源码版请运行 Setup.cmd。") from exc
    p = subprocess.run([str(READER), "--test"], input=b"quit\n", capture_output=True,
                       cwd=ROOT, env=worker_env(), timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    reply = p.stdout.strip()
    if p.returncode == 3:
        return ""
    if p.returncode or reply not in (b"ready\tze", b"ready\tz", b"ready\te"):
        raise RuntimeError("文字识别自检未通过，请检查 Windows 语言选项后重试。")
    return reply[6:].decode("ascii")
