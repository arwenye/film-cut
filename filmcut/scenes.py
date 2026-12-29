"""Local shot boundaries and review suggestions. Never write an edit decision."""

import json
import math
import re
import tempfile
from collections import Counter
from itertools import groupby, pairwise
from pathlib import Path
from statistics import median
from typing import NamedTuple
from urllib.parse import quote

from . import config, delivery, scene_notes
from .core import check, data_hash, digest, ff, num, read, stamp, write
from .media import verify_source

# These labels explain the selection window, not the reason for a cut.
RISE, FALL = "原声抬起", "原声回落"
SETTLE, MOVE = "画面由动转静", "画面变化集中"
STILL, WATCH = "平稳画面，适合留白", "画面有层次，复看动作"
PICK_LABELS = {RISE, FALL, SETTLE, MOVE, STILL, WATCH}


def options(commands):
    cmd = commands.add_parser("scenes", help="分镜、选片、保存标记和查找看片记录")
    cmd.add_argument("ids", nargs="*", help="素材 ID，省略时分析已盘点的全部视频")
    action = cmd.add_mutually_exclusive_group()
    action.add_argument("--marks", type=Path, help="核对选片页导出的标记文件")
    action.add_argument("--find", metavar="词", help="从本片已记录的选段查找，空格分词")
    action.add_argument(
        "--describe",
        nargs=3,
        metavar=("起秒", "止秒", "描述"),
        action="append",
        help="给一个视频的源时间段记下看片描述，可重复",
    )
    cmd.add_argument(
        "--save", action="store_true", help="把核对通过的 --marks 变更记入本片"
    )
    cmd.add_argument("--limit", type=int, default=12, help="最多推荐几段，默认 12")
    cmd.add_argument(
        "--threshold",
        type=float,
        default=22.0,
        help="切分阈值 5–80，越低越灵敏，默认 22",
    )


def metadata(path):
    # Both filters use a microsecond time base. pts_time loses precision on long takes.
    with path.open(encoding="utf8", errors="replace") as stream:
        row = {}
        for line in stream:
            if line.startswith("frame:"):
                if row:
                    yield row
                match = re.search(r"\bpts:\s*(-?\d+)", line)
                check(match, "缺少有效时间戳，请检查原片")
                row = {"time": int(match[1]) / 1_000_000}
            elif line.startswith(("lavfi.signalstats.", "lavfi.astats.Overall.")):
                key, _, value = line.partition("=")
                row[key.rsplit(".", 1)[-1]] = float(value)
        if row:
            yield row


class Frame(NamedTuple):
    time: float
    delta: float
    y: float
    u: float
    v: float
    contrast: float


def measure(p, src, folder):
    # Decode once at native frame times. Keep only small statistics, never raw frames.
    vf = "scale=128:72:out_range=tv,format=yuv420p,settb=AVTB,signalstats,metadata=print:file=video.txt"
    args = ["-map", "0:V:0", "-vf", vf]
    if src["audio"]:
        af = (
            "aresample=8000,aformat=channel_layouts=mono,asetnsamples=n=2000:p=0,asettb=AVTB,"
            "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level,"
            "ametadata=print:file=audio.txt"
        )
        args += ["-map", "0:a:0", "-af", af]
    ff(
        p,
        "-xerror",
        "-filter_threads",
        1,
        "-i",
        src["path"],
        *args,
        "-f",
        "null",
        "-",
        cwd=folder,
    )
    frames = [
        Frame(
            r["time"],
            r["YDIF"] + 0.4 * (r["UDIF"] + r["VDIF"]),
            r["YAVG"],
            r["UAVG"],
            r["VAVG"],
            r["YHIGH"] - r["YLOW"],
        )
        for r in metadata(folder / "video.txt")
        if 0 <= r["time"] < src["duration"]
    ]
    check(
        frames and all(a.time <= b.time for a, b in pairwise(frames)),
        "未解出有效连续的画面时间戳，请检查视频",
    )
    audio = {}
    if src["audio"]:
        for r in metadata(folder / "audio.txt"):
            audio[round(r["time"] * 4)] = max(-80, r["RMS_level"])
    return frames, audio


