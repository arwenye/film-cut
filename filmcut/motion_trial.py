"""Review packaging on the approved rough cut and adopt a whole track, reversibly."""

import json
import shutil
from pathlib import Path

from . import captions, config, motion
from .core import (
    check,
    current,
    data_hash,
    digest,
    ff,
    input_hashes,
    stamp,
    state,
    write,
)
from .edit import plan
from .trials import load_trial


def options(commands):
    sub = commands.add_parser(
        "motion", help="试看片头、人物条和动态信息"
    ).add_subparsers(dest="action", required=True)
    sub.add_parser("preview", help="在已审粗剪上试一份包装单").add_argument(
        "recipe", type=Path
    )
    for name in ("apply", "restore"):
        sub.add_parser(
            name, help="采用方案" if name == "apply" else "恢复采用前的包装"
        ).add_argument("trial")


def context(p):
    s = state(p)
    check(current(p, s) in ("screen", "final"), "先通过原声粗剪，再在该版本上试包装")
    cfg = config.project(p)
    inputs = input_hashes(p, "screen", cfg)
    check(inputs is not None, "请补齐声画审片输入")
    inputs.pop(motion.TRACK, None)
    inputs["motion#engine"] = motion.version()
    return data_hash(
        [s["approvals"]["rough"], digest(p / "edit/timeline.json"), cfg, inputs]
    )


def preview(p, spec, before, ctx, tl, total, cues):
    cfg = config.project(p)
    fps = tl["fps"]
    cards = motion.normalize(spec, fps, total)
    check(cards, "试映至少需要一项包装")
    rough = p / state(p)["renders"]["rough"]["file"]
    folder = p / "cache/motion" / stamp()
    folder.mkdir(parents=True)
    events, _ = captions.tracks(p, cfg, cues, total)
    notes = list(motion.warnings(cards, fps, events, cfg))
    caption = captions.export(p, folder, total, cfg, cues)
    w, h = config.size(cfg, False)
    with motion.frames(p, folder, cards, fps, total, w, h) as directory:
        for i, c in enumerate(cards):
            start, n = c["start"], c["count"]
            inputs = [["-ss", start / fps, "-t", n / fps, "-i", rough]]
            graph = [f"[0:v]fps={fps},setpts=PTS-STARTPTS,split[base][clean]"]
            stream = motion.overlay(
                inputs, graph, "base", [(start, 0, n)], directory, fps
            )
            if caption:
                for name in ("clean", stream):
                    graph.append(
                        f"[{name}]setpts=PTS+{start},ass=captions.ass,setpts=PTS-STARTPTS[{name}sub]"
                    )
            args = [arg for src in inputs for arg in src]
            args += ["-filter_complex", ";".join(graph)]
            for name, suffix in (("clean", "a"), (stream, "b")):
                args += [
                    "-map",
                    f"[{name}{'sub' if caption else ''}]",
                    "-map",
                    "0:a",
                    "-c:v",
                    "libx264",
                    "-crf",
                    16,
                    "-preset",
                    "veryfast",
                    "-c:a",
                    "aac",
                    f"{i}{suffix}.mp4",
                ]
            ff(p, *args, cwd=folder)
    check(ctx == context(p), "试映时工程有改动，请重新预览")
    write(folder / "trial.json", {"before": before, "after": spec, "context": ctx})
    page = Path(__file__).with_name("motion.html").read_text(encoding="utf8")
    payload = json.dumps(
        {"cards": cards, "notes": notes, "fps": fps, "trial": folder.name},
        ensure_ascii=False,
    ).replace("<", r"\u003c")
    write(folder / "review.html", page.replace("__DATA__", payload))
    return {
        "trial": folder.name,
        "review": (folder / "review.html").relative_to(p).as_posix(),
    }


def execute(p, a):
    ctx = context(p)
    tl, _, total, cues, _ = plan(p, True)
    path = p / motion.TRACK
    old = path.read_text(encoding="utf8") if path.exists() else None
    if a.action == "preview":
        return preview(p, config.load(a.recipe.expanduser()), old, ctx, tl, total, cues)
    trial = load_trial(p, "motion", a.trial)
    check(ctx == trial["context"], "粗剪、配置或声画输入已变，请重新预览")
    motion.normalize(trial["after"], tl["fps"], total)
    after = json.dumps(trial["after"], ensure_ascii=False, indent=2) + "\n"
    check(old in (trial["before"], after), "另一个包装方案已经生效，请先重新预览")
    new = after if a.action == "apply" else trial["before"]
    if old == new:
        return {"changed": False}
    folder = p / "history" / stamp()
    write(folder / "motion-change.json", {"trial": a.trial, "action": a.action})
    if old is not None:
        shutil.copyfile(path, folder / "motion.json")
    if new is None:
        path.unlink()
    else:
        write(path, new)
    return {
        "changed": True,
        "review_from": "screen",
        "backup": folder.relative_to(p).as_posix(),
    }
