"""CLI contract using a disposable project, no recordings or optional downloads."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from filmcut.core import ff, read, write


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
            "notes": [{"text": "测试", "at": 0.2}],
        }
        write(notes, payload)
        before = read(p / "state.json")
        self.assertEqual(
            self.cli("status", "--notes", notes)["feedback"],
            {"count": 1, "matches": True},
        )
        self.assertEqual(before, read(p / "state.json"))
        write(notes, {**payload, "version": "old"})
        self.assertFalse(self.cli("status", "--notes", notes)["feedback"]["matches"])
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
        self.assertEqual(self.cli("status")["state"], "review")
        write(p / "edit/narration.srt", "1\n00:00:00,100 --> 00:00:00,800\n测试\n")
        stale = self.cli("status")
        self.assertEqual(stale["state"], "stale")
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
