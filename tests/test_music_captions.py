"""Use only generated noise and explicit placeholder labels for subtitle fixtures."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from filmcut import captions, config
from filmcut.__main__ import main
from filmcut.core import (
    configure,
    current,
    decision,
    ff,
    files,
    init,
    read,
    stage_inputs,
    state,
    write,
)
from filmcut.edit import plan
from filmcut.library import shortlist
from filmcut.media import scan
from filmcut.render import render


def srt(text):
    return f"1\n00:00:00,800 --> 00:00:02,700\n{text}\n"


class MusicCaptions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.p = self.root / "project"
        self.edit = self.p / "edit"
        self.cfg = config.merge(
            config.template(), config.load(Path("examples/music-first.json"))
        )
        init(self.p, "test", self.cfg)

    def test_inputs_and_partial_overrides(self):
        music = self.root / "音频"
        music.mkdir()
        for sub in ["A", "B"]:
            (music / sub).mkdir()
            ff(self.p, "-f", "lavfi", "-i", "anoisesrc=d=1", music / sub / "同名.wav")
        local = self.root / "preferences.json"
        write(local, {"caption_styles": {"narration": {"outline": 3}}})
        with patch.object(
            sys,
            "argv",
            [
                "filmcut",
                str(self.p),
                "config",
                "--music-dir",
                str(music),
                "--music-prompt",
                "听现场",
                "--track",
                "同名",
                "--track",
                "A/同名.wav",
                "--track",
                "未提供",
                "--config",
                str(local),
            ],
        ):
            main()
        cfg = config.project(self.p)
        narr = captions.styles(cfg)["narration"]
        self.assertEqual((narr["outline"], narr["font"]), (3, "Noto Serif CJK SC"))
        shortlist(self.p)
        lines = (self.edit / "music-list.md").read_text(encoding="utf8")
        for word in ("同名，请指定", "未找到本地文件", "听现场", "优先"):
            self.assertIn(word, lines)
        self.assertEqual(len(read(self.edit / "music-library.json")), 2)
        self.assertFalse((self.edit / "catalog.json").exists())

    def test_import_local_lrc(self):
        p = self.p
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=5", p / "music/local.wav")
        shortlist(p)
        key = next(iter(read(self.edit / "music-library.json")))
        src = self.root / "test.lrc"
        write(
            src, "[ar:fixture]\n[offset:100]\n[00:00.30][00:03.30]测试行\n[00:01.50]\n"
        )
        captions.import_lyrics(p, key, src)
        target = captions.song_path(p, key, False)
        self.assertEqual(
            captions.subtitles(target, 5), [(0.2, 1.4, "测试行"), (3.2, 5, "测试行")]
        )
        captions.import_lyrics(p, key, src, True)
        self.assertEqual(
            target.read_bytes(), captions.song_path(p, key, True).read_bytes()
        )
        with self.assertRaises(ValueError):
            captions.lrc_rows("[00:00]A\n[00:00]B", 3)

    def test_mixed_scripts_are_local_to_lyrics_and_srt_is_plain(self):
        cfg = config.merge(self.cfg, config.load(Path("examples/caption-letters.json")))
        text = "开头 한글 ភ្នំខ្មែរ 结尾\n" + r"{\fnBad}"
        write(self.edit / "lyrics/a.srt", srt(text))
        write(self.edit / "lyrics/a.translation.srt", srt("中文翻译"))
        captions.export(
            self.p, self.root, 3, cfg, [{"id": "a", "at": 0, "in": 0, "dur": 3}]
        )
        self.assertEqual(captions.subtitles(self.root / "lyrics.srt", 3)[0][2], text)
        ass = (self.root / "captions.ass").read_text(encoding="utf8")
        self.assertIn(
            r"开头 {\fnNoto Sans CJK KR}한글{\r} {\fnNoto Sans Khmer\fsp0}ភ្នំខ្មែរ{\r} 结尾\N｛＼fnBad｝",
            ass,
        )
        self.assertIn("Style: translation,LXGW WenKai", ass)
        self.assertIn(
            r"{\fnNoto Sans Khmer\fsp0}", captions.ass_text("ខ្មែរ", captions.BASE)
        )
        self.assertEqual(captions.ass_text("한글", captions.BASE), "한글")
        for role, key, val in (
            ("base", "font_km", "X"),
            ("lyrics", "font_ko", r"a}\pos(0,0)"),
            ("lyrics", "font_km", None),
            ("lyrics", "font_en", "X"),
        ):
            with self.assertRaises(ValueError):
                captions.styles(
                    config.merge(cfg, {"caption_styles": {role: {key: val}}})
                )

    def test_font_preflight_stops_on_late_missing_glyph_and_simple_shaping(self):
        events = {"lyrics": [(0, 2, "a"), (20, 20.05, "ភ្នំ")]}
        for log, reason in (
            ("Glyph 0x1797 not found, selecting one more font", "U\\+1797"),
            ("fontselect: failed to find any fallback with glyph 0x17D2", "U\\+17D2"),
            ("Shaper: FriBidi (SIMPLE)", "HarfBuzz"),
        ):
            with (
                patch("filmcut.core.run", return_value=log),
                self.assertRaisesRegex(ValueError, reason),
            ):
                captions.check_fonts(self.p, self.cfg, events)
        with patch(
            "filmcut.core.run", return_value="Shaper: HarfBuzz (COMPLEX)"
        ) as run:
            captions.check_fonts(self.p, self.cfg, events)
            self.assertIn("color=c=0x18292b:s=320x180:r=1:d=2", run.call_args.args[1])
            self.assertFalse(run.call_args.kwargs["cwd"].exists())
            captions.check_fonts(self.p, self.cfg, {"lyrics": []})
            self.assertEqual(run.call_count, 1)

    def test_chinese_originals_share_ink_but_keep_the_source_clock_and_position(self):
        cues = [
            {"id": "cn", "in": 0, "at": 0, "dur": 3},
            {"id": "other", "in": 0, "at": 3, "dur": 3},
        ]
        write(self.edit / "music.json", {"cues": cues})
        for name, text in (
            ("cn", "中文原词"),
            ("other", "한글"),
            ("other.translation", "中文翻译"),
        ):
            write(self.edit / f"lyrics/{name}.srt", srt(text))
        with self.assertRaisesRegex(ValueError, "cn.translation"):
            captions.tracks(self.p, self.cfg, cues, 6)
        cfg = config.merge(
            self.cfg,
            {
                "caption_styles": {
                    "lyrics": {"chinese_tracks": ["cn"]},
                    "translation": {"font": "LXGW WenKai", "offset_ms": 100},
                }
            },
        )
        captions.export(self.p, self.root, 6, cfg, cues)
        self.assertEqual(
            captions.subtitles(self.root / "lyrics.srt", 6),
            [(0.8, 2.7, "中文原词"), (3.8, 5.7, "한글")],
        )
        self.assertEqual(
            captions.subtitles(self.root / "translation.srt", 6),
            [(3.9, 5.8, "中文翻译")],
        )
        self.assertFalse((self.root / "lyrics_zh.srt").exists())
        layout = captions.styles(cfg)
        self.assertEqual(layout["lyrics_zh"]["margin_y"], layout["lyrics"]["margin_y"])
        self.assertEqual(layout["lyrics_zh"]["font"], "LXGW WenKai")
        self.assertIn(
            "Style: lyrics_zh,LXGW WenKai",
            (self.root / "captions.ass").read_text(encoding="utf8"),
        )
        write(self.edit / "lyrics/cn.translation.srt", srt("不应被使用"))
        for mode in ("bilingual", "original", "translation", "off"):
            trial = {**cfg, "lyrics_mode": mode}
            events, _ = captions.tracks(self.p, trial, cues, 6)
            self.assertEqual(bool(events.get("lyrics_zh")), mode != "off")
            paths = stage_inputs(self.p, "screen", trial)
            self.assertNotIn("edit/lyrics/cn.translation.srt", paths)
            self.assertEqual("edit/lyrics/cn.srt" in paths, mode != "off")
        for bad in ("cn", [1], ["../other"]):
            with self.assertRaisesRegex(ValueError, "chinese_tracks"):
                captions.styles(
                    config.merge(
                        cfg, {"caption_styles": {"lyrics": {"chinese_tracks": bad}}}
                    )
                )

    def test_vertical_layout_is_per_role_and_preserves_the_source(self):
        text = "那天的雨，\n下到天亮。"
        write(self.edit / "subtitles.srt", srt("普通对白"))
        write(self.edit / "narration.srt", srt(text))
        cfg = config.merge(
            config.template(),
            {
                "caption_styles": {
                    "narration": {"direction": "vertical", "shift": [-5, 0]}
                }
            },
        )
        captions.export(self.p, self.root, 3, cfg, [])
        self.assertEqual(captions.subtitles(self.root / "narration.srt", 3)[0][2], text)
        ass = (self.root / "captions.ass").read_text(encoding="utf8")
        self.assertIn("普通对白", ass)
        self.assertIn(r"那\N天\N的\N雨\N，", ass)
        cols = [
            s
            for s in ass.splitlines()
            if s.startswith("Dialogue:") and ",narration," in s
        ]
        self.assertEqual(len(cols), 2)
        points = [line.split(r"\pos(")[1].split(")")[0].split(",") for line in cols]
        self.assertGreater(float(points[0][0]), float(points[1][0]))
        self.assertEqual(points[0][1], points[1][1])
        for role in captions.ROLES:
            other = config.merge(
                config.template(), {"caption_styles": {role: {"direction": "vertical"}}}
            )
            styles = captions.styles(other)
            self.assertEqual(
                [r for r in captions.ROLES if styles[r].get("direction") == "vertical"],
                [role],
            )
        for invalid in (None, True, 90, "rotate", []):
            with self.assertRaisesRegex(ValueError, "direction"):
                config.validate(
                    config.merge(
                        cfg, {"caption_styles": {"lyrics": {"direction": invalid}}}
                    )
                )

    def test_column_breaks_preserve_clusters_and_punctuation(self):
        self.assertEqual(
            list(captions.vertical_columns("甲乙丙。", 3)), [["甲", "乙"], ["丙", "。"]]
        )
        self.assertEqual(
            list(captions.vertical_columns("ភ្លៀង\n한글", 8)),
            [["ភ្លៀ", "ង"], ["한", "글"]],
        )
        self.assertEqual(
            list(captions.vertical_columns("e\u0301🌙", 1)), [["é"], ["🌙"]]
        )

    def test_styles_and_validation(self):
        for invalid in (
            {"font": "test\n[Events]"},
            {"color": "red"},
            {"bold": 1},
            {"size": 900},
            {"position": "未知"},
            {"margin_y": -1},
            {"oops": 1},
        ):
            with self.assertRaises(ValueError):
                config.validate(
                    config.merge(self.cfg, {"caption_styles": {"dialogue": invalid}})
                )
        legacy = {k: v for k, v in self.cfg.items() if k not in config.EXTENSIONS}
        write(self.p / "config.json", legacy)
        self.assertEqual(config.project(self.p)["music_priority"], "story_first")
        self.assertEqual(config.project(self.p)["lyrics_mode"], "off")

    def test_song_clock_and_conflicts(self):
        cues = [
            {"id": "a", "at": 2, "in": 1, "dur": 1},
            {"id": "a", "at": 5, "in": 0, "dur": 3},
        ]
        write(self.edit / "lyrics/a.srt", srt("原文"))
        with self.assertRaisesRegex(ValueError, "translation"):
            captions.tracks(self.p, self.cfg, cues, 8)
        write(self.edit / "lyrics/a.translation.srt", srt("译文").replace("800", "900"))
        with self.assertRaisesRegex(ValueError, "时间码"):
            captions.tracks(self.p, self.cfg, cues, 8)
        write(self.edit / "lyrics/a.translation.srt", srt("译文"))
        cfg = config.merge(
            self.cfg,
            {"caption_styles": {"translation": {"margin_y": 7, "offset_ms": 100}}},
        )
        events, notes = captions.tracks(self.p, cfg, cues, 8)
        self.assertEqual(events["lyrics"][0], (2, 3, "原文"))
        self.assertAlmostEqual(events["translation"][1][0], 5.9)
        self.assertTrue(any("检查遮挡" in n for n in notes))
        for mode, shown in [
            ("off", []),
            ("original", ["lyrics"]),
            ("translation", ["translation"]),
        ]:
            tracks, _ = captions.tracks(self.p, {**cfg, "lyrics_mode": mode}, cues, 8)
            self.assertEqual([key for key, val in tracks.items() if val], shown)

    def test_music_first_and_reapproval(self):
        p = self.p
        ff(p, "-f", "lavfi", "-i", "color=c=navy:s=320x180:r=25:d=3", p / "raw/a.mp4")
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=4:amplitude=0.1", p / "music/音频.wav")
        scan(p, [p / "raw"], False)
        shot = next(iter(read(self.edit / "catalog.json")))
        shortlist(p)
        key = next(iter(read(self.edit / "music-library.json")))
        write(
            self.edit / "timeline.json",
            {"shots": [{"id": shot, "in": 0, "dur": 3, "why": "test"}]},
        )
        for step in ("brief", "select"):
            decision(p, step, "test")
        with self.assertRaisesRegex(ValueError, "配乐优先"):
            decision(p, "edit", "test")
        cue = {
            "id": key,
            "in": 0.5,
            "at": 0,
            "dur": 3,
            "rights": "生成测试噪声",
            "db": -15,
        }
        write(self.edit / "music.json", {"cues": [cue]})
        decision(p, "edit", "test")
        render(p, "rough")
        rough = p / state(p)["renders"]["rough"]["file"]
        self.assertNotEqual(
            rough.read_bytes(), (rough.parent / "audition.mp4").read_bytes()
        )
        decision(p, "rough", "test")
        for name, text in [
            ("subtitles", "对白"),
            ("narration", "旁白"),
            ("lyrics/" + key, "原文"),
            ("lyrics/" + key + ".translation", "译文"),
        ]:
            write(self.edit / (name + ".srt"), srt(text))
        render(p, "screen")
        out = (p / state(p)["renders"]["screen"]["file"]).parent
        ass = (out / "captions.ass").read_text(encoding="utf8")
        self.assertEqual(ass.count("Dialogue: "), 4)
        self.assertIn("0:00:00.30,0:00:02.20,lyrics", ass)
        self.assertIn("Noto Serif CJK SC,46,&H00B6E3FF", ass)
        self.assertEqual(len(list(out.glob("*.srt"))), 4)
        decision(p, "screen", "test")
        # Old receipts were bound to the entire library. Don't upgrade or bypass them.
        old = state(p)
        for stage, rec in old["approvals"].items():
            rec.pop("scope")
            rec["files"] = files(p, old, stage, legacy=True)
        self.assertEqual(current(p, old), "final")
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=1", p / "music/spare.wav")
        shortlist(p)
        self.assertEqual(current(p, old), "edit")
        self.assertEqual(current(p, state(p)), "final")
        write(self.edit / "lyrics/unused.srt", srt("测试"))
        self.assertEqual(current(p, state(p)), "final")
        cfg = config.merge(
            self.cfg, {"music_sources": {"prompt": "听听候选", "playlist": ["spare"]}}
        )
        configure(p, cfg)
        self.assertEqual(current(p, state(p)), "final")
        spare = p / "music/candidates"
        spare.mkdir()
        configure(
            p, config.merge(cfg, {"music_sources": {"directory": "music/candidates"}})
        )
        shortlist(p)
        self.assertEqual(current(p, state(p)), "final")
        self.assertIn(key, read(self.edit / "music-library.json"))
        library = read(self.edit / "music-library.json")
        changed = config.merge(library, {key: {"signature": [1, 2]}})
        write(self.edit / "music-library.json", changed)
        self.assertEqual(current(p, state(p)), "edit")
        write(self.edit / "music-library.json", library)
        trans = self.edit / f"lyrics/{key}.translation.srt"
        write(trans, srt("修改译文"))
        self.assertEqual(current(p, state(p)), "screen")
        write(trans, srt("译文"))
        self.assertEqual(current(p, state(p)), "final")
        cue["db"] = -8
        write(self.edit / "music.json", {"cues": [cue]})
        self.assertEqual(current(p, state(p)), "screen")
        cue["in"] = 1
        write(self.edit / "music.json", {"cues": [cue]})
        self.assertEqual(current(p, state(p)), "edit")
        self.assertEqual(plan(p)[2], 3)
