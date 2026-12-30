"""Estimate source-clock offsets from local scratch audio. Never stretch a take."""

import tempfile
from pathlib import Path

from . import config, media, multicam, trials
from .core import check, ff, num, read, stamp, write

RATE = 4000


def options(commands):
    cmd = commands.add_parser("sync", help="按共同录音对齐机位、选片和导出草案")
    cmd.set_defaults(handler=execute)
    sub = cmd.add_subparsers(dest="action", required=True)
    preview = sub.add_parser("preview", help="测量主声与各机位的偏移和漂移")
    preview.add_argument("master", help="主声素材 ID")
    preview.add_argument("cameras", nargs="+", help="要对齐的视频 ID")
    preview.add_argument(
        "--guess", type=float, default=0, help="主声秒减画面秒，默认 0"
    )
    preview.add_argument("--search", type=float, default=60, help="猜测值两侧搜索秒数")
    pick = sub.add_parser("pick", help="在主声起止秒内对照同步机位")
    pick.add_argument("trial")
    pick.add_argument("start", type=float)
    pick.add_argument("end", type=float)
    sub.add_parser("cuts", help="将导出的机位选择转成镜头草案").add_argument(
        "file", type=Path
    )
    for op in ("apply", "restore"):
        sub.add_parser(op, help="采用或撤销本次同步").add_argument("trial")


def numpy():
    try:
        import numpy as np
    except ImportError:
        raise ValueError(
            "仅波形同步需要 NumPy，请用当前 Python 运行 -m pip install numpy"
        ) from None
    return np


def match(np, ref, clip, start, length, guess, radius):
    # A normalized sliding dot product, not a vote for the loudest moment.
    left = max(0, start + guess - radius)
    right = min(len(ref), start + guess + radius + length)
    row = {"camera": round((start + length / 2) / RATE, 5)}
    if right - left < length + RATE // 8:
        return dict(row, reason="搜索范围不足")
    needle = clip[start : start + length].astype(float)
    needle -= needle.mean()
    energy = (needle**2).sum()
    if energy < length * 1e-9:
        return dict(row, reason="静音")
    samples = ref[left:right].astype(float)
    # Only valid lags are used, so circular wraparound stays outside the slice.
    size = 1 << (len(samples) - 1).bit_length()
    dot = np.fft.irfft(
        np.fft.rfft(samples, size) * np.fft.rfft(needle, size).conj(), size
    )

    def sums(x):
        s = np.cumsum(np.r_[0.0, x])
        return s[length:] - s[:-length]

    power = sums(samples * samples) - sums(samples) ** 2 / length
    corr = np.abs(dot[: len(power)]) / np.sqrt(
        energy * np.maximum(power, 1e-9 * length)
    )
    peak = int(corr.argmax())
    score = float(corr[peak])
    margin = RATE // 50
    corr[max(0, peak - margin) : peak + margin + 1] = 0
    rival = float(corr.max())
    row.update(score=round(score, 3), rival=round(rival, 3))
    if not (score >= 0.32 and score >= rival * 1.35):
        return dict(row, reason="相关性低或重复峰")
    delta = left + peak - start
    return dict(row, offset=delta / RATE)


