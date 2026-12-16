"""Read two known plain zlib text regions from a user-confirmed local story pack.

Only layout metadata and integrity digests live here. No game text, translation
service, download, executable loading, archive modification or key material.
"""
from contextlib import closing
import ctypes
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import struct
from tempfile import TemporaryDirectory
from uuid import uuid4
import zlib

import catalog
from dialogue import HAN, TAG, card, foreign_turn, norm
from engine import digest

STORY = Path("pack/story000/story000.rpf")
# Offsets, compressed lengths and SHA-256. Only the tested layout is accepted.
REGIONS = (
    (0x3578BE910, 9308704, "97f721036827f853959837e559cdd700c9c6e1fda17d2635abfac882652c2e1b"),
    (0x358AC8910, 9576688, "c432c08e7db53455dd7f907748f671eb9448f5b162327a930f346f55ed2a4ade"),
)
TABLES, ENTRIES = 1227, 253811
UNSUPPORTED = "这份剧情文本与已验证版本不符，已停止。可用「导入字幕」选择自己的对照表。"
NOT_FOUND = "找不到本地剧情包。请选择包含 pack 文件夹的游戏本体目录。"
CACHE = "game-text-1.json"
_INSTRUCTIONS = re.compile(r"~(?:INPUT|BLIP|HUD|PAD|KEY|FOCUS|[A-Z]_)[^~]*~", re.I)
_LETTER = re.compile("[A-Za-z]")
_PREFIX = (b"x\xda", b"x\x9c", b"x\x01")
_MAGIC = b"0DRP\x7a\0\0\0"


def _local(path, *, allow_missing=False):
    """Reject network paths, alternate data streams and redirected directories."""
    if (not path.is_absolute() or len(path.drive) != 2 or ":" in str(path)[2:]
            or ".." in path.parts or "\0" in str(path)):
        return False
    if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3):
        return False
    for p in (*reversed(path.parents), path):
        try:
            if p.lstat().st_file_attributes & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
                return False
        except FileNotFoundError:
            return allow_missing
        except (OSError, ValueError):
            return False
    return True


def _config(path):
    if not _local(path) or not path.is_file():
        return ""
    with path.open("rb") as f:
        data = f.read(65537)
    return data.decode("utf-8-sig").strip() if len(data) <= 65536 else ""


def suggest(exe):
    """Only called on a user click. Return a proposed root, never read the pack."""
    if not exe:
        return None
    target = Path(exe)
    if not _local(target) or not target.is_file():
        return None
    parent = target.parent
    roots = [parent, parent.parent] if parent.name.lower() == "bin" else [parent]
    try:
        name = target.name.lower()
        raw = ""
        if name == "vodka.exe":
            text = _config(parent/"launcher-config.json")
            if text:
                raw = json.loads(text).get("paths", {}).get("gameDir", "")
        elif name == "larp.exe":
            raw = _config(roots[-1]/"game-dir.txt")
        if isinstance(raw, str) and raw:
            root = Path(raw.strip().strip('"'))
            if not root.drive and not root.root:
                root = roots[-1]/root
            roots.insert(0, root)
    except (ValueError, OSError, AttributeError, RecursionError):
        pass
    for path in roots:
        if _local(path/STORY) and (path/STORY).is_file():
            return path
    return None


def regions(root):
    pack = Path(root)/STORY
    if not _local(pack) or not pack.is_file():
        raise ValueError(NOT_FOUND)
    blobs = []
    with pack.open("rb") as source:
        for offset, size, checksum in REGIONS:
            source.seek(offset)
            part = source.read(size)
            if len(part) != size or hashlib.sha256(part).hexdigest() != checksum:
                raise ValueError(UNSUPPORTED)
            blobs.append(part)
    return blobs


def _inflate(data, pos):
    """Read consecutive, 16-byte-aligned streams, bounded per text table."""
    result = bytearray()
    for _ in range(64):
        if not data.startswith(_PREFIX, pos):
            break
        chunk = data[pos:pos+524288]
        dec = zlib.decompressobj()
        part = dec.decompress(chunk, 2097153-len(result))
        if not dec.eof or len(result)+len(part) > 2097152:
            raise ValueError(UNSUPPORTED)
        if result and part[16:24] == _MAGIC:
            break
        result.extend(part)
        end = pos+len(chunk)-len(dec.unused_data)
        pos = (end+15) & ~15
        if any(data[end:pos]):
            break
    return result


def _decode(raw):
    """Follow table descriptors and string offsets. Do not pair by row number."""
    def read(fmt, at):
        if at < 0 or at+struct.calcsize(fmt) > len(raw):
            raise ValueError(UNSUPPORTED)
        return struct.unpack_from(fmt, raw, at)[0]

    def address(at, size):
        start = read("<Q", at)-0x50000000
        if start < 0 or start+size > len(raw):
            raise ValueError(UNSUPPORTED)
        return start

    directory = address(56, 64)
    desc = [struct.unpack_from("<IIQ", raw, directory+i*16) for i in range(4)]
    if (raw[16:24] != _MAGIC or [t[0] for t in desc] != [0xA8478889, 0x99331089, 257, 16]
            or desc[1][1] != 16):
        raise ValueError(UNSUPPORTED)
    records, meta, buckets, strings = [
        address(directory+i*16+8, size) for i, (_, size, _) in enumerate(desc)]
    groups, count = struct.unpack_from("<II", raw, meta)
    if (not 0 < count <= 20000 or desc[0][1] != count*16 or groups > 4096
            or desc[2][1] != groups*272):
        raise ValueError(UNSUPPORTED)
    stop = strings+desc[3][1]
    out = {}
    for base in range(buckets, buckets+groups*272, 272):
        for slot in range(16):
            if raw[base+slot] & 128:
                continue
            ptr = base+16+slot*16
            key = read("<I", ptr)
            index = read("<Q", ptr+8) >> 24
            if key in out or index >= count:
                raise ValueError(UNSUPPORTED)
            start = strings+(read("<Q", records+16*index+8) >> 20)
            end = raw.find(b"\0", start, stop)
            if end < start:
                raise ValueError(UNSUPPORTED)
            out[key] = raw[start:end].decode("utf-8")
    if len(out) != count:
        raise ValueError(UNSUPPORTED)
    return out


