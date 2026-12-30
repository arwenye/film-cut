"""Try extra source time at one cut and move the following film with it."""

import shutil
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from . import captions, config, joins, motion
from .core import (
    LIBRARY,
    MUSIC,
    check,
    data_hash,
    digest,
    num,
    read,
    shot_edges,
    stage_inputs,
    stamp,
    write,
)
from .edit import plan
from .library import include_tracks
from .media import catalog
from .render import window
from .trials import screen_context

TIMELINE = "edit/timeline.json"
TEXT = ("edit/subtitles.srt", "edit/narration.srt")
FILES = (TIMELINE, MUSIC, motion.TRACK, *TEXT)


def binding(p):
    return data_hash(
        [
            config.project(p),
            digest(p / "edit/catalog.json"),
            digest(p / TIMELINE),
            screen_context(p),
        ]
    )


def extend(p, tl, cfg, i, seconds, head=False):
    verified, data, total, _, _ = plan(p, cfg=cfg, trial=deepcopy(tl))
    fps = verified["fps"]
    frames = round(num(seconds) * fps)
    check(frames > 0, "延长时间需要至少一帧，请用秒数")
    delta = frames / fps
    at = shot_edges(verified["shots"], fps)[i]
    left, right = verified["shots"][i - 1 : i + 1]
    side = "后镜" if head else "前镜"
    for kind, (ka, a), (kb, b) in (
        ("画面", (left["id"], left["in"]), (right["id"], right["in"])),
        ("主声", joins.sound(left), joins.sound(right)),
    ):
        if kind == "主声" and not data[kb if head else ka]["audio"]:
            continue
        end = a + left["dur"]
        available = b if head else data[ka]["duration"] - end
        check(
            available + 1e-7 >= delta,
            f"{side}{kind}余量仅 {max(0, int((available + 1e-7) * fps))} 帧，请缩短或另选空镜",
        )
        lo, hi, used, stop = (
            (b - delta, b, a, end) if head else (end, end + delta, b, b + right["dur"])
        )
        check(
            ka != kb or hi <= used + 1e-7 or lo >= stop - 1e-7,
            f"延长会重放相邻镜的{kind}，可移动切点或另选空镜",
        )
    shot = tl["shots"][i if head else i - 1]
    shot["dur"] = (round(shot["dur"] * fps) + frames) / fps
    if head:
        for key in ("in", "audio_in"):
            if key in shot:
                shot[key] = max(0, round(shot[key] - delta, 9))
        if "transition" in left:
            tl["shots"][i - 1]["transition"]["to"][1] = shot["in"]

    def move(a, b, label, cut=at):
        check(
            not (a < cut - 1e-7 and b > cut + 1e-7),
            f"{label}跨过 {at:g} 秒接点，请先安排它的起落或换一个接点",
        )
        return delta if a >= cut - 1e-7 else 0

    def shift(item, label):
        a = item["at"]
        if move(a, a + item["dur"], label):
            item["at"] = round(a + delta, 9)

    for span in tl.get("protect", []):
        if move(*span, "保护区"):
            span[:] = [round(t + delta, 9) for t in span]
    for layer in tl.get("layers", []):
        shift(layer, "独立音轨")
    for shot in tl["shots"][i:]:
        if "still_frame" in shot:
            shift(shot["still_frame"], "静帧")
    changes = {TIMELINE: tl}
    original = read(p / MUSIC)
    music = deepcopy(original)
    for cue in music["cues"]:
        shift(cue, "配乐")
    if music != original:
        changes[MUSIC] = music
    if (p / motion.TRACK).exists():
        original = config.load(p / motion.TRACK)
        spec = deepcopy(original)
        for card, c in zip(spec["cards"], motion.normalize(spec, fps, total)):
            a = c["start"] / fps
            if move(a, a + c["count"] / fps, "包装"):
                card["at"] = (c["start"] + frames) / fps
        if spec != original:
            changes[motion.TRACK] = spec
    for name in TEXT:
        if (p / name).exists():
            rows = captions.subtitles(p / name, total)
            shifted = []
            for a, b, text in rows:
                offset = move(a, b, "字幕", round(at, 3))
                shifted.append((a + offset, b + offset, text))
            if shifted != rows:
                changes[name] = captions.format_srt(shifted)
    return changes, at, delta, total, fps


