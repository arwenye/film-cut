"""CLI contract using a disposable project, no recordings or optional downloads."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from filmcut.core import feedback_positions, ff, read, write


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.p = self.root / "剪辑"
        self.cli("init", "--idea", "合成测试")

    def cli(self, *args, fail=False):
        # -S keeps the dependency checks deterministic on developer machines.
        res = subprocess.run(
            [sys.executable, "-S", "-m", "filmcut", self.p, *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONPATH": str(self.root)},
        )
        if fail:
            self.assertNotEqual(res.returncode, 0)
            self.assertEqual(res.stdout, "")
            self.assertNotIn("Traceback", res.stderr)
            self.assertNotIn("usage:", res.stderr)
            self.assertTrue(res.stderr.strip())
            return res.stderr
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stderr, "")
        self.assertEqual(len(res.stdout.splitlines()), 1)
        result = json.loads(res.stdout)
        self.assertIsInstance(result, dict)
        return result

    def test_exact_options_only_and_no_implicit_writes(self):
        self.cli("config", "--track", "保留歌单")
        before = self.cli("config")
        state = read(self.p / "state.json")
        for args in (
            ("config", "--full", "essay"),
            ("scan", str(self.p / "raw"), "--rep"),
            ("scenes", "--marks", "sample.json", "--sa"),
            ("transition", "preview", "1", "--shi", "-3"),
            ("approve", "brief", "--not", "test"),
        ):
            with self.subTest(args=args):
                error = self.cli(*args, fail=True)
                self.assertIn("--help", error)
        self.assertEqual(before, self.cli("config"))
        self.assertEqual(state, read(self.p / "state.json"))
        self.assertFalse((self.p / "hyperframes").exists())
        self.assertTrue(
            self.cli("config", "--full-preset", "essay", "--dry-run")["preview"]
        )

    def test_preview_is_small_and_read_only(self):
        before = self.cli("config")
        result = self.cli("config", "--duration", "90s", "--dry-run")
        self.assertEqual(
            result,
            {
                "changed": {"target_seconds": 90},
                "review_from": "brief",
                "preview": True,
            },
        )
        self.assertEqual(before, self.cli("config"))
        overrides = self.root / "patch.json"
        write(overrides, {"caption_styles": {"narration": {"color": "#FFDDCC"}}})
        result = self.cli("config", "--config", overrides)
        self.assertEqual(
            result,
            {
                "changed": {"caption_styles.narration.color": "#FFDDCC"},
                "review_from": "screen",
            },
        )
        self.assertEqual(self.cli("config", "--config", overrides), {"changed": {}})
        self.assertNotIn("review_from", self.cli("config", "--track", "spare"))
        self.cli("config", "--fps", "-1", fail=True)
        self.cli("config", "--duration", "bad", fail=True)
        self.cli("render", "rough", fail=True)

    def test_brief_and_caption_sample_before_editing(self):
        p = self.p
        before = {
            name: (p / name).read_bytes()
            for name in (
                "state.json",
                "config.json",
                "brief.md",
                "project.md",
                "edit/subtitles.srt",
            )
        }
        self.assertEqual(self.cli("status")["stage"], "brief")
        self.assertIn("复述方案", (p / "status.md").read_text(encoding="utf8"))
        self.cli("render", "rough", fail=True)
        self.cli("caption-sample", fail=True)
        style = self.root / "style.json"
        write(style, {"caption_styles": {"lyrics": {"font_ko": "Noto Sans CJK KR"}}})
        sample = self.cli(
            "caption-sample",
            "--config",
            style,
            "--lyrics",
            "한글",
            "--translation",
            "试映",
        )
        self.assertEqual(set(sample), {"review"})
        png = p / sample["review"]
        self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))
        self.assertIn(
            r"{\fnNoto Sans CJK KR}한글",
            png.with_name("captions.ass").read_text(encoding="utf8"),
        )
        self.assertEqual(before, {name: (p / name).read_bytes() for name in before})
        self.assertEqual(list((p / "history").iterdir()), [])
        self.assertEqual(
            self.cli("config", "--config", style, "--dry-run")["review_from"], "screen"
        )
        write(style, {"style": "另一个故事"})
        self.cli("caption-sample", "--config", style, "--dialogue", "test", fail=True)

    def test_story_before_timeline(self):
        p = self.p
        brief, selects = p / "brief.md", p / "edit/selects.md"
        self.assertIn("scan", self.cli("check", "--story", fail=True))
        ff(p, "-f", "lavfi", "-i", "color=blue:s=160x90:d=2", p / "raw/a.mp4")
        ff(p, "-f", "lavfi", "-i", "anullsrc=d=3", p / "raw/b.wav")
        self.cli("scan", "--fast")
        data = read(p / "edit/catalog.json")
        sound, video = sorted(data, key=lambda k: data[k]["kind"])
        self.assertIn("brief.md", self.cli("check", "--story", fail=True))
        idea = "- [画1] 蓝色\n- [声1] 脚步\n- [画2] 背影\n- [声2] 雨声\n"
        write(brief, idea + "- [画1] 重复编号\n")
        self.assertIn("重复", self.cli("check", "--story", fail=True))
        write(brief, idea)
        self.cli("approve", "brief", "--note", "合成练习")
        self.assertEqual(
            self.cli("check", "--story")["pending"], ["画1", "声1", "画2", "声2"]
        )
        original = selects.read_text(encoding="utf8")
        notes = original + (
            f"|{video}|0–1|[画1] 蓝色开头|远景||||\n"
            f"|{video}|1-2|[画1] 蓝色结尾|远景||||\n"
            f"|{sound}|0.5–2|[新声] 安静的间隙|||||\n\n"
            "- [声1] 暂缺 已听完录音，没听到脚步，考虑留白\n"
            "- [画2] 待核 另一台相机还未接入\n"
        )
        write(selects, notes)
        files = [brief, selects, p / "state.json", p / "edit/timeline.json"]
        before = [path.read_bytes() for path in files]
        self.assertEqual(
            self.cli("check", "--story"),
            {
                "matched": 1,
                "missing": ["声1"],
                "pending": ["画2", "声2"],
                "discoveries": 1,
                "review": "edit/selects.md",
            },
        )
        self.assertEqual([path.read_bytes() for path in files], before)
        self.assertEqual(self.cli("status")["stage"], "select")
        for bad in (
            f"|{video}|0–2|[声2] 无音轨|",
            f"|{sound}|0–2|[新画] 只有声音|",
            f"|{video}|0–3|[新画] 越界|",
            f"|{video}|1–1|[新画] 空区间|",
            f"|{video}|0–2|[画3] 编号错误|",
            f"|{sound}|0–2|[声1] 与暂缺冲突|",
            "|未知|0–1|[新声] 错误来源|",
            "- [画1] 待核 与选片冲突",
        ):
            with self.subTest(row=bad):
                write(selects, notes + bad)
                self.assertIn("selects.md", self.cli("check", "--story", fail=True))
        write(selects, notes)
        self.cli("check", "--story", "--mix", fail=True)
        self.cli("check", "--story", "--hdr", fail=True)
        self.cli("approve", "select", "--note", "先按已有素材继续")
        extra = self.root / "补录"
        extra.mkdir()
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=1", extra / "c.wav")
        self.cli("scan", extra, "--fast")
        (added,) = read(p / "edit/catalog.json").keys() - data.keys()
        write(selects, notes.split("\n\n- ")[0] + f"\n|{added}|0–1|[声1] 补录测试|\n")
        self.assertEqual(self.cli("check", "--story")["missing"], [])
        self.assertEqual(self.cli("status")["stage"], "select")
        extra.rename(self.root / "已拔盘")
        self.assertIn("待核", self.cli("check", "--story", fail=True))
        (self.root / "已拔盘").rename(extra)
        (p / "raw/a.mp4").write_bytes(b"changed")
        self.assertIn("scan", self.cli("check", "--story", fail=True))

    def test_scenes(self):
        p = self.p
        self.assertIn("scan", self.cli("scenes", fail=True))
        ff(p, "-f", "lavfi", "-i", "smptebars=s=160x90:d=2", p / "raw/test.mp4")
        ff(p, "-f", "lavfi", "-i", "anullsrc=d=2", p / "raw/silence.wav")
        self.cli("scan", "--fast")
        data = read(p / "edit/catalog.json")
        clip, sound = sorted(data, key=lambda k: data[k]["kind"], reverse=True)
        result = self.cli("scenes", "--limit", "1")
        self.assertEqual(
            (result["videos"], result["scenes"], result["highlights"]), (1, 1, 1)
        )
        self.assertTrue((p / result["review"]).is_file())
        self.assertEqual(self.cli("scenes", clip)["highlights"], 1)
        self.cli("scenes", sound, fail=True)
        self.cli("scenes", "--threshold", "nan", fail=True)
        self.cli("scenes", "--limit", "0", fail=True)

    def test_saved_ranges_survive_new_boundaries_and_offline_search(self):
        p = self.p
        src = p / "raw/Rain.mp4"
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=0x444444:s=160x90:d=4:r=25,drawbox=color=0x666666:t=fill:enable='gte(n,50)'",
            src,
        )
        self.cli("scan", "--fast")
        inputs = [
            p / f
            for f in (
                "state.json",
                "edit/catalog.json",
                "edit/selects.md",
                "edit/timeline.json",
            )
        ]
        before = [f.read_bytes() for f in inputs]
        key = next(iter(read(p / "edit/catalog.json")))

        def page(threshold):
            summary = self.cli(
                "scenes", key, "--threshold", str(threshold), "--limit", "1"
            )
            return read((p / summary["review"]).with_name("scenes.json"))

        old = page(50)
        self.assertEqual(len(old["scenes"]), 1)
        mark = {**old["scenes"][0], "sample": old["sources"][key]["sample"]}
        file = p / "marks.json"
        write(
            file,
            {
                "version": old["version"],
                "selections": [mark],
                "notes": [{**mark, "text": "导演补充 · 等车"}],
            },
        )
        self.cli("scenes", "--marks", file)
        self.assertFalse((p / "edit/scene-notes.json").exists())
        for n in (1, 0):
            self.assertEqual(self.cli("scenes", "--marks", file, "--save")["saved"], n)
        self.cli("scenes", key, "--describe", "0", "4", "车窗 </script> 雨声")
        self.cli(
            "scenes",
            key,
            "--describe",
            "0",
            "3",
            "车窗",
            "--describe",
            "3",
            "6",
            "无效",
            fail=True,
        )
        self.cli("scenes", "--save", fail=True)
        new = page(22)
        self.assertEqual(len(new["scenes"]), 2)
        (r,) = new["saved"]
        self.assertEqual((r["in"], r["out"], r["kept"]), (0, 4, True))
        self.assertIn("等车", r["text"])
        self.assertIn("雨声", r["description"])
        self.assertEqual(self.cli("scenes", "--find", "车窗")["total"], 1)
        self.assertEqual([f.read_bytes() for f in inputs], before)
        offline = src.with_suffix(".offline")
        src.rename(offline)
        (clip,) = self.cli("scenes", "--find", "rain 等车 雨声")["clips"]
        self.assertTrue(clip["offline"])
        offline.rename(src)
        src.write_bytes(b"new")
        self.assertEqual(self.cli("scenes", "--find", "车窗")["total"], 0)

    def test_feedback_uses_displayed_cut_clock(self):
        shots = [{"dur": 4 / 30}, {"dur": 26 / 30}]
        notes = [{"at": t} for t in (1, 0.132, 0.133, 0)]
        notes[2]["withMusic"] = True
        table = feedback_positions(shots, 30, notes, "rough")
        self.assertEqual(
            table.splitlines()[2:],
            [
                "|1|1.000|无配乐粗剪|2|0.133–1.000|0.000–1.000|",
                "|2|0.132|无配乐粗剪|1|0.000–0.133|0.000–1.000|",
                "|3|0.133|配乐试听|2|0.133–1.000|0.000–1.000|",
                "|4|0.000|无配乐粗剪|1|0.000–0.133|0.000–1.000|",
            ],
        )

    def test_feedback_context_includes_only_immediate_neighbours(self):
        shots = [{"dur": d} for d in (1, 2, 3, 4, 5)]
        notes = [{"at": t} for t in (0, 3, 15)]
        table = feedback_positions(shots, 25, notes, "screen")
        self.assertIn("|1|0.000–1.000|0.000–3.000|", table)
        self.assertIn("|3|3.000–6.000|1.000–10.000|", table)
        self.assertIn("|5|10.000–15.000|6.000–15.000|", table)

    def test_commands_and_review(self):
        p = self.p
        self.assertEqual(self.cli("status")["stage"], "brief")
        media = self.root / "拍摄"
        media.mkdir()
        ff(p, "-f", "lavfi", "-i", "color=green:s=160x90:d=2", media / "a.mp4")
        (media / "bad.mp4").write_bytes(b"bad")
        result = self.cli("scan", media, "--fast")
        self.assertEqual((result["total"], result["warnings"]), (1, 1))
        self.assertTrue((p / result["log"]).is_file())
        self.assertTrue(self.cli("scan", media, "--dry-run")["preview"])
        new = self.root / "新盘"
        media.rename(new)
        self.assertEqual(self.cli("relink", media, new)["relinked"], 1)
        self.cli("scan")
        shot = next(iter(read(p / "edit/catalog.json")))
        self.assertTrue(
            (p / self.cli("inspect", shot, "0", "1", "1")["frames"]).is_dir()
        )
        ff(p, "-f", "lavfi", "-i", "anoisesrc=d=3:amplitude=0.01", p / "music/test.wav")
        self.assertEqual(self.cli("music-list")["tracks"], 1)
        key = next(iter(read(p / "edit/music-library.json")))
        source = self.root / "test.lrc"
        write(source, "[00:00.10]占位")
        self.assertTrue(
            (p / self.cli("import-lyrics", key, source)["lyrics"]).is_file()
        )
        self.assertIn("librosa", self.cli("beats", key, fail=True))
        # Stand-ins verify only the optional tool adapters and JSON paths.
        write(
            self.root / "librosa.py",
            """def load(*a,**k):return [], 22050
