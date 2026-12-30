"""A tiny AV bench using geometric test patterns and noise, no personal assets."""

import tempfile
import unittest
from pathlib import Path

from filmcut.config import template
from filmcut.core import current, decision, ff, init, read, state, write
from filmcut.edit import plan, subtitles
from filmcut.media import fingerprint, relink, scan, signature
from filmcut.render import render


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "试剪 单元 '01"
        init(self.p, "合成素材测试", {**template(), "fps": 25, "aspect_ratio": "16:9"})
        self.edit = self.p / "edit"

    def test_relink(self):
        path = self.p / "raw" / "片段.mp4"
        path.write_bytes(b"1234")
        src = r"E:\相机\片段.mp4"
        idx = self.edit / "catalog.json"
        write(
            idx,
            {
                "a": {
                    "path": src,
                    "sample": fingerprint(path),
                    "signature": signature(path),
                }
            },
        )
        path.write_bytes(b"1235")
        with self.assertRaises(ValueError):
            relink(self.p, r"E:\相机", self.p / "raw")
        self.assertEqual(read(idx)["a"]["path"], src)
        path.write_bytes(b"1234")
        relink(self.p, r"E:\相机", self.p / "raw")
        self.assertEqual(read(idx)["a"]["path"], str(path))

    def test_add_refresh_preview_replace_and_relink(self):
        p = self.p
        a, b, new = (p.parent / x for x in ("A", "B", "new"))
        for folder in (a, b):
            folder.mkdir()
            ff(p, "-f", "lavfi", "-i", "color=navy:s=160x90:d=1", folder / "same.mp4")
        index = self.edit / "catalog.json"
        scan(p, [a], False)
        key = next(iter(read(index)))
        scan(p, [b], False)
        before = read(index)
        self.assertEqual(len(before), 2)
        scan(p, [], False)
        self.assertEqual(before, read(index))
        a.rename(new)
        with self.assertRaisesRegex(ValueError, "重连"):
            scan(p, [b], False)
        self.assertEqual(before, read(index))
        relink(p, str(a), str(new))
        scan(p, [], False)
        self.assertEqual(read(index)[key]["path"], str(new / "same.mp4"))
        result = scan(p, [b], False, replace=True, dry_run=True)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(len(read(index)), 2)
        scan(p, [b], False, replace=True)
        self.assertNotIn(key, read(index))
        self.assertTrue((new / "same.mp4").exists())

    def test_legacy_scan_never_invents_roots(self):
        p = self.p
        root = p.parent / "盘"
        root.mkdir()
        src = root / "a.mp4"
        ff(p, "-f", "lavfi", "-i", "color=blue:s=160x90:d=1", src)
        scan(p, [root], False)
        saved = state(p)
        saved.pop("scan_roots")
        write(p / "state.json", saved)
        for roots in ([], [p / "raw"]):
            with self.assertRaises(ValueError):
                scan(p, roots, False)
        before = read(self.edit / "catalog.json")
        scan(p, [root], False)
        self.assertEqual(before, read(self.edit / "catalog.json"))
        src.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            scan(p, [], False)
        self.assertEqual(before, read(self.edit / "catalog.json"))

    def test_bad_subs(self):
        s = self.edit / "subtitles.srt"
        write(
            s,
            "1\n00:00:00,000 --> 00:00:01,000\n雨\n\n2\n00:00:00,900 --> 00:00:02,000\n风",
        )
        with self.assertRaises(ValueError):
            subtitles(s, 3)

    def test_manual_sync_and_bounds(self):
        p = self.p
        ff(p, "-f", "lavfi", "-i", "color=green:s=160x90:d=2", p / "raw/a.mp4")
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=3", p / "raw/b.wav")
        scan(p, [], False)
        video, audio = read(self.edit / "catalog.json")
        shot = {
            "id": video,
            "in": 0.2,
            "dur": 1,
            "why": "test",
            "audio_id": audio,
            "sync": [0.8, 1.2],
        }
        path = self.edit / "timeline.json"
        write(path, {"shots": [shot]})
        self.assertEqual(plan(p)[0]["shots"][0]["audio_in"], 0.6)
        self.assertNotIn("audio_in", read(path)["shots"][0])
        for changes in (
            {"audio_in": 1},
            {"sync": [0.8, 0.1]},
            {"sync": [1, 4]},
            {"sync": [1]},
        ):
            write(path, {"shots": [{**shot, **changes}]})
            with self.assertRaises(ValueError):
                plan(p)

    def test_music_and_guard(self):
        from filmcut.music import music_notes

        cue = {
            "id": "beat",
            "at": 1,
            "in": 3,
            "dur": 5,
            "bpm": 120,
            "first": 0,
            "rights": "test",
            "db": -14,
        }
        write(self.edit / "music.json", {"cues": [cue]})
        music_notes(
            self.p, {"beat": {"signature": [0, 0]}}, 8, [2.04, 3.03, 4.2], [[3, 3.3]]
        )
        notes = (self.edit / "music-review.md").read_text(encoding="utf8")
        for expected in ("-40 ms", "保护对白", "超过 120 ms", "恒速估算"):
            self.assertIn(expected, notes)

    def test_gates(self):
        p = self.p
        with self.assertRaises(ValueError):
            render(p, "final")
        decision(p, "brief", "test")
        write(p / "brief.md", "change")
        self.assertEqual(current(p, state(p)), "brief")
        decision(p, "brief", "changed")
        decision(p, "brief", "undo", True)
        self.assertEqual(current(p, state(p)), "brief")

    def test_workflow(self):
        p = self.p
        for cam in ("a", "b"):
            (p / "raw" / cam).mkdir()
            sound = (
                ["-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.04:d=2"]
                if cam == "a"
                else []
            )
            ff(
                p,
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x180:r=25:d=2",
                *sound,
                "-c:v",
                "libx264",
                p / "raw" / cam / "同名.mp4",
            )
        ff(p, "-f", "lavfi", "-i", "anoisesrc=amplitude=0.03:d=4", p / "music/test.wav")
        scan(p, [p / "raw", p / "music"])
        self.assertEqual(len(list((p / "cache/stills").glob("*.jpg"))), 6)
        audio, a, b = list(read(self.edit / "catalog.json"))
        self.assertNotEqual(a, b)
        decision(p, "brief", "simulated")
        decision(p, "select", "simulated")
        tl = {
            "fps": 25,
            "shots": [
                dict(id=a, dur=1, why="a", **{"in": 0}),
                dict(id=b, dur=1, why="b", **{"in": 0.4}),
            ],
            "layers": [dict(id=audio, role="vo", at=0.2, dur=0.4, db=-3, **{"in": 0})],
            "protect": [[0.8, 1.1]],
        }
        write(self.edit / "timeline.json", tl)
        decision(p, "edit", "simulated")
        render(p, "rough")
        decision(p, "rough", "simulated")
        write(self.edit / "subtitles.srt", "1\n00:00:00,100 --> 00:00:01,200\n听雨\n")
        cue = dict(
            id=audio,
            at=0,
            dur=2,
            db=-6,
            fade_in=0.1,
            fade_out=0.2,
            beats=[0.5, 1],
            rights="fixture",
            vocals=[[0.8, 1.1]],
            **{"in": 0},
        )
        write(self.edit / "music.json", {"cues": [cue]})
        render(p, "screen")
        self.assertIn(
            "与保护声冲突", (self.edit / "music-review.md").read_text(encoding="utf8")
        )
        write(self.edit / "mix.md", "new")
        with self.assertRaises(ValueError):
            decision(p, "screen", "stale")
        render(p, "screen")
        decision(p, "screen", "simulated")
        render(p, "final")
        out = p / state(p)["renders"]["final"]["file"]
        self.assertTrue((out.parent / "report.md").read_text(encoding="utf8").strip())
        self.assertTrue(out.is_file())
        page = (out.parent / "review.html").read_text(encoding="utf8")
        self.assertNotIn("__DATA__", page)
        self.assertIn("接镜与呼吸", page)
        self.assertIn("硬切 · 主声", page)
        self.assertIn(
            "1.000 秒 · 1 → 2 · 硬切",
            (self.edit / "checks.md").read_text(encoding="utf8"),
        )
        self.assertTrue((out.parent / "captions.ass").is_file())
        write(self.edit / "music.json", {"cues": []})
        self.assertEqual(current(p, state(p)), "screen")
        with self.assertRaises(ValueError):
            render(p, "final")
        tl["shots"][0]["dur"] = 4
        write(self.edit / "timeline.json", tl)
        self.assertEqual(current(p, state(p)), "edit")
        with self.assertRaises(ValueError):
            plan(p)
