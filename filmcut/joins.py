"""One cut at a time. Visual overlap consumes handles, never timeline frames."""

from .core import check, num

# Public names are data, never interpreted as FFmpeg code.
EFFECTS = {
    "cut": "硬切",
    "black": "淡黑",
    "white": "淡白",
    "fade": "叠化",
    "wipeleft": "向左擦除",
    "wiperight": "向右擦除",
    "wipeup": "向上擦除",
    "wipedown": "向下擦除",
    "slideleft": "向左推",
    "slideright": "向右推",
    "slideup": "向上推",
    "slidedown": "向下推",
    "smoothleft": "柔推向左",
    "smoothright": "柔推向右",
    "circleopen": "圆形展开",
    "circleclose": "圆形收拢",
    "radial": "径向扫过",
    "hblur": "横向模糊",
    "zoomin": "缩放进入",
    "pixelize": "像素化",
    "dissolve": "颗粒溶解",
}
SOUNDS = {"cut": "原接法", "j": "下一镜声音先到", "l": "上一镜声音晚退"}
DIPS = {"black", "white"}
CUT = {"effect": "cut", "seconds": 0, "sound": "cut", "audio_seconds": 0}


def recipe(value):
    check(
        isinstance(value, dict) and set(value) == set(CUT), "转场参数不完整或含未知字段"
    )
    for key, choices, seconds in (
        ("effect", EFFECTS, "seconds"),
        ("sound", SOUNDS, "audio_seconds"),
    ):
        check(value[key] in choices, "未知转场方式，请查看 transition list")
        d = num(value[seconds], 0, 3)
        check((d == 0) == (value[key] == "cut"), "硬切时长应为零，其他转场时长须大于零")
    check(
        value["sound"] == "cut" or value["audio_seconds"] >= 0.02,
        "声音转场最短 0.02 秒",
    )
    return value


def validate(item):
    check(
        isinstance(item, dict) and set(item) == {"to", "recipe"}, "转场缺少接点或配方"
    )
    recipe(item["recipe"])


def at(shot):
    return shot["transition"]["recipe"] if shot and "transition" in shot else CUT


def sound(shot):
    return shot.get("audio_id", shot["id"]), shot.get("audio_in", shot["in"])


def continuous(left, right):
    first, a = sound(left)
    second, b = sound(right)
    return first == second and abs(a + left["dur"] - b) <= 0.0001


def frames(value, fps):
    n = round(value["seconds"] * fps)
    check(not value["seconds"] or n >= 2, "画面转场至少需要两帧")
    return n // 2, n - n // 2


def inspect(shots, data, fps, protect):
    cursor = 0
    used_v = used_a = 0
    notes = []
    for i, left in enumerate(shots):
        cursor += round(left["dur"] * fps)
        if "transition" not in left:
            used_v = used_a = 0
            continue
        item = left["transition"]
        validate(item)
        check(i + 1 < len(shots), "最后一个镜头后没有转场接点")
        right = shots[i + 1]
        check(
            item["to"] == [right["id"], right["in"]], "转场右侧镜头已变，请重新定位接点"
        )
        v = at(left)
        before, after = frames(v, fps)
        mode = v["effect"]
        cut = cursor / fps
        if before:
            check(
                not (left.get("fade_black") or right.get("fade_black")),
                "镜头已有首尾淡黑，避免叠加画面转场",
            )
            check(
                used_v + before < round(left["dur"] * fps)
                and after < round(right["dur"] * fps),
                "转场过长或相邻画面转场相撞，请缩短",
            )
            if mode not in DIPS:
                check(
                    left["in"] + left["dur"] + after / fps
                    <= data[left["id"]]["duration"] + 0.0001
                    and right["in"] + 0.0001 >= before / fps,
                    f"接点 {i + 1} 画面余量不足。需上一镜出点后 {after} 帧、下一镜入点前 {before} 帧，请缩短或改用硬切、淡黑",
                )
        used_v = after
        a = v["audio_seconds"]
        lead = a if v["sound"] == "j" else 0
        tail = a if v["sound"] == "l" else 0
        if a:
            check(
                used_a + lead < left["dur"] - 0.01 and tail < right["dur"] - 0.01,
                "声音转场过短、过长或彼此相撞，请调整",
            )
            check(
                not any(
                    lo < cut + tail - 1e-7 and hi > cut - lead + 1e-7
                    for lo, hi in protect
                ),
                "声音转场会替换对白或旁白保护区，请缩短或保留原接法",
            )
            donor = right if lead else left
            key, start = sound(donor)
            check(data[key]["audio"], "相邻镜头没有可借用的现场声")
            check(
                start + 0.000001 >= lead
                and (
                    not tail
                    or start + left["dur"] + tail <= data[key]["duration"] + 0.0001
                ),
                "真实声音余量不足，请缩短或保留原接法",
            )
            check(
                not continuous(left, right),
                "主声已经连续，保留原接法即可",
            )
        used_a = tail
        notes.append(
            f"接点 {i + 1} · {cut:.3f} 秒 · {EFFECTS[mode]} {before + after} 帧 · {SOUNDS[v['sound']]} {a:g} 秒。复核切点外的画面、隐私与台词。"
        )
    return notes


