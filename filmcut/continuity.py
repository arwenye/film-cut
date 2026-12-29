"""Compare small runs of graded frames either side of a picture cut."""

from statistics import median

from . import config, delivery, grading
from .core import check, ff, stamp, write
from .render import picture_filters


def stats(raw):
    # Retain near-clipping information even for all-black/all-white images.
    rgb = list(zip(raw[::3], raw[1::3], raw[2::3]))
    values = {
        "暗部": sum(max(x) <= 9 for x in rgb) / len(rgb),
        "高光": sum(min(x) >= 250 for x in rgb) / len(rgb),
    }
    profile = grading.measure(raw)
    if profile:
        values.update(
            {
                "亮度": profile["tone"][1],
                "饱和度": profile["sat"],
                "红偏": profile["red"][1],
                "蓝偏": profile["blue"][1],
            }
        )
    return values


def compare(left, right):
    flags = []
    for k, threshold in (
        ("亮度", 0.12),
        ("饱和度", 0.10),
        ("红偏", 0.065),
        ("蓝偏", 0.065),
        ("高光", 0.12),
        ("暗部", 0.18),
    ):
        if k in left and k in right:
            delta = right[k] - left[k]
            if abs(delta) >= threshold:
                flags.append(f"{k} {delta:+.0%}")
    if "亮度" not in left or "亮度" not in right:
        flags.append("接近全黑或全白，需看片")
    return flags


def sample(p, folder, label, shot, src, cfg, fps, tail, rec709):
    # Exclude fades, subtitles, joins and graphics. Measure the underlying plate.
    n = min(3, round(shot["dur"] * fps))
    start = shot["in"] + (shot["dur"] - n / fps if tail else 0)
    w, h = config.size(cfg, False)
    vf = picture_filters(
        folder,
        {**shot, "fade_black": 0, "dur": n / fps},
        src,
        fps,
        w,
        h,
        cfg["framing"],
        rec709,
    )
    graph = (
        "[0:V:0]"
        + ",".join(vf)
        + ",split[still][s];[s]scale=96:54:flags=area,format=rgb24[raw]"
    )
    ff(
        p,
        "-ss",
        f"{start:.9f}",
        "-i",
        src["path"],
        "-filter_complex",
        graph,
        "-map",
        "[still]",
        "-frames:v",
        1,
        "-q:v",
        3,
        label + ".jpg",
        "-map",
        "[raw]",
        "-frames:v",
        n,
        "-f",
        "rawvideo",
        "sample.rgb",
        cwd=folder,
    )
    raw = folder / "sample.rgb"
    pixels = raw.read_bytes()
    raw.unlink()
    size = 96 * 54 * 3
    check(len(pixels) == size * n, f"{label} 未取得完整采样，请核实源入出点")
    rows = [stats(pixels[k : k + size]) for k in range(0, len(pixels), size)]
    return {
        "source": round(start, 6),
        "image": label + ".jpg",
        "values": {
            k: round(median(row[k] for row in rows), 4)
            for k in rows[0]
            if all(k in row for row in rows)
        },
    }


def review(p, tl, data, cfg, a):
    shots = tl["shots"]
    cuts = set(a.cuts or range(1, len(shots)))
    check(cuts and min(cuts) > 0 and max(cuts) < len(shots), "请指定相邻镜头之间的接点")
    fps = tl["fps"]
    rec709 = any(
        "color" in x or data[x["id"]]["transfer"] in delivery.CURVES for x in shots
    )
    folder = p / "cache/color" / (stamp() + "-check")
    folder.mkdir(parents=True)
    rows = []
    frame = 0
    for i, left in enumerate(shots[:-1], 1):
        frame += round(left["dur"] * fps)
        if i not in cuts:
            continue
        pair = []
        notes = []
        for side, shot in enumerate((left, shots[i])):
            src = data[shot["id"]]
            if delivery.signal(src):
                notes.append("HDR 按 SDR 审片映射")
            else:
                check(
                    a.confirm_sdr
                    or all(
                        src.get(k) not in (None, "unknown")
                        for k in ("transfer", "primaries")
                    ),
                    f"镜头 {i + side} 缺标签，核实为 SDR 后加 --confirm-sdr",
                )
            pair.append(
                sample(p, folder, f"{i}-{side}", shot, src, cfg, fps, side == 0, rec709)
            )
        if "transition" in left or left.get("fade_black") or shots[i].get("fade_black"):
            notes.append("有转场或黑场，另看完整预览")
        if "still_frame" in left or "still_frame" in shots[i]:
            notes.append("取样来自底层镜头，有静帧时另看完整预览")
        rows.append(
            {
                "cut": i,
                "at": round(frame / fps, 6),
                "sides": pair,
                "flags": compare(*(r["values"] for r in pair)),
                "notes": sorted(set(notes)),
            }
        )
    write(folder / "checks.json", rows)
    issues = [r["cut"] for r in rows if r["flags"]]
    page = [
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>色彩连续性</title><style>body{background:#171717;color:#eee;margin:4% auto;width:min(94%,1080px);font:16px/1.6 system-ui}article{border-top:1px solid #555;margin:32px 0}img{width:49%;vertical-align:middle}b,a{color:#f7c993}a{white-space:nowrap}small{color:#bbb}</style>
<h1>色彩连续性</h1><p>按片序看。同一场先比人脸、墙面或衣服。跨段变色可能有意，结合前后情绪判断。这里显示已调色的底片，不含转场、字幕和包装。</p>""",
        f"<p>检查 {len(rows)} 处，建议复核 {len(issues)} 处。百分数为归一化指标的差值。</p>",
    ]
    if issues:
        page.append(
            "跳到提示处　"
            + "　".join(f'<a href="#cut-{i}">{i} → {i + 1}</a>' for i in issues)
        )
    for r in rows:
        i = r["cut"]
        page.append(
            f"<article id='cut-{i}'><h2>镜头 {i} → {i + 1}　{r['at']:.3f} 秒</h2><b>{'　'.join(r['flags']) or '未见明显跳变'}</b><p>{'　'.join(r['notes'])}</p>"
        )
        page.extend(
            f'<img loading="lazy" alt="镜头 {i + j}" src="{s["image"]}"> '
            for j, s in enumerate(r["sides"])
        )
        page.append(
            "<p><small>原片秒数　"
            + " → ".join(str(x["source"]) for x in r["sides"])
            + "</small></p></article>"
        )
    write(folder / "index.html", "\n".join(page) + "</html>")
    return {
        "review": (folder / "index.html").relative_to(p).as_posix(),
        "checked": len(rows),
        "flagged": issues,
    }
