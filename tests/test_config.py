"""Settings, receipt compatibility, and FFmpeg output geometry."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from filmcut import captions, config
from filmcut.core import (
    configure,
    current,
    decision,
    ff,
    init,
    probe,
    read,
    state,
    status,
    write,
)
from filmcut.edit import plan
from filmcut.media import scan
from filmcut.render import render, segment


class ConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.p = self.root / "试剪 project"

    def cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-m", "filmcut", str(self.p), *args],
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_defaults_and_reference_cover_every_setting(self):
        library = config.load(config.LIBRARY)
        fields = set().union(*config.GROUPS.values())
        self.assertEqual(set(library["defaults"]), fields)
        config.validate({**library["defaults"], "preset": "base"})
        reference = (config.LIBRARY.parent / "docs/config.md").read_text(
            encoding="utf8"
        )
        documented = {
            line.split("`")[1]
            for line in reference.splitlines()
            if line.startswith("| `")
        }
        self.assertEqual(documented, fields)

    def test_template_and_isolation(self):
        self.assertEqual(
            config.template()["preset"], config.load(config.LIBRARY)["default_preset"]
        )
        for key in config.load(config.LIBRARY)["presets"]:
            cfg = config.template(key)
            self.assertEqual(cfg["preset"], key)
        init(self.p, "")
        saved = config.project(self.p)
        with patch.object(config, "LIBRARY", self.root / "missing.json"):
            self.assertEqual(config.project(self.p), saved)
        (self.p / "config.json").unlink()
        with self.assertRaisesRegex(ValueError, "缺失"):
            config.project(self.p)

    def test_cli_overrides(self):
        custom = self.root / "自定义.json"
        write(custom, {"target_seconds": 47, "duck_db": -9, "shot_seconds": [2, 8]})
        self.cli(
            "init",
            "--config",
            str(custom),
            "--preset",
            "portrait",
            "--duration",
            "1.5m",
        )
        c = config.project(self.p)
        self.assertEqual(
            (c["aspect_ratio"], c["target_seconds"], c["duck_db"]), ("9:16", 90, -9)
        )
        self.cli("config", "--aspect", "1:1", "--dry-run")
        self.assertEqual(config.project(self.p), c)
        self.cli("config", "--style", "夏天，等一班车", "--aspect", "1:1")
        self.assertEqual(
            config.project(self.p),
            {**c, "style": "夏天，等一班车", "aspect_ratio": "1:1"},
        )
        self.assertEqual(
            read(next((self.p / "history").glob("*/config-before.json"))), c
        )
        self.cli("config", "--full-preset", "essay")
        self.assertEqual(config.project(self.p), config.template("essay"))
        self.cli("config", "--config", "examples/quiet.json")
        self.assertEqual(
            config.project(self.p),
            {**config.template("essay"), **read(Path("examples/quiet.json"))},
        )

    def test_personal_settings_survive_new_style(self):
        self.cli(
            "init",
            "--config",
            "examples/music-first.json",
            "--track",
            "A",
            "--duration",
            "75",
            "--aspect",
            "9:16",
        )
        before = config.project(self.p)
        self.cli("config", "--preset", "essay")
        after = config.project(self.p)
        self.assertEqual(after["style"], config.template("essay")["style"])
        for k in (
            *config.EXTENSIONS,
            "target_seconds",
            "aspect_ratio",
            "duck_db",
            "fps",
        ):
            self.assertEqual(before[k], after[k])
        self.cli("config", "--full-preset", "essay", "--dry-run")
        self.assertEqual(after, config.project(self.p))
        self.cli("config", "--full-preset", "essay")
        self.assertEqual(config.project(self.p), config.template("essay"))

    def test_reject_invalid_before_writing(self):
        custom = self.root / "bad.json"
        for cfg in (
            {"shot_seconds": [8, 1]},
            {"fpz": 30},
            {"target_seconds": False},
            {"subtitle_size": -3},
            {"aspect_ratio": "0:0"},
            {"style": ""},
        ):
            write(custom, cfg)
            self.cli("init", "--config", str(custom), ok=False)
            self.assertFalse(self.p.exists())
        self.cli("init", "--preset", "none", ok=False)
        self.cli("init", "--duration", "nan", ok=False)
        self.assertFalse(self.p.exists())

    def test_legacy(self):
        p = self.p
        p.mkdir()
        write(p / "brief.md", "旧片")
        write(p / "state.json", {"approvals": {}, "renders": {}})
        write(p / "edit/timeline.json", {"fps": 24})
        decision(p, "brief", "旧版")
        self.assertEqual(current(p, state(p)), "select")
        self.assertFalse((p / "config.json").exists())
        self.cli("config", "--duration", "2m")
        self.assertEqual(config.project(p)["fps"], 24)
        self.assertEqual(current(p, state(p)), "brief")

    def test_portrait_pipeline(self):
        p = self.p
        cfg = {
            **config.template("portrait"),
            "fps": 24,
            "framing": "crop",
            "subtitle_size": 64,
            "pacing": "等一句话说完 </script>",
        }
        cfg["music_sources"]["prompt"] = "仅本地曲库提示"
        init(p, "仅导演可见的故事", cfg)
        write(p / "project.md", "仅本地看片笔记")
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=320x180:r=24:d=1",
            "-c:v",
            "libx264",
            p / "raw/a.mp4",
        )
        scan(p, [], False)
        data = read(p / "edit/catalog.json")
        key = next(iter(data))
        shot = {"id": key, "in": 0, "dur": 1, "why": "构图测试"}
        write(p / "edit/timeline.json", {"shots": [shot]})
        write(p / "edit/subtitles.srt", "1\n00:00:00,060 --> 00:00:00,980\n晴\n")
        for stage in ("brief", "select", "edit"):
            decision(p, stage, "test")
        checks = (p / "edit/checks.md").read_text(encoding="utf8")
        self.assertIn("59.000", checks)
        self.assertIn("1/1", checks)
        for stage in ("rough", "screen", "final"):
            render(p, stage)
            folder = (p / state(p)["renders"][stage]["file"]).parent
            v = read(folder / "probe.json")["streams"][0]
            self.assertEqual(
                (v["width"], v["height"]),
                (1080, 1920) if stage == "final" else (540, 960),
            )
            self.assertEqual(v["nb_frames"], "24")
            self.assertEqual(read(folder / "config.json"), cfg)
            page = (folder / "review.html").read_text(encoding="utf8")
            self.assertIn("竖屏人物短片", page)
            clean = folder / "placement.mp4"
            self.assertEqual(clean.is_file(), stage == "screen")
            if stage == "screen":
                streams = probe(p, clean)["streams"]
                self.assertEqual([s["codec_type"] for s in streams], ["video"])
                self.assertEqual(streams[0]["nb_frames"], "24")
                before = state(p)
                path = self.root / "notes.json"
                note = {
                    "at": 0.5,
                    "text": "移动对白",
                    "caption": {"role": "dialogue", "shift": [2, -14.25]},
                }
                write(path, {"version": folder.name, "notes": [note]})
                feedback = status(p, path)["feedback"]
                self.assertEqual(
                    feedback["caption_styles"], {"dialogue": {"shift": [2, -14.25]}}
                )
                for direction in captions.DIRECTIONS:
                    edited = {**note["caption"], "direction": direction}
                    write(
                        path,
                        {
                            "version": folder.name,
                            "notes": [{**note, "caption": edited}],
                        },
                    )
                    patch = status(p, path)["feedback"]["caption_styles"]
                    self.assertEqual(
                        patch,
                        {"dialogue": {"shift": [2, -14.25], "direction": direction}},
                    )
                self.assertEqual(state(p), before)
                self.assertEqual(config.project(p), cfg)
                for changes in [
                    {"font": "LXGW WenKai", "size": 16, "color": "#efBC01"},
                    {"shift": [0, 1], "size": 120, "direction": "vertical"},
                    {"color": "#000000"},
                ]:
                    caption = {"role": "dialogue", **changes}
                    write(
                        path,
                        {
                            "version": folder.name,
                            "notes": [{**note, "caption": caption}],
                        },
                    )
                    self.assertEqual(
                        status(p, path)["feedback"]["caption_styles"],
                        {"dialogue": changes},
                    )
                self.assertEqual(state(p), before)
                self.assertEqual(config.project(p), cfg)
                write(path, {"version": "older", "notes": [note]})
                self.assertNotIn("caption_styles", status(p, path)["feedback"])
                for rows in (
                    *[
                        [{**note, "caption": {"role": "dialogue", **invalid}}]
                        for invalid in (
                            {},
                            {"font": "x\n[Events]"},
                            {"size": None},
                            {"size": 121},
                            {"size": True},
                            {"color": "#AAA"},
                            {"font_ko": "A"},
                            {"color": "#12345Z"},
                            {"offset_ms": 1},
                        )
                    ],
                    [{**note, "caption": {**edited, "direction": "rotate"}}],
                    [note, note],
                    [{**note, "at": 0}],
                    [{**note, "caption": {"role": "narration", "shift": [1, 1]}}],
                    [{**note, "caption": {"role": "dialogue", "shift": [False, 2]}}],
                ):
                    write(path, {"version": folder.name, "notes": rows})
                    with self.assertRaises(ValueError):
                        status(p, path)
            self.assertIn(r"等一句话说完 \u003c/script>", page)
            for private in ("仅本地曲库提示", "仅导演可见的故事", "仅本地看片笔记"):
                self.assertNotIn(private, page)
            if stage != "rough":
                ass = (folder / "captions.ass").read_text(encoding="utf8")
                self.assertIn("PlayResY: 1920", ass)
                self.assertIn("SC,64,", ass)
            if stage != "final":
                decision(p, stage, "test")
        for field, value, stage in [
            ("subtitle_size", 54, "screen"),
            ("aspect_ratio", "4:3", "edit"),
            ("target_seconds", 33, "brief"),
        ]:
            configure(p, {**cfg, field: value})
            self.assertEqual(current(p, state(p)), stage)
            with self.assertRaises(ValueError):
                render(p, "final")
        configure(p, cfg)
        self.assertEqual(current(p, state(p)), "final")
        write(p / "edit/timeline.json", {"fps": 30, "shots": [shot]})
        with self.assertRaisesRegex(ValueError, "不一致"):
            plan(p)

    def test_caption_shift_and_individual_review_layers(self):
        p = self.p
        cfg = config.merge(
            config.template(), {"caption_styles": {"dialogue": {"shift": [2, -10]}}}
        )
        init(p, "", cfg)
        events = {"dialogue": [(0, 1, "A"), (1, 2, "BB")], "narration": [(0, 2, "A")]}
        layers = captions.check_fonts(p, cfg, events, layers=True)
        self.assertEqual(len({s["png"] for s in layers}), 3)
        self.assertEqual(layers[1]["direction"], "horizontal")
        self.assertNotEqual(layers[1]["alternate"], layers[1]["png"])
        self.assertEqual(layers[0]["shift"], [2, -10])
        self.assertEqual(layers[-1]["shift"], [0, 0])
        self.assertEqual(layers[0]["size"], cfg["subtitle_size"])
        self.assertEqual(layers[0]["color"], captions.BASE["color"])
        self.assertNotIn("text", layers[0])
        self.assertEqual(
            [o["patch"] for o in layers[0]["options"]],
            [o["patch"] for o in layers[1]["options"]],
        )
        for choice in layers[1]["options"]:
            self.assertTrue(choice["alternate"] and choice["png"])
        captions.write_ass(p, cfg, events)
        ass = (p / "captions.ass").read_text(encoding="utf8")
        self.assertEqual(ass.count(r"\pos(998.40,892.00)"), 2)
        self.assertIn(captions.ass_color(captions.BASE["color"]), ass)
        for shift in ([0, 101], [1], ["1", 2], True):
            with self.assertRaises(ValueError):
                captions.styles(
                    config.merge(cfg, {"caption_styles": {"lyrics": {"shift": shift}}})
                )

    def test_review_font_choices_guard_scripts_and_substitution(self):
        layout = captions.styles(config.template())
        faces = list(captions.review_faces("lyrics", layout["lyrics"], "한글. ភ្នំ!"))
        self.assertEqual(
            faces[0], {"font_km": "Noto Sans Khmer", "font_ko": "Noto Sans CJK SC"}
        )
        self.assertIn({"font_km": "Freehand", "font_ko": "Nanum Pen"}, faces)
        log = "fontselect: (LXGW WenKai, 400, 0) -> file.ttf, 0, LXGWWenKai-Regular"
        self.assertTrue(captions.face_matches(log, {"font": "LXGW WenKai"}))
        self.assertFalse(
            captions.face_matches(
                log.replace("LXGWWenKai-Regular", "NotoSans-Regular"),
                {"font": "LXGW WenKai"},
            )
        )
        self.assertFalse(captions.face_matches(log, faces[-1]))
        init(self.p, "", config.template())
        with patch("filmcut.captions.face_matches", return_value=False):
            layers = captions.check_fonts(
                self.p, config.template(), {"lyrics_zh": [(0, 1, "A")]}, layers=True
            )
        self.assertEqual(
            (layers[0]["role"], layers[0]["ink"]), ("lyrics", "translation")
        )
        self.assertEqual(layers[0]["options"], [])
        self.assertEqual(layers[0]["size"], layout["translation"]["size"])

    def test_all_proxy_ratios_and_per_shot_framing(self):
        p = self.p
        init(p, "")
        src = p / "raw/test.mp4"
        ff(p, "-f", "lavfi", "-i", "color=c=red:s=320x180:r=25:d=0.4", src)
        shot = {"id": "x", "in": 0, "dur": 0.4}
        for i, ratio in enumerate(config.SIZES):
            w, h = config.size({"aspect_ratio": ratio}, False)
            self.assertTrue(w % 2 == h % 2 == 0)
            x, y = map(float, ratio.split(":"))
            self.assertAlmostEqual(w / h, x / y)
            dst = p / f"{i}.mov"
            segment(
                p,
                dst,
                shot,
                {"x": {"path": src, "audio": False}},
                25,
                w,
                h,
                False,
                "pad",
            )
            from filmcut.core import probe

            v = probe(p, dst)["streams"][0]
            self.assertEqual((v["width"], v["height"]), (w, h))
        for mode in ("pad", "crop"):
            dst = p / f"{mode}.mov"
            segment(
                p,
                dst,
                {**shot, "framing": mode},
                {"x": {"path": src, "audio": False}},
                25,
                540,
                960,
                False,
                "pad",
            )
            pixel = subprocess.check_output(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-i",
                    str(dst),
                    "-vf",
                    "crop=2:2:0:0",
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            self.assertEqual(pixel[0] > 200, mode == "crop")
