"""Noise, level steps and timing fixtures only. No recording or model required."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from filmcut import music
from filmcut.core import decision, ff, init, probe, read, state, write
from filmcut.library import shortlist
from filmcut.media import scan
from filmcut.render import music_preview, render


class MusicEdges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "分轨"
        init(self.p, "试听")
        self.cue = {
            "id": "A",
            "in": 5,
            "at": 2,
            "dur": 10,
            "db": -15,
            "rights": "合成测试",
        }

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "可选 NumPy")
    def test_level_transitions_and_false_grid(self):
        import numpy as np

        sr = 2000
        samples = np.random.default_rng(42).normal(0, 0.03, 24 * sr)
        samples[8 * sr : 16 * sr] *= 6
        grid = [t / 2 for t in range(48)]
        profile = music.dynamics(samples, sr, grid)
        sections = profile["sections"]
        self.assertEqual([s["energy"] for s in sections], ["平稳", "抬升", "回落"])
        self.assertTrue(all(s["bpm"] is None for s in sections))
        self.assertAlmostEqual(sections[1]["in"], 8, delta=0.3)
        samples.reshape(-1, 1000)[:, 200:] *= 0.001
        self.assertTrue(
            any(s["bpm"] == 120 for s in music.dynamics(samples, sr, grid)["sections"])
        )
        with self.assertRaisesRegex(ValueError, "静音"):
            music.dynamics(samples * 0, sr, [])

    def test_inward_only_and_vocal_protection(self):
        cue = self.cue

        def suggest(c, protect=(), extra=()):
            return music.suggest(
                self.p,
                c,
                [c, *extra],
                {"duration": 18},
                protect,
                {"valleys": [5.5, 14]},
            )[0]

        option = suggest(cue)
        self.assertEqual((option["at"], option["in"], option["dur"]), (2.5, 5.5, 8.5))
        self.assertEqual(option["at"] - option["in"], cue["at"] - cue["in"])
        self.assertLessEqual(option["fade_in"] + option["fade_out"], option["dur"])
        self.assertEqual(suggest(cue, [(2.4, 2.7)])["at"], 2)
        avoid = suggest(cue, [(1.7, 2.6), (11.5, 13)])
        self.assertAlmostEqual(avoid["at"], 2.8)
        self.assertAlmostEqual(avoid["at"] + avoid["dur"], 11.3)
        self.assertEqual(suggest({**cue, "vocals": [[5.1, 6]]})["at"], 2)
        split = suggest(cue, extra=[{**cue, "in": 15, "at": 12}])
        self.assertNotIn("fade_out", split)
        explicit = {**cue, "fade_in": 0, "fade_out": 3}
        self.assertEqual(suggest(explicit), explicit)
        write(self.p / "edit/lyrics/A.srt", "1\n00:00:13,900 --> 00:00:15,500\n占位\n")
        opt = suggest(cue)
        self.assertEqual(opt["in"] + opt["dur"], 15)
        write(self.p / "edit/A.beats.json", {"signature": [0, 1], "valleys": [5.5]})
        self.assertEqual(music.profile_for(self.p, cue, {"signature": [0, 2]}), {})

    def test_audition_and_dry_tracks(self):
        p = self.p
        ff(p, "-f", "lavfi", "-i", "color=black:s=160x90:d=4", p / "raw/v.mp4")
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=1:a=0.02:seed=16", p / "raw/vo.wav")
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=4:a=0.04:seed=12",
            p / "music/noise.wav",
        )
        scan(p, [], False)
        catalog = read(p / "edit/catalog.json")
        a, v = sorted(catalog, key=lambda k: catalog[k]["kind"])
        shortlist(p)
        key = next(iter(read(p / "edit/music-library.json")))
        tl = {
            "shots": [{"id": v, "in": 0, "dur": 4, "why": "test"}],
            "layers": [{"id": a, "role": "vo", "in": 0, "dur": 1, "at": 1, "db": -9}],
        }
        write(p / "edit/timeline.json", tl)
        original = {"cues": [{**self.cue, "id": key, "in": 0, "dur": 2, "at": 1}]}
        write(p / "edit/music.json", original)
        with self.assertRaisesRegex(ValueError, "粗剪"):
            music_preview(p)
        for step in ("brief", "select", "edit"):
            decision(p, step, "合成测试")
        render(p, "rough")
        decision(p, "rough", "合成测试")
        before = state(p)
        result = music_preview(p)
        self.assertTrue(result["changed"])
        trial = (p / result["review"]).parent
        self.assertNotIn("duck_db", read(trial / "music.json")["cues"][0])
        self.assertEqual(state(p), before)
        self.assertEqual(read(p / "edit/music.json"), original)
        self.assertEqual(read(p / "edit/timeline.json"), tl)
        self.assertIn(
            "对白保护区", (p / "edit/music-review.md").read_text(encoding="utf8")
        )
        self.assertNotEqual(
            (trial / "film.mp4").read_bytes(), (trial / "audition.mp4").read_bytes()
        )
        folder = (p / render(p, "screen", stems=True)["handoff"]).parent
        self.assertTrue((folder / "picture.mov").is_file())
        tracks = read(folder / "handoff.json")["tracks"]
        self.assertEqual(list(tracks), ["001-vo.wav", "002-bgm.wav"])
        for name in tracks:
            stream = probe(p, folder / name)["streams"][0]
            self.assertEqual(
                (stream["codec_name"], stream["duration_ts"]), ("pcm_s24le", 4 * 48000)
            )
        decision(p, "screen", "合成测试")
        self.assertTrue((p / render(p, "final", stems=True)["handoff"]).is_file())
