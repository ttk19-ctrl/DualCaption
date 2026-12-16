"""Locate plausible local GTA VI display processes. No binaries are executed."""
import ctypes as c
from ctypes import wintypes as wt
from itertools import islice
from pathlib import Path
import re

from windows_game import visible_programs

_NAMES = frozenset(("gta6.exe", "gtavi.exe", "gta_vi.exe", "gta vi.exe", "gta 6.exe",
                    "gta_6.exe", "vodka.exe", "larp.exe"))
_BRANCH = re.compile(r"(?:gta|gta[ _-]?(?:vi|6)|grand theft auto (?:vi|6)|vodka|larp(?:city)?)"
                     r"(?:[ _-]v?\d+(?:\.\d+){0,3})?", re.I)
_ROOTS = ("", "Games", "游戏", "Rockstar Games", "SteamLibrary/steamapps/common",
          "Steam/steamapps/common", "Program Files (x86)/Steam/steamapps/common",
          "Program Files/Rockstar Games", "Program Files/Epic Games", "Epic Games")
_LIMIT = 96


def fixed_drives():
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [wt.LPCWSTR]
    drives = kernel.GetLogicalDrives()
    for i in range(26):
        if drives & (1 << i):
            root = chr(65+i) + ":\\"
            if kernel.GetDriveTypeW(root) == 3:  # DRIVE_FIXED
                yield Path(root)


def _plain(path):
    return not path.is_symlink() and not path.is_junction()


def _children(folder):
    try:
        if _plain(folder) and folder.is_dir():
            yield from islice(folder.iterdir(), 1024)
    except OSError:
        return


def _roots(drives):
    for drive in drives:
        for suffix in _ROOTS:
            folder = drive
            try:
                for part in Path(suffix).parts:
                    folder = folder / part
                    if not _plain(folder) or not folder.is_dir():
                        break
                else:
                    for entry in _children(folder):
                        if _BRANCH.fullmatch(entry.name):
                            yield entry
            except OSError:
                continue


def in_folders(roots):
    """Search a few known levels only, skipping backups, junctions and other games."""
    found, seen = set(), set()
    for root in islice(roots, _LIMIT):
        queue = [(root, 0)]
        while queue and len(seen) < _LIMIT:
            folder, depth = queue.pop()
            if folder in seen:
                continue
            seen.add(folder)
            for item in _children(folder):
                try:
                    if item.name.casefold() in _NAMES:
                        if _plain(item) and item.is_file():
                            found.add(item)
                    elif depth < 3 and (item.name.lower() in ("bin", "x64", "win64")
                                        or _BRANCH.fullmatch(item.name)):
                        queue.append((item, depth+1))
                except OSError:
                    continue
    return sorted(found, key=lambda p: (p.name.lower() != "vodka.exe", p))


def discover():
    """A visible matching process wins over inactive installations."""
    try:
        active = [p for p in visible_programs() if p.name.casefold() in _NAMES
                  and not p.drive.startswith("\\\\")]
    except OSError:
        active = []
    return active or in_folders(_roots(fixed_drives()))