class beat:
    def beat_track(**k):return 100,None
class frames_to_time:
    def __init__(self,*a,**k):pass
    def tolist(self):return [0.2,0.8]
""",
        )
        self.assertTrue((p / self.cli("beats", key)["beats"]).is_file())
        self.assertIn("至少两个", self.cli("music-list", "--compare", key, fail=True))
        self.assertEqual(
            self.cli("music-list", "--compare", key, key),
            {"match": "edit/music-match.md"},
        )
        write(
            p / "edit/timeline.json",
            {"shots": [{"id": shot, "in": 0, "dur": 1, "why": "test"}]},
        )
        self.assertEqual(self.cli("check")["seconds"], 1)
        for stage in ("brief", "select", "edit"):
            self.cli("approve", stage, "--note", "合成样例")
        self.assertEqual(self.cli("status")["state"], "prepare")
        rough = self.cli("render", "rough")
        self.assertTrue((p / rough["review"]).is_file())
        self.assertTrue((p / "logs/render.jsonl").is_file())
        current = self.cli("status")
        self.assertEqual(current["state"], "review")
        self.assertEqual(current["review"], rough["review"])
        self.assertEqual(current["last_approved"], "edit")
        notes = self.root / "意见.json"
        payload = {
            "version": current["version"],
            "notes": [{"text": "私人看片笔记", "at": 0.2}],
        }
        write(notes, payload)
        before = read(p / "state.json")
        self.assertEqual(
            self.cli("status", "--notes", notes)["feedback"],
            {"count": 1, "matches": True},
        )
        self.assertEqual(before, read(p / "state.json"))
        report = p / "status.md"
        self.assertIn(
            "|1|0.200|无配乐粗剪|1|0.000–1.000|0.000–1.000|",
            report.read_text(encoding="utf8"),
        )
        self.assertNotIn("私人看片笔记", report.read_text(encoding="utf8"))
        write(notes, {"version": current["version"], "notes": []})
        self.assertEqual(
            self.cli("status", "--notes", notes)["feedback"],
            {"count": 0, "matches": True},
        )
        self.assertNotIn("批注定位", report.read_text(encoding="utf8"))
        self.assertEqual(before, read(p / "state.json"))
        write(notes, {**payload, "version": "old"})
        self.assertFalse(self.cli("status", "--notes", notes)["feedback"]["matches"])
        self.assertNotIn("批注定位", report.read_text(encoding="utf8"))
        for change in ({"at": 1.5}, {"withMusic": True}, {"text": ""}):
            write(notes, {**payload, "notes": [{**payload["notes"][0], **change}]})
            self.cli("status", "--notes", notes, fail=True)
        write(notes, payload)
        self.assertEqual(
            self.cli("approve", "rough", "--note", "合成样例")["stage"], "screen"
        )
        self.assertIn("Whisper".lower(), self.cli("transcribe", fail=True).lower())
        write(self.root / "whisper.py", "print('synthetic adapter output')")
        self.assertTrue((p / self.cli("transcribe")["transcript"]).is_dir())
        self.cli("render", "screen")
        self.assertFalse(self.cli("status", "--notes", notes)["feedback"]["matches"])
        self.cli("config", "--music-prompt", "备选")
        screen = self.cli("status")
        self.assertEqual(screen["state"], "review")
        write(notes, {**payload, "version": screen["version"]})
        write(p / "edit/narration.srt", "1\n00:00:00,100 --> 00:00:00,800\n测试\n")
        stale = self.cli("status", "--notes", notes)
        self.assertEqual(stale["state"], "stale")
        self.assertFalse(stale["feedback"]["matches"])
        self.assertNotIn("批注定位", report.read_text(encoding="utf8"))
        self.assertIn("edit/narration.srt", stale["changed"])
        self.assertNotIn("review", stale)
        self.cli("approve", "screen", "--note", "旧样片", fail=True)
        self.cli("render", "screen")
        self.assertEqual(
            self.cli("approve", "screen", "--note", "测试")["state"], "export"
        )
        self.cli("render", "final")
        self.assertEqual(self.cli("status")["state"], "verify")
        self.cli("config", "--aspect", "4:3")
        stale = self.cli("status")
        self.assertEqual((stale["stage"], stale["state"]), ("edit", "stale"))
        self.assertNotIn("review", stale)
        self.assertNotIn("review.html", (p / "status.md").read_text(encoding="utf8"))
        self.assertEqual(
            self.cli("reopen", "edit", "--note", "合成样例")["stage"], "edit"
        )
