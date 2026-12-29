"""Shortlist possible hard cuts. Story, causality and blocking need a viewer."""

from html import escape
from itertools import permutations
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from . import config, delivery, scene_notes, scenes
from .core import check, ff, probe, read, write
from .edit import plan
from .render import segment


def edge(p, folder, n, shot, tail, data, cfg, fps, rec709):
    count = min(2 * fps, round(shot["dur"] * fps))
    offset = (shot["dur"] - count / fps) if tail else 0
    part = {**shot, "dur": count / fps, "in": shot["in"] + offset}
    if "audio_id" in part:
        part["audio_in"] += offset
    name = folder / f"{n}-{'tail' if tail else 'head'}.mov"
    segment(
        p,
        name,
        part,
        data,
        fps,
        *config.size(cfg, False),
        False,
        cfg["framing"],
        rec709,
    )
    src = {"path": str(name), "duration": part["dur"], "audio": True}
    frames, levels = scenes.measure(p, src, folder)
    width = max(2, round(fps * 0.24))
    group = frames[-width:] if tail else frames[:width]
    means = {
        k: round(median(getattr(f, k) for f in group), 2)
        for k in ("y", "u", "v", "delta")
    }
    has_audio = data[shot.get("audio_id", shot["id"])]["audio"]
    means["db"] = (
        levels[max(levels) if tail else min(levels)] if levels and has_audio else None
    )
    return name, means, part["dur"]


def difference(a, b):
    luma = abs(a["y"] - b["y"])
    color = abs(a["u"] - b["u"]) + abs(a["v"] - b["v"])
    motion = abs(a["delta"] - b["delta"])
    audio = (
        abs(a["db"] - b["db"]) if a["db"] is not None and b["db"] is not None else None
    )
    return (
        luma + 0.5 * color + motion + min(30, audio if audio is not None else 12),
        f"亮度差 {luma:.0f} · 色度差 {color:.0f} · 运动量差 {motion:.1f} · "
        + (f"声级差 {audio:.1f} dB" if audio is not None else "缺现场声"),
    )


def stitch(p, folder, parts, name, expected):
    write(folder / "list.txt", "".join(f"file '{s.name}'\n" for s in parts))
    ff(
        p,
        "-f",
        "concat",
        "-safe",
        "1",
        "-i",
        "list.txt",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        name + ".mp4",
        cwd=folder,
    )
    video = probe(p, folder / (name + ".mp4"))["streams"][0]
    check(
        int(video.get("nb_frames", 0)) == expected,
        "预览帧数不一致",
    )


def find(p, folder, a):
    cfg = config.project(p)
    if a.scenes:
        report = scenes.report_path(p, a.scenes)
        saved = read(report)
        tl = {
            "shots": [
                {k: row[k] for k in ("id", "in", "dur", "why")}
                for row in saved["highlights"]
            ]
        }
    else:
        tl = read(p / "edit/timeline.json")
    shots = tl["shots"]
    pool = list(dict.fromkeys(a.pool or range(1, len(shots) + 1)))
    check(
        2 <= len(pool) <= 24 and 1 <= min(pool) and max(pool) <= len(shots),
        "请用 --pool 圈定 2 到 24 个有效候选镜号",
    )
    check(a.anchor is None or a.anchor in pool, "起始镜号应在选定范围里")
    selected = [shots[i - 1] for i in pool]
    # These are alternative neighbours. Old transitions have no meaning here.
    for x in selected:
        x.pop("transition", None)
    candidates = {"fps": tl.get("fps", cfg["fps"]), "shots": selected}
    solved, data, *_ = plan(p, cfg=cfg, trial=candidates)
    by_number = dict(zip(pool, solved["shots"]))
    if a.scenes:
        for shot in selected:
            key = shot["id"]
            check(
                scene_notes.matches(saved["sources"][key], data[key]),
                "原片已变，请重新分镜",
            )
    fps = solved["fps"]
    rec709 = any(
        "color" in x or data[x["id"]]["transfer"] in delivery.CURVES for x in selected
    )
    edges = {}
    choices = []
    with TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        for i, j in permutations(pool, 2):
            if a.anchor is not None and a.anchor != i:
                continue
            left, right = by_number[i], by_number[j]
            if (
                left["id"] == right["id"]
                and max(left["in"], right["in"])
                < min(left["in"] + left["dur"], right["in"] + right["dur"]) - 1e-6
            ):
                continue
            for n, tail in ((i, True), (j, False)):
                if (n, tail) not in edges:
                    edges[n, tail] = edge(
                        p, work, n, by_number[n], tail, data, cfg, fps, rec709
                    )
            cost, note = difference(edges[i, True][1], edges[j, False][1])
            choices.append((cost, i, j, note))
        seen = set()
        rows = []
        for _, i, j, note in sorted(choices):
            if (j, i) in seen:
                continue
            seen.add((i, j))
            name = f"pair-{len(rows) + 1}"
            l, metrics_l, duration = edges[i, True]
            r, metrics_r, duration_r = edges[j, False]
            stitch(p, work, [l, r], name, round((duration + duration_r) * fps))
            (work / (name + ".mp4")).replace(folder / (name + ".mp4"))
            left, right = by_number[i], by_number[j]
            rows.append(
                {
                    "pair": [i, j],
                    "cut": duration,
                    "file": name + ".mp4",
                    "out": [left["id"], round(left["in"] + left["dur"], 6)],
                    "in": [right["id"], right["in"]],
                    "metrics": [metrics_l, metrics_r],
                    "note": note,
                }
            )
            if len(rows) == 3:
                break
    check(rows, "没有不重叠的候选，请换一组镜头")
    write(folder / "pairs.json", rows)
    html = [
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>接镜候选</title><style>body{background:#191b1c;color:#eee;font:16px/1.65 system-ui;width:min(92%,820px);margin:4% auto}video{width:100%;max-height:57vh;background:black}b{color:#f3c893}article{margin-bottom:48px}</style>
<h1>接镜候选</h1>先听硬切和主声，再看动作、视线与时间顺序是否说得通。差值只用于初筛。"""
    ]
    for row in rows:
        i, j = row["pair"]
        html.append(f'''<article><h2>{"推荐片段" if a.scenes else "镜头"} {i} → {j}</h2>
<video controls playsinline preload="metadata" src="{row["file"]}"></video>
<p><b>第 {row["cut"]:.3f} 秒切换</b>　原片 {escape(row["out"][0])} {row["out"][1]:.3f} → {escape(row["in"][0])} {row["in"][1]:.3f} 秒</p>
<p>{row["note"]}</p></article>''')
    write(folder / "index.html", "\n".join(html) + "</html>")
    return {
        "review": (folder / "index.html").relative_to(p).as_posix(),
        "pairs": [x["pair"] for x in rows],
    }
