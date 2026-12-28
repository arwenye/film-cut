"""Synthetic sources only. Cover source timing, scene-local suggestions and replay."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from filmcut import scenes
from filmcut.core import decision, digest, ff, init, probe, read, write
from filmcut.edit import plan
from filmcut.media import scan


class Scenes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "分镜 '01"
        init(self.p, "只看候选")

    def run_scenes(self, *ids, limit=12, threshold=22.0):
        result = scenes.execute(
            self.p,
            SimpleNamespace(ids=ids, marks=None, limit=limit, threshold=threshold),
        )
        page = self.p / result["review"]
        self.assertTrue(page.is_file())
        return page, read(page.with_name("scenes.json"))

    def video(self, name, filters, *args):
        path = self.p / "raw" / name
        ff(
            self.p,
            "-f",
            "lavfi",
            "-i",
            filters,
            *args,
            "-c:v",
            "libx264",
            "-crf",
            0,
            path,
        )
        return path

    def test_chroma_cut_flash_and_fractional_rate(self):
        # Red and green have almost the same luma. White lasts only two frames.
        self.video(
            "灯.mp4",
            "color=red:s=160x90:r=30000/1001:d=4,"
            "drawbox=color=white:t=fill:enable='between(n,15,16)',"
            "drawbox=color=green:t=fill:enable='gte(n,60)'",
        )
        scan(self.p, [], False)
        _, result = self.run_scenes()
        self.assertEqual([s["in"] for s in result["scenes"]], [0, 2.002])
        self.assertEqual(result["scenes"][0]["out"], 2.002)
        self.assertEqual(
            result["scenes"][1]["out"],
            next(iter(read(self.p / "edit/catalog.json").values()))["duration"],
        )
        self.assertFalse(result["highlights"])

    def test_variable_timestamps_and_threshold(self):
        self.video(
            "变帧率.mp4",
            "color=0x444444:s=160x90:d=4:r=25,"
            "drawbox=color=0x666666:t=fill:enable='gte(n,50)',"
            "setpts='if(lt(N,25),PTS,25+2*(PTS-25))'",
            "-fps_mode",
            "vfr",
        )
        scan(self.p, [], False)
        _, report = self.run_scenes()
        self.assertEqual([s["in"] for s in report["scenes"]], [0, 3])
        self.assertEqual(len(self.run_scenes(threshold=50)[1]["scenes"]), 1)

    def test_local_audio_events_and_quiet_alternative(self):
        p = self.p
        self.video(
            "原声.mp4",
            "smptebars=s=160x90:d=22",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=22:amplitude=0.01:seed=1,"
            "volume=enable='between(t,4,5)+between(t,16,17)':volume=24",
            "-c:a",
            "aac",
        )
        self.video("安静.mp4", "smptebars=s=90x160:d=4")
        scan(p, [], False)
        page, result = self.run_scenes()
        self.assertFalse(result["warnings"])
        self.assertEqual(len(result["scenes"]), 2)
        events = result["highlights"][:2]
        self.assertEqual(len(result["highlights"]), 3)
        self.assertIn("留白", result["highlights"][-1]["why"])
        self.assertNotIn("原声", result["highlights"][-1]["why"])
        a, b = sorted(events, key=lambda item: item["in"])
        self.assertLessEqual(a["in"] + a["dur"], b["in"])
        for pick, when in zip((a, b), (4.5, 16.5)):
            self.assertIn("原声", pick["why"])
            self.assertAlmostEqual(pick["at"], when, delta=1)
            self.assertLess(pick["in"], when)
            self.assertGreater(pick["in"] + pick["dur"], when)
            streams = probe(p, page.parent / pick["preview"])["streams"]
            self.assertEqual([s["codec_name"] for s in streams], ["h264", "aac"])
            self.assertEqual(int(streams[0]["nb_frames"]), round(25 * pick["dur"]))
            for stream in streams:
                self.assertEqual(float(stream["start_time"]), 0)
                self.assertAlmostEqual(
                    float(stream["duration"]), pick["dur"], delta=0.002
                )
        self.assertEqual(len(self.run_scenes(limit=1)[1]["highlights"]), 1)
        self.assertEqual(len(self.run_scenes(a["id"], a["id"])[1]["sources"]), 1)

    def test_motion_to_stillness_and_shot_limits(self):
        p = self.p
        self.video(
            "动作.mp4",
            "testsrc2=s=320x180:r=25:d=4,tpad=stop_mode=clone:stop_duration=6",
        )
        scan(p, [], False)
        cfg = read(p / "config.json")
        cfg.update(shot_seconds=[2, 3], fps=30)
        write(p / "config.json", cfg)
        _, report = self.run_scenes()
        self.assertEqual(len(report["scenes"]), 1)
        pick = report["highlights"][0]
        self.assertIn("由动转静", pick["why"])
        self.assertLess(abs(pick["at"] - 4), 0.6)
        self.assertEqual(pick["dur"], 3)
        write(p / "edit/timeline.json", {"shots": [pick]})
        self.assertEqual(plan(p)[2], 3)

    def test_cache_approval_and_partial_failures(self):
        p = self.p
        good = self.video("一 & 二.mp4", "smptebars=s=160x90:d=3")
        scan(p, [], False)
        for stage in ("brief", "select"):
            decision(p, stage, "合成测试")
        keep = [
            good,
            p / "edit/catalog.json",
            p / "state.json",
            p / "edit/selects.md",
            p / "edit/timeline.json",
        ]
        before = [digest(f) for f in keep]
        page, report = self.run_scenes()
        self.assertNotIn(
            str(p), page.with_name("scenes.json").read_text(encoding="utf8")
        )
        with patch(
            "filmcut.scenes.ff", side_effect=AssertionError("unnecessary decode")
        ):
            _, again = self.run_scenes()
        self.assertEqual(report["highlights"], again["highlights"])
        self.assertEqual(before, [digest(f) for f in keep])
        self.video("异常.mp4", "smptebars=s=160x90:d=2")
        scan(p, [], False)
        with patch("filmcut.scenes.measure", side_effect=ValueError("解码失败")):
            _, mixed = self.run_scenes()
        self.assertEqual(len(mixed["warnings"]), 1)
        self.assertEqual(len(mixed["sources"]), 1)
        self.assertIn("解码失败", (p / "logs/scenes.jsonl").read_text(encoding="utf8"))
        good.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "scan"):
            self.run_scenes()

    def test_exported_marks_and_stale_source(self):
        p = self.p
        self.video("测试.mp4", "smptebars=s=160x90:d=8")
        scan(p, [], False)
        _, report = self.run_scenes()
        pick = report["highlights"][0]
        data = read(p / "edit/catalog.json")
        key = pick["id"]
        mark = {
            "id": key,
            "sample": data[key]["sample"],
            "scene": 1,
            "in": pick["in"],
            "out": pick["in"] + pick["dur"],
        }
        marks = {
            "version": report["version"],
            "selections": [mark, {**mark, "in": 0, "out": 8}],
        }
        path = p / "标记.json"
        write(path, marks)
        self.assertEqual(scenes.check_marks(p, path, data)["matched"], 2)
        data[key]["signature"][1] += 1
        with self.assertRaisesRegex(ValueError, "变化"):
            scenes.check_marks(p, path, data)
        data[key]["signature"][1] -= 1
        mark["out"] += 0.1
        write(path, marks)
        with self.assertRaisesRegex(ValueError, "范围"):
            scenes.check_marks(p, path, data)
        marks["version"] = "../.."
        write(path, marks)
        with self.assertRaisesRegex(ValueError, "版本"):
            scenes.check_marks(p, path, data)

    def test_short_shots_and_safe_page(self):
        name = "短镜头.mp4"
        self.video(name, "color=black:s=160x90:d=0.6")
        scan(self.p, [], False)
        page, result = self.run_scenes()
        self.assertEqual(len(result["scenes"]), 1)
        self.assertFalse(result["highlights"])
        text = (
            page.read_text(encoding="utf8")
            .split('type="application/json">')[1]
            .split("</script>")[0]
        )
        self.assertEqual(json.loads(text)["scenes"], result["scenes"])
        with self.assertRaisesRegex(ValueError, "视频"):
            self.run_scenes("absent")
