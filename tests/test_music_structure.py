"""Artificial feature matrices and isolated chord labels. No recordings required."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from filmcut import music
from filmcut.core import init, write
from filmcut.music_analysis import structure
from filmcut.music_form import song_form
from filmcut.music_harmony import chords, harmony, relation
from filmcut.music_transition import assess, transition


@unittest.skipUnless(importlib.util.find_spec("numpy"), "可选 NumPy")
class Form(unittest.TestCase):
    def analyze(self, groups, levels):
        import numpy as np

        # Synthetic, time-varying fingerprints. No pitch or beat tracker involved.
        rng = np.random.default_rng(0)
        colors = rng.uniform(0.01, 0.08, (5, 12, 32))
        for group, block in enumerate(colors):
            block[group] += rng.uniform(0.45, 0.7, 32)
            block[group + 6] += rng.uniform(0.15, 0.35, 32)
        profile = {
            "sections": [
                {
                    "in": 8 * i,
                    "out": 8 * (i + 1),
                    "rms_db": db,
                    "bpm": None,
                    "energy": "测试",
                    "attacks_per_second": 0,
                }
                for i, db in enumerate(levels)
            ],
            "valleys": [],
        }
        matrix = np.concatenate([colors[i] for i in groups], axis=1)
        profile.update(structure(matrix, 0.25, profile, []))
        return profile

    def test_recurrence_intro_and_quiet_bridge(self):
        result = self.analyze(
            [0, 1, 2, 3, 1, 2, 4], [-33, -19, -11, -30, -19, -11, -29]
        )
        parts = result["form"]
        self.assertEqual(
            [s["role"] for s in parts],
            ["前奏", "主歌", "副歌", "间奏", "主歌", "副歌", "尾奏"],
        )
        self.assertEqual([s["group"] for s in parts], list("ABCDBCE"))
        self.assertEqual(parts[-1]["out"], 56)
        self.assertEqual([s["out"] for s in parts[:-1]], [s["in"] for s in parts[1:]])
        self.assertIn("结构分界", result["phrases"][0]["why"])

    def test_cue_mapping_and_lyric_warning(self):
        profile = self.analyze(
            [0, 1, 2, 3, 1, 2, 4], [-33, -19, -11, -30, -19, -11, -29]
        )
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "test"
            init(p, "test")
            source = {"duration": 56, "signature": [1, 2]}
            c = {
                "id": "A",
                "at": 10,
                "in": 15,
                "dur": 14,
                "db": -10,
                "rights": "test",
                "vocals": [[25, 26]],
            }
            write(p / "edit/A.beats.json", dict(profile, signature=source["signature"]))
            write(p / "edit/music.json", {"cues": [c]})
            music.music_notes(p, {"A": source}, 30, [], [])
            report = (p / "edit/music-review.md").read_text(encoding="utf8")
            self.assertIn("副歌候选", report)
            self.assertIn("有歌声或歌词", report)
            self.assertNotIn("尾奏候选", report)
            _, points = music.audition(p, [c], {"A": source}, {}, 30, [])
            self.assertEqual([t for t, _, _ in points[0]["form"]], [11, 19])

            # A boundary trimmed from the proposal must still be auditionable in the original.
            c.update({"in": 12, "dur": 14, "vocals": []})
            _, points = music.audition(p, [c], {"A": source}, {}, 30, [])
            self.assertIn("仅当前", points[0]["form"][-1][-1])

    def test_loudness_alone_cannot_create_a_chorus(self):
        for groups, levels in (
            ([0, 0, 0, 0], [-25, -10, -25, -10]),
            ([0, 1, 0, 1], [-15] * 4),
            ([0, 1, 2, 3], [-25, -10, -25, -10]),
        ):
            roles = [s["role"] for s in self.analyze(groups, levels)["form"]]
            self.assertNotIn("副歌", roles)
            self.assertNotIn("主歌", roles)

    def test_unmetered_novelty_and_flat_evidence(self):
        import numpy as np

        result = self.analyze([0, 1, 0, 1], [-15] * 4)
        self.assertEqual([s["group"] for s in result["form"]], list("ABAB"))
        for matrix in (np.ones((12, 80)), np.zeros((12, 80))):
            data = structure(
                matrix, 0.25, {"sections": [{"in": 0, "out": 20}], "valleys": []}, []
            )
            self.assertEqual(data["chords"], [])
            self.assertEqual(data["form"][0]["role"], "未分段")

    def test_timbre_can_separate_otherwise_equivalent_sections(self):
        import numpy as np

        color = np.eye(12)[[0, 4, 7]].mean(axis=0)
        sections = [
            {"in": i * 8, "out": (i + 1) * 8, "brightness": x}
            for i, x in enumerate((0.16, 0.34, 0.16))
        ]
        parts = song_form(lambda a, b: color, sections, [])
        self.assertEqual([s["group"] for s in parts], list("ABA"))

    def test_seven_families_weak_input_and_gaps(self):
        import numpy as np

        for intervals, kind in [
            ([0, 4, 7], ""),
            ([0, 3, 7], "m"),
            ([0, 3, 6], "dim"),
            ([0, 4, 7, 10], "7"),
            ([0, 4, 7, 11], "maj7"),
            ([0, 3, 7, 10], "m7"),
            ([0, 3, 6, 10], "m7♭5"),
        ]:
            for root in range(12):
                color = np.roll(np.eye(12)[intervals].mean(axis=0), root)
                found = chords(lambda a, b, c=color: c, 2, [0.48, 1, 1.51])
                self.assertEqual(
                    [(c["kind"], c["root"], c["in"], c["out"]) for c in found],
                    [(kind, root, 0, 2)],
                )
        for pitches in ([1], [2, 7], [0, 3, 4, 7], list(range(12))):
            color = np.eye(12)[pitches].mean(axis=0)
            self.assertEqual(chords(lambda a, b, c=color: c, 2, []), [])
        matrix = np.zeros((12, 40))
        matrix[[0, 4, 7], :10] = 1
        matrix[[0, 4, 7], 30:] = 1
        matrix[[0, 4, 7], 16] = 1
        data = structure(
            matrix, 0.1, {"sections": [{"in": 0, "out": 4}], "valleys": []}, []
        )
        self.assertEqual(
            [(c["in"], c["out"]) for c in data["chords"]], [(0, 1), (3, 4)]
        )


def event(start, end, kind="", root=0):
    return {
        "in": start,
        "out": end,
        "name": ("C" if root == 0 else "G") + kind,
        "root": root,
        "kind": kind,
    }


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.a = {
            "id": "A",
            "in": 0,
            "at": 0,
            "dur": 8,
            "vocals": [],
            "bpm": 120,
            "first": 0,
        }
        self.b = {**self.a, "id": "B", "at": 8, "in": 2}
        self.left = {
            "key": {"name": "C大调", "root": 0, "mode": "大调"},
            "chords": [event(0, 8)],
        }
        self.right = {**self.left, "chords": [event(0, 2, "m"), event(2, 10)]}

    def test_internal_seventh_vs_new_semitone(self):
        self.assertTrue(relation(event(0, 1, "maj7"), event(0, 1))[0])
        self.assertFalse(relation(event(0, 1, "m"), event(0, 1))[0])
        left = {"chords": [event(0, 8, "7", 7)]}
        self.assertIn("属到主", harmony(self.a, self.b, left, self.right)[1])

    def test_check_actual_overlap_including_internal_change(self):
        b = dict(self.b, at=6)
        self.right["chords"] = [event(2, 2.5), event(2.5, 3, "m"), event(3, 10)]
        status, _, msg = assess(self.a, b, self.left, self.right)
        self.assertEqual(status, "建议分开")
        self.assertIn("0.50–1.00", msg)
        self.assertIn("半音", msg)
        self.assertEqual(assess(self.a, self.b, self.left, self.right)[0], "可试对拍")
        self.right["chords"] = [event(2, 2.5)]
        self.assertEqual(assess(self.a, b, self.left, self.right)[0], "待试听")

    def test_screen_preroll_and_try_a_different_alignment(self):
        def run(locked):
            a, b = dict(self.a), dict(self.b)
            note = transition(a, b, self.left, self.right, 12, [], [], locked, [], [])
            return b, note

        b, note = run(True)
        self.assertEqual(b, self.b)
        self.assertIn("未采用交叠", note)
        self.assertIn("半音", note)
        b, note = run(False)
        self.assertLess(b["at"], 8)
        self.assertEqual(b["in"], 2)
        self.assertIn("未检出明显冲突", note)

    def test_no_confident_match_or_explicit_fade(self):
        for profile in ({"key": self.left["key"]}, {**self.left, "chords": []}):
            self.assertEqual(assess(self.a, self.b, self.left, profile)[0], "待试听")
        a = dict(self.a, fade_out=0)
        b = dict(self.b)
        transition(a, b, self.left, self.right, 12, [], [], False, [], [])
        self.assertEqual(b, self.b)
        self.assertEqual(a["fade_out"], 0)
