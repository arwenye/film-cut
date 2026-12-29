"""Synthetic sources only. Cover source timing, scene-local suggestions and replay."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from filmcut import scenes
from filmcut.core import decision, digest, ff, init, probe, read, write
from filmcut.edit import plan
from filmcut.media import catalog, inspect_range, scan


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
        pauses = result["highlights"][2:]
        self.assertEqual(len(pauses), 2)
        self.assertTrue(all(r["still"] and "留白" in r["why"] for r in pauses))
        self.assertEqual({r["id"] for r in pauses}, set(result["sources"]))
        a, b = sorted(events, key=lambda item: item["in"])
        rest = next(r for r in pauses if r["id"] == a["id"])
        self.assertGreaterEqual(rest["dur"], 2)
        self.assertLessEqual(a["in"] + a["dur"], rest["in"])
        self.assertLessEqual(rest["in"] + rest["dur"], b["in"])
        limited = self.run_scenes(a["id"], limit=2)[1]["highlights"]
        self.assertEqual([r["still"] for r in limited], [False, True])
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
        self.assertEqual(self.run_scenes(limit=1)[1]["highlights"], events[:1])
        self.assertEqual(len(self.run_scenes(a["id"], a["id"])[1]["sources"]), 1)

    def test_copies_decode_once_but_both_remain_selectable(self):
        first = self.video("A.mp4", "smptebars=s=160x90:d=4")
        shutil.copyfile(first, first.with_name("B.mp4"))
        scan(self.p, [], False)
        a, b = catalog(self.p)
        with patch("filmcut.scenes.measure", wraps=scenes.measure) as measure:
            _, report = self.run_scenes(b, a)
        self.assertEqual(measure.call_count, 1)
        self.assertEqual([r["id"] for r in report["highlights"]], [b])
        self.assertEqual([r["id"] for r in report["scenes"]], [b, a])
        self.assertEqual(report["sources"][a]["duplicate_of"], b)
        self.assertEqual(self.run_scenes(a)[1]["highlights"][0]["id"], a)

    def test_sample_alone_never_hides_a_take(self):
        # Identical padding at all three sample sites, different bytes in between.
        src = self.video("A.mp4", "smptebars=s=160x90:d=2")
        content = src.read_bytes()
        self.assertLess(len(content), 65536)
        for n, name in enumerate(("A.mp4", "B.mp4")):
            src.with_name(name).write_bytes(
                content.ljust(90000, b"\0") + bytes([n]) + bytes(220000)
            )
        scan(self.p, [], False)
        self.assertEqual(len({r["sample"] for r in catalog(self.p).values()}), 1)
        _, report = self.run_scenes()
        self.assertEqual(len(report["highlights"]), 2)

    def test_selected_sources_only_even_when_restoring_marks(self):
        p = self.p
        self.video("A.mp4", "smptebars=s=160x90:d=2")
        b = self.video("B.mp4", "smptebars=s=90x160:d=2")
        scan(p, [], False)
        first, other = catalog(p)
        _, report = self.run_scenes()
        path = p / "marks.json"
        write(
            path,
            {
                "version": report["version"],
                "selections": [
                    {
                        **report["scenes"][0],
                        "sample": report["sources"][first]["sample"],
                    }
                ],
            },
        )
        b.rename(b.with_suffix(".offline"))
        with self.assertRaises(OSError):
            catalog(p)  # Whole-project approval still checks all sources.
        self.assertEqual(set(self.run_scenes(first)[1]["sources"]), {first})
        self.assertIn("frames", inspect_range(p, first, 0, 1, 1))
        args = SimpleNamespace(ids=[], marks=path, limit=12, threshold=22)
        self.assertEqual(scenes.execute(p, args)["matched"], 1)
        with self.assertRaises(OSError):
            self.run_scenes(other)
        (p / "raw/A.mp4").write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "scan"):
            scenes.execute(p, args)
        with self.assertRaisesRegex(ValueError, "scan"):
            self.run_scenes(first)

    def test_fast_pan_never_becomes_a_pause(self):
        self.video(
            "运动.mp4",
            "nullsrc=s=160x90:r=25:d=4,"
            "geq=lum='if(lt(mod(X+4*N,32),16),60,180)':cb=128:cr=128",
        )
        scan(self.p, [], False)
        _, report = self.run_scenes()
        self.assertEqual(len(report["scenes"]), 1)
        self.assertFalse(
            any(r["still"] or "留白" in r["why"] for r in report["highlights"])
        )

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
        pause = report["highlights"][1]
        self.assertTrue(pause["still"])
        self.assertGreaterEqual(pause["in"], pick["in"] + pick["dur"])
        self.assertLessEqual(pause["in"] + pause["dur"], 10)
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

    def test_context_is_independent_of_selection(self):
        p = self.p
        src = self.video("停顿.mp4", "smptebars=s=160x90:d=8")
        scan(p, [], False)
        _, report = self.run_scenes()
        data = read(p / "edit/catalog.json")
        key = next(iter(data))
        mark = {**report["scenes"][0], "sample": data[key]["sample"]}
        note = {**mark, "text": "这把椅子是外婆常坐的。"}
        marks = {"version": report["version"], "selections": [], "notes": [note]}
        path = p / "说明.json"
        write(path, marks)
        original = digest(p / "edit/selects.md")
        result = scenes.check_marks(p, path, data)
        self.assertEqual((result["matched"], result["notes"]), (0, 1))
        self.assertEqual(original, digest(p / "edit/selects.md"))
        for bad in (
            None,
            [],
            [False],
            [{"text": "  "}],
            [{**note, "text": "长" * 501}],
            [{**note, "out": 13}],
            [{**note, "sample": "wrong"}],
        ):
            write(path, {**marks, "notes": bad})
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scenes.check_marks(p, path, data)
        for notes in ([], [note]):
            write(path, {**marks, "selections": [mark], "notes": notes})
            self.assertEqual(scenes.check_marks(p, path, data)["matched"], 1)
        write(path, marks)
        src.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "scan"):
            scenes.check_marks(p, path, data)

    def test_save_delta_preserves_other_sources_and_rejects_old_edits(self):
        p = self.p
        for name in ("a.mp4", "b.mp4"):
            self.video(name, "smptebars=s=160x90:d=2")
        scan(p, [], False)
        data = catalog(p)
        a, b = data
        path = p / "marks.json"

        def store(report, notes=(), keep=(), remove=()):
            def ref(key):
                return {
                    "id": key,
                    "scene": 1,
                    "in": 0,
                    "out": 2,
                    "sample": data[key]["sample"],
                }

            write(
                path,
                {
                    "version": report["version"],
                    "selections": [ref(k) for k in keep],
                    "notes": [{**ref(k), "text": t} for k, t in notes],
                    "removed": [{**ref(k), "field": f} for k, f in remove],
                },
            )
            return scenes.check_marks(p, path, data, save=True)

        _, old = self.run_scenes()
        store(old, [(a, "最初"), (b, "同名副本")], [a])
        _, new = self.run_scenes(a)
        store(new, [(a, "修改")], remove=[(a, "kept")])
        with self.assertRaisesRegex(ValueError, "已更新"):
            store(old, [(a, "旧版覆盖")])
        file = p / "edit/scene-notes.json"
        rows = {r["id"]: r for r in read(file)}
        self.assertEqual(rows[a]["text"], "修改")
        self.assertNotIn("kept", rows[a])
        self.assertEqual(rows[b]["text"], "同名副本")
        self.assertTrue(list((p / "history").glob("*/scene-notes.json")))
        _, latest = self.run_scenes(a)
        store(latest, remove=[(a, "text")])
        self.assertEqual(read(file), [rows[b]])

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
