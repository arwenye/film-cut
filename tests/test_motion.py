"""Optional graphics, isolated from the original picture, captions and reviews."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from filmcut import config, motion, motion_trial
from filmcut.core import decision, ff, init, probe, read, state, status, write
from filmcut.joins import CUT
from filmcut.media import scan
from filmcut.render import render

TITLE = {"kind": "title", "title": "等风的人", "at": 0.2, "dur": 1.2}


class Motion(unittest.TestCase):
    def test_zine_recipe_and_window(self):
        spec = config.load(motion.ENGINE.parent / "examples/zine.json")
        for fps in (24, 25, 30, 50, 60):
            cards = motion.normalize(spec, fps, 11)
            self.assertEqual([c["layout"] for c in cards], list(motion.LAYOUTS))
        stills = motion.normalize(spec, 1, 6, poster=True)
        self.assertEqual([c["start"] for c in stills], list(range(6)))
        for k in motion.LAYOUTS:
            for w, h in config.SIZES.values():
                for ratio in (None, 16 / 9, 9 / 16, 1):
                    x, y, a, b = motion.window(k, w, h, ratio)
                    self.assertTrue(0 <= x < x + a <= w and 0 <= y < y + b <= h)
                    if ratio:
                        self.assertAlmostEqual(a / b, ratio, delta=0.015)
        c = {"layout": "line", **TITLE}
        for change in [
            {"kind": "person"},
            {"layout": "url(x)"},
            {"position": "左上"},
            {"window": [0, 0, 1, 1]},
            {"still": True},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                motion.normalize({"cards": [{**c, **change}]}, 25, 2)
        with self.assertRaisesRegex(ValueError, "layout"):
            motion.normalize({"cards": [TITLE]}, 1, 1, poster=True)
        notes = list(
            motion.warnings(
                cards, 60, {"dialogue": [(0, 1, "对白")]}, config.template()
            )
        )
        self.assertTrue(any("dialogue" in n for n in notes))

    def test_poster_source_guard(self):
        p = self.p
        f = p / "raw/clip.mp4"
        ff(p, "-f", "lavfi", "-i", "color=s=64x64:d=1", f)
        scan(p, [], False)
        key = next(iter(read(p / "edit/catalog.json")))
        for k, at in [(key, 1), (key, -1), ("unknown", 0)]:
            with self.assertRaises(ValueError):
                motion_trial.poster(p, k, {}, at)
        with self.assertRaisesRegex(ValueError, "1–6"):
            motion_trial.poster(p, key, {"cards": [{}] * 7}, 0)
        f.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "重新 scan"):
            motion_trial.poster(p, key, {}, 0)

    @unittest.skipUnless(
        shutil.which("node")
        and (motion.ENGINE / "node_modules/@remotion/renderer").exists(),
        "optional Remotion dependencies",
    )
    def test_poster_from_photo_before_rough_cut(self):
        p = self.p
        f = p / "raw/相片.png"
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=red:s=320x180",
            "-frames:v",
            1,
            "-threads",
            1,
            f,
        )
        scan(p, [], False)
        key = next(iter(read(p / "edit/catalog.json")))
        before, source = state(p), f.read_bytes()
        draft = p / "edit/poster.json"
        write(draft, {"cards": [{"layout": "minimal", "title": "码头"}]})
        with self.assertRaisesRegex(ValueError, "照片"):
            motion_trial.poster(p, key, read(draft), 1)
        raw = subprocess.check_output(
            [sys.executable, "-m", "filmcut", p, "motion", "poster", key, draft]
        )
        self.assertEqual(len(raw.splitlines()), 1)
        poster = p / json.loads(raw)["posters"][0]
        self.assertEqual(state(p), before)
        self.assertEqual(f.read_bytes(), source)
        self.assertFalse((p / motion.TRACK).exists())
        self.assertEqual(list(poster.parent.iterdir()), [poster])
        rgb = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                poster,
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ]
        )
        self.assertEqual(len(rgb), 1920 * 1080 * 3)
        self.assertGreater(min(rgb[:3]), 190)
        center = (540 * 1920 + 745) * 3
        self.assertGreater(rgb[center], 220)
        self.assertLess(rgb[center + 1], 35)

    def test_timing_styles_and_warnings(self):
        spec = config.load(motion.ENGINE.parent / "examples/motion.json")
        for fps in (24, 25, 30, 50, 60):
            cards = motion.normalize(spec, fps, 22)
            self.assertEqual({c["kind"] for c in cards}, set(motion.ANCHORS))
            self.assertEqual(cards[-1]["start"], round(17.6 * fps))
        spec = {
            "scale": 0.8,
            "theme": "journal",
            "cards": [{**TITLE, "position": "右下", "scale": 1.1}],
        }
        cards = motion.normalize(spec, 25, 1.4)
        self.assertEqual(cards[0]["anchor"], 3)
        self.assertEqual(cards[0]["scale"], 1.1)
        self.assertEqual(list(motion.layers(cards, 0, 18)), [(5, 5, 13)])
        self.assertEqual(list(motion.layers(cards, 18, 18)), [(18, 0, 17)])
        self.assertEqual(list(motion.layers(cards, 35, 22)), [])
        notes = list(
            motion.warnings(
                cards, 25, {"dialogue": [(0, 0.8, "片名")]}, config.template()
            )
        )
        self.assertIn("遮挡", notes[-1])

    def test_reject_bad_recipes(self):
        for change in [
            {"at": -1},
            {"at": 1.5},
            {"dur": 0.5},
            {"dur": True},
            {"title": "  "},
            {"kind": "stat", "value": 1.25},
            {"position": "画外"},
            {"accent": "url(x)"},
            {"font": "font();"},
            {"title": "a\nb"},
            {"scale": float("nan")},
            {"color": "#123"},
            {"speed": 0},
            {"subb": "extra"},
            {"file": "draft.js"},
            {"theme": "x"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                motion.normalize({"cards": [{**TITLE, **change}]}, 25, 2)
        with self.assertRaisesRegex(ValueError, "重叠"):
            motion.normalize({"cards": [TITLE, TITLE]}, 25, 3)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name) / "包装 '试片"
        init(self.p, "合成素材")

    def test_overlay_10_bit_white_and_timing(self):
        # Decode luma. The HDR plate should keep its original codes outside the title.
        p = self.p
        folder = p / "cache"
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "nullsrc=s=128x72:r=25:d=0.08,format=gbrap,geq=r=255:g=255:b=255:a='if(lt(X,64),0,255)'",
            "-threads",
            1,
            "-start_number",
            5,
            folder / "%d.png",
        )
        for curve, white in [("smpte2084", 573), ("arib-std-b67", 721)]:
            args = [
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "nullsrc=s=128x72:r=25:d=0.2,format=yuv420p10le,geq=lum=267:cb=512:cr=512",
                ]
            ]
            graph = []
            stream = motion.overlay(args, graph, "0:v", [(5, 2, 2)], "cache", 25, curve)
            out = p / (curve + ".raw")
            ff(
                p,
                *(x for group in args for x in group),
                "-filter_complex",
                ";".join(graph),
                "-map",
                f"[{stream}]",
                "-pix_fmt",
                "yuv420p10le",
                "-f",
                "rawvideo",
                out,
                cwd=p,
            )
            raw = memoryview(out.read_bytes()).cast("H")
            self.assertEqual(len(raw), 5 * 128 * 72 * 3 // 2)
            for n in range(5):
                pos = n * 128 * 72 * 3 // 2
                self.assertAlmostEqual(raw[pos + 12], 267, delta=1)
                self.assertAlmostEqual(
                    raw[pos + 104], white if n in (2, 3) else 267, delta=4
                )

    @unittest.skipUnless(
        shutil.which("node")
        and (motion.ENGINE / "node_modules/@remotion/renderer").exists(),
        "optional Remotion dependencies",
    )
    def test_preview_apply_cross_cut_restore(self):
        p = self.p

        def cli(*args):
            result = subprocess.run(
                [sys.executable, "-m", "filmcut", p, "motion", *args],
                check=False,
                capture_output=True,
                encoding="utf8",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(result.stdout.splitlines()), 1)
            return json.loads(result.stdout)

        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=0x161e26:s=640x360:d=4:r=25",
            "-c:v",
            "libx264",
            p / "raw/a.mp4",
        )
        scan(p, [], False)
        key = next(iter(read(p / "edit/catalog.json")))
        shots = [{"id": key, "in": t, "dur": 1, "why": "合成"} for t in (0.4, 1.4, 2.4)]
        shots[0]["transition"] = {
            "to": [key, 1.4],
            "recipe": {**CUT, "effect": "fade", "seconds": 0.24},
        }
        write(p / "edit/timeline.json", {"shots": shots})
        write(p / "edit/subtitles.srt", "1\n00:00:00,040 --> 00:00:02,800\nHello\n")
        for stage in ("brief", "select", "edit", "rough", "screen"):
            if stage in ("rough", "screen"):
                render(p, stage)
            decision(p, stage, "仅合成测试")
        spec = {
            "cards": [
                {**TITLE, "title": "</script>风"},
                {**TITLE, "at": 1.68, "kind": "person"},
            ]
        }
        draft = p / "edit/draft.json"
        write(draft, spec)
        before = state(p)
        trial = cli("preview", draft)
        page = p / trial["review"]
        self.assertNotIn("</script>风", page.read_text(encoding="utf8"))
        self.assertEqual(state(p), before)
        self.assertFalse((p / motion.TRACK).exists())
        self.assertEqual(
            probe(p, page.with_name("1b.mp4"))["streams"][0]["nb_frames"], "30"
        )
        tid = trial["trial"]
        self.assertTrue(cli("apply", tid)["changed"])
        self.assertFalse(cli("apply", tid)["changed"])
        self.assertEqual(status(p)["stage"], "screen")
        self.assertEqual(status(p)["state"], "stale")
        self.assertEqual(read(p / motion.TRACK), spec)
        with self.assertRaises(ValueError):
            decision(p, "screen", "旧审片不得通过")
        output = p / render(p, "screen")["review"]
        movie = output.with_name("film.mp4")
        self.assertEqual(probe(p, movie)["streams"][0]["nb_frames"], "75")
        self.assertFalse(list(output.parent.rglob("*.png")))
        records = [
            json.loads(line)
            for line in (p / "logs/render.jsonl")
            .read_text(encoding="utf8")
            .splitlines()
        ]
        self.assertTrue(any(r.get("motion") == 60 for r in records))
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                movie,
                "-vf",
                "crop=iw:ih/2:0:ih/5",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        size = 960 * 270
        for n in [0, 24, 25, 39, 58, 74]:
            self.assertEqual(
                max(raw[n * size : (n + 1) * size]) > 150, n in (24, 25, 58)
            )
        decision(p, "screen", "仅测试")
        self.assertTrue(cli("restore", tid)["changed"])
        self.assertFalse((p / motion.TRACK).exists())
        self.assertEqual(status(p)["stage"], "screen")
        write(p / "edit/mix.md", "已改动")
        failed = subprocess.run(
            [sys.executable, "-m", "filmcut", p, "motion", "apply", tid],
            check=False,
            capture_output=True,
            encoding="utf8",
        )
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("重新预览", failed.stderr)
        self.assertFalse(failed.stdout)
