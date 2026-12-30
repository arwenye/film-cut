"""One motivated still inside a shot. The underlying picture and sound keep running."""

import itertools
from copy import deepcopy

from . import config, delivery, grading, joins, trials
from .core import check, num, read, shot_edges, stamp, write


def options(commands):
    cmd = commands.add_parser("still", help="让一张照片或视频帧短暂接过画面")
    cmd.set_defaults(handler=execute)
    sub = cmd.add_subparsers(dest="action", required=True)
    cmd = sub.add_parser("preview", help="按成片起止秒对照，省略素材时定住起始帧")
    cmd.add_argument("start", type=float)
    cmd.add_argument("end", type=float)
    cmd.add_argument("--why", required=True, help="观众在这里需要看清什么")
    cmd.add_argument("--source", help="已盘点的照片或视频 ID")
    cmd.add_argument("--in", dest="source_time", type=float, help="取视频帧的原片秒")
    cmd.add_argument("--framing", choices=("pad", "crop"))
    for key in ("brightness", "contrast", "saturation"):
        cmd.add_argument("--" + key, type=float)
    for action in ("apply", "restore"):
        sub.add_parser(
            action, help="采纳对照" if action == "apply" else "恢复原剪法"
        ).add_argument("trial")


def validate(item):
    check(
        isinstance(item, dict)
        and {"at", "dur", "why"}
        <= item.keys()
        <= {"at", "dur", "why", "id", "in", "framing", "grade", "color"},
        "静帧需要成片 at、dur 和 why，请核对字段",
    )
    check(
        isinstance(item["why"], str) and item["why"].strip(),
        "请写明这次停留要让观众看到什么",
    )
    if "id" not in item:
        check(
            len(item) == 3, "直接定格沿用镜头处理。单独取帧或试色请指定素材 ID 和源秒"
        )
    else:
        check(item.get("framing", "pad") in ("pad", "crop"), "静帧只支持 pad 或 crop")
        grading.equalizer(item)
        if "color" in item:
            grading.validate(item["color"])


def span(item, fps):
    first = num(item["at"]) * fps
    count = num(item["dur"]) * fps
    check(
        abs(first - round(first)) < 0.0001
        and abs(count - round(count)) < 0.0001
        and round(count) > 0,
        "静帧起点和时长须为整帧，至少一帧",
    )
    return round(first), round(first) + round(count)


def inspect(tl, data):
    fps = tl["fps"]
    start = head = 0
    previous = None
    for i, shot in enumerate(tl["shots"], 1):
        end = start + round(shot["dur"] * fps)
        tail, following = joins.frames(joins.at(shot), fps)
        if "still_frame" in shot:
            item = shot["still_frame"]
            validate(item)
            a, b = span(item, fps)
            check(start <= a < b <= end, f"第 {i} 镜静帧超出镜头，请按成片时间重新定位")
            fade = round(shot.get("fade_black", 0) * fps)
            check(
                a >= start + max(head, fade) and b <= end - max(tail, fade),
                f"第 {i} 镜静帧会盖住转场或淡黑，请缩短范围",
            )
            label = "定格当前帧"
            if "id" in item:
                key = item["id"]
                check(isinstance(key, str) and key in data, "未找到静帧素材，请先 scan")
                src = data[key]
                if src["kind"] == "image":
                    check("in" not in item, "照片无需指定源秒")
                    label = f"照片 {key}"
                else:
                    check(
                        src["kind"] == "video"
                        and "in" in item
                        and num(item["in"]) < src["duration"],
                        "视频取帧需指定有效原片秒，音频无法用作静帧",
                    )
                    label = f"视频 {key} 源 {item['in']:g} 秒"
                if delivery.signal(src):
                    check(
                        not item.get("grade") and "color" not in item,
                        "HDR 静帧不能套用 SDR 调色",
                    )
            note = (
                "两张静帧相连，回看中间是否需要动作。"
                if previous == a
                else "复听原声，看回到运动时是否跳动作。"
            )
            previous = b
            yield {
                "at": a / fps,
                "note": f"第 {i} 镜 · {label}至 {b / fps:.3f} 秒 · {item['why'].rstrip('。')}。{note}",
            }
        head, start = following, end


