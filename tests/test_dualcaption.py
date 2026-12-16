"""Windows tests with invented dialogue only. No OCR pack or third-party HUD needed."""
from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bridge
import catalog
from dialogue import Lookup
import engine
from story_reader import (Stabilizer, NpcFocus, omit_repeated_dialogue, parse_reply,
                          transient_read, turn_change)
import windows_game as win


class TextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="字幕 test ")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.index = catalog.build(ROOT/"examples/harbor.tsv", self.path)
        self.db = Lookup(self.index, context=True)
        self.addCleanup(self.db.close)

    def test_directions_and_wrap(self):
        self.assertEqual(self.db.lines(("就在那片", "云下面。"), "z"), ("Just below that cloud.", 1))
        self.assertEqual(self.db.lines(("Just below that cloud.",), "e"), ("就在那片云下面。", 1))

    def test_no_guess_on_ambiguous_short_line(self):
        self.assertIsNone(self.db.lines(("好啊。",), "z"))
        self.db.lines(("我们就在这里等船吧。",), "z")
        self.assertEqual(self.db.lines(("好啊。",), "z"), ("Sounds good.", 1))
        self.db.reset()
        self.assertIsNone(self.db.lines(("好啊。",), "z"))
        self.db.lines(("今天还要去书店吗？",), "z")
        self.assertEqual(self.db.lines(("好啊。",), "z"), ("I'd love to.", 1))

    def test_labels_and_tagged_speech(self):
        for key, val in (("【第二天】", "【The next day】"), ("（渡口书店）", "(Ferry Books)"),
                         ("（汽笛声）", "[Ship horn]")):
            self.assertEqual(self.db.lines((key,), "z"), (val, 1))
        self.assertIsNone(self.db.lines(("（西班牙语）就在那片云下面。",), "z"))

    def test_printed_sign_with_stray_punctuation(self):
        self.assertEqual(self.db.lines(("·（渡口书店）…",), "z"), ("(Ferry Books)", 1))
        self.assertIsNone(self.db.sign("3（渡口书店）"))
        self.assertIsNone(self.db.sign("渡口书店。"))

    def test_two_speakers(self):
        pair = self.db.lines(("你看见远处的灯塔了吗？", "就在那片云下面。"), "z")
        self.assertEqual(pair, ("Can you see the lighthouse?\nJust below that cloud.", 1))

    def test_failed_import_leaves_existing_data(self):
        src = self.path/"bad.tsv"
        for content in ("zh,en\nbad", "zh\ten\nx\ty", "zh\ten\tkind\n轮船\tBoat\tinvalid"):
            src.write_text(content, encoding="utf-8")
            with self.assertRaises(ValueError):
                catalog.build(src, self.path)
        self.assertEqual(catalog.validate(self.index), self.index)
        # Windows may expose the temp parent under its 8.3 alias.
        remaining = list(self.path.glob("*/story.db"))
        self.assertEqual(len(remaining), 1)
        self.assertTrue(remaining[0].samefile(self.index))

    def test_archive_no_extraction_or_collision(self):
        z = self.path/"demo.zip"
        def row(id_, lang, text):
            return json.dumps(dict(wave=id_, stream=1, label="L", language=lang, text=text))
        with zipfile.ZipFile(z, "w") as archive:
            archive.writestr("../trap.txt", "ignored")
            archive.writestr("lines.jsonl", "\n".join((
                row(1, "chinesesimp", "看那只海鸥。"), row(1, "american", "Look at that gull."),
                row(2, "chinesesimp", "离开码头。"), row(2, "american", "Leave the pier."),
                row(2, "american", "Leave now."))))
        dest = self.path/"import"
        with closing(Lookup(catalog.build(z, dest), context=True)) as lookup:
            self.assertEqual(lookup.lines(("看那只海鸥。",), "z"), ("Look at that gull.", 1))
            self.assertIsNone(lookup.lines(("离开码头。",), "z"))
        self.assertFalse((self.path/"trap.txt").exists())

    def test_unequal_time_slices(self):
        values = list(catalog.variants("蓝色~sl:2~绿色", "Blue~sl:2~Green~sl:3~Yellow"))
        self.assertEqual(values, [("蓝色绿色", "Blue Green Yellow", "ze")])

    def test_real_geometry_distinguishes_wrap_and_speaker(self):
        import base64
        def parse(band, source):
            return parse_reply(b"new\t"+band+b"\t"+base64.b64encode(source.encode())+b"\t", self.db)
        first = "你看见远处的灯塔了吗？"
        pair = parse(b"8250,9098,5000,0,8532,8815", first+"\n就在那片云下面。")
        self.assertEqual(pair[10], (.8532, .8815))
        self.assertEqual(parse(b"8250,8532", first)[10], (.8532, .879, True))
        self.assertFalse(parse(b"7767,8528", first)[10])
        self.assertFalse(parse(b"9111,9323", first)[10])

    def test_no_captions_when_away(self):
        self.assertIsNone(parse_reply(b"away", self.db))
        self.assertFalse(transient_read(b"away", self.db))
        self.assertTrue(transient_read(b"empty", self.db))
        self.assertFalse(turn_change(b"same\t8250,9098\t\t"))
        self.assertTrue(turn_change(b"new\t8250,9098\t\t"))


