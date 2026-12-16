"""Synthetic text tables only. Tests need neither an installation nor game data."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from struct import pack_into
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game_text as g


def table(rows):
    data = bytearray(2048)
    data[16:24] = b"0DRP\x7a\0\0\0"
    pack_into("<Q", data, 56, 0x50000000+96)
    pack_into("<IH", data, 72, 4, 4)
    pack_into("<II", data, 160, 1, len(rows))
    data[176:192] = b"\x80"*16
    blob = bytearray()
    for i, (key, value) in enumerate(rows):
        data[176+i] = 0
        pack_into("<QQ", data, 192+16*i, key, (i << 24) | 1)
        pack_into("<Q", data, 448+16*i+8, (len(blob) << 20) | 4)
        blob.extend(value.encode("utf-8")+b"\0")
    data[704:704+len(blob)] = blob
    for i, (kind, length, index) in enumerate(((0xA8478889, len(rows)*16, 448),
                                             (0x99331089, 16, 160),
                                             (257, 272, 176), (16, len(blob), 704))):
        pack_into("<IIQ", data, 96+16*i, kind, length, 0x50000000+index)
    return data


def compressed(rows):
    data = table(rows)
    part = zlib.compress(data[:512])
    return part + b"\0"*(-len(part) % 16) + zlib.compress(data[512:])


class LocalText(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.game = self.base/"本地 游戏"
        self.pack = self.game/g.STORY
        self.pack.parent.mkdir(parents=True)
        self.out = self.base/"test library"
        en = compressed([(10, "Look at the red sail."), (20, "I see a lantern."), (30, "")])
        zh = compressed([(20, "我看见了一盏灯。"), (30, "跳过空行。"), (10, "看看那张红帆。")])
        self.pack.write_bytes(en+zh)
        regions = ((0, len(en), hashlib.sha256(en).hexdigest()),
                   (len(en), len(zh), hashlib.sha256(zh).hexdigest()))
        mock = patch.multiple(g, REGIONS=regions, TABLES=1, ENTRIES=3)
        mock.start()
        self.addCleanup(mock.stop)

    def test_two_languages_by_id_and_reuse(self):
        before = self.pack.read_bytes()
        db, n, used = g.build(self.game, self.out)
        self.assertEqual((n, used), (2, False))
        with closing(sqlite3.connect(db)) as conn:
            self.assertEqual(set(conn.execute("SELECT zh, en FROM parallel")),
                             {("我看见了一盏灯。", "I see a lantern."), ("看看那张红帆。", "Look at the red sail.")})
            self.assertEqual(conn.execute("pragma quick_check").fetchone(), ("ok",))
        self.assertEqual(g.build(self.game, self.out), (db, 2, True))
        self.assertEqual(before, self.pack.read_bytes())
        self.assertNotIn(str(self.game), (self.out/g.CACHE).read_text())

    def test_bad_versions_cannot_reuse_or_replace_previous_index(self):
        path, _, _ = g.build(self.game, self.out)
        marker = (self.out/g.CACHE).read_bytes()
        previous = path.read_bytes()
        self.pack.write_bytes(self.pack.read_bytes()[:-1]+b"xx")
        with self.assertRaisesRegex(ValueError, "版本"):
            g.build(self.game, self.out)
        self.assertEqual(marker, (self.out/g.CACHE).read_bytes())
        self.assertEqual(path.read_bytes(), previous)

    def test_damaged_cache_can_be_rebuilt_without_overwriting(self):
        old, _, _ = g.build(self.game, self.out)
        old.with_name("context.db").write_bytes(b"broken")
        path, _, cached = g.build(self.game, self.out)
        self.assertFalse(cached)
        self.assertNotEqual(old, path)
        self.assertEqual(old.with_name("context.db").read_bytes(), b"broken")
        self.assertEqual(g.build(self.game, self.out), (path, 2, True))

    def test_missing_pack_and_incomplete_extraction(self):
        with self.assertRaisesRegex(ValueError, "pack"):
            g.build(self.base, self.out)
        with patch.object(g, "ENTRIES", 4), self.assertRaises(ValueError):
            g.build(self.game, self.out)
        self.assertFalse(list(self.out.iterdir()))
        with patch.object(g.catalog, "context", side_effect=OSError("full")), self.assertRaises(OSError):
            g.build(self.game, self.out)
        self.assertFalse(list(self.out.iterdir()))

    def test_mismatch_duplicate_labels_bounds_and_bomb(self):
        for data in (table([(1, "red"), (1, "blue")]), table([(1, "blue")])[:200]):
            with self.assertRaises(ValueError):
                g._decode(data)
        bad = table([(1, "red")])
        pack_into("<Q", bad, 456, 1024 << 20)
        with self.assertRaises(ValueError):
            g._decode(bad)
        with self.assertRaises(ValueError):
            g._inflate(zlib.compress(b"a"*2097153), 0)
        for tables in (([{1: "one"}], [{2: "二"}]), ([{1: "one"}, {1: "first"}], [{1: "一"}])):
            with self.assertRaises(ValueError):
                list(g._pairs(*tables))

    def test_duplicate_ids_across_different_tables(self):
        en = [{1: "red", 2: "blue"}, {1: "green", 3: "white"}]
        zh = [{3: "白", 1: "绿"}, {1: "红", 2: "蓝"}]
        self.assertEqual(list(g._pairs(en, zh)),
                         [("白", "white"), ("绿", "green"), ("红", "red"), ("蓝", "blue")])

    def test_suggest_without_opening_story(self):
        a = self.base/"vodka.exe"
        b = self.base/"bin"/"larp.exe"
        b.parent.mkdir()
        a.touch()
        b.touch()
        cfg = self.base/"launcher-config.json"
        cfg.write_text(json.dumps({"paths": {"gameDir": str(self.game)}}), encoding="utf-8-sig")
        (self.base/"game-dir.txt").write_text(self.game.name, encoding="utf-8")
        original = Path.open

        def guarded_open(path, *args, **kwargs):
            self.assertNotEqual(path, self.pack)
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", guarded_open):
            self.assertEqual(g.suggest(str(a)), self.game)
            self.assertEqual(g.suggest(str(b)), self.game)
            cfg.write_text("[]", encoding="utf-8")
            self.assertIsNone(g.suggest(str(a)))
            self.assertIsNone(g.suggest(""))

    def test_reject_network_relative_and_traversal(self):
        for p in (Path(r"\\host\share\demo"), Path("relative"), self.game/"..", Path(r"\\?\UNC\a\b")):
            with self.subTest(path=p), self.assertRaises(ValueError):
                g.build(p, self.out)
        with self.assertRaises(ValueError):
            g.build(self.game, Path(r"\\host\share\index"))
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