def boundaries(frames, duration, threshold):
    """Reject sustained motion and quick excursions back to the previous image."""
    yield 0
    last = 0
    skip = 0
    for i, f in enumerate(frames):
        if not i or i <= skip or f.delta < threshold:
            continue
        context = frames[max(0, i - 4) : i] + frames[i + 1 : i + 5]
        if f.delta < 2.5 * median(x.delta for x in context):
            continue
        before = frames[i - 1]
        for j in range(i + 1, len(frames)):
            after = frames[j]
            if after.time - f.time > 0.18:
                break
            if (
                after.delta >= threshold
                and abs(after.y - before.y)
                + abs(after.u - before.u)
                + abs(after.v - before.v)
                < 16
            ):
                skip = j
                break
        if skip < i and min(f.time - last, duration - f.time) >= 0.25:
            yield i
            last = f.time
    yield len(frames)


def cues(frames, audio, threshold):
    # Ignore the cut itself. Compare each quarter second to its local surroundings.
    bins = []
    for k, group in groupby(frames, lambda f: int(f.time * 4)):
        rows = list(group)
        # A rejected cut can still be fast motion. Keep its delta in the median.
        motion = [r.delta for r in rows if r is not frames[0]]
        bins.append((k, median(motion or [0]), median(r.contrast for r in rows)))
    for i, (k, move, contrast) in enumerate(bins):
        left, right = bins[max(0, i - 4) : i], bins[i + 1 : i + 5]
        prior = median([v for _, v, _ in left] or [move])
        later = median([v for _, v, _ in right] or [move])
        why = []
        score = 0
        # Relative changes matter more than absolute volume. Do not invent silence
        # at the start/end of a recording or when no sound stream is present.
        levels = [audio[j] for j, _, _ in left if j in audio]
        if k in audio and len(levels) >= 2:
            baseline = median(levels)
            db = audio[k] - baseline
            if abs(db) >= 9 and max(audio[k], baseline) >= -48:
                score += 1 + min(2, abs(db) / 15)
                why.append(RISE if db > 0 else FALL)
        if prior > 1.5 and max(move, later) < prior * 0.35 and len(right) >= 2:
            score += 2.5
            why.append(SETTLE)
        elif (
            move > 1.5
            and move > 1.8 * min(prior, later)
            and max(move, prior, later) < threshold
        ):
            score += min(2, move / 3 + 0.5)
            why.append(MOVE)
        still = not why and contrast >= 12 and max(move, prior, later) < 1
        if contrast >= 12:
            score += min(1, contrast / 100)
            if not why and move < threshold:
                why.append(STILL if still else WATCH)
        if why:
            yield score, k / 4 + 0.125, "、".join(why), still