def _tables(data):
    count = entries = 0
    for pos in range(0, len(data), 16):
        if not data.startswith(_PREFIX, pos):
            continue
        try:
            head = zlib.decompressobj().decompress(data[pos:pos+4096], 96)
        except zlib.error:
            continue
        if head[16:24] != _MAGIC or head[72:78] != b"\4\0\0\0\4\0":
            continue
        try:
            table = _decode(_inflate(data, pos))
        except (struct.error, zlib.error, UnicodeError) as exc:
            raise ValueError(UNSUPPORTED) from exc
        count += 1
        entries += len(table)
        if count > TABLES or entries > ENTRIES:
            raise ValueError(UNSUPPORTED)
        yield table
    if (count, entries) != (TABLES, ENTRIES):
        raise ValueError(UNSUPPORTED)


def _pairs(english, chinese):
    # Labels can repeat in different tables. Require a unique set of IDs first.
    remaining = {}
    for table in english:
        signature = frozenset(table)
        if signature in remaining:
            raise ValueError(UNSUPPORTED)
        remaining[signature] = table
    for table in chinese:
        opposite = remaining.pop(frozenset(table), None)
        if opposite is None:
            raise ValueError(UNSUPPORTED)
        for key, zh in table.items():
            en = opposite[key]
            if zh and en:
                yield zh, en
    if remaining:
        raise ValueError(UNSUPPORTED)


def _rows(pairs, db, progress):
    db.execute("CREATE TABLE parallel(zh TEXT NOT NULL, en TEXT NOT NULL)")
    for i, (zh, en) in enumerate(pairs):
        if i and i % 20000 == 0:
            progress(f"正在按编号配对中英文本，已检查 {i:,} 条")
        if (not HAN.search(zh) or not _LETTER.search(en)
                or _INSTRUCTIONS.search(zh) or _INSTRUCTIONS.search(en) or foreign_turn(zh)):
            continue
        for j, (a, b, direction) in enumerate(catalog.variants(zh, en)):
            if (not HAN.search(a) or not _LETTER.search(b) or any(ch in a+b for ch in "~{}")
                    or not (a+b).isprintable() or len(a) > 160 or len(b) > 320 or foreign_turn(a)):
                continue
            kind = "card" if card(a) else ("sound" if TAG.fullmatch(a) else "line")
            if kind == "line" and len(norm(a)) <= 2 and not a.endswith(tuple("。！？!?….")):
                continue
            if not j:
                db.execute("INSERT INTO parallel VALUES (?,?)", (a, b))
            # Label order is not playback order. Never invent a scene sequence.
            yield a, b, kind, "", direction


def _cached(directory, signature):
    marker = directory/CACHE
    try:
        info = json.loads(_config(marker))
        if (info.get("version") != signature or not re.fullmatch("[0-9a-f]{32}", info["index"])
                or type(info["count"]) is not int or not 0 < info["count"] <= ENTRIES):
            return None
        folder = directory/info["index"]
        for name in ("story.db", "context.db"):
            if not _local(folder/name) or digest(folder/name) != info[name]:
                return None
        return catalog.validate(folder/"story.db"), info["count"], True
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError, sqlite3.Error):
        return None


def build(root, directory, progress=lambda _: None):
    """Generate a private, reusable pair of databases. No game or index mutation."""
    progress("正在核对本地中英文资源版本…")
    en, zh = regions(root)
    dest = Path(directory)
    if not _local(dest, allow_missing=True):
        raise ValueError("请在本机磁盘运行助手，字幕库目录不能使用网络位置或目录链接。")
    dest = dest.resolve()
    signature = [item[2] for item in REGIONS]
    cached = _cached(dest, signature)
    if cached:
        return cached
    progress("正在读取两种语言的本机文本…")
    dest.mkdir(parents=True, exist_ok=True)
    final = dest/uuid4().hex
    with TemporaryDirectory(dir=dest) as tmp:
        stage = Path(tmp)
        with closing(sqlite3.connect(stage/"story.db")) as db:
            pairs = _pairs(_tables(en), _tables(zh))
            rows = _rows(pairs, db, progress)
            cues, labels, segments = catalog.collect(rows, progress)
            count = db.execute("SELECT count(*) FROM parallel").fetchone()[0]
            if not count:
                raise ValueError(UNSUPPORTED)
            progress("正在建立双语查询索引，请稍候…")
            catalog.write_index(db, cues)
        with closing(sqlite3.connect(stage/"context.db")) as db:
            catalog.context(db, cues, labels, segments)
        progress("正在检查生成的字幕库…")
        catalog.validate(stage/"story.db")
        info = {"version": signature, "index": final.name, "count": count,
                "story.db": digest(stage/"story.db"), "context.db": digest(stage/"context.db")}
        stage.rename(final)
    # The marker is optional. If writing it fails the validated new index still works.
    marker = dest/(final.name+".tmp")
    try:
        marker.write_text(json.dumps(info), encoding="utf-8")
        marker.replace(dest/CACHE)
    except OSError:
        pass
    return final/"story.db", count, False
