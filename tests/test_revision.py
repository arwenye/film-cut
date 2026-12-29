"""Exercise real decoded differences and intentional out-of-scope changes."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from filmcut import render, revision
from filmcut.core import decision, ff, init, read, state, write
from filmcut.media import scan


class Revision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = Path(tmp.name) / "小样 返修"
        init(p, "测试")
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=c=gray:s=160x90:r=25:d=4",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=4:r=48000:seed=32:amplitude=0.02",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            p / "raw/test.mp4",
        )
        scan(p, [], False)
        key = next(iter(read(p / "edit/catalog.json")))
        self.path = p / "edit/timeline.json"
        self.shots = [{"id": key, "in": i, "dur": 1, "why": "合成"} for i in [0, 1, 2]]
        write(self.path, {"shots": self.shots})
        for stage in ("brief", "select", "edit"):
            decision(p, stage, "仅合成")
        self.base = Path(render.render(p, "rough")["review"]).parent.name

    def cli(self, *args):
        r = subprocess.run(
            [sys.executable, "-m", "filmcut", self.p, *args],
            check=False,
            capture_output=True,
            encoding="utf8",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.splitlines()), 1)
        return json.loads(r.stdout)

    def test_exact_scope_and_frame_ranges(self):
        p = self.p
        # Preserve the old source sound explicitly via a float-valued sync point.
        self.shots[1].update(audio_id=self.shots[1]["id"], sync=[0.0, 0.0])
        self.shots[1]["grade"] = {"brightness": 0.15}
        write(self.path, {"shots": self.shots})
        decision(p, "edit", "仅合成")
        previous = state(p)
        for fields in ({"allow": [1]}, {"lock": ["picture"]}, {"allow": [4]}):
            with self.assertRaises(ValueError):
                render.render(p, "rough", against=self.base, **fields)
        self.assertEqual(previous, state(p))
        new = self.cli(
            "render",
            "rough",
            "--against",
            self.base,
            "--allow",
            "2",
            "--lock",
            "audio",
            "subs",
        )
        second = Path(new["review"]).parent.name
        diff = self.cli("compare", self.base, second)
        self.assertEqual(diff["changed"], {"picture": [2], "audio": [], "subs": []})
        self.assertEqual(
            read(p / diff["report"])["decoded"], {"film.mp4 picture": [[25, 50]]}
        )
        with self.assertRaisesRegex(ValueError, "已锁定"):
            revision.compare(p, self.base, second, lock=["picture"])
        (p / "renders" / self.base / "film.mp4").write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "已改变"):
            revision.compare(p, self.base, second)

    def test_unplanned_render_error_cannot_replace_current(self):
        p = self.p
        before = state(p)
        original = render.segment

        def unexpected(p, dst, shot, *args, **kw):
            modified = (
                {**shot, "grade": {"brightness": -0.2}} if shot["in"] == 0 else shot
            )
            original(p, dst, modified, *args, **kw)

        with (
            patch.object(render, "segment", unexpected),
            self.assertRaisesRegex(ValueError, "范围外"),
        ):
            render.render(
                p, "rough", against=self.base, allow=[2], lock=["audio", "subs"]
            )
        self.assertEqual(state(p), before)
        self.assertEqual(len(list(p.glob("renders/*/manifest.json"))), 1)
        self.assertEqual(len(list(p.glob("renders/*/review.html"))), 1)
        self.assertTrue(read(next(p.glob("cache/compare/*/diff.json")))["errors"])

    def test_subtitles_and_attachments(self):
        p = self.p
        decision(p, "rough", "仅合成")
        path = p / "edit/subtitles.srt"
        write(path, "1\n00:00:01,080 --> 00:00:01,880\n原句\n")
        version = Path(render.render(p, "screen")["review"]).parent.name
        write(path, "1\n00:00:01,080 --> 00:00:01,880\n新句\n")
        with self.assertRaisesRegex(ValueError, "subs 已锁定"):
            render.render(p, "screen", against=version, allow=[2], lock=["subs"])
        with self.assertRaisesRegex(ValueError, "同阶段"):
            render.render(p, "screen", against=self.base, allow=[2])
        write(p / "renders" / version / "captions.srt", "已改")
        with self.assertRaisesRegex(ValueError, "字幕附件"):
            revision.load(p, version)

    def test_audio_and_time_guard(self):
        p = self.p
        self.shots[1]["db"] = -8
        write(self.path, {"shots": self.shots})
        decision(p, "edit", "仅合成")
        with self.assertRaisesRegex(ValueError, "audio 已锁定"):
            render.render(p, "rough", against=self.base, allow=[2], lock=["audio"])
        changed = render.render(p, "rough", against=self.base, lock=["picture", "subs"])
        report = read(p / changed["comparison"]["report"])
        self.assertIn("film.mp4 audio", report["decoded"])
        self.assertEqual(report["plan"]["audio"], [2])
        self.shots[1]["dur"] = 0.8
        write(self.path, {"shots": self.shots})
        decision(p, "edit", "仅合成")
        with self.assertRaisesRegex(ValueError, "结构重剪"):
            render.render(p, "rough", against=self.base, allow=[2])
        with self.assertRaisesRegex(ValueError, "against"):
            render.render(p, "rough", lock=["subs"])
        with self.assertRaisesRegex(ValueError, "完整版本"):
            revision.load(p, "../../outside")
        manifest = p / "renders" / self.base / "manifest.json"
        item = read(manifest)
        item.pop("revision")
        write(manifest, item)
        with self.assertRaisesRegex(ValueError, "没有返修记录"):
            revision.load(p, self.base)


if __name__ == "__main__":
    unittest.main()
