"""Synthetic regression cases for the standalone overlay and local player picker."""
import base64
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog
from dialogue import Lookup
import game_finder
from story_reader import Cadence, Stabilizer, parse_reply, transient_read


def row(text, band="8810,9102,4950"):
    return b"new\t"+band.encode()+b"\t"+base64.b64encode(text.encode())+b"\t"


class ResponsiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = Lookup(catalog.build(ROOT/"examples/harbor.tsv", self.folder), context=True)
        self.addCleanup(self.db.close)
        self.s = Stabilizer()

    def test_missing_separator_keeps_same_turn(self):
        key = "船长：你看见远处的灯塔了吗？"
        hit = self.s.read(row(key), self.db, 1)
        cue = self.s.feed(hit, 1, .12, observed=("船长你看见远处的灯塔了吗",))
        for t in (1.06, 1.14, 1.21, 1.32):
            hit = self.s.read(row(key.replace("：", "")), self.db, t)
            self.assertEqual(hit[:2], cue[:2])
            self.assertEqual(hit[3], 1.)
            self.s.feed(hit, t, .12, observed=("船长你看见远处的灯塔了吗",))
        self.assertIsNone(self.s.read(row("（西班牙语）"+key), self.db, 1.36))
        self.assertFalse(transient_read(row("小林：船票呢？"), self.db, cue))
        self.assertTrue(transient_read(b"empty", self.db, cue))

    def test_uncertain_label_requires_recent_evidence(self):
        label = row("船长：你看看远处的灯塔了吗？")
        bare = row("船长你看见远处的灯塔了吗？")
        self.s.read(label, self.db, 1)
        self.assertEqual(self.s.read(bare, self.db, 1.12)[:4],
                         ("Can you see the lighthouse?", .881, "z", 1.))
        for gap in (b"away", b"empty", row("店员：新书到了。"), None):
            self.s.read(label, self.db, 2)
            if gap:
                self.s.read(gap, self.db, 2.05)
            result = self.s.read(bare, self.db, 2.12 if gap else 2.4)
            self.assertTrue(not result or result[3] < 1)

    def test_only_short_dialogue_uses_clean_baseline(self):
        band = "8810,9371,5000"
        self.assertEqual(self.s.read(row("就在那片云下面。", band), self.db, 1)[4], .9102)
        for raw in ("（渡口书店）", "你看见远处的灯塔了吗？", "【第二天】"):
            self.assertEqual(self.s.read(row(raw, band), self.db, 2)[4], .9371)

    def test_triple_and_wrap(self):
        band = "7670,9102,5000,0,7960,8240,8530,8810"
        a,b,c = "你看见远处的灯塔了吗？","就在那片云下面。","今天还要去书店吗？"
        turns = [self.db.match(line, "z")[0] for line in (a,b,c)]
        def triple(lines, pos=band):
            return parse_reply(row("\n".join(lines), pos), self.db)
        hit = triple([a,b,c])
        self.assertEqual(hit[10][3].split("\n"), turns)
        self.assertEqual(hit[0].split("\n"), turns)
        for missing in ("", "（西班牙语）"+b, "好啊。", "（汽笛声）"):
            self.assertEqual(triple([a,missing,c])[10][3].split("\n"), [turns[0],"",turns[2]])
        for lines,pos in [([a[:4],a[4:],c],"7750,9102,5000,0,8010,8240,8530,8810"),
                          ([a,c[:4],c[4:]],"7750,9102,5000,0,8010,8320,8610,8810")]:
            self.assertEqual(triple(lines,pos)[10][3].split("\n"), [turns[0],"",turns[2]])
        self.assertIsNone(triple([a,b,c],band.replace("7670","7990")))
        self.s.feed(hit, 1, .12)
        pair = parse_reply(row(a+"\n"+b,"8250,9098,5000,0,8532,8815"), self.db)
        self.assertEqual(self.s.feed(pair, 1.06, .12)[7], (.8532,.8815))

    def test_timing_and_slowdown(self):
        c = Cadence()
        def period(t, fresh=False, visible=False, cost=.012, planned=.18, away=False):
            return c.period("z","auto",t,cost,fresh,visible,away,planned)
        self.assertEqual(period(1), .1)
        self.assertEqual(period(2, True), .06)
        self.assertEqual(period(2.1, visible=True), .07)
        self.assertEqual(period(2.2, planned=.04), .04)
        self.assertEqual(period(2.3, cost=.055), .18)
        self.assertEqual(period(2.7, planned=.09), .09)
        self.assertEqual(period(3), .07)
        self.assertEqual(period(3.1, away=True), .18)
        self.assertEqual(period(3.2), .1)
        self.assertEqual(c.period("e","auto",4,0.,True,True,False,.12), .12)
        self.assertEqual(c.period("z",.3,4,0.,True,True,False,.3), .3)

    def test_native_player_not_bootstrap(self):
        players = []
        for name in ("Darner","Tequila"):
            path = self.folder/"GTA"/(name+"-1.2.3.4")/"native"/(name+".exe")
            path.parent.mkdir(parents=True)
            path.touch()
            (path.parent.parent/path.name).touch()
            players.append(path)
        with patch.object(game_finder,"fixed_drives",return_value=[self.folder]), \
             patch.object(game_finder,"visible_programs",return_value=[]):
            self.assertEqual(set(game_finder.discover()), set(players))
        with patch.object(game_finder,"visible_programs",
                          return_value=[players[0].parent.parent/players[0].name,players[0]]):
            self.assertEqual(game_finder.discover(), [players[0]])