def paint(inputs, graph, stream, item, offset, fps, data, filters):
    first, end = span(item, fps)
    a, b = first - offset, end - offset
    if "id" not in item:
        # Freeze the already graded frame, using the same clock on both inputs.
        graph.append(f"[{stream}]split[base][hold]")
        stream, replace = "base", a
    else:
        src = data[item["id"]]
        idx = len(inputs)
        seek = ["-ss", item["in"]] if "in" in item else []
        inputs.append([*seek, "-i", src["path"]])
        vf = filters(item, src)
        # Match the film clock before replacing frames. FFmpeg 6 can otherwise
        # interpret a source frame's duration (e.g. 512 ticks) as film frames.
        graph.append(
            f"[{idx}:V:0]trim=end_frame=1,setpts=PTS-STARTPTS,"
            + ",".join(vf)
            + f",tpad=stop_mode=clone:stop={b},settb=1/{fps},setpts=N,fps={fps}[hold]"
        )
        replace = 0
    graph.append(
        f"[{stream}][hold]freezeframes=first={a}:last={b - 1}:replace={replace}[held]"
    )
    return "held"


def execute(p, a):
    if a.action != "preview":
        return trials.commit(
            p,
            "still_frame",
            a.trial,
            "after" if a.action == "apply" else "before",
            validate,
        )
    from .edit import plan
    from .render import window
    from .transition import comparison

    cfg = config.project(p)
    path = p / "edit/timeline.json"
    tl = read(path)
    binding = trials.context(p, tl, cfg)
    screen = trials.screen_context(p)
    fps = tl.get("fps", cfg["fps"])
    check(type(fps) is int and fps > 0, "请核对镜头表帧率")
    edges = shot_edges(tl["shots"], fps)
    start, end = (round(num(t) * fps) / fps for t in (a.start, a.end))
    i = next(
        (
            j
            for j, (lo, hi) in enumerate(itertools.pairwise(edges))
            if lo <= start < end <= hi
        ),
        None,
    )
    check(i is not None, "请指定同一镜内的成片起止秒，至少一帧")
    item = {
        "at": start,
        "dur": (round(end * fps) - round(start * fps)) / fps,
        "why": a.why.strip(),
    }
    for key, v in (("id", a.source), ("in", a.source_time), ("framing", a.framing)):
        if v is not None:
            item[key] = v
    grade = {
        k: v
        for k in ("brightness", "contrast", "saturation")
        if (v := getattr(a, k)) is not None
    }
    if grade:
        item["grade"] = grade
    proposal = deepcopy(tl)
    old = tl["shots"][i].get("still_frame")
    check(
        not old or span(old, fps) == span(item, fps),
        "这镜已有另一处静帧，请先恢复或拆镜",
    )
    check(old != item, "这镜已采用相同静帧")
    proposal["shots"][i]["still_frame"] = item
    plan(p, cfg=cfg, trial=deepcopy(proposal))
    folder = p / "cache/still_frame" / stamp()
    lo, hi = max(0, start - 2), min(edges[-1], end + 2)
    for name, version in (("before", tl), ("after", proposal)):
        window(p, folder, version, cfg, lo, hi, name + ".mp4")
    check(
        binding == trials.context(p, read(path), config.project(p))
        and screen == trials.screen_context(p),
        "工程有变，请重新预览",
    )
    write(
        folder / "trial.json",
        {
            "context": binding,
            "screen": screen,
            "variants": {str(i + 1): {"before": old, "after": item}},
        },
    )
    return comparison(
        p,
        folder,
        {
            "id": folder.name,
            "index": i + 1,
            "time": start,
            "cut": start - lo,
            "end": end,
            "fps": fps,
            "full": True,
            "labels": ["原剪法", item["why"]],
        },
    )