def measure(ref, clip, fps, guess, search):
    """Positive offset means the master recording started earlier."""
    np = numpy()
    guess, radius = round(guess * RATE), round(search * RATE)
    a, b = max(0, -guess - radius), min(len(clip), len(ref) - guess + radius)
    if b - a < 2 * RATE:
        return {"reason": "可比较录音不足两秒", "windows": []}
    length = min(RATE, (b - a) // 4)
    count = min(11, (b - a) // length)
    starts = np.linspace(a, b - length, count, dtype=int)
    rows = [match(np, ref, clip, int(t), length, guess, radius) for t in starts]
    good = [r for r in rows if "offset" in r]
    result = {"windows": rows}
    if len(good) < 3:
        return dict(result, reason="缺少三个可辨认的共同声音窗口")
    offsets = [r["offset"] for r in good]
    lag = round(float(np.median(offsets)) * RATE) / RATE
    spread = max(offsets) - min(offsets)
    result["drift_ms"] = round(spread * 1000, 2)
    if spread > 0.5 / fps:
        return dict(result, reason="窗口偏移相差超过半帧，可能漂移或中途停录")
    lo, hi = max(0, -lag), min(len(clip) / RATE, len(ref) / RATE - lag)
    within = [r for r in rows if lo <= r["camera"] <= hi]
    if len(good) * 2 < len(within) or good[-1]["camera"] - good[0]["camera"] < 0.5 * (
        hi - lo
    ):
        return dict(result, reason="共同声音覆盖不足，不能确认首尾一致")
    return dict(result, offset=lag, overlap=[round(lo, 6), round(hi, 6)])


def decode(p, np, src, path):
    # first_pts pads a delayed first audio packet relative to the source clock.
    ff(
        p,
        "-i",
        src["path"],
        "-map",
        "0:a:0",
        "-af",
        f"aresample={RATE}:async=1:first_pts=0,highpass=f=90",
        "-ac",
        1,
        "-c:a",
        "pcm_f32le",
        "-f",
        "f32le",
        path,
    )
    check(path.stat().st_size, "未能解码录音")
    return np.fromfile(path, dtype="<f4")


def listen(p, folder, index, master, camera, analysis):
    good = [r["camera"] for r in analysis["windows"] if "offset" in r]
    for j, t in enumerate([good[0], good[len(good) // 2], good[-1]]):
        start = max(analysis["overlap"][0], t - 1.25)
        out = f"{index}-{j}.wav"
        ff(
            p,
            "-ss",
            f"{start + analysis['offset']:.6f}",
            "-t",
            2.5,
            "-i",
            master["path"],
            "-ss",
            f"{start:.6f}",
            "-t",
            2.5,
            "-i",
            camera["path"],
            "-filter_complex",
            "[0:a:0]aformat=sample_rates=24000:channel_layouts=mono[l];"
            "[1:a:0]aformat=sample_rates=24000:channel_layouts=mono[r];"
            "[l][r]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR[out]",
            "-map",
            "[out]",
            "-map_metadata",
            -1,
            folder / out,
        )


def preview(p, a):
    np = numpy()
    num(a.guess, -86400, 86400)
    num(a.search, 0.25, 300)
    check(
        a.master not in a.cameras and len(set(a.cameras)) == len(a.cameras),
        "主声和各机位请用不同素材",
    )
    cfg = config.project(p)
    tl = read(p / "edit/timeline.json")
    fps = tl.get("fps", cfg["fps"])
    check(fps in (24, 25, 30, 50, 60), "请检查剪辑单帧率")
    ctx = trials.context(p, tl, cfg)
    data = read(p / "edit/catalog.json")
    ids = [a.master, *a.cameras]
    for key in ids:
        check(key in data, "请从已盘点素材选择机位和主声")
        media.verify_source(key, data[key])
        check(key == a.master or data[key]["kind"] == "video", f"{key} 需要视频")
    master = data[a.master]
    check(master["audio"], "主声素材没有音轨")
    folder = p / "cache/sync" / stamp()
    folder.mkdir(parents=True)
    notes = [
        "# 多机位对齐",
        f"主声 {a.master}。主声秒 = 画面源秒 + 偏移。试听左耳主声、右耳机内声。漂移为可靠窗口的最大偏移差。",
    ]
    results, variants, offsets = {}, {}, {}
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        tmp = Path(temp) / "mono.raw"
        ref = decode(p, np, master, tmp)
        for index, key in enumerate(a.cameras, 1):
            src = data[key]
            r = {"reason": "无机内声", "windows": []}
            if src["audio"]:
                tmp.unlink()
                r = measure(
                    ref,
                    decode(p, np, src, tmp),
                    fps,
                    a.guess,
                    a.search,
                )
            results[key] = r
            notes.append(f"## {key}")
            if "offset" in r:
                lag = offsets[key] = r["offset"]
                lo, hi = r["overlap"]
                hi = min(hi, src["duration"], master["duration"] - lag)
                r["overlap"] = [lo, hi]
                notes.append(f"偏移 {lag:+.5f} 秒，画面可用范围 {lo:.3f}–{hi:.3f} 秒。")
                listen(p, folder, index, master, src, r)
                notes.append(
                    "　".join(
                        f"[{name}]({index}-{j}.wav)"
                        for j, name in enumerate(["起段", "中段", "尾段"])
                    )
                )
                for i, shot in enumerate(tl["shots"], 1):
                    if shot["id"] != key:
                        continue
                    if {"audio_id", "sync", "audio_in"} & shot.keys():
                        notes.append(f"镜头 {i} 保留已有主声设置。")
                    elif shot["in"] < lo or shot["in"] + shot["dur"] > hi + 1e-7:
                        notes.append(f"镜头 {i} 主声覆盖不足，保留原声。")
                    else:
                        variants[str(i)] = {
                            "before": None,
                            "after": {
                                "audio_id": a.master,
                                "sync": [lo, round(lo + lag, 6)],
                            },
                        }
            else:
                notes.append("保留原声。" + r["reason"])
            if "drift_ms" in r:
                notes.append(f"漂移范围 {r['drift_ms']} ms。")
            notes.append(
                "|画面源秒|偏移秒|主峰 / 次峰|\n|---|---|---|\n"
                + "\n".join(
                    f"|{w['camera']}|{w.get('offset', w.get('reason'))}|{w.get('score', '—')} / {w.get('rival', '—')}|"
                    for w in r["windows"]
                )
            )
    for key in ids:
        media.verify_source(key, data[key])
    check(
        ctx == trials.context(p, read(p / "edit/timeline.json"), config.project(p)),
        "分析期间工程有改动，请重新预览",
    )
    notes.append(
        ("采用时只更改镜头 " + "、".join(variants) + "。请核对画面动作和唇形。")
        if variants
        else "本次没有可写入的镜头。镜头表编排后可重新预览。"
    )
    write(folder / "report.md", "\n\n".join(notes))
    write(
        folder / "trial.json",
        {"context": ctx, "master": a.master, "variants": variants, "results": results},
    )
    return {
        "trial": folder.name,
        "review": (folder / "report.md").relative_to(p).as_posix(),
        "offsets": offsets,
        "unmatched": [k for k in results if k not in offsets],
        "shots": list(map(int, variants)),
    }


def execute(p, a):
    if a.action == "pick":
        return multicam.pick(p, a)
    if a.action == "cuts":
        return multicam.cuts(p, a.file)
    if a.action == "preview":
        return preview(p, a)
    return trials.commit(
        p, "sync", a.trial, "after" if a.action == "apply" else "before", None
    )
