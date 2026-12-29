"""Estimate local chord families and check the exact audio that would overlap."""

from itertools import pairwise
from math import ceil

NAMES = ("C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B")
INTERVALS = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "dim": (0, 3, 6),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "m7♭5": (0, 3, 6, 10),
}


def tones(root, kind):
    return {(root + n) % 12 for n in INTERVALS[kind]}


def chords(average, end, beats):
    """Pool between detected beats, subdividing long gaps. Unknowns stay gaps."""
    import numpy as np

    labels = [(root, kind) for root in range(12) for kind in INTERVALS]
    templates = np.zeros((len(labels), 12))
    for row, label in zip(templates, labels):
        row[list(tones(*label))] = 1
    templates /= np.linalg.norm(templates, axis=1, keepdims=True)
    edges = [0, *(t for t in beats if 0 < t < end), end]
    spans = []
    for a, b in pairwise(edges):
        steps = max(1, ceil((b - a) / 0.5)) if b - a > 0.8 else 1
        for i in range(steps):
            spans.append((a + i * (b - a) / steps, a + (i + 1) * (b - a) / steps))
    raw = np.stack([average(a, b) for a, b in spans])
    # A broad noise floor contributes no evidence for a chord.
    pitches = np.maximum(raw - np.median(raw, axis=1, keepdims=True), 0)
    pitches /= np.maximum(np.linalg.norm(pitches, axis=1, keepdims=True), 1e-9)
    scores = pitches @ templates.T
    result = []
    for (a, b), color, fit in zip(spans, raw, scores):
        if b - a < 0.15 or color.max() < 0.15 or color.std() < 0.035:
            continue
        best = int(fit.argmax())
        if fit[best] < 0.84 or fit[best] - np.partition(fit, -2)[-2] < 0.04:
            continue
        root, kind = labels[best]
        if min(color[k] for k in tones(root, kind)) < 0.26 * color.max():
            continue
        name = NAMES[root] + kind
        value = round(float(fit[best]), 3)
        if result and result[-1]["name"] == name and result[-1]["out"] == round(a, 4):
            result[-1]["out"] = round(b, 4)
            result[-1]["fit"] = min(result[-1]["fit"], value)
        else:
            result.append(
                {
                    "in": round(a, 4),
                    "out": round(b, 4),
                    "name": name,
                    "root": root,
                    "kind": kind,
                    "fit": value,
                }
            )
    return result


def chord_at(info, t):
    return next((c for c in info.get("chords", []) if c["in"] <= t < c["out"]), None)


def relation(a, b):
    """Only interval clashes introduced by mixing count, not internal tensions."""
    x, y = (tones(c["root"], c["kind"]) for c in (a, b))
    shared = len(x & y)
    intervals = {(u - v) % 12 for u in x - y for v in y - x}
    pair = a["name"] + " → " + b["name"]
    if intervals & {1, 11}:
        return False, pair + "，新增半音冲突风险"
    if not shared and 6 in intervals:
        return False, pair + "，无共同音且有三全音冲突风险"
    if not shared:
        return None, pair + "，无共同音，需试听"
    return True, pair + f"，{shared} 个共同音"


def overlap(left, right, start_a, start_b, duration):
    """Sweep the two source clocks together, including changes inside the blend."""

    def clipped(info, start):
        return [
            (max(0, c["in"] - start), min(duration, c["out"] - start), c)
            for c in info.get("chords", [])
            if c["in"] < start + duration and c["out"] > start
        ]

    first, second = clipped(left, start_a), clipped(right, start_b)
    i = j = 0
    covered = 0
    count = 0
    while i < len(first) and j < len(second):
        a, b, x = first[i]
        c, d, y = second[j]
        lo, hi = max(a, c), min(b, d)
        if hi - lo >= 0.04:
            ok, reason = relation(x, y)
            if ok is False:
                return False, f"交叠后 {lo:.2f}–{hi:.2f} 秒 · {reason}"
            if ok:
                covered += hi - lo
                count += 1
        i += b <= d
        j += d <= b
    if covered < duration * 0.8:
        return None, "交叠区和弦证据不足，需试听"
    return True, f"交叠区核对 {count} 组和弦，未检出明显冲突"


def harmony(a, b, left, right):
    if "chords" not in left or "chords" not in right:
        return None, "缺少局部和弦，请重跑 beats"
    if "at" in a and "at" in b:
        lo = max(a["at"], b["at"])
        hi = min(a["at"] + a["dur"], b["at"] + b["dur"])
        if hi - lo > 1e-6:
            return overlap(
                left, right, a["in"] + lo - a["at"], b["in"] + lo - b["at"], hi - lo
            )
    x = chord_at(left, a["in"] + a["dur"] - 0.01)
    y = chord_at(right, b["in"] + 0.01)
    if not x or not y:
        return None, "接点和弦待核"
    ok, note = relation(x, y)
    if (
        x["kind"] in ("", "7")
        and y["kind"] in ("", "m")
        and (x["root"] - y["root"]) % 12 == 7
    ):
        note += "，可能形成属到主的解决，先听顺接"
    return ok, note
