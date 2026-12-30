"""Synthetic cameras, steady test noise and an isolated personal library."""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from array import array
from pathlib import Path

from filmcut import config, grading, joins
from filmcut.core import current, decision, digest, ff, init, probe, read, state, write
from filmcut.media import scan
from filmcut.render import render, window
from filmcut.transition import estimate


def frames(path):
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-vf",
            "scale=1:1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return list(zip(raw[::3], raw[1::3], raw[2::3]))


def audio(path):
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "s16le",
            "-",
        ]
    )
    return array("h", data)


def level(sound, t):
    return sum(map(abs, sound[round(t * 48000) : round((t + 0.05) * 48000)])) / 2400


class Transitions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.p = self.home / "试镜 'two"
        init(self.p, "接点")
        self.tl = self.p / "edit/timeline.json"

    def cli(self, *args, fail=False, project=None):
        result = subprocess.run(
            [sys.executable, "-m", "filmcut", project or self.p, "transition", *args],
            capture_output=True,
            check=False,
            encoding="utf8",
            env={**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)},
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

    def scene(self):
        for i, c in enumerate(["red", "blue", "green"]):
            ff(
                self.p,
                "-f",
                "lavfi",
                "-i",
                f"color={c}:s=320x180:r=25:d=3",
                "-f",
                "lavfi",
                "-i",
                f"anoisesrc=d=3:r=48000:a={0.12 if i == 1 else 0.005}:seed=4",
                "-c:v",
                "libx264",
                "-c:a",
                "pcm_s16le",
                self.p / f"raw/{i}.mov",
            )
        scan(self.p, [], False)
        shots = [
            {"id": k, "in": 1, "dur": 1, "why": "fixture"}
            for k in read(self.p / "edit/catalog.json")
        ]
        write(self.tl, {"shots": shots})
        return shots

    def test_local_review_uses_film_clock_and_does_not_publish(self):
        shots = self.scene()
        p = self.p
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=3:seed=8:a=0.15:r=48000",
            p / "raw/sound.wav",
        )
        scan(p, [], False)
        key = next(
            k for k, v in read(p / "edit/catalog.json").items() if v["kind"] == "audio"
        )
        cue = {
            "id": key,
            "in": 0,
            "at": 0,
            "dur": 3,
            "db": 0,
            "fade_out": 1,
            "rights": "测试噪声",
        }
        write(p / "edit/music.json", {"cues": [cue]})
        write(p / "edit/subtitles.srt", "1\n00:00:02,300 --> 00:00:02,600\nON CLOCK\n")
        tl = {
            "shots": shots,
            "protect": [[1.9, 2.15]],
            "layers": [
                {**cue, "at": 2.55, "dur": 0.45, "fade_out": 0, "role": "ambience"}
            ],
        }
        write(self.tl, tl)
        before = state(p)
        cache = p / "cache/part"
        report = p / "edit/checks.md"
        write(report, "original")
        w = window(p, cache, tl, config.project(p), 2.0, 2.8)
        self.assertEqual(w["frames"], 20)
        self.assertEqual((cache / "list.txt").read_text().count("file "), 1)
        preview = p / w["review"]
        sound = audio(preview)
        self.assertGreater(level(sound, 0.62), level(sound, 0.02) * 1.5)
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                preview,
                "-vf",
                "scale=192:108",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        size = 192 * 108 * 3
        self.assertGreater(max(raw[10 * size : 11 * size : 3]), max(raw[:size:3]) + 15)
        r = self.cli("preview", "2", "--effect", "fade", "--full")
        folder = (p / r["review"]).parent
        for name in ("before", "after"):
            self.assertEqual(len(frames(folder / (name + ".mp4"))), 75)
        self.assertEqual(read(self.tl), tl)
        self.assertEqual(report.read_text(), "original")
        self.assertEqual(state(p), before)
        write(p / "edit/subtitles.srt", "")
        self.assertIn("重新预览", self.cli("apply", r["trial"], fail=True))

    def test_roll_uses_master_and_restores_only_the_reviewed_edit(self):
        shots = self.scene()
        tl = {"shots": shots, "protect": [[0.75, 1.25]]}
        write(self.tl, tl)
        self.assertIn("保护区", self.cli("preview", "1", "--shift", "-5", fail=True))
        shots[1].update(audio_id=shots[0]["id"], audio_in=2)
        write(self.tl, tl)
        self.assertIn("移出", self.cli("preview", "1", "--shift", "26", fail=True))
        r = self.cli("preview", "1", "--shift", "-5", "--effect", "fade")
        self.assertEqual(read(self.tl), tl)
        self.cli("apply", r["trial"])
        new = read(self.tl)["shots"]
        self.assertEqual([x["dur"] for x in new], [0.8, 1.2, 1])
        self.assertEqual(new[0]["transition"]["to"], [shots[1]["id"], 0.8])
        self.assertEqual(new[1]["audio_in"], 1.8)
        self.assertEqual(new[2], shots[2])
        self.cli("restore", r["trial"])
        self.assertEqual(read(self.tl), tl)

    def test_preview_keeps_frames_across_matrix_tag_changes(self):
        for i, chart in enumerate(("testsrc2", "smptebars")):
            ff(
                self.p,
                "-f",
                "lavfi",
                "-i",
                chart + "=s=320x180:r=25:d=1",
                "-c:v",
                "libx264",
                self.p / f"raw/{i}.mp4",
            )
        scan(self.p, [], False)
        tl = {
            "shots": [
                {"id": key, "in": 0, "dur": 1, "why": "合成"}
                for key in read(self.p / "edit/catalog.json")
            ]
        }
        result = window(
            self.p, self.p / "cache/part", tl, config.project(self.p), 0.2, 1.8
        )
        self.assertEqual(len(frames(self.p / result["review"])), 40)

    def test_find_nonadjacent_shots_and_skip_repeat(self):
        shots = self.scene()
        shots[0]["in"] = 0
        shots[2]["id"] = shots[0]["id"]
        shots.append(shots[0].copy())
        write(self.tl, {"shots": shots})
        before = state(self.p)
        result = self.cli("find", "--from", "1")
        self.assertEqual(result["pairs"], [[1, 3], [1, 2]])
        folder = (self.p / result["review"]).parent
        pair = read(folder / "pairs.json")[0]
        self.assertEqual(pair["cut"], 1)
        self.assertEqual(len(frames(folder / pair["file"])), 50)
        # Audition the contrasting cut in the requested direction, even when
        # the closest match is a different shot.
        direct = self.cli("find", "--from", "2", "--pool", "1", "2")
        self.assertEqual(direct["pairs"], [[2, 1]])
        pair = read((self.p / direct["review"]).with_name("pairs.json"))[0]
        self.assertEqual(pair["out"], [shots[1]["id"], 2])
        self.assertEqual(pair["in"], [shots[0]["id"], 0])
        self.assertEqual(state(self.p), before)
        self.assertEqual(shots, read(self.tl)["shots"])
        self.assertIn("选片页", self.cli("find", "--scenes", "../x", fail=True))
        self.assertIn("候选", self.cli("find", "--pool", "1", "5", fail=True))

    def test_direction_and_ambiguous_reference(self):
        # Alternating stripes distinguish a moving picture from a stationary wipe.
        a = bytes(20 + ((x // 8) % 2) * 55 for x in range(256) for _ in range(3))
        b = bytes(140 + ((x // 11) % 2) * 90 for x in range(256) for _ in range(3))
        seq = [(a[k * 3 :] + b[: k * 3]) * 144 for k in range(0, 257, 32)]
        self.assertEqual(estimate(seq), "slideleft")
        self.assertEqual(estimate(list(reversed(seq))), "slideright")
        self.assertIsNone(estimate([seq[0]] * 12))

    def test_reference_and_personal_library(self):
        b = self.p / "references/dip.mov"
        ff(
            self.p,
            "-f",
            "lavfi",
            "-i",
            "color=white:s=320x180:r=25:d=1,drawbox=color=black:t=fill:enable='between(t,0.32,0.68)'",
            "-c:v",
            "libx264",
            b,
        )
        result = self.cli("study", b, "--start", "0", "--end", "1")
        self.assertTrue((self.p / result["sheet"]).is_file())
        self.assertIn("淡黑", result["hint"])
        self.assertEqual(result["samples"], 12)
        self.cli("study", b, "--start", "0", "--end", "9", fail=True)
        saved = self.cli(
            "save", "入夜", "--effect", "black", "--seconds", "0.6", "--sound", "j"
        )
        other = self.home / "second"
        init(other, "另一个工程")
        self.assertEqual(
            self.cli("list", project=other)["saved"]["入夜"], saved["recipe"]
        )
        self.cli("save", "入夜", "--effect", "white", fail=True)
        self.cli("save", "x", "--effect", "fade;movie=bad", fail=True)
        self.cli("save", "x", "--effect", "fade", "--seconds", "nan", fail=True)
        self.cli("save", "x", "--trial", "../fake", fail=True)
        self.assertNotIn(
            str(self.p), (self.home / ".filmcut/transitions.json").read_text()
        )

    def test_one_dip_only_and_restore(self):
        self.scene()
        for stage in ("brief", "select", "edit"):
            decision(self.p, stage, "合成")
        before = read(self.tl)
        receipts = state(self.p)
        self.cli("save", "入夜", "--effect", "black")
        result = self.cli("preview", "1", "--preset", "入夜")
        folder = (self.p / result["review"]).parent
        self.assertTrue((folder / "index.html").is_file())
        self.assertEqual(state(self.p), receipts)
        self.assertEqual(read(self.tl), before)
        old = frames(folder / "before.mp4")
        new = frames(folder / "after.mp4")
        self.assertEqual(len(new), 50)
        self.assertGreater(old[25][2], 240)
        self.assertLess(max(new[25]), 5)
        self.assertGreater(new[0][0], 240)
        self.assertGreater(new[-1][2], 240)
        self.assertEqual(audio(folder / "before.mp4"), audio(folder / "after.mp4"))
        t = result["trial"]
        applied = self.cli("apply", t)
        self.assertEqual(current(self.p, state(self.p)), "edit")
        self.assertEqual(read(self.p / applied["backup"] / "timeline.json"), before)
        self.assertEqual(read(self.tl)["shots"][1:], before["shots"][1:])
        self.assertEqual(self.cli("apply", t), {"changed": 0})
        self.cli("restore", t)
        self.assertEqual(read(self.tl), before)
        before["shots"].reverse()
        write(self.tl, before)
        self.assertIn("重新预览", self.cli("apply", t, fail=True))

    def test_centered_overlaps_sound_and_color(self):
        shots = self.scene()
        shots[0]["color"] = {
            "version": 1,
            "match": grading.NEUTRAL,
            "look": {**grading.NEUTRAL, "sat": 0.94},
        }
        write(self.tl, {"shots": shots})
        res = self.cli(
            "preview", "1", "--effect", "fade", "--sound", "j", "--audio-seconds", ".2"
        )
        self.cli("apply", res["trial"])
        self.cli("save", "进门", "--trial", res["trial"])
        self.assertEqual(self.cli("list")["saved"]["进门"]["sound"], "j")
        self.home.joinpath(".filmcut/transitions.json").unlink()
        res = self.cli(
            "preview",
            "2",
            "--effect",
            "slideleft",
            "--sound",
            "l",
            "--audio-seconds",
            ".2",
        )
        self.cli("apply", res["trial"])
        for st in ("brief", "select", "edit"):
            decision(self.p, st, "合成")
        film = (self.p / render(self.p, "rough")["review"]).with_name("film.mp4")
        pixels = frames(film)
        self.assertEqual(len(pixels), 75)
        self.assertTrue(95 < pixels[25][0] < 152 and 105 < pixels[25][2] < 152)
        self.assertGreater(pixels[50][1], 30)
        self.assertGreater(pixels[50][2], 80)
        sound = audio(film)
        self.assertGreater(level(sound, 0.9), 8 * level(sound, 0.6))
        self.assertGreater(level(sound, 2.1), 8 * level(sound, 2.4))
        self.assertEqual(probe(self.p, film)["streams"][0]["color_primaries"], "bt709")
        self.assertEqual(read(self.tl)["shots"][0]["color"], shots[0]["color"])
        decision(self.p, "rough", "合成")
        write(self.p / "edit/subtitles.srt", "1\n00:00:00,900 --> 00:00:01,300\nA\n")
        render(self.p, "screen")
        decision(self.p, "screen", "合成")
        final = (self.p / render(self.p, "final")["review"]).with_name("film.mp4")
        stream = probe(self.p, final)["streams"][0]
        self.assertEqual(
            (stream["width"], stream["height"], stream["nb_frames"]), (1920, 1080, "75")
        )
        self.assertGreater(level(audio(final), 0.9), 8 * level(sound, 0.6))

    def test_guard_handles_protected_sound_and_neighbors(self):
        shots = self.scene()
        shots[1]["in"] = 0
        write(self.tl, {"shots": shots})
        for i, kind in [("1", "fade"), ("0", "cut"), ("3", "black")]:
            self.cli("preview", i, "--effect", kind, fail=True)
        self.assertIn("余量", self.cli("preview", "1", "--sound", "j", fail=True))
        write(self.tl, {"shots": shots, "protect": [[1.1, 1.3]]})
        before = digest(self.tl)
        self.assertIn("保护区", self.cli("preview", "1", "--sound", "l", fail=True))
        self.assertEqual(digest(self.tl), before)
        other = copy.deepcopy(shots)
        for i, kind in enumerate(("l", "j")):
            other[i]["transition"] = {
                "to": [other[i + 1]["id"], other[i + 1]["in"]],
                "recipe": {**joins.CUT, "sound": kind, "audio_seconds": 0.65},
            }
        with self.assertRaisesRegex(ValueError, "相撞"):
            joins.inspect(other, read(self.p / "edit/catalog.json"), 25, [])
        other[1]["in"] = 0.7
        with self.assertRaisesRegex(ValueError, "右侧"):
            joins.inspect(other, read(self.p / "edit/catalog.json"), 25, [])

    def test_extend_preserves_the_next_shot_and_moves_the_mix(self):
        shots = self.scene()
        p = self.p
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=3:seed=8:a=0.02:r=48000",
            p / "raw/noise.wav",
        )
        scan(p, [], False)
        key = next(
            k for k, v in read(p / "edit/catalog.json").items() if v["kind"] == "audio"
        )
        cue = {
            "id": key,
            "in": 0.1,
            "at": 1.0,
            "dur": 1.5,
            "db": -14,
            "rights": "测试噪声",
        }
        write(p / "edit/music.json", {"cues": [cue]})
        shots[0].update(audio_id=key, sync=[0.2, 0.4])
        shots[2]["still_frame"] = {"at": 2.2, "dur": 0.4, "why": "测试"}
        write(
            self.tl,
            {
                "shots": shots,
                "protect": [[0.7, 1], [1, 1.3]],
                "layers": [{**cue, "role": "vo"}],
            },
        )
        sub = p / "edit/subtitles.srt"
        sub.write_bytes(
            b"1\r\n00:00:00,100 --> 00:00:01,000\r\nA\r\n\r\n2\r\n00:00:01,000 --> 00:00:01,500\r\nB\r\n"
        )
        write(p / "edit/narration.srt", "1\n00:00:02,000 --> 00:00:02,700\nC\n")
        prior = {f: digest(f) for f in (p / "edit").glob("*") if f.is_file()}
        trial = self.cli("preview", "1", "--extend", "0.791")
        folder = (p / trial["review"]).parent
        self.assertEqual({f: digest(f) for f in prior}, prior)
        self.assertEqual(len(frames(folder / "before.mp4")), 75)
        proposed = frames(folder / "after.mp4")
        self.assertEqual(len(proposed), 95)
        self.assertGreater(proposed[44][0], 180)
        self.assertGreater(proposed[45][2], 180)
        self.assertGreater(proposed[69][2], 180)
        self.assertGreater(proposed[70][1], 90)
        id_ = trial["trial"]
        self.assertEqual(self.cli("apply", id_)["review_from"], "edit")
        self.assertEqual(self.cli("apply", id_), {"changed": 0})
        new = read(self.tl)
        self.assertEqual(new["shots"][0], {**shots[0], "dur": 1.8})
        self.assertEqual(new["shots"][1], shots[1])
        self.assertEqual(new["shots"][2]["still_frame"]["at"], 3)
        self.assertEqual(new["protect"], [[0.7, 1], [1.8, 2.1]])
        self.assertEqual(new["layers"][0]["at"], 1.8)
        self.assertEqual(read(p / "edit/music.json")["cues"][0], {**cue, "at": 1.8})
        self.assertIn("00:00:01,800 --> 00:00:02,300", sub.read_text())
        self.assertIn("00:00:02,800", (p / "edit/narration.srt").read_text())
        self.cli("restore", id_)
        self.assertEqual({f: digest(f) for f in prior}, prior)
        write(sub, "")
        self.assertIn("已变", self.cli("apply", id_, fail=True))
        self.assertEqual(digest(self.tl), prior[self.tl])

    def test_extend_refuses_ambiguous_spans_and_missing_handles(self):
        shots = self.scene()

        def rejected(why, *params):
            self.assertIn(
                why,
                self.cli("preview", "1", "--extend", *(params or ["0.4"]), fail=True),
            )

        rejected("余量", "1.2")
        rejected("单独", "0.4", "--shift", "1")
        rejected("至少一帧", "0")
        write(self.tl, {"shots": shots, "protect": [[0.7, 1.5]]})
        rejected("保护区")
        write(self.tl, {"shots": shots})
        sub = self.p / "edit/subtitles.srt"
        write(sub, "1\n00:00:00,700 --> 00:00:01,200\nA\n")
        rejected("字幕")
        write(sub, "")
        write(
            self.p / "edit/music.json",
            {"cues": [{"id": "test", "at": 0.2, "dur": 1.6}]},
        )
        rejected("配乐")
        write(self.p / "edit/music.json", {"cues": []})
        shots[1].update(audio_id=shots[0]["id"], audio_in=2)
        write(self.tl, {"shots": shots})
        rejected("重放")
        shots[0].update(audio_id=shots[2]["id"], audio_in=1.9)
        write(self.tl, {"shots": shots})
        rejected("主声余量")

    def test_extend_shifts_card_on_the_film_clock(self):
        from filmcut.ripple import extend

        self.scene()
        p = self.p
        card = {"at": 1, "dur": 1, "kind": "title", "title": "sample"}
        write(p / "edit/motion.json", {"cards": [card]})
        result = extend(p, read(self.tl), config.project(p), 1, 0.41)[0]
        self.assertEqual(result["edit/motion.json"]["cards"][0], {**card, "at": 1.4})
        write(p / "edit/motion.json", {"cards": [{**card, "at": 0.5}]})
        with self.assertRaisesRegex(ValueError, "包装"):
            extend(p, read(self.tl), config.project(p), 1, 0.4)

    def test_lead_in_keeps_original_action_and_sync(self):
        from filmcut import ripple

        shots = self.scene()
        shots[0]["transition"] = {
            "to": [shots[1]["id"], 1],
            "recipe": {**joins.CUT, "effect": "black", "seconds": 0.32},
        }
        shots[1].update(audio_id=shots[2]["id"], sync=[0.2, 0.4])
        write(self.tl, {"shots": shots})
        trial = self.cli("preview", "1", "--lead-in", "0.6")
        self.cli("apply", trial["trial"])
        new = read(self.tl)["shots"]
        self.assertEqual(new[0]["dur"], 1)
        self.assertEqual(new[0]["transition"]["to"][1], 0.4)
        self.assertEqual(new[1], {**shots[1], "in": 0.4, "dur": 1.6})
        self.assertEqual(new[2], shots[2])
        self.cli("restore", trial["trial"])
        self.assertEqual(read(self.tl)["shots"], shots)
        shots[1].pop("sync")
        shots[1]["audio_in"] = 0.8
        changed = ripple.extend(
            self.p, {"shots": shots}, config.project(self.p), 1, 0.6, True
        )[0]
        self.assertEqual(changed[ripple.TIMELINE]["shots"][1]["audio_in"], 0.2)
