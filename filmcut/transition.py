"""A/B a single picture or sound edit. Personal recipes contain no media or code."""

import copy
import json
from itertools import pairwise
from pathlib import Path

from . import config, delivery, joins, pairs
from .core import check, ff, probe, read, stamp, write
from .edit import plan
from .media import VIDEO
from .render import segment
from .render import window as render_window
from .trials import commit, context, load_trial, screen_context, set_layer, trim_fields


def options(commands):
    sub = commands.add_parser(
        "transition", help="找接镜、移动切点、试剪与收藏转场"
    ).add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="查看内置方式和个人配方")
    find = sub.add_parser("find", help="在剪辑单或分镜候选里试接两镜")
    find.add_argument("--scenes", help="选片页版本编号，按推荐片段顺序")
    find.add_argument("--pool", type=int, nargs="+", help="挑选一组镜号，最多 24 镜")
    find.add_argument("--from", dest="anchor", type=int, help="指定第一镜")
    study = sub.add_parser("study", help="拆解一小段本地参考视频")
    study.add_argument("reference", type=Path)
    study.add_argument("--start", type=float, required=True)
    study.add_argument("--end", type=float, required=True)
    preview = sub.add_parser("preview", help="对比一个接点，不改工程")
    preview.add_argument("after", type=int, help="在第几个镜头之后，从 1 开始")
    preview.add_argument(
        "--full", action="store_true", help="带配乐、独立音轨、包装和字幕对照"
    )
    preview.add_argument(
        "--shift",
        type=int,
        default=0,
        help="滚动修剪帧数，负数提前，正数延后，含完整声画",
    )
    extra = preview.add_mutually_exclusive_group()
    extra.add_argument(
        "--extend",
        type=float,
        metavar="SECONDS",
        help="多留前镜的实拍和原声，按秒取整帧，后续整体顺延",
    )
    extra.add_argument(
        "--lead-in",
        type=float,
        metavar="SECONDS",
        help="在下一镜开头补回实拍和原声，按秒取整帧，后续整体顺延",
    )
    preview.add_argument("--preset", help="使用个人转场库中的名字")
    save = sub.add_parser("save", help="以新名字收藏参数，不保存素材")
    save.add_argument("name")
    save.add_argument("--trial", help="收藏已预览的方案")
    for cmd in [preview, save]:
        cmd.add_argument("--effect", choices=joins.EFFECTS)
        cmd.add_argument("--seconds", type=float)
        cmd.add_argument("--sound", choices=joins.SOUNDS)
        cmd.add_argument("--audio-seconds", type=float)
    for mode, help_text in (("apply", "采纳试听版"), ("restore", "恢复该接点")):
        sub.add_parser(mode, help=help_text).add_argument("trial")


def estimate(frames):
    """Compare intermediate RGB samples with simple endpoint motion models."""
    a, b = frames[0], frames[-1]
    points = [
        (x, y, (y * 256 + x) * 3 + k)
        for y in range(4, 144, 10)
        for x in range(4, 256, 10)
        for k in (0, 1, 2)
    ]
    distance = sum(abs(a[i] - b[i]) for _, _, i in points)
    if distance < 12 * len(points):
        return None
    errors = {"fade": 0}
    for j, img in enumerate(frames[1:-1], 1):
        t = j / (len(frames) - 1)
        errors["fade"] += sum(
            abs(img[i] - (1 - t) * a[i] - t * b[i]) for _, _, i in points
        )
        # A wipe reveals a stationary picture. A slide moves both pictures.
        for name, dx, dy in (
            ("left", round(256 * t), 0),
            ("right", -round(256 * t), 0),
            ("up", 0, round(144 * t)),
            ("down", 0, -round(144 * t)),
        ):
            wipe = slide = 0
            for x, y, i in points:
                u, v = x + dx, y + dy
                src = a if 0 <= u < 256 and 0 <= v < 144 else b
                wipe += abs(img[i] - src[i])
                slide += abs(img[i] - src[((v % 144) * 256 + u % 256) * 3 + i % 3])
            for mode, e in (("slide", slide), ("wipe", wipe)):
                key = mode + name
                errors[key] = errors.get(key, 0) + e
    first, second = sorted(errors, key=errors.get)[:2]
    limit = 0.11 if first == "fade" else 0.25
    if errors[first] < min(limit * distance * (len(frames) - 2), 0.84 * errors[second]):
        return first
    return None


