"""Inventory and evidence checks using only synthetic fixtures."""

import argparse
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from filmcut import compare, media, scene_notes
from filmcut.core import read, write


class CompareTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name).resolve()
        self.folder = self.p / "raw"
        self.folder.mkdir()
        self.data = {}
        for i, name in enumerate(("20260102_a.jpg", "b.mp4", "c.jpg", "d.wav")):
            path = self.folder / name
            path.write_bytes(b"fixture")
            self.data[str(i)] = {
                "path": str(path),
                "signature": media.signature(path),
                "sample": media.fingerprint(path),
                "kind": ("image", "video", "image", "audio")[i],
                "duration": 6,
            }
        write(self.p / "edit/catalog.json", self.data)

    def compare(self, *args):
        parser = argparse.ArgumentParser()
        compare.options(parser.add_subparsers())
        before = {f: f.read_bytes() for f in self.p.rglob("*") if f.is_file()}
        result = compare.execute(self.p, parser.parse_args(["sources", *args]))
        for path, content in before.items():
            self.assertEqual(content, path.read_bytes())
        page = self.p / result["sources"]
        self.assertTrue(page.exists())
        self.assertNotIn("__DATA__", page.read_text(encoding="utf8"))
        return read(page.with_suffix(".json"))

    def test_unmarked_stale_and_audio_only(self):
        rows = [
            {"id": k, "in": 0, "out": 1, "signature": s["signature"], "sample": s["sample"]}
            for k, s in list(self.data.items())[:2]
        ]
        rows[1]["sample"] = "stale"
        write(self.p / scene_notes.FILE, rows)
        write(self.p / "edit/timeline.json", {
            "shots": [{"id": "derived", "audio_id": "1"}],
            "derived": {"derived": {"inputs": [{"key": "2"}]}},
            "layers": [{"id": "3"}],
        })
        out = self.compare()
        self.assertEqual(out["counts"]["total"], 3)
        self.assertEqual(out["counts"]["unmarked"], 2)
        self.assertEqual(out["counts"]["unreferenced"], 1)
        a, b, c = out["rows"]
        self.assertEqual(a["day"], "2026-01-02")
        self.assertEqual(a["notes"], 1)
        self.assertEqual(b["refs"], ["声音"])
        self.assertEqual(b["notes"], 0)
        self.assertEqual(c["refs"], ["画面关联"])

    def test_unregistered_overlapping_roots_and_private_dirs(self):
        other = self.folder / "second"
        other.mkdir()
        for filename in ("b.mp4", "lens.insv", ".trashed.jpg", "ignore.txt"):
            (other / filename).touch()
        report = self.compare("--discover", str(other), "--discover", str(self.folder))
        self.assertEqual(report["counts"]["outside"], 2)
        self.assertEqual({row["status"] for row in report["outside"]}, {"待登记", "需另行核对格式"})
        self.assertEqual(self.compare()["outside"], [])

    @patch("filmcut.compare.media.frame")
    def test_no_thumbs_on_excluded_or_stale(self, frame):
        Path(self.data["0"]["path"]).unlink()
        Path(self.data["1"]["path"]).write_bytes(b"changed length")
        out = self.compare("--frames", "--exclude", "2")
        self.assertEqual(out["counts"]["status"], {"无法读取": 1, "原件已变": 1, "已排除": 1})
        frame.assert_not_called()
        with self.assertRaises(ValueError):
            self.compare("--exclude", "missing")

    @patch("filmcut.compare.media.frame")
    def test_multiframe_partial_failure(self, frame):
        frame.side_effect = [None, ValueError("no picture"), None, None, None]
        out = self.compare("--frames")
        self.assertEqual(frame.call_count, 5)
        self.assertEqual([len(r["images"]) for r in out["rows"]], [1, 2, 1])
        self.assertEqual(out["rows"][1]["status"], "抽帧不全")
        self.assertEqual(out["rows"][1]["failed"], 1)
        self.assertEqual(out["rows"][1]["images"][0]["at"], 3)

    def test_no_catalog_and_invalid_dates(self):
        (self.p / "edit/catalog.json").unlink()
        out = self.compare("--discover", str(self.folder))
        self.assertEqual(out["counts"]["outside"], 3)
        self.assertEqual(compare.day({"path": "20260231.jpg"}), "")
        self.assertEqual(compare.day({"path": "a.jpg", "created": "2025-02-01T00:00:00Z"}), "2025-02-01")