def graph(shot, prev, nxt, data, fps, size_filters, *, hdr=False, paint=None):
    """Render one shot including its half of either adjacent transition."""
    inputs = []
    filters = []

    def source(path, start, dur):
        idx = len(inputs)
        inputs.append(["-ss", f"{max(0, start):.9f}", "-t", f"{dur:.9f}", "-i", path])
        return idx

    def video(part, start, count, name):
        record = data[part["id"]]
        idx = source(record["path"], start, count / fps)
        vf = size_filters({**part, "dur": count / fps}, record)
        # No padding for transition handles.
        vf = [s for s in vf if not s.startswith("tpad=")]
        filters.append(f"[{idx}:V:0]" + ",".join(vf + [f"fps={fps}"]) + f"[{name}]")

    n = round(shot["dur"] * fps)
    incoming = at(prev)
    outgoing = at(shot) if nxt else CUT
    pre, head = frames(incoming, fps)
    tail, post = frames(outgoing, fps)
    start = 0 if incoming["effect"] in DIPS else pre
    end = 0 if outgoing["effect"] in DIPS else post
    video(shot, shot["in"] - start / fps, n + start + end, "main")
    stream = "main"
    if start:
        video(prev, prev["in"] + prev["dur"] - pre / fps, pre + head, "earlier")
        filters.append(
            f"[earlier][main]xfade=transition={incoming['effect']}:duration={(pre + head) / fps:.9f}:offset=0[head]"
        )
        stream = "head"
    if end:
        video(nxt, nxt["in"] - tail / fps, tail + post, "later")
        filters.append(
            f"[{stream}][later]xfade=transition={outgoing['effect']}:duration={(tail + post) / fps:.9f}:offset={(start + n - tail) / fps:.9f}[tail]"
        )
        stream = "tail"
    vf = [
        f"trim=start_frame={start}:end_frame={start + n}",
        "setpts=PTS-STARTPTS",
        "format=yuv420p10le" if hdr else "format=yuv420p",
    ]
    if incoming["effect"] in DIPS:
        vf.append(f"fade=t=in:s=0:n={head}:color={incoming['effect']}")
    if outgoing["effect"] in DIPS:
        vf.append(
            f"fade=t=out:s={n - tail - 1}:n={tail + 1}:color={outgoing['effect']}"
        )
    filters.append(f"[{stream}]" + ",".join(vf) + "[picture]")

    # Move the audio edit, keeping both source clocks unchanged on either side.
    a = incoming["audio_seconds"] if incoming["sound"] == "l" else 0
    b = outgoing["audio_seconds"] if outgoing["sound"] == "j" else 0
    total = round(n * 48000 / fps)
    na, nb = round(a * 48000), round(b * 48000)
    pieces = []

    def piece(part, delta, samples, fade_in, fade_out, borrowed=False):
        key, t = sound(part)
        record = data[key]
        if record["audio"]:
            idx = source(record["path"], t + delta, samples / 48000)
            af = f"[{idx}:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={part.get('db', 0)}dB"
            if not borrowed:
                af += ",apad"
        else:
            af = "anullsrc=r=48000:cl=stereo"
        af += f",atrim=end_sample={samples}"
        if fade_in:
            af += ",afade=t=in:ns=240"
        if fade_out:
            af += f",afade=t=out:ss={samples - 240}:ns=240"
        label = f"[s{len(pieces)}]"
        filters.append(af + label)
        pieces.append(label)

    if na:
        piece(prev, prev["dur"], na, False, True, True)
    piece(shot, a, total - na - nb, na, nb)
    if nb:
        piece(nxt, -b, nb, True, False, True)
    filters.append("".join(pieces) + f"concat=n={len(pieces)}:v=0:a=1[audio]")
    picture = paint(inputs, filters, "picture") if paint else "picture"
    return [arg for src in inputs for arg in src] + [
        "-filter_complex_threads",
        1,
        "-filter_complex",
        ";".join(filters),
        "-map",
        f"[{picture}]",
        "-map",
        "[audio]",
    ]