def study(p, a, folder):
    path = a.reference.expanduser().resolve(strict=True)
    check(path.is_file() and path.suffix.lower() in VIDEO, "请提供本地参考视频")
    info = probe(p, path)
    d = a.end - a.start
    check(
        0 <= a.start < a.end <= float(info["format"].get("duration", 0))
        and 0.12 <= d <= 6,
        "请选视频内 0.12 到 6 秒，尽量仅包含一次转场",
    )
    # Read only the selected picture stream. The sheet can be inspected locally.
    raw = folder / "strip.rgb"
    ff(
        p,
        "-ss",
        a.start,
        "-t",
        d,
        "-i",
        path,
        "-map",
        "0:V:0",
        "-vf",
        f"fps={12 / d:.9f}:start_time=0,scale=256:144:force_original_aspect_ratio=decrease,pad=256:144:(ow-iw)/2:(oh-ih)/2,setsar=1",
        "-frames:v",
        12,
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        raw,
    )
    pixels = raw.read_bytes()
    stride = 256 * 144 * 3
    frames = [pixels[i : i + stride] for i in range(0, len(pixels), stride)]
    check(len(frames) >= 6, "有效参考帧不足，请扩大区间")
    ff(
        p,
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        "256x144",
        "-i",
        raw,
        "-vf",
        "tile=4x3:padding=2:margin=2",
        "-frames:v",
        1,
        "-q:v",
        2,
        folder / "strip.jpg",
    )
    raw.unlink()
    signal = [x[::17] for x in frames]
    values = [sum(x) / len(x) for x in signal]
    steps = [
        sum(abs(a - b) for a, b in zip(u, v)) / len(u) for u, v in pairwise(signal)
    ]
    hint = "先看接点前后主体运动的方向和遮挡，再选择最接近的方式"
    if min(values) + 35 < min(values[0], values[-1]) and min(values) < 22:
        hint = "中途接近黑场，可先试淡黑"
    elif max(values) - 35 > max(values[0], values[-1]) and max(values) > 170:
        hint = "中途明显变亮，可先试淡白"
    elif max(steps) > max(10, sum(steps) * 0.66):
        hint = "变化集中在一处，先看硬切或动作衔接"
    elif max(steps) > 2:
        mode = estimate(frames)
        if mode:
            hint = f"中间帧接近{joins.EFFECTS[mode]}（{mode}），建议对照试剪"
    times = [round(a.start + (i + 0.5) * d / 12, 4) for i in range(len(frames))]
    write(
        folder / "analysis.json",
        {
            "sample_seconds": times,
            "mean_rgb": [round(x, 1) for x in values],
            "frame_change": [round(x, 1) for x in steps],
            "hint": hint,
        },
    )
    return {
        "sheet": (folder / "strip.jpg").relative_to(p).as_posix(),
        "samples": len(frames),
        "hint": hint,
    }


def choose(a, base):
    value = base.copy()
    for kind, key in (("effect", "seconds"), ("sound", "audio_seconds")):
        mode = getattr(a, kind)
        length = getattr(a, key)
        if mode is not None:
            value[kind] = mode
            value[key] = 0 if mode == "cut" else value[key] or 0.4
        if length is not None:
            value[key] = length
    return joins.recipe(value)


