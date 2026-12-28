"""Reference analysis and non-destructive trials, one lighting setup at a time."""

import json
import re
import shutil
from pathlib import Path

from . import config, grading
from .core import check, data_hash, digest, ff, num, probe, read, stamp, write
from .edit import region
from .media import IMAGE, VIDEO, catalog
from .render import picture_filters


def options(commands):
    cmd = commands.add_parser("color", help="本地参考分析、机位匹配与风格试色")
    modes = cmd.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("analyze", "仅看参考风格"),
        ("preview", "试色，不改镜头表"),
    ):
        sub = modes.add_parser(name, help=help_text)
        sub.add_argument("reference", type=Path)
        sub.add_argument("--start", type=float, default=0, help="参考视频起点秒")
        sub.add_argument("--end", type=float, help="参考视频终点秒")
        sub.add_argument(
            "--confirm-sdr", action="store_true", help="已人工核实缺标签视频是 SDR"
        )
        if name == "preview":
            sub.add_argument(
                "--camera",
                type=int,
                nargs="+",
                action="append",
                required=True,
                help="同机位同光线下的镜头序号，从 1 开始。每台重复此项，第一组为基准",
            )
            sub.add_argument(
                "--match", type=float, default=0.85, help="机位匹配强度 0 到 1"
            )
            sub.add_argument(
                "--strength", type=float, default=0.55, help="参考风格强度 0 到 1"
            )
    for name, help_text in (
        ("apply", "采纳已看过的试色"),
        ("restore", "恢复本次试色前的配色"),
    ):
        sub = modes.add_parser(name, help=help_text)
        sub.add_argument("trial", help="试色编号")
        if name == "apply":
            sub.add_argument(
                "--stage",
                choices=("match", "look"),
                required=True,
                help="只统一机位或同时采纳风格",
            )


