"""Exercise real review files locally. Desktop responses are fixtures, never user projects."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from filmcut import chatcut
from filmcut.core import decision, ff, init, read, state, write
from filmcut.media import scan
from filmcut.render import render


def project(name="trial"):
    return {
        "verification": {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"surface": "desktop", "projectId": name}),
                }
            ]
        },
        "toolNames": ["push_asset", "edit_item"],
    }


SCHEMA = {
    "tool": {
        "inputSchema": {
            "properties": {
                "projectId": {"type": "string"},
                "filePath": {"type": "string"},
            }
        }
    }
}


class Handoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name) / "模拟 交接 ' & 01"
        init(self.p, "仅合成测试")

    def rough(self):
        p = self.p
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            "color=gray:s=320x180:d=2:r=25",
            "-c:v",
            "libx264",
            p / "raw/private.mp4",
        )
        scan(p, [], False)
        k = next(iter(read(p / "edit/catalog.json")))
        write(
            p / "edit/timeline.json",
            {
                "shots": [
                    {"id": k, "in": 0.8, "dur": 0.4, "why": "private text"},
                    {"id": k, "in": 0.12, "dur": 0.64, "why": "other"},
                ]
            },
        )
        for stage in ("brief", "select", "edit"):
            decision(p, stage, "合成")
        render(p, "rough")
        with self.assertRaises(ValueError):
            chatcut.prepare(p, "rough")
        decision(p, "rough", "合成")
        return chatcut.prepare(p, "rough")

    def test_real_plan_and_stale(self):
        p = self.p
        data = self.rough()
        plan = read(p / data["plan"])
        self.assertEqual(
            plan["cuts"],
            [
                {"sourceIn": 0, "startFrame": 0, "durationFrames": 10},
                {"sourceIn": 400000, "startFrame": 10, "durationFrames": 16},
            ],
        )
        self.assertNotIn("private", json.dumps(plan))
        self.assertNotIn(str(p), json.dumps(plan))
        with self.assertRaises(ValueError):
            chatcut.prepare(p, "screen")
        saved = state(p)
        key = data["handoff"]
        with patch.object(chatcut, "request") as call:
            write(p / data["plan"], {**plan, "movie": "raw/private.mp4"})
            with self.assertRaises(ValueError):
                chatcut.send(p, key, "trial")
            write(p / data["plan"], plan)
            write(p / "edit/story.md", "修改")
            with self.assertRaises(ValueError):
                chatcut.send(p, key, "trial")
            call.assert_not_called()
        self.assertEqual(state(p), saved)

    def test_target_schema_duplicate_and_uncertain(self):
        p = self.p
        data = self.rough()
        key = data["handoff"]
        before = state(p)
        with patch.object(chatcut, "request", return_value=project("other")) as call:
            with self.assertRaisesRegex(ValueError, "活动项目"):
                chatcut.send(p, key, "trial")
            call.assert_called_once_with(p, "connect", "--no-install")
        with (
            patch.object(
                chatcut,
                "request",
                side_effect=[project(), {"tool": {"inputSchema": {}}}],
            ),
            self.assertRaisesRegex(ValueError, "参数"),
        ):
            chatcut.send(p, key, "trial")
        result = {"result": {"structuredContent": {"assetId": "asset-1"}}}
        with patch.object(
            chatcut, "request", side_effect=[project(), SCHEMA, result]
        ) as call:
            self.assertEqual(
                chatcut.send(p, key, "trial"), {"sent": True, "assetId": "asset-1"}
            )
            self.assertFalse(chatcut.send(p, key, "trial")["sent"])
            self.assertEqual(call.call_count, 3)
            call.assert_called_with(
                p,
                "tools",
                "call",
                "push_asset",
                payload={"filePath": str(p / data["movie"]), "projectId": "trial"},
            )
        with patch.object(
            chatcut, "request", side_effect=[project("new"), SCHEMA, ValueError("超时")]
        ) as call:
            with self.assertRaisesRegex(ValueError, "超时"):
                chatcut.send(p, key, "new")
            with self.assertRaisesRegex(ValueError, "待核对"):
                chatcut.send(p, key, "new")
            self.assertEqual(call.call_count, 3)
        self.assertEqual(state(p), before)

    @patch("filmcut.chatcut.shutil.which", return_value="npx")
    @patch("filmcut.chatcut.subprocess.run")
    def test_cli_contract(self, run, which):
        run.return_value = subprocess.CompletedProcess(
            [], 0, json.dumps({"ok": True, **project()}), ""
        )
        self.assertEqual(chatcut.connection(self.p)["projectId"], "trial")
        self.assertIn("--no-install", run.call_args.args[0])
        run.return_value = subprocess.CompletedProcess(
            [], 0, '{"ok":true,"result":{"isError":true}}', ""
        )
        with self.assertRaisesRegex(ValueError, "ChatCut"):
            chatcut.request(
                self.p, "tools", "call", "push_asset", payload={"filePath": "私人名字"}
            )
        self.assertNotIn("私人名字", str(run.call_args.args))
        self.assertEqual(
            json.loads(run.call_args.kwargs["input"]), {"filePath": "私人名字"}
        )
        run.side_effect = subprocess.TimeoutExpired("test", 1)
        with self.assertRaisesRegex(ValueError, "超时"):
            chatcut.connection(self.p)
