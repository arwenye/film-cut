"""Whole-film scoring and field sound tests use synthetic noise and silent frames."""

import json
import subprocess
import sys
import tempfile
import unittest
from array import array
from pathlib import Path

from filmcut import music_ambience as room
from filmcut.core import decision, ff, init, read, state, write
from filmcut.edit import plan, validate_layer
from filmcut.library import shortlist
from filmcut.media import scan
from filmcut.music_scoring import bridge_gaps, score
from filmcut.render import music_preview, render


def phase(end, music=None, intensity=3, **extra):
    return dict(
        emotion="等待",
        why="把呼吸留到门响",
        intensity=intensity,
        music=music,
        **({"end": end} if end else {}),
        **extra,
    )


def power(path, t):
    samples = array(
        "h",
        subprocess.check_output(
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
        ),
    )
    return sum(v * v for v in samples) / len(samples)


class FilmScore(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p = p = Path(folder.name) / "试听"
        init(p, "情绪与留白")
        self.data = {"A": {"duration": 12, "signature": [1, 2], "kind": "audio"}}
        self.track = {"id": "A", "rights": "合成测试", "vocals": []}
        write(
            p / "edit/A.beats.json",
            {
                "signature": [1, 2],
                "sections": [
                    {"in": i * 4, "out": (i + 1) * 4, "rms_db": db}
                    for i, db in enumerate([-10, -26, -10])
                ],
            },
        )

    def test_follows_direction_without_restarting_track(self):
        for start, strengths in [(0, (5, 1)), (4, (1, 5))]:
            arc = [
                phase(4, self.track, strengths[0]),
                phase(None, self.track, strengths[1]),
            ]
            cues, points, gaps = score(self.p, arc, [], self.data, 8, [(5, 6)])
            self.assertEqual([(c["in"], c["dur"]) for c in cues], [(start, 8)])
            self.assertEqual([pt["intensity"] for pt in points], list(strengths))
            self.assertIn("保护声", points[-1]["notes"][0])
            self.assertFalse(gaps)
            self.assertNotIn("at", self.track)

    def test_silence_and_manual_selections(self):
        cue = {**self.track, "at": 0, "dur": 4, "in": 2, "db": -12}
        arc = [
            phase(2, None, 5),
            phase(6, 1),
            phase(8, bridge=True),
            phase(None, self.track, 5),
        ]
        cues, points, gaps = score(self.p, arc, [cue], self.data, 12, [])
        self.assertEqual([(c["in"], c["at"]) for c in cues], [(2, 2), (8, 8)])
        self.assertEqual(gaps, [(6, 8)])
        self.assertFalse(points[0]["music"])
        self.assertEqual(cue["at"], 0)
        self.data["A"]["signature"] = [1, 3]
        cues, points, _ = score(
            self.p, [phase(None, self.track, 1)], [], self.data, 4, []
        )
        self.assertIn("缺少分析", points[0]["notes"][0])

    def test_incomplete_invalid_or_unsafe_plans(self):
        for arc in [
            [],
            [phase(4)],
            [phase(8), phase(7)],
            [phase(8, True)],
            [phase(8, 1)],
            [phase(8, self.track, bridge=True)],
            [phase(8, self.track, 0)],
            [phase(8, {"id": "A"})],
            [phase(8, {"rights": "test"})],
            [phase(8, dict(self.track, vocals=[[7, 9]], **{"in": 0}))],
        ]:
            with self.subTest(arc=arc), self.assertRaises(ValueError):
                score(self.p, arc, [], self.data, 8, [])
        with self.assertRaisesRegex(ValueError, "循环"):
            score(self.p, [phase(None, self.track)], [], self.data, 13, [])
        write(self.p / "edit/lyrics/A.srt", "1\n00:00:03,000 --> 00:00:05,000\n占位\n")
        cues, _, _ = score(self.p, [phase(4, self.track, 1)], [], self.data, 4, [])
        self.assertGreaterEqual(cues[0]["in"], 5)
        # An explicit source edit stays put, but the audition must flag the fade.
        cues, points, _ = score(
            self.p, [phase(4, {**self.track, "in": 3}, 1)], [], self.data, 4, []
        )
        self.assertEqual(cues[0]["in"], 3)
        self.assertIn("渐变与歌声", points[0]["notes"][0])

    def test_only_free_joins(self):
        a = dict(self.track, at=0, dur=4)
        b = dict(a, id="B", at=4)
        self.assertEqual(bridge_gaps([a, b]), [(3.25, 4.75)])
        self.assertEqual(bridge_gaps([a, dict(b, at=6)]), [(4, 6)])
        for other in (dict(b, fade_in=0), dict(b, vocals=[[0, 1]]), dict(b, id="A")):
            with self.assertRaisesRegex(ValueError, "--rest"):
                bridge_gaps([a, other])

    def test_audio_handles_and_bad_candidates(self):
        def shot(k, join):
            return {
                "id": k,
                "in": 2,
                "dur": 3,
                "transition": {"recipe": {"sound": join, "audio_seconds": 0.5}},
            }

        tl = {
            "shots": [
                shot("X", "j"),
                dict(shot("Y", "l"), audio_id="Z", audio_in=4),
                shot("X", "cut"),
            ],
            "layers": [{"id": "Z", "in": 10, "dur": 1}],
        }
        data = {k: {"sample": k} for k in "XYZ"}
        use = room.occupied(tl, data)
        self.assertEqual(use["Z"], [(3.5, 7.5), (10, 11)])
        self.assertNotIn("Y", use)
        rows = [[i / 4, -33, -21] for i in range(12)]
        self.assertEqual(room.best(rows, 1, [(0, 2)], -33, 0)[1], 2)
        tonal = [[t, -32, -29] for t, _, _ in rows]
        self.assertIsNone(room.best(tonal, 1, [], -33, 0))
        for values in [
            [1, -96, -96],
            [1, -32, 0],
            [1, -15, -8],
            [2, -32, -21],
        ]:
            bad = [values, *rows[5:8]]
            self.assertIsNone(room.best(bad, 1, [], -33, 0))

    def test_match_timbre_when_background_levels_are_equal(self):
        rows = [[i / 4, -32, -18, 2 if i < 4 else -14] for i in range(8)]
        self.assertEqual(room.best(rows, 1, [], -32, 0, 2)[1], 0)
        self.assertGreaterEqual(room.best(rows, 1, [], -32, 0, -14)[1], 0.75)

    def test_protect_before_decoding(self):
        p = self.p
        data = {"V": {"kind": "video", "audio": True, "sample": "v"}}
        tl = {
            "shots": [{"id": "V", "in": 0, "dur": 8}],
            "layers": [{"role": "ambience", "id": "V", "at": 5, "in": 9, "dur": 1}],
        }
        for filename, t in [("subtitles", 1), ("narration", 3)]:
            write(
                p / f"edit/{filename}.srt",
                f"1\n00:00:0{t},000 --> 00:00:0{t + 1},000\n占位\n",
            )
        layers, points = room.find(
            p,
            p / "cache",
            None,
            tl,
            data,
            8,
            [(7, 8)],
            [(1, 2), (3, 4), (5, 6), (7, 8)],
            [],
        )
        self.assertFalse(layers)
        self.assertTrue(all("保护声" in v["notes"][0] for v in points))
        with self.assertRaisesRegex(ValueError, "校正"):
            write(p / "edit/narration.srt", "broken")
            room.find(p, p / "cache", None, tl, data, 8, [], [(1, 2)], [])

    def test_preview_finds_unused_field_recording_without_editing(self):
        p = self.p
        ff(p, "-f", "lavfi", "-i", "color=black:s=160x90:d=8", p / "raw/test.mp4")
        for name, src in [
            ("air", "anoisesrc=a=0.06:seed=38:d=4"),
            ("silent", "anullsrc=d=4"),
        ]:
            ff(
                p,
                "-f",
                "lavfi",
                "-i",
                "color=gray:s=160x90:d=4",
                "-f",
                "lavfi",
                "-i",
                src,
                "-c:a",
                "aac",
                p / f"raw/{name}.mp4",
            )
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=7:a=0.1:seed=31", p / "music/track.wav")
        scan(p, [], False)
        ids = {
            Path(r["path"]).stem: k for k, r in read(p / "edit/catalog.json").items()
        }
        shortlist(p)
        key = next(iter(read(p / "edit/music-library.json")))
        track = dict(self.track, id=key)
        tl = {"shots": [{"id": ids["test"], "in": 0, "dur": 8, "why": "test"}]}
        write(p / "edit/timeline.json", tl)
        for step in ("brief", "select", "edit"):
            decision(p, step, "合成测试")
        render(p, "rough")
        decision(p, "rough", "合成测试")
        before = state(p)
        original = read(p / "edit/music.json")
        arc = [phase(3, track), phase(5, None, 5, bridge=True), phase(None, track, 1)]
        write(p / "cache/arc.json", arc)
        with self.assertRaisesRegex(ValueError, "单独"):
            music_preview(p, rests=[(0, 2)], arc="cache/arc.json")
        result = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "filmcut",
                    str(p),
                    "music-preview",
                    "--plan",
                    "cache/arc.json",
                ],
                text=True,
                encoding="utf8",
            )
        )
        self.assertTrue(result["changed"])
        folder = (p / result["review"]).parent
        self.assertEqual(read(folder / "plan.json"), arc)
        self.assertIn("留白", (folder / "music-review.md").read_text(encoding="utf8"))
        candidates = read(folder / "ambience.json")["bridges"][0]["candidates"]
        self.assertEqual(len(candidates), 1)
        layer = candidates[0]["layer"]
        self.assertEqual((layer["id"], layer["at"], layer["dur"]), (ids["air"], 3, 2))
        self.assertGreater(power(folder / candidates[0]["clip"], 0.6), 100)
        self.assertLess(power(folder / "film.mp4", 1), 1)
        self.assertGreater(power(folder / "audition.mp4", 1), 100)
        self.assertLess(power(folder / "audition.mp4", 3.8), 1)
        self.assertGreater(power(folder / "room.mp4", 3.8), 100)
        self.assertLess(
            abs(power(folder / "room.mp4", 6) / power(folder / "audition.mp4", 6) - 1),
            0.15,
        )
        trial = read(folder / "timeline.json")
        self.assertEqual(trial["layers"], [layer])
        _, data, *_ = plan(p, trial=trial)
        with self.assertRaisesRegex(ValueError, "audio"):
            validate_layer(data, layer, 8)
        with self.assertRaisesRegex(ValueError, "音轨"):
            validate_layer(data, dict(layer, id=ids["test"]), 8, ambience=True)
        silent = music_preview(p, arc="cache/arc.json", ambience=[ids["silent"]])
        other = (p / silent["review"]).parent
        self.assertFalse((other / "room.mp4").exists())
        self.assertIn("未找到", read(other / "ambience.json")["bridges"][0]["reason"])
        self.assertEqual(read(p / "edit/timeline.json"), tl)
        self.assertEqual(read(p / "edit/music.json"), original)
        self.assertEqual(state(p), before)

        # An automatic search alone must not remove music when nothing is usable.
        second = p / "music/second.wav"
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=5:a=0.1:seed=32", second)
        shortlist(p)
        other_key = next(k for k in read(p / "edit/music-library.json") if k != key)
        cues = [
            {**track, "id": k, "at": i * 4, "in": 0, "dur": 4, "db": -10}
            for i, k in enumerate((key, other_key))
        ]
        write(p / "edit/music.json", {"cues": cues})
        self.assertFalse(music_preview(p, ambience=[ids["silent"]])["changed"])
        auto = (p / music_preview(p, ambience=[])["review"]).parent
        self.assertEqual(read(auto / "timeline.json")["layers"][0]["at"], 3.25)
        self.assertLess(power(auto / "audition.mp4", 3.8), 1)
        self.assertGreater(power(auto / "room.mp4", 3.8), 100)
        self.assertEqual(read(p / "edit/music.json")["cues"], cues)
