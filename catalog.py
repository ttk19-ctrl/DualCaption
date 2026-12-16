"""Import local parallel texts. No downloads, extraction or execution of input."""
from array import array
from collections import defaultdict
from contextlib import closing
import csv
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4
import zipfile

from dialogue import CARD_DIGITS, HAN, TAG, Lookup, foreign_turn, grams, norm

SCHEMA = """
PRAGMA user_version = 2;
CREATE TABLE cue(id INTEGER PRIMARY KEY, src TEXT UNIQUE NOT NULL, dest TEXT NOT NULL);
CREATE TABLE gram(name TEXT PRIMARY KEY, ids BLOB NOT NULL) WITHOUT ROWID;
"""
CONTEXT = """
PRAGMA user_version = 1;
CREATE TABLE anchor(src TEXT PRIMARY KEY, zone INTEGER, token TEXT, unique_scene INTEGER) WITHOUT ROWID;
CREATE TABLE follow(prev TEXT, src TEXT, english TEXT, token TEXT, PRIMARY KEY(prev,src)) WITHOUT ROWID;
CREATE TABLE scene(zone INTEGER, src TEXT, english TEXT, token TEXT, PRIMARY KEY(zone,src)) WITHOUT ROWID;
CREATE TABLE conflict(src TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE annotation(kind TEXT, src TEXT, english TEXT, PRIMARY KEY(kind,src)) WITHOUT ROWID;
"""
TYPES = {"line", "card", "sign", "sound"}
LIMIT = 500_000


def tsv_rows(source):
    with source.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        fields = reader.fieldnames or []
        if fields[:2] != ["zh", "en"] or set(fields[2:]) - {"kind", "scene"} or len(fields) != len(set(fields)):
            raise ValueError("首行需要 zh 和 en 两列，使用 Tab 分隔。可再加 kind 和 scene。")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"第 {reader.line_num} 行列数不符。")
            zh, en = row["zh"].strip(), row["en"].strip()
            kind = row.get("kind", "").strip() or "line"
            scene = row.get("scene", "").strip()
            if (kind not in TYPES or len(scene) > 64 or not HAN.search(zh) or not norm(en)
                    or max(len(zh), len(en)) > 360 or not (zh + en + scene).isprintable()):
                raise ValueError(f"第 {reader.line_num} 行请检查中文、英文、长度和类型。")
            yield zh, en, kind, scene, "ze"


def parts(text):
    for piece in re.split(r"~sl:[^~]*~", text, flags=re.I):
        piece = re.sub(r"~n~", " ", piece, flags=re.I)
        piece = " ".join(re.sub(r"~[^~\n]{1,70}~", "", piece).split())
        if piece:
            yield piece


def variants(zh, en):
    a, b = list(parts(zh)), list(parts(en))
    if not a or not b or max(len(a), len(b)) > 32:
        return
    yield "".join(a), " ".join(b), "ze"
    if len(a) == len(b) > 1:
        for i, (x, y) in enumerate(zip(a, b)):
            yield x, y, "ze"
            if len(a) > 2 and i:
                yield a[i-1]+x, b[i-1]+" "+y, "ze"
    elif len(b) == 1 and len(b[0]) <= 134:
        for x in a:
            yield x, b[0], "z"
    elif len(a) == 1 and len(a[0]) <= 54:
        for y in b:
            yield a[0], y, "e"


def archive_rows(source):
    """An ambiguous identifier is never aligned by ordinal position."""
    pairs = {}
    with zipfile.ZipFile(source) as archive:
        files = [f for f in archive.infolist() if f.filename == "lines.jsonl"]
        if len(files) != 1 or files[0].file_size > 512 * 1024**2 or files[0].flag_bits & 1:
            raise ValueError("需要未加密的 lines.jsonl，放在 ZIP 根目录，最大 512 MiB。")
        with archive.open(files[0]) as stream:
            for raw in iter(lambda: stream.readline(32769), b""):
                if len(raw) > 32768:
                    raise ValueError("JSONL 单行超过限制。")
                if b'"american"' not in raw and b'"chinesesimp"' not in raw:
                    continue
                item = json.loads(raw)
                lang = item["language"]
                if lang not in ("american", "chinesesimp"):
                    continue
                key = tuple(item[k] for k in ("wave", "stream", "label"))
                value = item["text"]
                if not isinstance(value, str) or len(value) > 4096:
                    continue
                if not all(type(x) in (str, int) and len(str(x)) <= 256 for x in key):
                    continue
                if key not in pairs and len(pairs) >= 200000:
                    raise ValueError("记录过多，请拆分字幕文件。")
                slot = pairs.setdefault(key, {})
                if lang in slot and slot[lang] != value:
                    slot[lang] = None
                else:
                    slot[lang] = value
    for pair in pairs.values():
        zh, en = pair.get("chinesesimp"), pair.get("american")
        if zh and en:
            for x, y, way in variants(zh, en):
                if HAN.search(x) and norm(y) and max(len(x), len(y)) <= 360 and (x+y).isprintable():
                    kind = "sound" if TAG.fullmatch(x) else "line"
                    yield x, y, kind, "", way


def merge(table, key, value):
    if table.setdefault(key, value) != value:
        table[key] = ""


