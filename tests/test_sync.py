"""Independent synthetic recordings. No network, music, or camera roll."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from filmcut import sync
from filmcut.core import ff, init, read, state, write
from filmcut.edit import plan
from filmcut.media import scan


@unittest.skipUnless(importlib.util.find_spec("numpy"), "optional waveform analysis")
class Sync(unittest.TestCase):
    def test_independent_clocks(self):
        np = sync.numpy()
        ref = np.random.default_rng(1).normal(size=240 * sync.RATE)
        clip = -0.32 * ref[167 * sync.RATE : 177 * sync.RATE] + np.random.default_rng(
            4
        ).normal(0, 0.15, 10 * sync.RATE)
        self.assertNotIn("offset", sync.measure(ref, clip, 25, 0, 1))
        self.assertEqual(sync.measure(ref, clip, 25, 166.2, 2)["offset"], 167)
        self.assertEqual(
            sync.measure(ref, ref[123 : 123 + sync.RATE * 8], 25, 0, 2)["offset"],
            123 / sync.RATE,
        )

    def test_drift_repetition_and_missing_signal(self):
        np = sync.numpy()
        ref = np.random.default_rng(1).normal(size=12 * sync.RATE)
        pulse = np.tile(ref[:400], 120)
        for x, y in [
            (ref, np.zeros(len(ref))),
            (pulse, pulse),
            (ref, ref[::-1]),
            (ref, ref[:500]),
        ]:
            self.assertNotIn("offset", sync.measure(x, y, 25, 0, 1))
        drift = np.r_[ref[:24000], ref[24160:]]
        result = sync.measure(ref, drift, 25, 0, 1)
        self.assertNotIn("offset", result)
        self.assertAlmostEqual(result["drift_ms"], 40, delta=1)
        self.assertIn("漂移", result["reason"])

    def test_preview_apply_restore_and_source_guards(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / "合成 ' 同步"
        init(p, "仅测试")
        m = p / "raw/master.wav"
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=9:seed=3:r=48000:amplitude=0.2,lowpass=f=1400",
            m,
        )
        for name, af in [
            ("a", "atrim=start=1.287,asetpts=PTS-STARTPTS,volume=-4dB"),
            ("b", "adelay=567:all=1"),
            ("c", None),
        ]:
            audio = ["-i", m, "-af", af, "-c:a", "aac"] if af else []
            ff(
                p,
                "-f",
                "lavfi",
                "-i",
                "color=s=128x72:d=7",
                *audio,
                "-t",
                7,
                "-c:v",
                "libx264",
                p / f"raw/{name}.mp4",
            )
        scan(p, [], False)
        a, b, c, master = read(p / "edit/catalog.json")
        path = p / "edit/timeline.json"
        shots = [
            {"id": k, "in": s, "dur": 1, "why": "测试"}
            for k, s in [(a, 2), (b, 1), (b, 0), (c, 1), (a, 3)]
        ]
        shots[-1].update(audio_id=master, audio_in=2)
        write(path, {"shots": shots})
        initial = state(p)

        def cli(*args, fail=False):
            r = subprocess.run(
                [sys.executable, "-m", "filmcut", p, "sync", *args],
                check=False,
                capture_output=True,
                encoding="utf8",
            )
            if fail:
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse(r.stdout)
                return r.stderr
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(r.stdout.splitlines()), 1)
            return json.loads(r.stdout)

        result = cli("preview", master, a, b, c)
        self.assertEqual(state(p), initial)
        self.assertEqual(read(path)["shots"], shots)
        self.assertAlmostEqual(result["offsets"][a], 1.287, delta=0.002)
        self.assertAlmostEqual(result["offsets"][b], -0.567, delta=0.002)
        self.assertEqual(result["shots"], [1, 2])
        self.assertEqual(result["unmatched"], [c])
        report = p / result["review"]
        self.assertIn("保留已有", report.read_text(encoding="utf8"))
        self.assertFalse(list(report.parent.rglob("*.raw")))
        with wave.open(str(report.with_name("1-1.wav"))) as stereo:
            self.assertEqual(stereo.getnchannels(), 2)
        trial = result["trial"]
        grid = cli("pick", trial, "0", "4")
        self.assertEqual(grid["skipped"], [c])
        folder = (p / grid["review"]).parent
        meta = read(folder / "trial.json")
        self.assertEqual(meta["angles"][a]["span"][0], 33)
        self.assertEqual(meta["frames"], 100)
        marks = p / "cuts.json"
        write(marks, {"trial": folder.name, "cuts": [{"id": a, "frame": 0}]})
        self.assertIn("覆盖", cli("cuts", marks, fail=True))
        write(
            marks,
            {
                "trial": folder.name,
                "cuts": [{"id": b, "frame": 0}, {"id": a, "frame": 50}],
            },
        )
        draft = read(p / cli("cuts", marks)["draft"])
        self.assertEqual([x["id"] for x in draft["shots"]], [b, a])
        self.assertEqual(
            [x["audio_in"] for x in plan(p, trial=draft)[0]["shots"]], [0, 2]
        )
        self.assertEqual(read(path)["shots"], shots)
        self.assertEqual(state(p), initial)
        r = cli("apply", trial)
        self.assertEqual(read(p / r["backup"] / "timeline.json")["shots"], shots)
        self.assertEqual(r["changed"], 2)
        self.assertEqual(cli("apply", trial)["changed"], 0)
        self.assertIn("重新预览", cli("cuts", marks, fail=True))
        applied = plan(p)[0]["shots"]
        self.assertAlmostEqual(applied[0]["audio_in"], 3.287, delta=0.002)
        self.assertAlmostEqual(applied[1]["audio_in"], 0.433, delta=0.002)
        self.assertEqual(applied[2:], shots[2:])
        self.assertEqual(cli("restore", trial)["changed"], 2)
        self.assertEqual(read(path)["shots"], shots)
        self.assertEqual(state(p), initial)
        write(path, {"shots": shots[::-1]})
        self.assertIn("重新预览", cli("apply", trial, fail=True))
        write(path, {"shots": shots})
        m.write_bytes(b"replaced")
        self.assertIn("重新 scan", cli("apply", trial, fail=True))
        self.assertEqual(read(path)["shots"], shots)


if __name__ == "__main__":
    unittest.main()