def inspect_source(p, path, confirmed, warnings):
    image = path.suffix.lower() in IMAGE
    check(
        path.is_file() and (image or path.suffix.lower() in VIDEO),
        "请提供本地图片或视频文件",
    )
    info = probe(p, path)
    stream = next(
        (
            s
            for s in info["streams"]
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    check(stream, "文件缺少可用画面")
    transfer = stream.get("color_transfer")
    primaries = stream.get("color_primaries")
    matrix = stream.get("color_space")
    grading.sdr(transfer, primaries, matrix)
    if transfer in (None, "unknown") or primaries in (None, "unknown"):
        if image:
            warnings.add(
                "缺少完整色彩标签的截图按常见 sRGB 显示值估计。请先将 P3 或带特殊 ICC 的图片转成 sRGB。"
            )
        else:
            check(
                confirmed,
                f"{path.name} 缺少完整色彩标签。请先核实相机设置，确属 SDR 后加 --confirm-sdr",
            )
            warnings.add("缺标签视频按已确认的 SDR 处理，未标矩阵按 Rec.709 估计。")
    if not matrix and stream.get("codec_name") in ("mjpeg", "webp"):
        matrix = "bt470bg"
    return {
        "path": str(path),
        "space": matrix,
        "image": image,
        "duration": float(
            stream.get("duration") or info.get("format", {}).get("duration") or 0
        ),
    }


def samples(p, folder, source, times, warnings, shot=None):
    frames = []
    valid = []
    for t in times:
        raw = folder / "sample.rgb"
        vf = grading.equalizer(shot or {})
        vf.append("scale=128:72:flags=area" + grading.scale_options(source))
        args = [] if source["image"] else ["-ss", f"{t:.8f}"]
        ff(
            p,
            *args,
            "-i",
            source["path"],
            "-map",
            "0:V:0",
            "-vf",
            ",".join(vf),
            "-frames:v",
            1,
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            raw,
        )
        pixels = raw.read_bytes()
        raw.unlink()
        if len(pixels) != 128 * 72 * 3:
            continue
        frame = grading.measure(pixels)
        if frame is not None:
            frames.append(frame)
            valid.append(t)
    if len(frames) < len(times):
        warnings.add("部分采样无画面或接近全黑、全白，已略过。")
    result = grading.center(frames)
    if result["tone"][2] - result["tone"][0] < 0.12:
        warnings.add("部分画面明暗范围很窄，请核对是否适合作为参照。")
    if any(
        abs(x["tone"][1] - result["tone"][1]) > 0.20
        or any(abs(x[c][1] - result[c][1]) > 0.09 for c in ("red", "blue"))
        for x in frames
    ):
        warnings.add("采样间明暗或偏色变化明显，建议缩小参考时间段或按光线分组。")
    return result, valid


def analyze(p, folder, a, warnings):
    source = inspect_source(
        p, a.reference.expanduser().resolve(strict=True), a.confirm_sdr, warnings
    )
    if source["image"]:
        check(a.start == 0 and a.end is None, "截图不需要设置起止秒数")
        times = [0]
    else:
        end = source["duration"] if a.end is None else a.end
        check(
            0 <= a.start < end <= source["duration"],
            "参考时间段超出视频，请核对起止秒数",
        )
        times = [a.start + (end - a.start) * (i + 0.5) / 7 for i in range(7)]
    profile, valid = samples(p, folder, source, times, warnings)
    # Local thumbnail for the review page only. Reference audio never enters a cut.
    ff(
        p,
        *([] if source["image"] else ["-ss", valid[len(valid) // 2]]),
        "-i",
        source["path"],
        "-map",
        "0:V:0",
        "-frames:v",
        1,
        "-vf",
        "scale=480:-2",
        "-q:v",
        2,
        folder / "reference.jpg",
    )
    info = {"profile": profile, "sample_seconds": valid, "valid_frames": len(valid)}
    write(folder / "reference.json", info)
    return profile, len(valid)


def describe(profile):
    lo, _, hi = profile["tone"]
    contrast = (
        "反差明显" if hi - lo > 0.62 else "反差柔和" if hi - lo < 0.37 else "中等反差"
    )
    saturation = (
        "低彩度"
        if profile["sat"] < 0.10
        else "彩度较高"
        if profile["sat"] > 0.25
        else "中等彩度"
    )

    def cast(r, b):
        g = -(0.2126 * r + 0.0722 * b) / 0.7152
        if max(r, g, b) - min(r, g, b) < 0.022:
            return "接近中性"
        if g > max(r, b) + 0.025:
            return "偏绿"
        if g < min(r, b) - 0.025:
            return "偏品红"
        return "偏暖" if r > b else "偏冷"

    shades = [cast(r, b) for r, b in zip(profile["red"], profile["blue"])]
    return [
        contrast,
        saturation,
        *[k + v for k, v in zip(("暗部", "中间调", "亮部"), shades)],
    ]


def context(p, tl, cfg):
    return data_hash([tl, cfg, digest(p / "edit/catalog.json")])


def set_layer(shot, layer):
    if layer is None:
        shot.pop("color", None)
    else:
        grading.validate(layer)
        shot["color"] = layer


def compare_clip(p, folder, number, shot, source, cfg, variants, first):
    fps = cfg["fps"]
    frames = round(shot["dur"] * fps)
    check(
        frames > 0 and abs(shot["dur"] * fps - frames) < 0.0001, "试色镜头时长需要整帧"
    )
    w, h = config.size(cfg, False)
    width, height = [max(2, round(x / 3) * 2) for x in (w, h)]
    length = min(frames, 3 * fps)
    offset = frames - length if first else 0
    # One encoded strip, cropped in the browser. All views share the very same clock.
    graph = ["[0:V:0]split=3[a][b][c]"]
    for label, mode in zip("abc", ("before", "match", "look")):
        part = {**shot, "dur": length / fps}
        part.pop("fade_black", None)
        set_layer(part, variants[mode])
        filters = picture_filters(
            folder, part, source, fps, width, height, cfg["framing"], rec709=True
        )
        graph.append(f"[{label}]" + ",".join(filters) + f"[{label}1]")
    graph.append("[a1][b1][c1]hstack=inputs=3:shortest=1[v]")
    name = f"shot-{number}.mp4"
    ff(
        p,
        "-ss",
        shot["in"] + offset / fps,
        "-i",
        source["path"],
        "-filter_complex_threads",
        1,
        "-filter_complex",
        ";".join(graph),
        "-map",
        "[v]",
        "-an",
        "-c:v",
        "libx264",
        *grading.SIGNAL_709,
        "-crf",
        16,
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        name,
        cwd=folder,
    )
    video = probe(p, folder / name)["streams"][0]
    check(
        int(video.get("nb_frames", 0)) == length, "试色片帧数不足，请核对素材与时间范围"
    )
    return {
        "number": number,
        "file": name,
        "ratio": width / height,
        "source_in": round(shot["in"] + offset / fps, 3),
    }


def preview(p, folder, a, reference, warnings):
    data = catalog(p)
    cfg = config.project(p)
    tl = read(p / "edit/timeline.json")
    check(tl.get("fps", cfg["fps"]) == cfg["fps"], "剪辑单与项目帧率不一致，请先核对")
    shots = tl["shots"]
    binding = context(p, tl, cfg)
    num(a.match, 0, 1)
    num(a.strength, 0, 1)
    numbers = [n for group in a.camera for n in group]
    check(
        len(set(numbers)) == len(numbers)
        and all(1 <= i <= len(shots) for i in numbers),
        "每个镜头只能选一次，请用镜头表中的序号，从 1 开始",
    )
    profiles = []
    sources = {}
    for group in a.camera:
        measured = []
        for n in group:
            shot = shots[n - 1]
            record = region(data, shot, "video")
            if shot["id"] not in sources:
                sources[shot["id"]] = inspect_source(
                    p, Path(record["path"]), a.confirm_sdr, warnings
                )
            times = [shot["in"] + shot["dur"] * x for x in (0.2, 0.5, 0.8)]
            measured.append(
                samples(p, folder, sources[shot["id"]], times, warnings, shot)[0]
            )
        profiles.append(grading.center(measured))
    anchor = profiles[0]
    look = grading.fit(anchor, reference, a.strength)
    variants = {}
    for i, (group, profile) in enumerate(zip(a.camera, profiles)):
        if abs(profile["tone"][1] - anchor["tone"][1]) > 0.19:
            warnings.add("机位之间亮度差异较大，请确认是同一光线下可比的画面。")
        match = grading.fit(profile, anchor, a.match, camera=True)
        layer = {"version": 1, "match": match, "look": grading.NEUTRAL}
        for n in group:
            variants[str(n)] = {
                "before": shots[n - 1].get("color"),
                "match": layer if match != grading.NEUTRAL else None,
                "look": {**layer, "look": look}
                if match != grading.NEUTRAL or look != grading.NEUTRAL
                else None,
                "camera": i + 1,
            }
    clips = []
    for n in sorted(numbers):
        shot = shots[n - 1]
        options = variants[str(n)]
        clip = compare_clip(
            p,
            folder,
            n,
            shot,
            sources[shot["id"]],
            cfg,
            options,
            not clips and len(numbers) > 1,
        )
        clips.append({**clip, "camera": options["camera"]})
    check(
        binding == context(p, read(p / "edit/timeline.json"), config.project(p)),
        "试色期间工程改变，请重新试色",
    )
    write(
        folder / "trial.json",
        {"context": binding, "variants": variants, "profiles": profiles},
    )
    return clips, profiles


def commit(p, trial, stage):
    check(
        re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{6}", trial), "请提供本工程返回的试色编号"
    )
    folder = p / "cache/color" / trial
    trial_data = read(folder / "trial.json")
    variants = trial_data["variants"]
    path = p / "edit/timeline.json"
    tl = read(path)
    before = digest(path)
    possible = {"before", "match", "look"}
    changed = 0
    for number, choices in variants.items():
        check(1 <= int(number) <= len(tl["shots"]), "镜头数量已变，请重新预览")
        shot = tl["shots"][int(number) - 1]
        changed += choices[stage] != shot.get("color")
        possible = {k for k in possible if choices[k] == shot.get("color")}
        set_layer(shot, choices["before"])
    check(
        possible and context(p, tl, config.project(p)) == trial_data["context"],
        "镜头、配置或素材表已变，旧试色不可套用。请重新预览",
    )
    catalog(p)
    if stage in possible:
        return {"changed": 0}
    for number, choices in variants.items():
        set_layer(tl["shots"][int(number) - 1], choices[stage])
    check(digest(path) == before, "镜头表已改变，请重新预览")
    backup = p / "history" / stamp()
    backup.mkdir()
    shutil.copyfile(path, backup / "timeline.json")
    write(backup / "color.json", {"trial": trial, "stage": stage})
    write(path, tl)
    return {
        "changed": changed,
        "review_from": "edit",
        "backup": backup.relative_to(p).as_posix(),
    }


def color(p, a):
    if a.action in ("apply", "restore"):
        return commit(p, a.trial, "before" if a.action == "restore" else a.stage)
    folder = p / "cache/color" / stamp()
    folder.mkdir(parents=True)
    warnings = set()
    profile, count = analyze(p, folder, a, warnings)
    clips, profiles = (
        preview(p, folder, a, profile, warnings) if a.action == "preview" else ([], [])
    )
    summary = describe(profile)
    payload = {
        "clips": clips,
        "cameras": profiles,
        "match": getattr(a, "match", 0),
        "summary": summary,
        "profile": profile,
        "warnings": sorted(warnings),
        "count": count,
        "strength": getattr(a, "strength", 0),
        "trial": folder.name,
    }
    html = Path(__file__).with_name("color.html").read_text(encoding="utf8")
    write(
        folder / "index.html",
        html.replace(
            "__COLOR__", json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
        ),
    )
    result = {
        "review": (folder / "index.html").relative_to(p).as_posix(),
        "style": summary,
    }
    if clips:
        result["trial"] = folder.name
    if warnings:
        result["warnings"] = sorted(warnings)
    return result