def collect(rows, progress):
    cues, labels, segments = {}, {}, []
    budget = 0
    for i, (zh, en, kind, scene, way) in enumerate(rows, 1):
        budget += len(zh) + len(en)
        if i > LIMIT or budget > 32_000_000:
            raise ValueError("索引过大，请分批导入。")
        if i % 10000 == 0:
            progress(f"正在整理第 {i:,} 条记录")
        if foreign_turn(zh):
            if segments and segments[-1]:
                segments.append(None)
            continue
        a, b = norm(zh), norm(en)
        if kind == "card":
            a = a.translate(CARD_DIGITS)
        if kind != "line" or TAG.search(zh):
            merge(labels, (kind, a), en)
        if kind != "line":
            continue
        if "z" in way and 2 <= len(a) <= 200:
            merge(cues, "z"+a, en)
        if "e" in way and 5 <= len(b) <= 200:
            merge(cues, "e"+b, zh)
        if scene and "z" in way:
            segments.append((scene, a, en))
        elif segments and segments[-1]:
            segments.append(None)
    if not any(cues.values()) and not any(labels.values()):
        raise ValueError("没有可用的中英对照，请检查语种、内容和重复项。")
    if sum(k == "sign" for k, _ in labels) > 256:
        raise ValueError("标牌最多 256 条，超出后会拖慢匹配。")
    return cues, labels, segments


def context(db, cues, labels, segments):
    db.executescript(CONTEXT)
    db.executemany("INSERT INTO conflict VALUES (?)", ((k,) for k, v in cues.items() if not v))
    db.executemany("INSERT INTO annotation VALUES (?,?,?)",
                   ((k, s, v) for (k, s), v in labels.items() if v))
    zones, anchors, scenes = {}, {}, {}
    prev = None
    for i, segment in enumerate(segments, 1):
        if segment is None:
            prev = None
            continue
        scene, key, en = segment
        zone = zones.setdefault(scene, len(zones)+1)
        token = str(i)
        if prev and prev[0] == zone and 2 <= len(key) <= 12:
            db.execute("INSERT INTO follow VALUES (?,?,?,?)", (prev[1], key, en, token))
        merge(anchors, key, (zone, token, 1))
        merge(scenes, (zone, key), (en, token))
        prev = zone, token
    db.executemany("INSERT INTO anchor VALUES (?,?,?,?)",
                   ((k, *v) for k, v in anchors.items() if v and len(k) >= 4))
    db.executemany("INSERT INTO scene VALUES (?,?,?,?)",
                   ((z, k, *v) for (z, k), v in scenes.items() if v and 2 <= len(k) <= 12))
    db.commit()


def write_index(db, cues):
    db.executescript(SCHEMA)
    spans = defaultdict(lambda: array("I"))
    db.executemany("INSERT INTO cue(src,dest) VALUES (?,?)", cues.items())
    for num, key in db.execute("SELECT id,src FROM cue"):
        if len(key)-1 < (6 if key[0] == "z" else 9):
            continue
        for span in grams(key):
            ids = spans[span]
            if len(ids) <= 1800:
                ids.append(num)
        if len(spans) > 900000:
            raise ValueError("词组数量超出上限。")
    db.executemany("INSERT INTO gram VALUES (?,?)",
                   ((s, ids.tobytes()) for s, ids in spans.items() if len(ids) <= 1800))
    db.commit()


def validate(path):
    """Only open trusted, locally generated pairs, never migrate in place."""
    path = Path(path).resolve(strict=True)
    for name, version, tables in (
        (path, 2, ("cue", "gram")),
        (path.with_name("context.db"), 1, ("anchor", "follow", "scene", "conflict", "annotation")),
    ):
        with closing(sqlite3.connect(name.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            available = {r[1] for r in db.execute("PRAGMA table_list") if r[2] == "table"}
            if db.execute("PRAGMA user_version").fetchone() != (version,) or set(tables)-available:
                raise ValueError("索引版本或结构不兼容，请重新导入原始对照表。")
    with closing(Lookup(path, context=True)) as lookup:
        lookup.lines(("索引测试句子",), "z")
    return path


def build(source, directory, progress=lambda _: None):
    source = Path(source).resolve(strict=True)
    dest = Path(directory).resolve()
    if source.suffix.lower() == ".db":
        return validate(source)
    if source.suffix.lower() not in (".tsv", ".zip"):
        raise ValueError("请选择 TSV、ZIP 或本机已有的 story.db。")
    limit = 64 if source.suffix.lower() == ".tsv" else 256
    if source.stat().st_size > limit * 1024**2:
        raise ValueError(f"文件过大，上限为 {limit} MiB。")
    progress("正在读取本地对照表")
    rows = tsv_rows(source) if source.suffix.lower() == ".tsv" else archive_rows(source)
    cues, labels, segments = collect(rows, progress)
    progress("正在建立本地索引")
    dest.mkdir(parents=True, exist_ok=True)
    final = dest / uuid4().hex
    with TemporaryDirectory(dir=dest) as stage:
        folder = Path(stage)
        with closing(sqlite3.connect(folder/"story.db")) as db:
            write_index(db, cues)
        with closing(sqlite3.connect(folder/"context.db")) as db:
            context(db, cues, labels, segments)
        validate(folder/"story.db")
        folder.rename(final)
    return final/"story.db"
