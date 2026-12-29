"""Create a sandbox screening from generated test patterns only."""

import json
import sys
from pathlib import Path

from .config import template
from .core import decision, ff, init, read, state, write
from .media import scan
from .render import render


def example(p):
    init(p, "审片练习 · 合成测试图与低电平噪声", {**template(), "target_seconds": 11})
    # init rejects any existing directory. No real project can be approved here.
    for i, pattern in enumerate(("testsrc2", "smptebars", "testsrc")):
        ff(
            p,
            "-f",
            "lavfi",
            "-i",
            f"{pattern}=size=640x360:rate=25:duration=5",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=pink:amplitude=0.018:d=5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            p / f"raw/{i}.mp4",
        )
    scan(p, [])
    ids = list(read(p / "edit/catalog.json"))
    reasons = [
        "先观察运动方向",
        "停在静态色条，感受前一刀是否太急",
        "回到运动，比较声音能否连接两个画面",
    ]
    shots = [
        {"id": key, "in": 0.2, "dur": d, "why": reason}
        for key, d, reason in zip(ids, [4, 3, 4], reasons)
    ]
    write(
        p / "edit/timeline.json",
        {"shots": shots, "layers": [], "protect": []},
    )
    for stage in ("brief", "select", "edit"):
        decision(p, stage, "仅自动测试图，模拟通过")
    render(p, "rough")
    decision(p, "rough", "仅自动测试图，模拟通过")
    write(
        p / "edit/subtitles.srt",
        """1
00:00:00,300 --> 00:00:03,500
审片练习　／　合成测试画面

2
00:00:04,300 --> 00:00:06,800
播放中可以点「想保留」或「走神了」

3
00:00:07,200 --> 00:00:10,700
看完再点「对照创作意图」
""",
    )
    render(p, "screen")
    return (p / state(p)["renders"]["screen"]["file"]).parent


if __name__ == "__main__":
    try:
        folder = example(
            Path(sys.argv[1] if len(sys.argv) > 1 else "projects/demo").resolve()
        )
        print(json.dumps({"review": str(folder / "review.html")}))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
