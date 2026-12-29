"""Source-linked handoffs. Only synthetic frames, noise and a fake Resolve API."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from unittest.mock import MagicMock, patch

from filmcut import config, grading, joins, motion, resolve_edit, resolve_luts, trials
from filmcut.core import decision, ff, init, probe, read, stamp, state, write
from filmcut.library import shortlist
from filmcut.media import scan
from filmcut.render import render


def time(node, attr):
    return Fraction(node.get(attr)[:-1])


def connection(parent, child):
    return time(parent, "offset") + time(child, "offset") - time(parent, "start")


class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        p = cls.p = Path(tmp.name) / "edit # & 测试"
        init(p, "synthetic test")
        for i, name in enumerate(["red", "blue", "gray"]):
            ff(
                p,
                "-f",
                "lavfi",
                "-i",
                f"color={name}:s=160x90:r=25:d=6",
                "-f",
                "lavfi",
                "-i",
                f"anoisesrc=d=6:a=0.02:seed={i + 11}",
                "-c:v",
                "libx264",
                "-c:a",
                "pcm_s16le",
                "-timecode",
                f"0{i}:00:00:00",
                p / f"raw/{name}.mov",
            )
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=6:a=0.02:seed=4", p / "raw/field.wav")
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=6:a=0.02:seed=5", p / "music/noise.wav")
        scan(p, [], False)
        shortlist(p)
        cls.ids = ids = {
            Path(x["path"]).stem: k for k, x in read(p / "edit/catalog.json").items()
        }
        key = next(
            k
            for k, v in read(p / "edit/music-library.json").items()
            if Path(v["path"]).stem == "noise"
        )
        a, b = ids["red"], ids["blue"]
        shots = [
            {
                "id": a,
                "in": 0.4,
                "color": {
                    "version": 1,
                    "match": {**grading.NEUTRAL, "sat": 1.1},
                    "look": {**grading.NEUTRAL, "sat": 0.94},
                },
            },
            {"id": b, "in": 1.2, "audio_id": a, "sync": [0, 0.2]},
            {"id": a, "in": 3, "audio_id": ids["field"], "audio_in": 2, "db": -3},
            {"id": b, "in": 4},
        ]
        for i, shot in enumerate(shots):
            shot.update(dur=1, why="test")
            if i < 3:
                recipe = {
                    **joins.CUT,
                    "effect": ["fade", "black", "wipeleft"][i],
                    "seconds": 0.2,
                    "sound": ["cut", "j", "l"][i],
                    "audio_seconds": [0, 0.2, 0.12][i],
                }
                shot["transition"] = {
                    "to": [shots[i + 1]["id"], shots[i + 1]["in"]],
                    "recipe": recipe,
                }
        layers = [
            {
                "id": ids["field"],
                "role": role,
                "at": 0.31 + i * 0.5,
                "in": 0.1,
                "dur": 0.7,
                "db": -6,
            }
            for i, role in enumerate(["vo", "sfx", "ambience"])
        ]
        write(p / "edit/timeline.json", {"shots": shots, "layers": layers})
        cue = {
            "id": key,
            "in": 0.1,
            "dur": 2,
            "db": -18,
            "fade_in": 0.5,
            "fade_out": 0.5,
            "rights": "synthetic noise",
        }
        write(p / "edit/music.json", {"cues": [dict(cue, at=0.25), dict(cue, at=1.75)]})
        for stage in ("brief", "select", "edit"):
            decision(p, stage, "fixture")
        render(p, "rough")
        decision(p, "rough", "fixture")
        write(p / "edit/subtitles.srt", "1\n00:00:01,400 --> 00:00:02,300\nA & <B>\n")
        write(p / "edit/narration.srt", "1\n00:00:01,500 --> 00:00:02,500\nC\n")
        before = state(p)
        cmd = [sys.executable, "-m", "filmcut", p, "resolve", "--4k"]
        out = subprocess.check_output(cmd)
        assert len(out.splitlines()) == 1 and state(p) == before
        cls.folder = (p / json.loads(out)["timeline"]).parent
        cls.xml = ET.parse(cls.folder / "timeline.fcpxml")
        cls.report = read(cls.folder / "handoff.json")

    def test_originals_clocks_transitions_and_angles(self):
        root = self.xml
        self.assertEqual(root.find(".//format").get("width"), "3840")
        self.assertEqual(time(root.find(".//sequence"), "duration"), 4)
        self.assertIn("%23%20%26", root.find(".//media-rep").get("src"))
        main = root.findall(".//spine/asset-clip")
        tr = root.find(".//transition")
        self.assertEqual(time(tr, "offset"), Fraction(23, 25))
        self.assertEqual(time(main[1], "offset"), time(tr, "offset"))
        self.assertEqual(time(main[0], "duration"), Fraction(28, 25))
        self.assertEqual(time(main[1], "start"), 3600 + Fraction(28, 25))
        self.assertEqual(time(main[1], "duration"), Fraction(27, 25))
        self.assertEqual(len(root.findall(".//adjust-blend")), 2)
        self.assertIn("擦除", root.find(".//marker").get("value"))
        alt = main[0].find("asset-clip[@enabled='0']")
        self.assertEqual(alt.get("ref"), main[1].get("ref"))
        self.assertEqual(time(alt, "start"), 3600 + Fraction(1, 5))
        self.assertGreater(int(alt.get("lane")), 0)
        self.assertEqual(self.report["angles"][0]["master"], self.ids["red"])
        self.assertTrue(all(n.get("srcEnable") == "video" for n in main))
        self.assertFalse(self.report["reviewed"])
        self.assertIn("草案", (self.folder / "README.md").read_text(encoding="utf8"))

    def test_connected_sound_and_captions(self):
        root = self.xml
        audio = self.report["audio"]
        self.assertEqual(
            {x["role"] for x in audio}, {"main", "vo", "sfx", "ambience", "bgm"}
        )
        self.assertEqual([x["at"] for x in audio[:4]], [0, 1, 1.8, 3.12])
        self.assertAlmostEqual(audio[2]["in"], 1.8)
        self.assertEqual(audio[1]["id"], self.ids["red"])
        self.assertNotEqual(audio[-1]["lane"], audio[-2]["lane"])
        self.assertEqual(len(root.findall(".//adjust-volume")), 9)
        self.assertIsNotNone(root.find(".//adjust-volume/param/fadeOut"))
        self.assertIsNotNone(
            root.find(".//adjust-volume/param/keyframeAnimation/keyframe")
        )
        parent = root.findall(".//spine/asset-clip")[1]
        clip = parent.find("asset-clip[@audioRole='dialogue.Main']")
        self.assertEqual(connection(parent, clip), 1)
        self.assertEqual(time(clip, "start"), Fraction(7, 5))
        self.assertEqual(time(clip, "duration"), Fraction(4, 5))
        captions = parent.findall("caption")
        self.assertEqual(len({n.get("lane") for n in captions}), 2)
        self.assertEqual(captions[0].findtext("text"), "A & <B>")
        self.assertEqual(connection(parent, captions[0]), Fraction(7, 5))
        self.assertTrue(
            all(
                (self.folder / f).exists()
                for f in ("captions.ass", "captions.srt", "narration.srt")
            )
        )

    def test_export_guards_and_optional_angle(self):
        p = self.p
        trial = stamp()
        cfg = config.project(p)
        trialfile = p / "cache/sync" / trial / "trial.json"
        meta = {
            "context": trials.context(p, read(p / "edit/timeline.json"), cfg),
            "master": self.ids["red"],
            "results": {self.ids["gray"]: {"offset": 0.5, "overlap": [0, 0.6]}},
        }
        write(trialfile, meta)
        result = resolve_edit.deliver(p, sync=trial)
        info = read((p / result["guide"]).with_name("handoff.json"))
        alt = next(a for a in info["angles"] if a["id"] == self.ids["gray"])
        self.assertEqual(alt["at"], 0.12)
        self.assertAlmostEqual(alt["in"], 0.02)
        before = set((p / "renders").iterdir())
        write(trialfile, {**meta, "results": {self.ids["gray"]: {"reason": "漂移"}}})
        with self.assertRaisesRegex(ValueError, "可靠"):
            resolve_edit.deliver(p, sync=trial)
        write(trialfile, {**meta, "context": "stale"})
        with self.assertRaisesRegex(ValueError, "重新预览"):
            resolve_edit.deliver(p, sync=trial)
        with (
            patch("filmcut.resolve_edit.current", return_value="rough"),
            self.assertRaisesRegex(ValueError, "rough"),
        ):
            resolve_edit.deliver(p)
        with (
            patch(
                "filmcut.resolve_edit.trials.screen_context",
                side_effect=["before", "after"],
            ),
            self.assertRaisesRegex(ValueError, "已改变"),
        ):
            resolve_edit.deliver(p)
        self.assertEqual(before, set((p / "renders").iterdir()))

    def test_bind_luts_preflight_and_recovery(self):
        tl = MagicMock()
        tl.GetName.return_value = self.report["timeline"]
        tl.GetSetting.return_value = "25"
        tl.GetStartFrame.return_value = 1000
        items = []
        for row in self.report["shots"]:
            item = MagicMock()
            item.GetStart.return_value, item.GetEnd.return_value = (
                n + 1000 for n in row["record"]
            )
            item.GetMediaPoolItem.return_value.GetClipProperty.return_value = row[
                "file"
            ]
            item.GetVersionNameList.return_value = ["Original"]
            item.GetLeftOffset.return_value = row["source_frame"]
            items.append(item)
        tl.GetItemListInTrack.return_value = items
        shot = items[0]
        g = shot.GetNodeGraph.return_value
        g.GetNumNodes.return_value = 2
        names = [self.report["shots"][0]["luts"][k] for k in ("match", "look")]
        g.GetLUT.side_effect = lambda n: names[n - 1]
        self.assertEqual(resolve_luts.bind(tl, self.folder)["nodes"], 2)
        shot.AddVersion.assert_not_called()
        items[-1].GetStart.return_value += 1
        with self.assertRaisesRegex(ValueError, "切点"):
            resolve_luts.bind(tl, self.folder, True)
        shot.AddVersion.assert_not_called()
        items[-1].GetStart.return_value -= 1
        shot.GetLeftOffset.return_value += 1
        with self.assertRaisesRegex(ValueError, "入点"):
            resolve_luts.bind(tl, self.folder, True)
        shot.AddVersion.assert_not_called()
        shot.GetLeftOffset.return_value -= 1
        resolve_luts.bind(tl, self.folder, True)
        self.assertEqual([Path(c.args[1]).name for c in g.SetLUT.call_args_list], names)
        g.GetNumNodes.return_value = 1
        self.assertEqual(resolve_luts.bind(tl, self.folder)["nodes"], 1)
        g.SetLUT.return_value = False
        with self.assertRaisesRegex(RuntimeError, "切回"):
            resolve_luts.bind(tl, self.folder, True)
        shot.LoadVersionByName.assert_called_with("Original", 0)
        shot.GetVersionNameList.return_value = ["Original", "Other"]
        with self.assertRaisesRegex(ValueError, "单一"):
            resolve_luts.bind(tl, self.folder, True)

    @unittest.skipUnless(
        shutil.which("node")
        and (motion.ENGINE / "node_modules/@remotion/renderer").is_dir(),
        "optional Remotion",
    )
    def test_independent_alpha_clip(self):
        p = self.p
        path = p / motion.TRACK
        write(
            path, {"cards": [{"kind": "title", "title": "Test", "at": 1.2, "dur": 1}]}
        )
        try:
            folder = (p / resolve_edit.deliver(p)["timeline"]).parent
        finally:
            path.unlink()
        stream = probe(p, folder / "overlay-001.mov")["streams"][0]
        self.assertIn("yuva", stream["pix_fmt"])
        self.assertEqual(int(stream["nb_frames"]), 25)
        xml = ET.parse(folder / "timeline.fcpxml")
        node = xml.find(".//asset[@id='overlay1']/media-rep")
        self.assertEqual(
            node.get("src"), (folder / "overlay-001.mov").resolve().as_uri()
        )
        parent = xml.findall(".//spine/asset-clip")[1]
        self.assertEqual(
            connection(parent, parent.find("asset-clip[@ref='overlay1']")),
            Fraction(6, 5),
        )