def hit(text, pair=False, score=1):
    return (text, .825 if pair else .8815, "z", score, .9098, "", "", .494, 0., pair)


class StabilityTests(unittest.TestCase):
    def setUp(self):
        self.st = Stabilizer()

    def test_delayed_sample_keeps_only_confirmed_text(self):
        sample = hit("A", score=.882)
        self.assertIsNone(self.st.feed(sample, 0, .12))
        shown = self.st.feed(sample, .09, .12)
        self.assertIsNotNone(shown)
        self.assertGreater(self.st.expires, .365)
        self.assertEqual(self.st.feed(sample, .365, .12), shown)
        self.assertIsNone(self.st.feed(None, .65, .12, miss=True))
        self.assertIsNone(self.st.feed(sample, .70, .12))
        self.assertIsNone(self.st.feed(sample, .98, .12))

    def test_mixed_misses_have_one_deadline(self):
        initial = self.st.feed(hit("A\nB", True), 0, .09)
        self.assertEqual(self.st.feed(hit("A", True), .090, .09), initial)
        self.assertEqual(self.st.feed(None, .170, .09, miss=True), initial)
        self.assertEqual(self.st.feed(hit("B", True), .235, .09), initial)
        self.assertAlmostEqual(self.st.expires, .250)
        self.assertIsNone(self.st.feed(None, .251, .09, miss=True))

    def test_replacement_never_waits(self):
        self.st.feed(hit("A\nB", True), .0, .09)
        self.st.feed(hit("B", True), .09, .09)
        self.assertEqual(self.st.feed(hit("C", True), .12, .09)[0], "C")
        self.assertEqual(self.st.feed(hit("B\nC", True), .2, .09)[0], "B\nC")
        self.assertEqual(self.st.feed(hit("C"), .26, .09)[0], "C")

    def test_fuzzy_pair_always_keeps_confirmed_speaker(self):
        self.st.feed(hit("A\nB", True), .0, .09)
        # With no measured move, leave the old pair intact until confirmation.
        self.assertEqual(self.st.feed(hit("B\nC", True, .91), .09, .09)[0], "A\nB")
        self.assertLessEqual(self.st.expires, .25)
        self.assertEqual(self.st.feed(hit("B\nC", True, .91), .16, .09)[0], "B\nC")
        self.assertIsNone(self.st.feed(None, .24, .09))

    def test_verified_scroll_retires_previous_neighbor(self):
        geometry = (.8532, .8815)
        self.st.feed(hit("A\nB", True)+(geometry,), 0, .09)
        fuzzy = hit("B\nC", True, .91)
        candidate = fuzzy[:6] + ("C",) + fuzzy[7:] + (geometry,)
        survivor = self.st.feed(candidate, .09, .09)
        self.assertEqual(survivor[0], "B")
        self.assertEqual(survivor[7], geometry + (True,))
        self.assertEqual(self.st.feed(candidate, .16, .09)[0], "B\nC")

    def test_observed_native_line_has_to_be_present(self):
        original = self.st.feed(hit("Lighthouse"), 0, .12, observed=("longline",))
        for t in (.12, .24, .36):
            self.assertEqual(self.st.feed(None, t, .12, miss=True, observed=("longline","new")), original)
        self.st.feed(None, .48, .12, miss=True, observed=())
        self.assertIsNone(self.st.feed(None, .65, .12, miss=True, observed=()))

    def test_surviving_fuzzy_line_confirmed_before_deadline(self):
        pair = ("A\nB", .8684, "z", 1., .9323, "", "", .5, 0., False, ())
        upper = ("A", .8684, "z", .867, .89, "", "", .5, 0., False, ())
        self.st.feed(pair, 0, .12)
        self.st.feed(upper, .12, .12)
        self.assertIsNone(self.st.survivor)
        self.st.feed(upper, .22, .12)
        self.assertEqual(self.st.survivor[1][0], "A")
        self.assertAlmostEqual(self.st.expires, .28)
        self.assertGreater(self.st.survivor[0], .35)
        self.assertEqual(self.st.feed(upper, .35, .12)[0], "A")

    def test_third_turn_requires_both_native_lines(self):
        pair = ("A\nB", .8684, "z", 1., .9323, "one\ntwo", "", .5, 0., False, ())
        single = ("A", .8260, "z", 1., .9323, "one", "", .5, 0., False, ())
        self.st.feed(pair, 0, .12)
        self.assertEqual(self.st.feed(single, .12, .12, observed=("one","two","three"))[0], "A\nB")
        self.assertEqual(self.st.feed(single, .23, .12, observed=("one","three","four"))[0], "A")
        self.assertIsNone(self.st.feed(None, .30, .12))

    def test_confirmed_first_speaker_survives_unknown_third_row(self):
        pair = ("A\nB", .8687, "z", .9, .9323, "", "", .5, 0., False, ())
        self.st.feed(pair, 0, .12, observed=("alpha", "bravo"))
        self.st.feed(pair, .07, .12, observed=("alpha", "bravo"))
        for t in (.19, .30, .42, .54):
            shown = self.st.feed(None, t, .12, miss=True, observed=("alpha", "different", "third"))
            self.assertEqual(shown[0], "A\nB" if t < .35 else "A")
        self.assertIsNone(self.st.feed(None, .65, .12))
        self.assertIsNone(self.st.feed(None, .7, .12, miss=True, observed=("alpha","different","third")))

    def test_no_bounce_when_upper_was_already_at_bottom(self):
        fallback = ("A", .8253, "z", 1., .9094, "alpha\nbravo", "", .5, 0., True, ())
        upper = ("A", .8253, "z", 1., .8528, "alpha", "", .5, 0., False, (.8528, .879, True))
        self.assertFalse(self.st.feed(fallback, 0, .12)[7])
        self.assertFalse(self.st.feed(upper, .12, .12)[7])
        self.assertFalse(self.st.feed(upper, .24, .12)[7])
        self.st = Stabilizer()
        self.st.feed(hit("A"), 0, .12)
        self.assertEqual(self.st.feed(upper, .12, .12)[7], upper[10])

    def test_cards_disappear_without_hold(self):
        self.st.feed(hit("【The next day】"), 0, .09)
        self.assertIsNone(self.st.feed(None, .09, .09, miss=True))

    def test_foreground_change_does_not_renew(self):
        self.st.feed(hit("A"), 0, .09)
        self.st.feed(None, .09, .09, miss=True)
        self.assertIsNone(self.st.feed(None, .13, .09))


