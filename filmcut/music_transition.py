"""Compare the two actual edges. All beat positions and keys use source time."""

from itertools import pairwise
from math import ceil
from statistics import median

from .core import check, num
from .music_harmony import harmony
from .music_harmony import overlap as chord_overlap


def conflicts(a, b, ranges):
    return any(a < y and b > x for x, y in ranges)


def grid(c, info, start, end):
    bpm = c.get("bpm", info.get("bpm"))
    if bpm is not None:
        num(bpm, 20, 400)
    if "beats" in c or "bpm" not in c:
        points = c.get("beats", info.get("beats", []))
        check(isinstance(points, list), "beats 需要歌曲源秒数组")
        check(all(num(a) < num(b) for a, b in pairwise(points)), "beats 必须严格递增")
        return [t for t in points if start <= num(t) < end]
    if not bpm or "first" not in c:
        return []
    first = num(c["first"])
    return [
        first + j * 60 / bpm
        for j in range(
            max(0, ceil((start - first) * bpm / 60)), ceil((end - first) * bpm / 60)
        )
    ]


def edge(c, info, incoming):
    start, end = c["in"], c["in"] + c["dur"]
    t = start + 0.01 if incoming else end - 0.01
    section = next((s for s in info.get("sections", []) if s["in"] <= t < s["out"]), {})
    local = next(
        (s for s in info.get("tonality", []) if s["in"] <= t < s["in"] + 2), {}
    )
    key = local.get("key", info.get("key"))
    beats = grid(c, info, start, end)
    beats = beats[:9] if incoming else beats[-9:]
    gaps = [b - a for a, b in pairwise(beats)]
    tempo = None
    if len(gaps) >= 2:
        gap = median(gaps)
        nearest = beats[0] - start if incoming else end - beats[-1]
        if (
            0.15 <= gap <= 3
            and nearest <= 1.5 * gap
            and all(abs(x - gap) < 0.15 * gap for x in gaps)
        ):
            # Average over several intervals to suppress frame quantization.
            tempo = round(60 * len(gaps) / sum(gaps), 1)
    elif "beats" not in c:
        tempo = c.get("bpm", section.get("bpm", info.get("bpm")))
    level = section.get("rms_db")
    return (
        key,
        tempo,
        level + c.get("db", 0) if level is not None else None,
        local.get("color"),
    )


def assess(a, b, left, right):
    ka, ta, la, ca = edge(a, left, False)
    kb, tb, lb, cb = edge(b, right, True)
    risk = False
    detailed = "chords" in left or "chords" in right
    reasons = []
    if ka and kb:

        def relative(k):
            return (k["root"] + (3 if k["mode"] == "小调" else 0)) % 12

        delta = (relative(ka) - relative(kb)) % 12
        risk = delta not in (0, 5, 7)
        relation = (
            "远关系调"
            if risk
            else "五度相邻"
            if delta
            else "同调"
            if ka["mode"] == kb["mode"]
            else "关系大小调"
        )
        reasons.append(f"{ka['name']} → {kb['name']}（{relation}）")
        if not detailed and ca and cb:
            # Check for clashing prominent neighbours at the join even in related keys.
            common = sum(x * y for x, y in zip(ca, cb))
            clash = sum(x * (cb[i - 1] + cb[(i + 1) % 12]) for i, x in enumerate(ca))
            if clash > 2 * common + 0.12:
                risk = True
                reasons.append("交界处半音冲突风险")
    else:
        reasons.append("局部调性待核")
    compatible = True
    if detailed:
        compatible, explanation = harmony(a, b, left, right)
        risk |= compatible is False
        reasons.append(explanation)
    elif left and right:
        reasons.append("旧分析仅比较调性和音高分布，重跑 beats 可查和弦")
    ratio = None
    if ta and tb:
        ratio = min((1, 0.5, 2), key=lambda r: abs(tb * r / ta - 1))
        drift = abs(tb * ratio / ta - 1)
        risk |= drift > 0.03
        reasons.append(
            f"{ta:g} → {tb:g} BPM（{'同速比较' if ratio == 1 else '半倍或倍速比较'}，相差 {drift:.1%}）"
        )
    else:
        reasons.append("节奏待核")
    if la is not None and lb is not None and abs(la - lb) > 6:
        reasons.append(f"估计音量跳变 {lb - la:+.1f} dB，先复核增益")
        risk = True
    status = (
        "建议分开"
        if risk
        else "可试对拍"
        if ka and kb and ratio and compatible
        else "待试听"
    )
    return status, ratio, f"{a['id']} → {b['id']} · {status} · " + " · ".join(reasons)


