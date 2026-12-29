"""Synthetic pulse grids, chroma summaries and unpitched noise only."""

import importlib.util
import subprocess
import tempfile
import unittest
from array import array
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from filmcut import music
from filmcut.core import decision, ff, init, read, state, write
from filmcut.library import shortlist
from filmcut.media import scan
from filmcut.music_analysis import structure, tonality
from filmcut.music_transition import assess
from filmcut.render import music_preview, render


class Score(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p = Path(folder.name) / "试听"
        init(self.p, "换歌")
        self.a = {
            "id": "A",
            "at": 0,
            "in": 0,
            "dur": 8,
            "bpm": 120,
            "first": 0,
            "vocals": [],
            "rights": "合成测试",
            "db": -10,
        }
        self.b = {**self.a, "id": "B", "at": 8, "duck_db": -8}
        self.data = {k: {"signature": [k, 1], "duration": 20} for k in ("A", "B")}
        self.left = {"key": {"root": 0, "mode": "大调", "name": "C大调"}}
        self.right = {"key": {"root": 9, "mode": "小调", "name": "A小调"}}
        self.bed = {"role": "ambience", "id": "wind", "at": 7, "dur": 2, "db": -10}
        for k, info in zip(self.data, [self.left, self.right]):
            write(self.p / f"edit/{k}.beats.json", {**info, "signature": [k, 1]})

    def try_mix(self, *, layers=(), protect=(), **kw):
        return music.audition(
            self.p, [self.a, self.b], self.data, {"layers": layers}, 16, protect, **kw
        )

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "可选 NumPy")
    def test_local_key_and_phrase_without_volume_change(self):
        import numpy as np

        triad = np.eye(12)[[0, 4, 7]].sum(axis=0)
        self.assertEqual(tonality(triad)["name"], "C大调")
        for unpitched in (np.ones(12), np.zeros(12), np.eye(12)[0]):
            self.assertIsNone(tonality(unpitched))
        chroma = np.repeat(np.stack([triad, np.roll(triad, 6)], axis=1), 32, axis=1)
        result = structure(
            chroma,
            0.25,
            {"sections": [{"in": 0, "out": 16}], "valleys": []},
            [i / 2 for i in range(32)],
        )
        self.assertEqual(result["phrases"][0]["time"], 8)
        self.assertIn("和声变化", result["phrases"][0]["why"])
        self.assertEqual(
            [result["tonality"][i]["key"]["root"] for i in [0, -1]], [0, 6]
        )
        cue = {**self.a, "in": 7}
        option, notes = music.suggest(self.p, cue, [cue], self.data["A"], [], result)
        self.assertEqual((option["in"], option["at"]), (8, 1))
        self.assertTrue(any("乐句候选" in line for line in notes))

    def test_pair_before_picture_and_local_override(self):
        def fake(p, k):
            info = self.left if k == "A" else self.right
            path = f"edit/{k}.beats.json"
            write(
                p / path,
                {**info, "sections": [{"in": 0, "out": 8, "bpm": 120}], "phrases": []},
            )
            return {"beats": path}

        with patch.object(music, "analyze", fake):
            report = music.compare(self.p, ["A", "B"])
        self.assertIn(
            "关系大小调", (self.p / report["match"]).read_text(encoding="utf8")
        )
        other = {
            **self.right,
            "tonality": [
                {"in": 0, "key": dict(self.right["key"], root=3, name="E♭小调")}
            ],
        }
        self.assertEqual(assess(self.a, self.b, self.left, other)[0], "建议分开")
        self.assertEqual(assess(self.a, self.b, {}, self.right)[0], "待试听")
        self.assertEqual(
            assess(self.a, {**self.b, "bpm": 60}, self.left, self.right)[1], 2
        )
        self.assertEqual(
            assess(self.a, {**self.b, "bpm": 83}, self.left, self.right)[0], "建议分开"
        )

    def test_compensate_frame_quantization_without_forcing_a_match(self):
        # Rounding a half-second interval to the tracker hop yields 21 or 22 frames.
        hop = 512 / 22050
        left = [round((i * 0.5) / hop) * hop for i in range(16)]
        right = [round((i * 0.5 + 0.012) / hop) * hop for i in range(16)]
        a, b = dict(self.a, beats=left), dict(self.b, beats=right)
        self.assertEqual(assess(a, b, self.left, self.right)[0], "可试对拍")
        # No reliable edge pulse after a long silent tail.
        a["beats"] = left[:6]
        self.assertEqual(assess(a, b, self.left, self.right)[0], "待试听")

        def local(pitch):
            color = [0.0] * 12
            color[pitch] = 1
            return {"key": self.left["key"], "color": color}

        start = {"tonality": [{"in": 6, **local(0)}]}
        end = {"tonality": [{"in": 0, **local(1)}]}
        self.assertIn("半音冲突", assess(self.a, self.b, start, end)[2])

    def test_align_against_both_clocks(self):
        before = deepcopy([self.a, self.b])
        (a, b), points = self.try_mix()
        self.assertIn("对拍交叠", points[0]["notes"][0])
        self.assertEqual((a["fade_out"], b["at"], b["fade_in"], b["dur"]), (1, 7, 1, 9))
        self.assertEqual(before, [self.a, self.b])
        self.assertEqual(self.try_mix(locked=True)[0][1]["at"], 8)
        self.assertEqual(self.try_mix(protect=[(7.4, 7.9)])[0][1]["at"], 8)
        self.b["in"] = 2
        b = self.try_mix(locked=True)[0][1]
        self.assertEqual((b["at"], b["in"], b["at"] + b["dur"]), (7, 1, 16))
        self.b["first"] = 0.1
        b = self.try_mix()[0][1]
        phase = (b["at"] + 0.1 - b["in"]) / 0.5
        self.assertAlmostEqual(phase, round(phase), places=5)

    def test_avoid_edits_at_unsafe_joins(self):
        self.data["B"]["duration"] = 8
        self.assertEqual(self.try_mix()[0][1]["at"], 8)
        self.data["B"]["duration"] = 20
        self.b["fade_in"] = 0
        self.assertEqual(self.try_mix(layers=[self.bed])[0][1]["at"], 8)
        del self.b["fade_in"]
        del self.b["vocals"]
        self.assertEqual(self.try_mix(layers=[self.bed])[0][1]["at"], 8)
        self.b["vocals"] = []
        write(self.p / "edit/lyrics/A.srt", "1\n00:00:07,600 --> 00:00:08,200\n占位\n")
        self.assertEqual(self.try_mix(layers=[self.bed])[0][1]["at"], 8)

    def test_ambience_needs_real_coverage(self):
        self.b["bpm"] = 83
        (a, b), points = self.try_mix(layers=[self.bed])
        self.assertEqual((a["dur"], b["at"], b["in"]), (7.25, 8.75, 0.75))
        self.assertIn("wind", points[0]["notes"][0])
        for bed in [[], [dict(self.bed, dur=0.5)], [dict(self.bed, role="sfx")]]:
            self.assertEqual(self.try_mix(layers=bed)[0][1]["at"], 8)

    def test_order_and_withdraw_are_deliberate(self):
        self.a["dur"] = 6
        options, _ = self.try_mix(order=[2, 1], rests=[(2, 3), (4, 5)])
        self.assertEqual([c["at"] for c in options], [0, 3, 5, 10])
        self.assertEqual([c["in"] for c in options], [0, 3, 5, 0])
        self.assertEqual(options[2]["duck_db"], -8)
        self.assertNotIn("duck_db", options[-1])
        self.assertEqual(self.try_mix(rests=[(0, 16)])[0], [])
        self.a["vocals"] = [[1, 2.5]]
        with self.assertRaisesRegex(ValueError, "歌声"):
            self.try_mix(rests=[(2, 4)])
        for kw in ({"order": [1, 1]}, {"rests": [(7, 20)]}, {"rests": [(5, 4)]}):
            with self.assertRaises(ValueError):
                self.try_mix(**kw)
        self.a["dur"] = 9
        with self.assertRaisesRegex(ValueError, "交叠"):
            self.try_mix(order=[2, 1])

    def test_beat_advice_and_audition_respect_dialogue(self):
        write(self.p / "edit/subtitles.srt", "1\n00:00:07,400 --> 00:00:07,900\n占位\n")
        self.assertEqual(self.try_mix()[0][1]["at"], 8)
        write(self.p / "edit/music.json", {"cues": [self.a, self.b]})
        music.music_notes(self.p, self.data, 16, [2.08, 7.6], [], {"fps": 25})
        report = (self.p / "edit/music-review.md").read_text(encoding="utf8")
        self.assertIn("第 1 刀 -2 帧", report)
        self.assertIn("7.600 s → 7.500 s，保护对白", report)

    def test_dialogue_and_protected_sounds(self):
        write(self.p / "edit/subtitles.srt", "1\n00:00:02,000 --> 00:00:03,000\n占位\n")
        write(self.p / "edit/music.json", {"cues": [self.a, self.b]})
        tl = {"shots": [{"dur": 16, "why": "听完开门声"}]}
        music.music_notes(self.p, self.data, 16, [], [(2.1, 3.5), (10, 11)], tl)
        text = (self.p / "edit/music-review.md").read_text(encoding="utf8")
        self.assertIn("撤歌候选 2.000–3.500", text)
        self.assertIn("听完开门声", text)
        self.assertIn("撤歌候选 10.000–11.000", text)

    def test_render_bridge_and_directed_rest(self):
        p = self.p
        ff(p, "-f", "lavfi", "-i", "color=black:s=160x90:d=8", p / "raw/test.mp4")
        for i, path in enumerate(["raw/wind.wav", "music/a.wav", "music/b.wav"]):
            ff(p, "-f", "lavfi", "-i", f"anoisesrc=d=6:a=0.1:seed={i + 10}", p / path)
        scan(p, [], False)
        catalog = read(p / "edit/catalog.json")
        sound, video = sorted(catalog, key=lambda k: catalog[k]["kind"])
        shortlist(p)
        keys = list(read(p / "edit/music-library.json"))
        tl = {
            "shots": [{"id": video, "in": 0, "dur": 8, "why": "test"}],
            "layers": [{**self.bed, "id": sound, "at": 3, "in": 0}],
        }
        write(p / "edit/timeline.json", tl)
        original = {
            "cues": [
                dict(c, id=keys[i], at=4 * i, dur=4)
                for i, c in enumerate([self.a, self.b])
            ]
        }
        write(p / "edit/music.json", original)
        for step in ("brief", "select", "edit"):
            decision(p, step, "合成测试")
        render(p, "rough")
        decision(p, "rough", "合成测试")
        before = state(p)
        trial = (p / music_preview(p)["review"]).parent
        self.assertIn("环境声", (trial / "index.html").read_text(encoding="utf8"))

        def power(path, t):
            raw = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-ss",
                    str(t),
                    "-i",
                    str(path),
                    "-t",
                    "0.25",
                    "-ac",
                    "1",
                    "-f",
                    "s16le",
                    "pipe:1",
                ]
            )
            samples = array("h", raw)
            return sum(v * v for v in samples) / len(samples)

        bed = power(p / before["renders"]["rough"]["file"], 3.9)
        self.assertGreater(bed, 100)
        self.assertAlmostEqual(power(trial / "audition.mp4", 3.9) / bed, 1, delta=0.25)
        other = (p / music_preview(p, [2, 1], [(1, 2)])["review"]).parent
        self.assertLess(power(other / "audition.mp4", 1.4), 1)
        self.assertGreater(power(other / "film.mp4", 1.4), 100)
        self.assertEqual(
            [c["id"] for c in read(other / "music.json")["cues"]],
            [keys[1], keys[1], keys[0]],
        )
        self.assertEqual(read(p / "edit/music.json"), original)
        self.assertEqual(state(p), before)
