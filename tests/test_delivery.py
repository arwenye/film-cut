"""End-to-end SDR, PQ and HLG exports from synthetic, known signal values."""

import json
import subprocess
import sys
import tempfile
import unittest
from array import array
from pathlib import Path

from filmcut import config, delivery
from filmcut.core import decision, digest, ff, init, probe, read, state, status, write
from filmcut.edit import plan
from filmcut.joins import CUT
from filmcut.media import scan
from filmcut.render import render


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "混剪 '01"
        init(self.p, "画质测试")

    def cli(self, *args, fail=False):
        result = subprocess.run(
            [sys.executable, "-m", "filmcut", self.p, "render", *args],
            capture_output=True,
            check=False,
            encoding="utf8",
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

    def media(self, curve):
        p = self.p
        for i, tr in enumerate((curve, "bt709")):
            hdr = tr in delivery.CURVES
            prim, matrix = ("bt2020", "bt2020nc") if hdr else ("bt709", "bt709")
            image = (
                "nullsrc=s=960x540:r=25:d=1,format=yuv420p10le,geq=lum='64+800*X/W':cb=512:cr=512"
                if hdr
                else "color=white:s=960x540:r=25:d=1,format=yuv420p10le"
            )
            ff(
                p,
                "-f",
                "lavfi",
                "-i",
                image,
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=amplitude=.01:d=1:r=48000:seed=1",
                "-c:v",
                "libx264",
                "-crf",
                0,
                "-preset",
                "ultrafast",
                "-x264-params",
                f"colorprim={prim}:transfer={tr}:colormatrix={matrix}",
                "-color_range",
                "tv",
                "-colorspace",
                matrix,
                "-color_primaries",
                prim,
                "-color_trc",
                tr,
                "-c:a",
                "pcm_s16le",
                p / f"raw/{i}.mov",
            )
        scan(p, [], True)
        self.assertEqual(len(list((p / "cache/stills").glob("*.jpg"))), 6)
        keys = list(read(p / "edit/catalog.json"))
        shots = [{"id": k, "in": 0.16, "dur": 0.32, "why": "fixture"} for k in keys]
        shots[0]["transition"] = {
            "to": [keys[1], 0.16],
            "recipe": {**CUT, "effect": "fade", "seconds": 0.16},
        }
        write(p / "edit/timeline.json", {"shots": shots})
        write(p / "edit/subtitles.srt", "1\n00:00:00,040 --> 00:00:00,580\nHello\n")
        write(p / "edit/narration.srt", "1\n00:00:00,120 --> 00:00:00,400\nA\n")

    def approve_fixture(self):
        for st in ("brief", "select", "edit", "rough", "screen"):
            if st in ("rough", "screen"):
                out = render(self.p, st)
                path = (self.p / out["review"]).with_name("film.mp4")
                v = probe(self.p, path)["streams"][0]
                self.assertEqual(
                    (v["width"], v["height"], v["pix_fmt"]), (960, 540, "yuv420p")
                )
                if st == "screen":
                    self.assertEqual(v.get("color_transfer"), "bt709")
            decision(self.p, st, "仅合成测试")

    def check_hdr(self, curve, uhd):
        p = self.p
        self.media(curve)
        original = digest(p / "raw/0.mov")
        preflight = json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "filmcut", p, "check", "--hdr"]
            )
        )
        self.assertEqual(preflight["hdr"], delivery.CURVES[curve])
        self.assertEqual(state(p)["approvals"], {})
        self.approve_fixture()
        approvals = state(p)["approvals"]
        out = self.cli("final", "--hdr", *(["--4k"] if uhd else []))
        file = p / out["file"]
        v, a, *subs = probe(p, file)["streams"]
        w, h = (3840, 2160) if uhd else (1920, 1080)
        self.assertEqual((v["width"], v["height"], v["nb_frames"]), (w, h, "16"))
        self.assertEqual(
            (v["color_transfer"], v["color_space"], v["color_primaries"]),
            (curve, "bt2020nc", "bt2020"),
        )
        self.assertEqual(
            (v["codec_name"], v["profile"], v["pix_fmt"]),
            ("hevc", "Main 10", "yuv420p10le"),
        )
        self.assertAlmostEqual(float(a["duration"]), 0.64, places=3)
        self.assertEqual([s["codec_name"] for s in subs], ["mov_text", "mov_text"])
        # Decode all frames. A mere retag or an 8-bit intermediate should fail.
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-i",
                file,
                "-vf",
                "crop=iw:2:0:ih/2",
                "-pix_fmt",
                "yuv420p10le",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        codes = array("H", raw)
        self.assertEqual(len(codes), 16 * 3 * w)
        self.assertGreater(len(set(codes[:w])), 400)
        self.assertAlmostEqual(codes[w // 2], 464, delta=9)
        self.assertAlmostEqual(
            codes[-3 * w + w // 2], 573 if curve == "smpte2084" else 721, delta=10
        )
        self.assertEqual(status(p)["delivery"], out["delivery"])
        self.assertEqual(digest(p / "raw/0.mov"), original)
        self.assertEqual(state(p)["approvals"], approvals)
        self.assertTrue(file.with_name("captions.ass").exists())
        write(file.with_name("narration.srt"), "edited")
        self.assertEqual(status(p)["state"], "stale")
        return file

    def test_pq_and_sdr_4k(self):
        hdr = self.check_hdr("smpte2084", True)
        first = digest(hdr)
        out = self.cli("final", "--4k")
        v, _ = probe(self.p, self.p / out["file"])["streams"]
        self.assertEqual(
            (v["width"], v["height"], v["codec_name"], v["color_transfer"]),
            (3840, 2160, "h264", "bt709"),
        )
        self.assertEqual(v["nb_frames"], "16")
        self.assertIn("放大", (self.p / out["report"]).read_text(encoding="utf8"))
        self.assertEqual(digest(hdr), first)

    def test_hlg(self):
        self.check_hdr("arib-std-b67", False)

    def test_unsafe_inputs_and_presets(self):
        for ratio, size in zip(
            config.SIZES,
            [
                (3840, 2160),
                (2160, 3840),
                (2160, 2160),
                (2160, 2700),
                (2880, 2160),
                (3840, 1606),
            ],
        ):
            self.assertEqual(config.size({"aspect_ratio": ratio}, uhd=True), size)
        for flag in ("--4k", "--hdr"):
            self.assertIn("final", self.cli("screen", flag, fail=True))
        self.assertIn("brief", self.cli("final", "--hdr", fail=True))
        src = {
            "transfer": "smpte2084",
            "primaries": "bt2020",
            "space": "bt2020nc",
            "range": "tv",
            "pix_fmt": "yuv420p10le",
        }
        for change in (
            {"pix_fmt": "yuv420p"},
            {"dolby": True},
            {"space": "bt709"},
            {"primaries": None},
            {"range": None},
            {"transfer": "log100"},
        ):
            with self.assertRaises(ValueError):
                delivery.signal({**src, **change})
        shots = [{"id": "a"}, {"id": "b"}]
        for second in (
            {**src, "transfer": "arib-std-b67"},
            {},
        ):
            with self.assertRaises(ValueError):
                delivery.choose(self.p, shots, {"a": src, "b": second}, True)
        with self.assertRaisesRegex(ValueError, "纯 SDR"):
            delivery.choose(self.p, shots, {"a": {}, "b": {}}, True)

    def test_sdr_grade_cannot_touch_hdr(self):
        self.media("smpte2084")
        tl = read(self.p / "edit/timeline.json")
        tl["shots"][0]["grade"] = {"brightness": 0.1}
        with self.assertRaisesRegex(ValueError, "SDR 调色"):
            plan(self.p, trial=tl)
