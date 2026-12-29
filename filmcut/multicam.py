"""One master clock, one local proxy. Cut decisions stay separate from the edit."""

import json
import math
from copy import deepcopy
from pathlib import Path

from . import config, delivery, media, trials
from .core import check, ff, num, probe, read, stamp, write
from .edit import plan


def verify(p, trial):
    cfg = config.project(p)
    tl = read(p / "edit/timeline.json")
    check(
        trial["context"] == trials.context(p, tl, cfg),
        "镜头、配置或素材有变，请重新预览同步",
    )
    data = read(p / "edit/catalog.json")
    for key in [trial["master"], *trial["angles"]]:
        media.verify_source(key, data[key])
    return data


def grid(p, folder, trial, data):
    fps, n = trial["fps"], trial["frames"]
    args = ["-ss", trial["start"], "-t", n / fps, "-i", data[trial["master"]]["path"]]
    graph = []
    for i, (key, angle) in enumerate(trial["angles"].items(), 1):
        src = data[key]
        lo, hi = angle["span"]
        args += ["-ss", angle["source"], "-t", (hi - lo) / fps, "-i", src["path"]]
        filters = [
            f"fps={fps}:start_time=0",
            *delivery.review_filters(src),
            "scale=480:270:force_original_aspect_ratio=decrease:force_divisible_by=2",
            "pad=480:270:(ow-iw)/2:(oh-ih)/2:black",
            "setsar=1",
            "format=yuv420p",
            "setpts=PTS-STARTPTS",
            f"trim=end_frame={hi - lo}",
            f"tpad=start={lo}:stop={n}:color=black",
            f"trim=end_frame={n}",
            f"setpts=N/({fps}*TB)",
        ]
        graph.append(f"[{i}:V:0]" + ",".join(filters) + f"[v{i}]")
    count = len(trial["angles"])
    cols = trial["cols"]
    stream = "[v1]"
    if count > 1:
        layout = "|".join(f"{j % cols * 480}_{j // cols * 270}" for j in range(count))
        streams = "".join(f"[v{j + 1}]" for j in range(count))
        graph.append(
            streams
            + f"xstack=inputs={count}:layout={layout}:fill=black:shortest=1[out]"
        )
        stream = "[out]"
    ff(
        p,
        *args,
        "-filter_complex",
        ";".join(graph),
        "-map",
        stream,
        "-map",
        "0:a:0",
        "-af",
        f"aresample=48000:async=1:first_pts=0,apad,atrim=end_sample={round(n * 48000 / fps)}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        20,
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        folder / "grid.mp4",
    )
    video = probe(p, folder / "grid.mp4")["streams"][0]
    check(
        int(video.get("nb_frames", 0)) == n,
        f"预览长度异常 {video.get('nb_frames')} 帧，预期 {n} 帧，请核实原片时间范围",
    )


def pick(p, a):
    sync = trials.load_trial(p, "sync", a.trial)
    check("master" in sync, "旧同步记录没有主声编号，请重新运行 sync preview")
    master = sync["master"]
    cfg = config.project(p)
    fps = read(p / "edit/timeline.json").get("fps", cfg["fps"])
    trial = {
        "context": sync["context"],
        "master": master,
        "fps": fps,
        "angles": {},
        "skipped": {},
    }
    data = verify(p, trial)
    src = data[master]
    start = round(num(a.start, 0, src["duration"]) * fps)
    end = min(
        round(num(a.end, 0, src["duration"] + 0.001) * fps),
        math.floor(src["duration"] * fps + 1e-6),
    )
    check(end > start, "请给主声范围内至少一帧的选片区间")
    trial.update(start=start / fps, frames=end - start)
    results = sync["results"]
    trial["names"] = {k: Path(data[k]["path"]).name for k in [master, *results]}
    if src["kind"] == "video":
        results = {master: {"offset": 0, "overlap": [0, src["duration"]]}, **results}
    for key, row in results.items():
        if "offset" not in row:
            trial["skipped"][key] = row["reason"]
            continue
        lag = row["offset"]
        first, last = row["overlap"]
        lo = max(start, math.ceil((first + lag) * fps - 1e-6))
        hi = min(end, math.floor((last + lag) * fps + 1e-6))
        if hi <= lo:
            trial["skipped"][key] = "选段内没有同步画面"
            continue
        trial["angles"][key] = {
            "span": [lo - start, hi - start],
            "source": round(lo / fps - lag, 9),
        }
    check(trial["angles"], "这段没有可靠同步的机位，请核对同步报告与主声时间")
    trial["cols"] = math.ceil(math.sqrt(len(trial["angles"])))
    folder = p / "cache/multicam" / stamp()
    folder.mkdir(parents=True)
    trial["trial"] = folder.name
    verify(p, trial)
    grid(p, folder, trial, data)
    verify(p, trial)
    write(folder / "trial.json", trial)
    html = Path(__file__).with_name("multicam.html").read_text(encoding="utf8")
    write(
        folder / "index.html",
        html.replace(
            "__DATA__", json.dumps(trial, ensure_ascii=False).replace("<", r"\u003c")
        ),
    )
    return {
        "review": (folder / "index.html").relative_to(p).as_posix(),
        "skipped": list(trial["skipped"]),
    }


def cuts(p, path):
    request = read(path)
    trial = trials.load_trial(p, "multicam", request["trial"])
    verify(p, trial)
    marks = request["cuts"]
    fps = trial["fps"]
    check(
        isinstance(marks, list) and marks and marks[0]["frame"] == 0, "请从首帧选择机位"
    )
    shots = []
    for i, mark in enumerate(marks):
        key = mark["id"]
        a = mark["frame"]
        b = marks[i + 1]["frame"] if i + 1 < len(marks) else trial["frames"]
        check(
            type(a) is int and type(b) is int and a < b and (b - a) / fps >= 0.04,
            "切点应按整帧递增，每段至少 0.04 秒",
        )
        check(key in trial["angles"], "机位未可靠同步")
        angle = trial["angles"][key]
        lo, hi = angle["span"]
        check(lo <= a and b <= hi, f"{key} 无法覆盖第 {a} 到 {b} 帧，请在停录前换机位")
        source = round(angle["source"] + (a - lo) / fps, 9)
        sound = round(trial["start"] + a / fps, 9)
        shots.append(
            {
                "id": key,
                "in": source,
                "dur": (b - a) / fps,
                "why": "同步选片",
                "audio_id": trial["master"],
                "sync": [source, sound],
            }
        )
    draft = {"fps": fps, "shots": shots}
    plan(p, trial=deepcopy(draft))
    target = p / "cache/multicam" / trial["trial"] / stamp() / "shots.json"
    write(target, draft)
    return {"draft": target.relative_to(p).as_posix(), "shots": len(shots)}