def excerpt(p, folder, tl, cfg, after, name, window):
    tl, data, _, _, _ = plan(p, cfg=cfg, trial=copy.deepcopy(tl))
    fps = tl["fps"]
    shots = tl["shots"]
    left, right = shots[after - 1 : after + 1]
    # Include both sides with the original source time and master audio offset.
    skip = max(0, left["dur"] - window)
    left["in"] += skip
    if "audio_id" in left:
        left["audio_in"] += skip
    left["dur"] -= skip
    prev = shots[after - 2] if not skip and after > 1 else None
    nxt = (
        shots[after + 1] if right["dur"] <= window and after + 1 < len(shots) else None
    )
    right["dur"] = min(window, right["dur"])
    rec709 = any(
        "color" in shot or data[shot["id"]]["transfer"] in delivery.CURVES
        for shot in shots
    )
    w, h = config.size(cfg, False)
    parts = []
    for i, (shot, before, following) in enumerate(
        ((left, prev, right), (right, left, nxt))
    ):
        path = folder / f"{name}-{i}.mov"
        segment(
            p,
            path,
            shot,
            data,
            fps,
            w,
            h,
            False,
            cfg["framing"],
            rec709,
            before,
            following,
        )
        parts.append(path)
    pairs.stitch(p, folder, parts, name, round((left["dur"] + right["dur"]) * fps))
    for path in parts:
        path.unlink()
    (folder / "list.txt").unlink()
    return left["dur"]


def roll(p, tl, cfg, i, shift):
    """Move a boundary on the same clock. Preserve sync anchors and total duration."""
    verified, _, _, _, protect = plan(p, cfg=cfg, trial=copy.deepcopy(tl))
    fps = verified["fps"]
    a, b = verified["shots"][i - 1 : i + 1]
    delta = shift / fps
    pos = round(sum(x["dur"] for x in tl["shots"][:i]) * fps) / fps
    lo, hi = sorted((pos, pos + delta))
    if any(l < hi and r > lo for l, r in protect):
        ka, ta = joins.sound(a)
        kb, tb = joins.sound(b)
        check(
            ka == kb
            and abs(ta + a["dur"] - tb) < 1e-6
            and a.get("db", 0) == b.get("db", 0)
            and not joins.at(a)["audio_seconds"],
            "移动切点会改变保护区主声，请保留原切点或对齐连续主声",
        )
    left, right = tl["shots"][i - 1 : i + 1]
    left["dur"] = (round(a["dur"] * fps) + shift) / fps
    right["dur"] = (round(b["dur"] * fps) - shift) / fps
    check(min(left["dur"], right["dur"]) >= 0.04, "切点移出相邻镜头，请减少帧数")
    for k in ("in", "audio_in"):
        if k in right:
            right[k] = round(right[k] + delta, 9)
    return delta


