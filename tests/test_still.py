"""Synthetic colour changes reveal the exact frame at both ends of a hold."""

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from filmcut import config, joins, media, render, resolve_edit, revision, still
from filmcut.core import decision, ff, init, probe, read, state, write


def decode(path, audio=False):
    flags = (
        ["-vn", "-f", "s16le"]
        if audio
        else ["-vf", "scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo"]
    )
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", path, *flags, "-"])
    if audio:
        return raw
    return "".join(
        "RGB"[row.index(max(row))] for row in zip(raw[::3], raw[1::3], raw[2::3])
    )


class Stills(unittest.TestCase):
    def test_quiet_scene_labels_never_freeze_the_picture(self):
        shots = [{"dur": 1, "still": flag} for flag in (True, False)]
        tl = {"fps": 25, "shots": shots}
        self.assertEqual(list(still.inspect(tl, {})), [])
        shots[0]["still_frame"] = {"at": 0.5, "dur": 0.4, "why": "读清地址"}
        with self.assertRaisesRegex(ValueError, "整帧"):
            list(still.inspect(tl, {}))
        shots[0]["still_frame"]["at"] = 12 / tl["fps"]
        self.assertEqual(len(list(still.inspect(tl, {}))), 1)
        self.assertIs(shots[0]["still"], True)

    def test_guard(self):
        item = {"at": 1, "dur": 0.4, "why": "等一下"}
        tl = {"fps": 25, "shots": [{"dur": 1}, {"dur": 1, "still_frame": item}]}
        data = {"v": {"kind": "video", "duration": 1}, "p": {"kind": "image"}}
        self.assertEqual(next(still.inspect(tl, data))["at"], 1)
        for bad in [
            {"at": 0.8},
            {"dur": 0.11},
            {"dur": 1.08},
            {"why": " "},
            {"id": "p", "in": 0},
            {"id": "v"},
            {"id": "v", "in": 1},
            {"id": "p", "grade": {"saturation": 3}},
            {"in": 0},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tl["shots"][1]["still_frame"] = {**item, **bad}
                list(still.inspect(tl, data))
        tl["shots"][1]["still_frame"] = item
        tl["shots"][0]["transition"] = {
            "recipe": dict(joins.CUT, effect="fade", seconds=0.4)
        }
        with self.assertRaisesRegex(ValueError, "转场"):
            list(still.inspect(tl, data))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "回忆"
        self.cfg = dict(config.template(), fps=25)
        init(self.p, "试验", self.cfg)

    def scene(self):
        p = self.p
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=red:s=160x90:d=1:r=25",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=160x90:d=1:r=25",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=2:a=0.1:seed=9",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-c:a",
            "pcm_s16le",
            p / "raw/scene.mov",
        )
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=lime:s=160x90",
            "-frames:v",
            1,
            "-threads",
            1,
            p / "raw/green.png",
        )
        media.scan(p, [], False)
        self.ids = {src["kind"]: k for k, src in media.catalog(p).items()}
        self.timeline = {
            "shots": [
                {"id": self.ids["video"], "in": start, "dur": dur, "why": "合成"}
                for start, dur in [(0, 0.4), (0.4, 1.6)]
            ]
        }
        self.path = p / "edit/timeline.json"
        write(self.path, self.timeline)

    def cli(self, *args, fail=False):
        job = subprocess.run(
            [sys.executable, "-m", "filmcut", self.p, "still", *args],
            capture_output=True,
            check=False,
            encoding="utf8",
        )
        if fail:
            self.assertNotEqual(job.returncode, 0)
            self.assertNotIn("Traceback", job.stderr)
            return job.stderr
        self.assertEqual(job.returncode, 0, job.stderr)
        return json.loads(job.stdout)

    def test_freeze_and_take_other_frame(self):
        self.scene()
        item = {"at": 0.8, "dur": 0.4, "why": "看清动作"}
        for source, red in [({}, 30), ({"id": self.ids["video"], "in": 1.4}, 20)]:
            self.timeline["shots"][1]["still_frame"] = {**item, **source}
            out = render.window(
                self.p, self.p / "cache" / str(red), self.timeline, self.cfg, 0.4, 1.6
            )
            self.assertEqual(
                decode(self.p / out["review"]), "R" * (red - 10) + "B" * (40 - red)
            )

    def test_source_frame_duration_uses_film_clock(self):
        self.scene()
        self.timeline["shots"][1]["still_frame"] = {
            "at": 0.8,
            "dur": 0.4,
            "why": "回看",
            "id": self.ids["video"],
            "in": 1.4,
        }
        out = render.window(
            self.p, self.p / "cache/rate", self.timeline, dict(self.cfg, fps=30), 0, 2
        )
        self.assertEqual(decode(self.p / out["review"]), "R" * 24 + "B" * 36)

    def test_photo_leaves_one_frame_at_50fps(self):
        self.scene()
        self.timeline["shots"][1]["still_frame"] = {
            "at": 0.8,
            "dur": 59 / 50,
            "why": "回忆",
            "id": self.ids["image"],
        }
        out = render.window(
            self.p, self.p / "cache/photo", self.timeline, dict(self.cfg, fps=50), 0, 2
        )
        self.assertEqual(decode(self.p / out["review"]), "R" * 40 + "G" * 59 + "B")

    def test_photo_preview_commit_and_restore(self):
        self.scene()
        p = self.p
        before = state(p)
        params = ["--source", self.ids["image"], "--why", "看清照片 </script>"]
        self.assertIn("同一镜", self.cli("preview", ".3", ".6", *params, fail=True))
        result = self.cli("preview", ".8", "1.2", *params)
        trial = result["trial"]
        page = p / result["review"]
        self.assertNotIn(params[-1], page.read_text(encoding="utf8"))
        original, proposal = (page.with_name(s + ".mp4") for s in ("before", "after"))
        self.assertEqual(decode(original), "R" * 25 + "B" * 25)
        self.assertEqual(decode(proposal), "R" * 20 + "G" * 10 + "B" * 20)
        self.assertEqual(decode(original, True), decode(proposal, True))
        self.assertEqual(before, state(p))
        self.assertEqual(read(self.path), self.timeline)
        mix = p / "edit/mix.md"
        previous = mix.read_bytes()
        write(mix, "已修改")
        self.assertIn("重新预览", self.cli("apply", trial, fail=True))
        mix.write_bytes(previous)
        self.assertEqual(self.cli("apply", trial)["changed"], 1)
        tl = read(self.path)

        def capture(shots):
            return revision.capture(
                p, dict(shots, fps=25), self.cfg, [], [], 2, "test", "rough"
            )["shots"]

        old, new = capture(self.timeline), capture(tl)
        self.assertEqual(old[0], new[0])
        self.assertEqual(old[1]["audio"], new[1]["audio"])
        self.assertNotEqual(old[1]["picture"], new[1]["picture"])
        for stage in ("brief", "select", "edit"):
            decision(p, stage, "synthetic")
        review = p / render.render(p, "rough")["review"]
        self.assertEqual(decode(review.with_name("film.mp4")), decode(proposal))
        self.assertIn("看清照片", review.read_text(encoding="utf8"))
        decision(p, "rough", "synthetic")
        xml = p / resolve_edit.deliver(p)["timeline"]
        report = read(xml.parent / "handoff.json")
        (insert,) = report["stills"]
        self.assertEqual((insert["start"], insert["frames"]), (20, 10))
        self.assertEqual(report["lanes"][f"V{insert['lane'] + 1}"], "still")
        clip = ET.parse(xml).find(".//asset-clip[@ref='still2']")
        self.assertEqual(clip.get("srcEnable"), "video")
        movie = xml.parent / insert["file"]
        self.assertEqual(len(probe(p, movie)["streams"]), 1)
        self.assertEqual(decode(movie), "G" * 10)
        self.assertEqual(self.cli("restore", trial)["changed"], 1)
        self.assertEqual(read(self.path), self.timeline)