class HostTests(unittest.TestCase):
    def test_host_never_launches_target(self):
        with patch("subprocess.Popen", side_effect=AssertionError):
            self.assertIsNone(win.running(ROOT/"Setup.cmd"))

    def test_version_gate_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                bridge.verify(Path(folder))

    def test_optional_channel_prefs_and_dedup(self):
        with tempfile.TemporaryDirectory() as folder:
            state = bridge.HudState(Path(folder)/"GameSub")
            data = [
                dict(source_kind="npc", translated_text="灯塔", source_text="Lighthouse"),
                dict(source_kind="radio", translated_text="晚安", source_text="Good night"),
            ]
            state.feed(dict(event="caption", channels=data, valid_until_us=bridge.clock()+1_000_000))
            view = state.snapshot()
            cue = ("Lighthouse", .8, "z", .9, "灯塔")
            NpcFocus().apply(view, cue, state.lines)
            omit_repeated_dialogue(view, cue)
            self.assertEqual([r["source"] for r in view["caption"]["channels"]], ["radio"])
            self.assertEqual(len(state.snapshot()["caption"]["channels"]), 2)

    def test_worker_mismatch_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine, "MANIFEST", Path(tmp)/"missing"):
            with patch.object(engine.subprocess, "run", side_effect=AssertionError):
                with self.assertRaises(RuntimeError):
                    engine.probe()


if __name__ == "__main__":
    unittest.main()
