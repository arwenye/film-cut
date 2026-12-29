"""Editing observations refer to the film clock and leave creative choices intact."""

import unittest
from copy import deepcopy

from filmcut import joins, rhythm, scenes
from filmcut.core import shot_edges


class Rhythm(unittest.TestCase):
    def setUp(self):
        self.shots = [{"id": i, "in": 1, "dur": 6, "why": "画面好看"} for i in range(5)]
        self.data = {i: {"audio": True, "duration": 8} for i in range(5)}

    def review(self, *, layers=(), speech=()):
        tl = {"fps": 25, "shots": self.shots, "layers": layers}
        before = deepcopy(tl)
        result = rhythm.picture(tl, self.data, shot_edges(self.shots, 25)[1:-1], speech)
        self.assertEqual(tl, before)
        return result

    def test_one_question_for_the_same_run(self):
        labels, (point,) = self.review()
        self.assertEqual(labels, ["硬切 · 主声换段"] * 4)
        self.assertEqual(point["at"], 6)
        self.assertEqual(point["note"].count("？"), 1)
        self.assertIn("时长接近、理由重复、连续声画同切", point["note"])
        self.assertIn("前镜出点后", point["note"])
        self.assertNotIn("还有原声", str(self.review(speech=[(5, 7)])))
        self.data[0]["duration"] = 7
        self.assertIn("下镜入点前", str(self.review()))
        self.shots[1]["in"] = 0
        self.assertNotIn("还有原声", str(self.review()))

    def test_continuous_master_ambience_and_silence(self):
        bed = {"role": "ambience", "db": -18, "at": 0, "dur": 30}
        labels, points = self.review(layers=[bed])
        self.assertIn("环境声跨切", labels[0])
        self.assertNotIn("声画同切", str(points))
        self.assertIn("声画同切", str(self.review(layers=[dict(bed, db=-96)])))
        for shot in self.shots:
            shot["db"] = -96
        self.assertNotIn("声画同切", str(self.review()))
        for shot in self.shots:
            shot.pop("db")
        for item in self.data.values():
            item["audio"] = False
        self.assertNotIn("声画同切", str(self.review()))
        self.data["main"] = {"audio": True, "duration": 30}
        for i, shot in enumerate(self.shots):
            shot.update(audio_id="main", audio_in=6 * i)
        labels, points = self.review()
        self.assertEqual(labels, ["硬切 · 主声源连续"] * 4)
        self.assertNotIn("声画同切", str(points))

    def test_effects_and_copied_selection_reasons(self):
        self.shots[0]["why"] = scenes.SETTLE
        self.shots[1]["why"] = scenes.MOVE + "、" + scenes.RISE
        for s in self.shots[1:4]:
            s["transition"] = {"recipe": dict(joins.CUT, effect="fade", seconds=0.4)}
        self.shots[0]["transition"] = {
            "recipe": dict(joins.CUT, sound="j", audio_seconds=0.2)
        }
        labels, points = self.review()
        self.assertIn("下一镜声音先到", labels[0])
        self.assertTrue(any(p["at"] == 6 and "分镜推荐" in p["note"] for p in points))
        self.assertTrue(any(p["at"] == 12 and "连续叠化" in p["note"] for p in points))
        self.assertNotIn("声画同切", str(points))

    def test_hold_and_acceleration(self):
        for shot in self.shots:
            shot["why"] = str(shot["id"])
            self.data[shot["id"]]["audio"] = False
        for frames in ([150, 149, 148, 147, 146], [70, 85, 162, 58, 90]):
            for s, n in zip(self.shots, frames):
                s["dur"] = n / 25
            self.assertFalse(self.review()[1])
        self.shots = self.shots[:1]
        self.assertEqual(self.review(), ([], []))

    def test_song_clock_holds_and_protected_voice(self):
        cue = {"in": 8, "at": 2, "dur": 26}
        info = {
            "sections": [
                {"in": 4, "energy": "抬升"},
                {"in": 15, "energy": "抬升"},
                {"in": 24, "energy": "回落"},
            ],
            "form": [
                {"in": 24, "role": "副歌"},
                {"in": 26, "role": "副歌"},
                {"in": 34, "role": "副歌"},
            ],
        }
        cuts = [6, 12, 18, 24]
        beats = [12, 18, 24, 30]
        points = list(rhythm.music(cue, info, cuts, beats, 25, [(17, 19)]))
        self.assertEqual([p["at"] for p in points], [6, 9, 18, 20])
        self.assertIn("连续 4 刀", points[0]["note"])
        self.assertIn("第 2 镜内", points[1]["note"])
        self.assertIn("对白", points[2]["note"])
        self.assertIn("副歌候选", points[3]["note"])
        self.assertFalse(list(rhythm.music(cue, {}, cuts, [], 25, [])))
        self.assertFalse(list(rhythm.music(cue, {}, [6, 12, 18.08, 24], beats, 25, [])))
        near = list(rhythm.music(cue, info, cuts, [], 25, []))
        self.assertIn("附近有切点", near[1]["note"])
        self.assertNotIn("拍", str(near))

    def test_beat_roll_respects_both_sources(self):
        left, right = self.shots[:2]
        self.assertTrue(rhythm.room(left, right, self.data, 0.08))
        left.update(audio_id=3, audio_in=2)
        self.assertFalse(rhythm.room(left, right, self.data, 0.08))
        self.assertTrue(rhythm.room(left, right, self.data, -0.08))
        right.update(audio_id=4, audio_in=0)
        self.assertFalse(rhythm.room(left, right, self.data, -0.08))