def align(a, b, left, right, ratio, duration, locked):
    """Match two successive pulses, keeping the exit and preferring zero phase shift."""
    end = a["at"] + a["dur"]
    limit = min(2.5, a["dur"] * 0.35, b["dur"] * 0.35)
    outgoing = [
        a["at"] - a["in"] + t
        for t in grid(a, left, a["in"] + a["dur"] - limit, a["in"] + a["dur"])
    ]
    incoming = grid(b, right, max(0, b["in"] - limit), b["in"] + limit)
    # Twice as many pulses on one side, so try both phases.
    x, y = (2 if ratio == 2 else 1), (2 if ratio == 0.5 else 1)
    choices = []
    for t, u in zip(outgoing, outgoing[x:]):
        for v, w in zip(incoming, incoming[y:]):
            shift = t - (b["at"] + v - b["in"])
            if abs(shift) > limit or (locked and abs(shift) > 1e-6):
                continue
            if abs((u - t) - (w - v)) > 0.04 or w - v + t >= end - 0.001:
                continue
            start = min(v, b["in"])
            overlap = round(end - t + v - start, 6)
            if overlap > limit or start + b["dur"] + overlap > duration + 1e-6:
                continue
            if overlap + a.get("fade_in", 0) > a["dur"]:
                continue
            choices.append((abs(shift), abs(overlap - 1.2), overlap, start, shift))
    # Aligning a beat may expose DIFFERENT material before the chosen start.
    # Check every candidate against the shifted clocks, not only the first pair.
    detail = ""
    for _, _, overlap, v, shift in sorted(choices):
        if "chords" not in left and "chords" not in right:
            break
        ok, detail = chord_overlap(
            left, right, a["in"] + a["dur"] - overlap, v, overlap
        )
        if ok:
            break
    else:
        return None, detail
    a["fade_out"] = overlap
    b.update(
        at=round(end - overlap, 6), dur=round(b["dur"] + overlap, 6), fade_in=overlap
    )
    b["in"] = round(v, 6)
    return (
        f"从 {b['at']:.3f} 秒起对拍交叠 {overlap:g} 秒，第二段相对画面偏移 {shift:+.3f} 秒，复听重拍。",
        detail,
    )


def transition(
    a, b, left, right, duration, layers, protect, locked, voices_a, voices_b
):
    """Only touch freely adjoining cues. Never add a second copy of room tone."""
    t = b["at"]
    status, ratio, note = assess(a, b, left, right)
    if abs(a["at"] + a["dur"] - t) > 1e-6 or "fade_out" in a or "fade_in" in b:
        return note + "。保留原有空隙、重叠或指定渐变。"
    if "vocals" not in a or "vocals" not in b or voices_a is None or voices_b is None:
        return note + "。歌声范围待核，不自动交叠或留空。"
    if status == "可试对拍":
        first, second = dict(a), dict(b)
        match, detail = align(first, second, left, right, ratio, duration, locked)
        if not match and detail:
            note += "。未采用交叠，" + detail
        if match:
            overlap = first["fade_out"]
            out = a["in"] + a["dur"]
            if (
                not conflicts(t - overlap, t, protect)
                and not conflicts(out - overlap, out, voices_a)
                and not conflicts(second["in"], second["in"] + overlap, voices_b)
                and (
                    abs(second["at"] - second["in"] - b["at"] + b["in"]) < 1e-6
                    or not voices_b
                    and not conflicts(t, t + b["dur"], protect)
                )
            ):
                a.update(first)
                b.update(second)
                return note + "。" + match + detail
    bed = next(
        (
            c
            for c in layers
            if c["role"] == "ambience"
            and c["at"] <= t - 0.75
            and c["at"] + c["dur"] >= t + 0.75
            and c["db"] > -96
        ),
        None,
    )
    if bed:
        side = min(0.75, 0.15 * min(a["dur"], b["dur"]))
        fade = min(0.6, side)
        out = a["in"] + a["dur"]
        if (
            side >= 0.2
            and not conflicts(out - side - fade, out, voices_a)
            and not conflicts(b["in"], b["in"] + side + fade, voices_b)
            and a.get("fade_in", 0) + side + fade <= a["dur"]
            and b.get("fade_out", 0) + side + fade <= b["dur"]
        ):
            a.update(dur=round(a["dur"] - side, 6), fade_out=fade)
            b.update(at=round(t + side, 6), dur=round(b["dur"] - side, 6), fade_in=fade)
            b["in"] = round(b["in"] + side, 6)
            return (
                note
                + f"。{t - side:.3f}–{t + side:.3f} 秒撤歌，用粗剪中已有的环境声 {bed['id']} 过渡，复听音量。"
            )
    return note + "。未找到安全的对拍或环境声过渡，保留分界。"
