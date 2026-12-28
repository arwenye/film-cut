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