def preview(p, folder, tl, cfg, i, seconds, head):
    before = binding(p)
    changes, at, delta, total, fps = extend(p, deepcopy(tl), cfg, i, seconds, head)
    start, end = max(0, at - 5), min(total, at + 5)
    # Isolate the proposed tracks. Share original files through the existing catalog.
    with TemporaryDirectory(dir=folder) as temp:
        shadow = Path(temp)
        (shadow / "logs").mkdir()
        inputs = stage_inputs(p, "screen", cfg) + [
            TIMELINE,
            "edit/catalog.json",
            LIBRARY,
            "config.json",
        ]
        for name in inputs:
            if name in changes:
                write(shadow / name, changes[name])
            elif (p / name).is_file():
                (shadow / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p / name, shadow / name)
        after = binding(shadow)
        window(p, folder, tl, cfg, start, end, "before.mp4")
        try:
            window(shadow, shadow / "view", changes[TIMELINE], cfg, start, end + delta)
        finally:
            log = shadow / "logs/commands.jsonl"
            if log.exists():
                with (p / "logs/commands.jsonl").open("ab") as out:
                    out.write(log.read_bytes())
        (shadow / "view/preview.mp4").replace(folder / "after.mp4")
        trial = {"extend": delta, "before": before, "after": after, "files": {}}
        for name in changes:
            trial["files"][name] = {}
            for stage, root in (("before", p), ("after", shadow)):
                path = folder / stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / name, path)
                trial["files"][name][stage] = digest(path)
    check(before == binding(p), "工程有变，请重新预览")
    write(folder / "trial.json", trial)
    return {
        "id": folder.name,
        "cut": at - start,
        "time": at,
        "extra": delta,
        "head": head,
        "full": True,
        "index": i,
        "fps": fps,
        "labels": [
            f"原长 {total:.3f} 秒",
            ("后镜补回" if head else "前镜多留")
            + f" {delta:.3f} 秒 · 全片 {total + delta:.3f} 秒",
        ],
    }


def commit(p, trial, info, stage):
    folder = p / "cache/transition" / trial
    files = info["files"]
    check(TIMELINE in files and set(files) <= set(FILES), "试剪文件异常，请重新预览")
    current = binding(p)
    previous = "before" if stage == "after" else "after"
    if current == info[stage]:
        return {"changed": 0}
    check(current == info[previous], "镜头、配置、素材或声画已变，请重新预览")
    include_tracks(p, catalog(p), [c["id"] for c in read(p / MUSIC)["cues"]])
    for name, hashes in files.items():
        check(
            digest(folder / stage / name) == hashes[stage]
            and digest(p / name) == hashes[previous],
            "预览或工程文件有变，请重新预览",
        )
    backup = p / "history" / stamp()
    backup.mkdir()
    for name in files:
        shutil.copyfile(p / name, backup / Path(name).name)
    write(backup / "transition.json", {"trial": trial, "stage": stage})
    check(current == binding(p), "工程有变，请重新预览")
    written = []
    try:
        for name in files:
            path = p / name
            tmp = path.with_name("." + path.name + ".tmp")
            shutil.copyfile(folder / stage / name, tmp)
            tmp.replace(path)
            written.append(name)
        check(binding(p) == info[stage], "延长后的声画与预览不一致，已恢复原版")
    except Exception:
        for name in written:
            shutil.copyfile(backup / Path(name).name, p / name)
        raise
    return {
        "changed": 1,
        "review_from": "edit",
        "backup": backup.relative_to(p).as_posix(),
    }