def suggest(scene, frames, audio, threshold, seconds, fps):
    start, end = scene["in"], scene["out"]
    length = math.floor(min(end - start, seconds) * fps + 1e-7)
    if length < fps:
        return []
    dur = round(length / fps, 9)
    picks = []
    occupied = set()

    def priority(item):
        score, at, _, _ = item
        # Keep the onset of a sustained event. For steady shots prefer the middle.
        return -score, at if score > 1 else abs(at - (start + end) / 2)

    def add(begin, duration, cue):
        score, at, why, still = cue
        picks.append(
            {
                "id": scene["id"],
                "scene": scene["scene"],
                "in": round(begin, 9),
                "at": at,
                "dur": duration,
                "why": why,
                "score": round(score, 3),
                "still": still,
            }
        )

    ranked = sorted(cues(frames, audio, threshold), key=priority)
    steady = {}
    for cue in ranked:
        score, at, _, still = cue
        if still:
            steady[int(at * 4)] = cue
        if score <= 1 or not start <= at < end:
            continue
        begin = max(start, min(at - dur / 2, end - dur))
        bins = range(math.floor(begin * 4), math.ceil((begin + dur) * 4))
        if occupied.isdisjoint(bins):
            occupied.update(bins)
            add(begin, dur, cue)

    # Keep one continuous pause outside the event windows. Never label a whole
    # moving clip as still on the strength of a single quiet quarter-second.
    available = sorted(steady.keys() - occupied)
    runs = groupby(enumerate(available), key=lambda pair: pair[1] - pair[0])
    longest = max(([k for _, k in group] for _, group in runs), key=len, default=[])
    if longest:
        a, b = max(start, longest[0] / 4), min(end, (longest[-1] + 1) / 4)
        span = min(dur, round(math.floor((b - a) * fps + 1e-7) / fps, 9))
        if span >= min(dur, 2):
            add((a + b - span) / 2, span, steady[longest[len(longest) // 2]])
    if not picks:
        for cue in ranked:
            if not cue[3] and start <= cue[1] < end:
                add(max(start, min(cue[1] - dur / 2, end - dur)), dur, cue)
                break
    return picks


def analyze(p, key, src, threshold, seconds, fps, cache):
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        frames, audio = measure(p, src, Path(tmp))
    scenes, picks = [], []
    cuts = boundaries(frames, src["duration"], threshold)
    for n, (a, b) in enumerate(pairwise(cuts), 1):
        start = frames[a].time if a else 0
        end = frames[b].time if b < len(frames) else src["duration"]
        scene = {"id": key, "scene": n, "in": start, "out": end}
        scenes.append(scene)
        picks.extend(suggest(scene, frames[a:b], audio, threshold, seconds, fps))
    return {"scenes": scenes, "picks": picks}


def shortlist(picks, limit):
    # Surface each source's best event before filling remaining slots with repeats.
    first, more, seen = [], [], set()
    for item in sorted(picks, key=lambda r: -r["score"]):
        k = (item["id"], item["score"] > 1)
        (more if k in seen else first).append(item)
        seen.add(k)
    ranked = sorted(first + more, key=lambda r: r["score"] <= 1)
    chosen = ranked[:limit]
    if limit >= 2 and not any(r["still"] for r in chosen):
        pause = next((r for r in ranked[limit:] if r["still"]), None)
        if pause:
            chosen[-1] = pause
    return chosen


def preview(p, cache, pick, src, fps):
    dst = cache / (data_hash([2, pick["in"], pick["dur"], fps]) + ".mp4")
    if not dst.is_file():
        # A seek between two frames can otherwise delay the first image by a frame.
        filters = [
            f"fps={fps}:start_time=0",
            f"trim=end_frame={round(pick['dur'] * fps)}",
        ]
        if src.get("transfer") in delivery.CURVES:
            filters.extend(delivery.review_filters(src))
        filters.extend(
            [
                "scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2",
                "format=yuv420p",
            ]
        )
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / "preview.mp4"
            ff(
                p,
                "-ss",
                pick["in"],
                "-t",
                pick["dur"],
                "-i",
                src["path"],
                "-map",
                "0:V:0",
                "-map",
                "0:a:0?",
                "-vf",
                ",".join(filters),
                "-c:v",
                "libx264",
                "-crf",
                23,
                "-preset",
                "veryfast",
                "-c:a",
                "aac",
                "-ac",
                2,
                "-ar",
                48000,
                "-map_metadata",
                -1,
                part,
            )
            part.replace(dst)
    return "../" + cache.name + "/" + dst.name


def report_path(p, version):
    check(
        isinstance(version, str) and re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{6}", version),
        "请提供选片页的版本编号",
    )
    path = p / "cache/scenes" / version / "scenes.json"
    check(path.is_file(), "未找到对应选片版本，请核对工程或重新选片")
    return path


def check_marks(p, path, data, *, save=False):
    marks = read(path.expanduser())
    check(
        isinstance(marks, dict)
        and isinstance(marks.get("version"), str)
        and isinstance(marks.get("selections"), list)
        and isinstance(marks.get("notes", []), list)
        and isinstance(marks.get("removed", []), list)
        and (marks["selections"] or marks.get("notes") or marks.get("removed")),
        "需要选片页导出的版本和保留标记或镜头说明",
    )
    notes = marks.get("notes", [])
    for i, note in enumerate(notes, 1):
        check(
            isinstance(note, dict)
            and isinstance(note.get("text"), str)
            and note["text"].strip()
            and len(note["text"]) <= 500,
            f"第 {i} 条镜头说明需为 1–500 字的文字",
        )
    source = report_path(p, marks["version"])
    report = read(source)
    previous = {scene_notes.span(r): r for r in report.get("saved", [])}
    ranges = {
        (r["scene"], scene_notes.span(r))
        for rows in (report["scenes"], report["highlights"], report.get("saved", []))
        for r in rows
    }
    removed = marks.get("removed", [])
    entries = marks["selections"] + notes + removed
    for i, mark in enumerate(entries, 1):
        check(
            isinstance(mark, dict) and isinstance(mark.get("id"), str),
            f"第 {i} 条标记缺少素材 ID",
        )
        key = mark["id"]
        src = report["sources"].get(key)
        check(
            src
            and key in data
            and mark.get("sample") == src["sample"] == data[key]["sample"]
            and src["signature"] == data[key]["signature"],
            f"第 {i} 条素材已变化或失效，请重做分镜",
        )
        check(
            type(mark.get("scene")) is int
            and (
                mark["scene"],
                (key, num(mark.get("in")), round(num(mark.get("out")), 9)),
            )
            in ranges,
            f"第 {i} 条标记不在该版选片范围内",
        )
    for key in {mark["id"] for mark in entries}:
        verify_source(key, data[key])
    for r in removed:
        check(
            r.get("field") in ("kept", "text")
            and r["field"] in previous.get(scene_notes.span(r), {}),
            "只能取消本页已有的标记或说明",
        )
    changes = [
        *((scene_notes.span(r), "kept", True) for r in marks["selections"]),
        *((scene_notes.span(r), "text", r["text"]) for r in notes),
        *((scene_notes.span(r), r["field"], None) for r in removed),
    ]
    return {
        **(scene_notes.save(p, data, changes, previous) if save else {}),
        **({"removed": len(removed)} if removed else {}),
        "matched": len(marks["selections"]),
        **({"notes": len(notes)} if notes else {}),
        "review": source.with_name("index.html").relative_to(p).as_posix(),
    }


def execute(p, args):
    num(args.limit, 1, 100)
    num(args.threshold, 5, 80)
    index = p / "edit/catalog.json"
    check(index.is_file(), "请先运行 scan 盘点视频")
    data = read(index)
    save = getattr(args, "save", False)
    check(not save or args.marks, "--save 需要同时指定 --marks 文件")
    if args.marks:
        check(not args.ids, "核对标记时请省略素材 ID")
        return check_marks(p, args.marks, data, save=save)
    keys = list(dict.fromkeys(args.ids)) or [
        k for k, r in data.items() if r["kind"] == "video"
    ]
    check(keys, "未找到视频，请先 scan 视频所在目录")
    for key in keys:
        check(key in data and data[key]["kind"] == "video", f"{key} 不是已盘点的视频")
    if getattr(args, "find", None) is not None:
        return scene_notes.find(p, data, set(args.ids), args.find, args.limit)
    if getattr(args, "describe", None):
        check(len(args.ids) == 1, "请指定一个视频 ID 和要记录的源时间")
        return scene_notes.describe(p, data, keys[0], args.describe)
    for key in keys:
        verify_source(key, data[key])
    cfg = config.project(p)
    lo, hi = cfg.get("shot_seconds", [4, 14])
    seconds = min(12, max(2, min(hi, max(lo, 6))))
    root = p / "cache/scenes"
    folder = root / stamp()
    sources, caches, scenes, picks, issues = {}, {}, [], [], []
    log = "logs/scenes.jsonl"

    def record(**details):
        with (p / log).open("a", encoding="utf8") as out:
            out.write(
                json.dumps(
                    {"run": folder.name, "at": stamp(), **details}, ensure_ascii=False
                )
                + "\n"
            )

    # Only read full files for potential duplicates. A sample alone cannot prove identity.
    samples = {k: (data[k]["signature"][0], data[k]["sample"]) for k in keys}
    counts = Counter(samples.values())
    originals = {}
    for pos, key in enumerate(keys, 1):
        src = data[key]
        params = [
            2,  # Analysis format and scoring version.
            key,
            {name: val for name, val in src.items() if name != "path"},
            args.threshold,
            seconds,
            cfg["fps"],
        ]
        cache = caches[key] = root / data_hash(params)
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / "analysis.json"
        record(id=key, video=pos, total=len(keys), cached=path.is_file())
        try:
            sha = digest(Path(src["path"])) if counts[samples[key]] > 1 else None
            original = originals.get(sha)
            if original:
                result = {
                    "scenes": [{**scene, "id": key} for scene in original],
                    "picks": [],
                }
            elif path.is_file():
                result = read(path)
            else:
                result = analyze(
                    p, key, src, args.threshold, seconds, cfg["fps"], cache
                )
                verify_source(key, src)
                write(path, result)
        except (OSError, ValueError) as error:
            record(id=key, error=str(error))
            issues.append(f"{key} 分析失败")
            continue
        scenes.extend(result["scenes"])
        picks.extend(result["picks"])
        sources[key] = {
            "name": Path(src["path"]).name,
            "audio": src["audio"],
            "sample": src["sample"],
            "signature": src["signature"],
        }
        if original:
            sources[key]["duplicate_of"] = original[0]["id"]
        elif sha:
            originals[sha] = result["scenes"]
        record(id=key, scenes=len(result["scenes"]))

    check(scenes, f"没有可用的分镜，请检查视频及 FFmpeg，详见 {log}")
    highlights = shortlist(picks, args.limit)
    for item in highlights:
        key = item["id"]
        try:
            item["preview"] = preview(p, caches[key], item, data[key], cfg["fps"])
        except (OSError, ValueError) as error:
            record(id=key, error=str(error))
            issues.append(f"{key} 第 {item['scene']} 镜预览失败，请查原片")
    latest = read(index)
    for key in sources:
        check(latest.get(key) == data[key], "分析时素材表发生变化，请重新运行 scenes")
        verify_source(key, data[key])
    report = {
        "version": folder.name,
        "sources": sources,
        "scenes": scenes,
        "highlights": highlights,
        "warnings": issues,
    }
    saved = scene_notes.for_page(p, sources)
    if saved:
        report["saved"] = saved
    write(folder / "scenes.json", report)
    # Absolute paths belong only on the local review page, never in exported selections.
    for key, src in sources.items():
        path = Path(data[key]["path"])
        src["uri"] = (
            "../../../" + quote(path.relative_to(p).as_posix())
            if path.is_relative_to(p)
            else path.as_uri()
        )
    template = Path(__file__).with_name("scenes.html").read_text(encoding="utf8")
    payload = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c")
    write(folder / "index.html", template.replace("__SCENES__", payload))
    summary = {
        "videos": len(sources),
        "scenes": len(scenes),
        "highlights": len(highlights),
        "review": (folder / "index.html").relative_to(p).as_posix(),
    }
    if saved:
        summary["saved"] = len(saved)
    if issues:
        summary.update(warnings=len(issues), log=log)
    record(**summary)
    return summary
