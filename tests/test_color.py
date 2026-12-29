"""End-to-end colour tests use generated charts and test noise only."""

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from filmcut import continuity, grading, resolve
from filmcut.core import current, decision, digest, ff, init, probe, read, state, write
from filmcut.media import scan
from filmcut.render import render

CHART = "color=0x505050:s=320x180:r=25:d=1.5,drawbox=x=107:y=0:w=107:h=180:color=0x888888:t=fill,drawbox=x=214:y=0:w=106:h=180:color=0xbcbcbc:t=fill"


def decode(path, *args):
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), *args, "-"]
    )


class Color(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "试色 '01"
        init(self.p, "合成色阶")
        self.timeline = self.p / "edit/timeline.json"
        self.ref = self.p / "references/参考图.png"

    def cli(self, *args, fail=False):
        result = subprocess.run(
            [sys.executable, "-m", "filmcut", self.p, "color", *args],
            capture_output=True,
            encoding="utf8",
            check=False,
        )
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        return json.loads(result.stdout)

    def chart(self):
        ff(
            self.p,
            "-f",
            "lavfi",
            "-i",
            CHART,
            "-vf",
            "format=rgb24,lutrgb=r=val+18:b=val-11",
            "-frames:v",
            1,
            self.ref,
        )

    def scene(self):
        self.chart()
        for i, vf in enumerate(("null", "eq=brightness=0.07,colorbalance=gm=.04")):
            ff(
                self.p,
                "-f",
                "lavfi",
                "-i",
                CHART,
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=amplitude=.02:d=1.5",
                "-vf",
                vf + ",format=yuv420p",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                self.p / f"raw/camera-{i}.mp4",
            )
        scan(self.p, [], False)
        a, b = read(self.p / "edit/catalog.json")
        write(
            self.timeline,
            {
                "shots": [
                    {"id": key, "in": 0, "dur": 0.6, "why": "test"} for key in (a, b, a)
                ]
            },
        )

    def test_color_cut_check(self):
        self.scene()
        tl = read(self.timeline)
        tl["shots"][1]["id"] = tl["shots"][0]["id"]
        tl["shots"][2]["grade"] = {"brightness": 0.24}
        write(self.timeline, tl)
        before = state(self.p)
        self.assertIn("--confirm-sdr", self.cli("check", fail=True))
        r = self.cli("check", "--confirm-sdr")
        self.assertEqual(r["flagged"], [2])
        page = self.p / r["review"]
        rows = read(page.with_name("checks.json"))
        self.assertEqual(rows[1]["at"], 1.2)
        html = page.read_text(encoding="utf8")
        self.assertIn("亮度", html)
        self.assertLess(html.index("id='cut-1'"), html.index("id='cut-2'"))
        self.assertIn('href="#cut-2"', html)
        self.assertNotIn('href="#cut-1"', html)
        self.assertEqual(len(list(page.parent.glob("*.jpg"))), 4)
        self.assertEqual(
            self.cli("check", "--cuts", "1", "--confirm-sdr")["flagged"], []
        )
        self.assertEqual(read(self.timeline), tl)
        self.assertEqual(before, state(self.p))

    def test_extremes_and_chroma(self):
        white, black, red, grey = [
            continuity.stats(bytes(c) * 120)
            for c in [(255, 255, 255), (0, 0, 0), (200, 55, 50), (128, 128, 128)]
        ]
        flags = " ".join(
            continuity.compare(white, black) + continuity.compare(grey, red)
        )
        for t in ("暗部", "高光", "红偏", "饱和度"):
            self.assertIn(t, flags)

    def test_source_timecode(self):
        self.assertEqual(resolve.timecode("01:00:00;00", Fraction(30000, 1001)), 107892)
        self.assertEqual(resolve.timecode("01:00:00;00", Fraction(60000, 1001)), 215784)
        self.assertEqual(resolve.timecode("00:10:00:03", 25), 15003)
        with self.assertRaises(ValueError):
            resolve.timecode("00:01:00;01", Fraction(30000, 1001))
        self.assertEqual(resolve.seconds(1, Fraction(30000, 1001)), "1001/30000s")

    def test_resolve_originals_and_separate_luts(self):
        self.scene()
        self.assertIn("edit", self.cli("resolve", fail=True))
        tl = read(self.timeline)
        tl["shots"][1].update(
            {
                "in": 0.2,
                "framing": "crop",
                "color": {
                    "version": 1,
                    "match": {**grading.NEUTRAL, "sat": 1.1},
                    "look": {**grading.NEUTRAL, "sat": 0.9},
                },
            }
        )
        write(self.timeline, tl)
        for stage in ("brief", "select", "edit"):
            decision(self.p, stage, "合成测试")
        before = state(self.p)
        r = self.cli("resolve", "--4k")
        file = self.p / r["timeline"]
        root = ET.parse(file)
        self.assertEqual(root.find(".//format").get("width"), "3840")
        self.assertEqual(len(root.findall(".//asset")), 2)
        self.assertIn("%20", root.find(".//media-rep").get("src"))
        cuts = root.findall(".//asset-clip")
        self.assertEqual([c.get("offset") for c in cuts], ["0s", "3/5s", "6/5s"])
        self.assertEqual(cuts[1].get("start"), "1/5s")
        self.assertEqual(cuts[1].find("adjust-conform").get("type"), "fill")
        rows = read(file.with_name("handoff.json"))["shots"]
        self.assertEqual(rows[-1]["record"], [30, 45])
        self.assertEqual(
            set(rows[1]["luts"].values()),
            {x.name for x in (file.parent / "LUTs").glob("*.cube")},
        )
        self.assertEqual(len(set(rows[1]["luts"].values())), 2)
        self.assertEqual(read(self.timeline), tl)
        self.assertEqual(state(self.p), before)

    def test_still_video_and_safety(self):
        self.chart()
        before = digest(self.timeline)
        image = self.cli("analyze", self.ref)
        self.assertIn("中间调偏暖", image["style"])
        self.assertNotIn("trial", image)
        video = self.p / "references/test.mp4"
        ff(self.p, "-f", "lavfi", "-i", CHART, "-pix_fmt", "yuv420p", video)
        self.assertIn("confirm-sdr", self.cli("analyze", video, fail=True))
        args = ("analyze", video, "--confirm-sdr")
        result = self.cli(*args, "--start", ".2", "--end", "1.2")
        profile = read((self.p / result["review"]).with_name("reference.json"))
        self.assertEqual(profile["valid_frames"], 7)
        self.assertTrue(all(0.2 < t < 1.2 for t in profile["sample_seconds"]))
        self.assertIn("超出", self.cli(*args, "--end", "30", fail=True))
        self.cli("analyze", self.ref, "--start", "1", fail=True)
        self.assertEqual(before, digest(self.timeline))

    def test_real_hdr_tag_cannot_be_overridden(self):
        hdr = self.p / "references/HDR.mov"
        ff(
            self.p,
            "-f",
            "lavfi",
            "-i",
            CHART,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-color_trc",
            "smpte2084",
            "-color_primaries",
            "bt2020",
            "-colorspace",
            "bt2020nc",
            hdr,
        )
        self.assertIn("HDR", self.cli("analyze", hdr, "--confirm-sdr", fail=True))
        for tr in ("arib-std-b67", "log100", "log316"):
            with self.assertRaises(ValueError):
                grading.sdr(tr, None, None)
        self.assertIsNone(grading.measure(bytes([0, 0, 0]) * 500))

    def test_bounds_and_gamut(self):
        a = {"tone": [0.2, 0.5, 0.8], "red": [0.03] * 3, "blue": [0] * 3, "sat": 0.18}
        b = {"tone": [0, 1, 1], "red": [-0.5] * 3, "blue": [0.6] * 3, "sat": 0.8}
        self.assertEqual(grading.fit(a, b, 0), grading.NEUTRAL)
        transform = grading.fit(a, b, 1)
        for rgb in [(0, 0, 0), (1, 1, 1)]:
            for v, w in zip(grading.transform(rgb, transform), rgb):
                self.assertAlmostEqual(v, w)
        for rgb in [(1, 0, 0.7), (0, 0.1, 0.8), (0.8, 0.9, 0)]:
            self.assertTrue(all(0 <= k <= 1 for k in grading.transform(rgb, transform)))
        with self.assertRaises(ValueError):
            grading.validate(
                {"version": 1, "match": transform, "look": {**transform, "sat": 2}}
            )

    def test_match_style_approval_rollback_and_timing(self):
        self.scene()
        p = self.p
        for stage in ("brief", "select", "edit"):
            decision(p, stage, "合成测试")
        original = p / render(p, "rough")["review"]
        before = read(self.timeline)
        receipts = state(p)
        result = self.cli(
            "preview", self.ref, "--confirm-sdr", "--camera", "1", "--camera", "2"
        )
        trial = result["trial"]
        folder = (p / result["review"]).parent
        self.assertEqual(state(p), receipts)
        self.assertEqual(read(self.timeline), before)
        self.assertEqual(current(p, state(p)), "rough")
        self.assertNotIn(
            "__COLOR__", (folder / "index.html").read_text(encoding="utf8")
        )

        def sample(n, view):
            raw = decode(
                folder / f"shot-{n}.mp4",
                "-vf",
                f"crop=iw/3:ih:iw/3*{view}:0,scale=120:72:in_color_matrix=bt709",
                "-frames:v",
                "1",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
            )
            return grading.measure(raw)

        a, b, m, l = sample(1, 0), sample(2, 0), sample(2, 1), sample(2, 2)
        self.assertLess(
            abs(m["tone"][1] - a["tone"][1]), abs(b["tone"][1] - a["tone"][1]) * 0.6
        )
        self.assertGreater(l["red"][1], m["red"][1] + 0.01)
        applied = self.cli("apply", trial, "--stage", "match")
        self.assertEqual(applied["changed"], 1)
        self.assertEqual(read(self.timeline)["shots"][0], before["shots"][0])
        self.assertEqual(current(p, state(p)), "edit")
        self.assertEqual(read(p / applied["backup"] / "timeline.json"), before)
        self.assertEqual(
            read(self.timeline)["shots"][1]["color"]["look"], grading.NEUTRAL
        )
        self.cli("apply", trial, "--stage", "look")
        after = read(self.timeline)
        self.assertEqual(after["shots"][2], before["shots"][2])
        self.assertEqual(self.cli("apply", trial, "--stage", "look"), {"changed": 0})
        self.ref.rename(self.ref.with_suffix(".offline"))
        decision(p, "edit", "仅合成测试")
        new = p / render(p, "rough")["review"]

        def audio(page):
            return decode(page.with_name("film.mp4"), "-vn", "-f", "s16le")

        self.assertEqual(audio(original), audio(new))
        self.assertEqual(
            probe(p, new.with_name("film.mp4"))["streams"][0]["nb_frames"], "45"
        )
        decision(p, "rough", "合成测试")
        write(p / "edit/subtitles.srt", "1\n00:00:00,200 --> 00:00:01,200\nA\n")
        render(p, "screen")
        decision(p, "screen", "合成测试")
        master = (p / render(p, "final")["review"]).with_name("film.mp4")
        output = probe(p, master)["streams"][0]
        self.assertEqual(
            (output["width"], output["height"], output["nb_frames"]), (1920, 1080, "45")
        )
        for key in ("color_space", "color_primaries", "color_transfer"):
            self.assertEqual(output.get(key), "bt709")
        self.cli("restore", trial)
        self.assertEqual(read(self.timeline), before)
        before["shots"][1]["in"] = 0.1
        write(self.timeline, before)
        self.assertIn(
            "重新预览", self.cli("apply", trial, "--stage", "look", fail=True)
        )
        self.assertEqual(read(self.timeline), before)

    def test_bad_selection_and_shared_camera(self):
        self.scene()
        args = ("preview", self.ref, "--confirm-sdr")
        for groups in [
            ("--camera", "0"),
            ("--camera", "1", "--camera", "1"),
            ("--camera", "4"),
            ("--camera", "1", "--strength", "2"),
        ]:
            self.cli(*args, *groups, fail=True)
        result = self.cli(*args, "--camera", "2", "--camera", "1", "3")
        variants = read((self.p / result["review"]).with_name("trial.json"))["variants"]
        self.assertEqual(variants["1"]["match"], variants["3"]["match"])
        self.assertEqual(variants["1"]["look"]["look"], variants["2"]["look"]["look"])
        self.assertNotEqual(variants["1"]["match"]["match"], grading.NEUTRAL)
