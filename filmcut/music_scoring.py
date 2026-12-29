"""Audition a story decision. The editor chooses the emotional order and silences."""

from itertools import pairwise

from . import captions
from .core import check, num
from .music_transition import conflicts


def breaks(p, cues, tl, total, protect):
    """Surface overlapping lines and protected sounds with the original shot intent."""
    spans = list(protect)
    for name in ("subtitles", "narration"):
        path = p / f"edit/{name}.srt"
        if path.is_file():
            try:
                spans.extend((a, b) for a, b, _ in captions.subtitles(path, total))
            except ValueError:
                continue  # A rough cut can be auditioned before SRT correction.
    covered = [(c["at"], c["at"] + c["dur"]) for c in cues]
    merged = []
    for a, b in sorted(spans):
        if not conflicts(a, b, covered):
            continue
        if merged and a <= merged[-1][1] + 0.35:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    for a, b in merged:
        t = 0
        why = ""
        for shot in tl.get("shots", []):
            t += shot["dur"]
            if t > a:
                why = shot.get("why", "").rstrip("。")
                break
        yield (
            a,
            b,
            f"撤歌候选 {a:.3f}–{b:.3f} 秒 · 对白、旁白或保护声与配乐重叠。对比当前混音和原声。{why}",
        )


def arrange(cues, order):
    if order is None:
        return [dict(c) for c in cues]
    check(
        sorted(order) == list(range(1, len(cues) + 1)),
        "请按 music.json 段号给出完整顺序，从 1 开始且不能重复",
    )
    timeline = sorted(cues, key=lambda c: c["at"])
    gaps = [b["at"] - a["at"] - a["dur"] for a, b in pairwise(timeline)]
    check(all(g >= -1e-6 for g in gaps), "选段已有交叠，请单独设计接点，不自动重排")
    at = timeline[0]["at"]
    result = []
    for index, gap in zip(order, [*gaps, 0]):
        c = dict(cues[index - 1], at=round(at, 6))
        result.append(c)
        at += c["dur"] + gap
    return result


def withdraw(cues, rests, total, voices):
    """Split on the film clock and resume on the original source clock."""
    for a, b in sorted(rests):
        check(num(a) < num(b) <= total, "撤歌区间需在影片内，结束晚于开始")
        result = []
        for c in cues:
            t = c["at"]
            end = t + c["dur"]
            if t >= b or end <= a:
                result.append(c)
                continue
            ranges = voices(c)
            check(ranges is not None, "歌词时间待核，无法安全撤歌")
            if a <= t and b >= end:
                continue
            for lo, hi, incoming in ((t, min(a, end), False), (max(t, b), end, True)):
                if hi <= lo:
                    continue
                fade, other = (
                    ("fade_in", "fade_out") if incoming else ("fade_out", "fade_in")
                )
                room = hi - lo - c.get(other, 0)
                check(room >= 0.08, "撤歌会留下太短的片段或切进原渐变，请调整范围")
                duration = round(min(0.5, room / 2), 6)
                edge = c["in"] + (lo if incoming else hi) - t
                check(
                    not conflicts(
                        edge - (0.01 if incoming else duration),
                        edge + (duration if incoming else 0.01),
                        ranges,
                    ),
                    "撤歌会切入歌声或歌词，请改到句间",
                )
                part = dict(c, at=lo, dur=round(hi - lo, 6))
                part["in"] = round(c["in"] + lo - t, 6)
                part[fade] = duration
                result.append(part)
        cues = result
    return cues