def preview(p, folder, a, library):
    cfg = config.project(p)
    path = p / "edit/timeline.json"
    tl = read(path)
    i = a.after
    check(
        1 <= i < len(tl["shots"]), "请指定两个相邻镜头间的接点，例如 1 表示第 1 镜之后"
    )
    if a.extend is not None or a.lead_in is not None:
        from . import ripple

        check(
            not a.shift
            and all(
                x is None
                for x in (a.preset, a.effect, a.seconds, a.sound, a.audio_seconds)
            ),
            "延长镜头请单独使用 --extend 或 --lead-in，移动切点或换效果请分开预览",
        )
        head = a.lead_in is not None
        return comparison(
            p,
            folder,
            ripple.preview(
                p, folder, tl, cfg, i, a.lead_in if head else a.extend, head
            ),
        )
    binding = context(p, tl, cfg)
    left, right = tl["shots"][i - 1 : i + 1]
    if "still_frame" in left or "still_frame" in right:
        a.full = True
    old = left.get("transition")
    base = joins.at(left)
    if a.preset is not None:
        check(a.preset in library, "个人库里没有这个名字，请查看 transition list")
        base = joins.recipe(library[a.preset])
    value = choose(a, base)
    new = (
        None
        if value == joins.CUT
        else {"to": [right["id"], right["in"]], "recipe": value}
    )
    check(a.shift or old != new, "接点没有变化，保留当前版即可")
    proposal = copy.deepcopy(tl)
    delta = 0
    if a.shift:
        a.full = True
        delta = roll(p, proposal, cfg, i, a.shift)
        if new:
            new["to"][1] = proposal["shots"][i]["in"]
    set_layer(proposal["shots"][i - 1], "transition", new, joins.validate)
    window = (
        4 if max(joins.at(left)["audio_seconds"], value["audio_seconds"]) >= 2.99 else 3
    )
    time = sum(s["dur"] for s in tl["shots"][:i])
    trial = {"context": binding, "variants": {str(i): {"before": old, "after": new}}}
    if a.shift:
        trial["trim"] = True
        trial["variants"] = {
            str(j + 1): {
                "before": trim_fields(tl["shots"][j]),
                "after": trim_fields(proposal["shots"][j]),
            }
            for j in (i - 1, i)
        }
    if a.full:
        trial["screen"] = screen_context(p)
        start = max(0, time + min(0, delta) - window)
        end = min(sum(s["dur"] for s in tl["shots"]), time + max(0, delta) + window)
        cut = time - start
        for name, version in (("before", tl), ("after", proposal)):
            render_window(p, folder, version, cfg, start, end, name + ".mp4")
        check(trial["screen"] == screen_context(p), "混音、字幕或包装有变，请重新预览")
    else:
        cut = excerpt(p, folder, proposal, cfg, i, "after", window)
        excerpt(p, folder, tl, cfg, i, "before", window)
    check(binding == context(p, read(path), config.project(p)), "工程有变，请重新预览")
    write(folder / "trial.json", trial)

    def label(v):
        count = sum(joins.frames(v, cfg["fps"]))
        return (
            f"{joins.EFFECTS[v['effect']]}"
            + (f" {count} 帧" if count else "")
            + " · "
            + joins.SOUNDS[v["sound"]]
            + (f" {v['audio_seconds']:g} 秒" if v["audio_seconds"] else "")
        )

    payload = {
        "id": folder.name,
        "cut": cut,
        "full": a.full,
        "time": round(time, 4),
        "index": i,
        "fps": cfg["fps"],
        "labels": [label(joins.at(left)), label(value)],
    }
    if a.shift:
        payload["labels"][1] += f" · {a.shift:+} 帧"
    return comparison(p, folder, payload)


def comparison(p, folder, payload):
    html = Path(__file__).with_name("transition.html").read_text(encoding="utf8")
    write(
        folder / "index.html",
        html.replace(
            "__TRIAL__", json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
        ),
    )
    return {
        "review": (folder / "index.html").relative_to(p).as_posix(),
        "trial": folder.name,
        "at": payload["time"],
        "proposal": payload["labels"][1],
    }


def transition(p, a):
    if a.action in ("apply", "restore"):
        return commit(
            p,
            "transition",
            a.trial,
            "after" if a.action == "apply" else "before",
            joins.validate,
        )
    home = Path.home() / ".filmcut" / "transitions.json"
    library = (
        read(home)
        if home.is_file()
        and (a.action in ("save", "list") or getattr(a, "preset", None))
        else {}
    )
    check(isinstance(library, dict), "个人转场库应为 JSON 对象")
    if a.action == "list":
        for value in library.values():
            joins.recipe(value)
        return {"effects": joins.EFFECTS, "sounds": joins.SOUNDS, "saved": library}
    if a.action == "save":
        name = a.name.strip()
        check(
            1 <= len(name) <= 48 and name.isprintable() and name not in library,
            "请给转场取未使用的名字，限 48 字",
        )
        if a.trial:
            variants = load_trial(p, "transition", a.trial).get("variants")
            check(variants, "延长镜头取决于实拍余量，不能收藏为转场配方")
            check(len(variants) == 1, "转场试验应只有一个接点")
            saved = next(iter(variants.values()))["after"]
            check(saved, "全部硬切无需收藏")
            joins.validate(saved)
            base = saved["recipe"]
        else:
            base = joins.CUT
        value = choose(a, base)
        check(value != joins.CUT, "请提供预览编号或指定画面、声音转场")
        if home.exists():
            write(home.parent / "history" / stamp() / "transitions.json", library)
        write(home, {**library, name: value})
        return {"saved": name, "recipe": value}
    folder = p / "cache/transition" / stamp()
    folder.mkdir(parents=True)
    if a.action == "find":
        return pairs.find(p, folder, a)
    if a.action == "study":
        return study(p, a, folder)
    return preview(p, folder, a, library)
