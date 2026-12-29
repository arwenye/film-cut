"""Audition a story decision. The editor chooses the emotional order and silences."""

from itertools import pairwise

from . import captions
from .core import check, num, read
from .library import include_tracks
from .music_transition import conflicts


def profile_for(p, c, source):
    path = p / "edit" / f"{c['id']}.beats.json"
    info = read(path) if path.exists() else {}
    return info if info.get("signature") == source["signature"] else {}


def voices(p, c, source):
    vocals = list(c.get("vocals", []))
    for translated in (False, True):
        lyrics = captions.song_path(p, c["id"], translated)
        if lyrics.is_file():
            try:
                vocals.extend(
                    (a, b) for a, b, _ in captions.subtitles(lyrics, source["duration"])
                )
            except (ValueError, KeyError, OSError):
                return None
    return vocals


def speech_ranges(p, total, protect, *, strict=False):
    spans = list(protect)
    for name in ("subtitles", "narration"):
        path = p / f"edit/{name}.srt"
        if path.is_file():
            try:
                spans.extend((a, b) for a, b, _ in captions.subtitles(path, total))
            except ValueError:
                if strict:
                    raise ValueError(f"请先校正 {name}.srt 再借用环境声") from None
    return spans


def breaks(p, cues, tl, total, protect):
    """Surface overlapping lines and protected sounds with the original shot intent."""
    spans = speech_ranges(p, total, protect)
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


def select_start(p, cue, source, phases, used):
    """Score safe windows of the selected song. Intensity is supplied by the editor."""
    length, duration = cue["dur"], source["duration"]
    check(duration + 1e-6 >= length, "选曲比对应的情绪段短，请分段或留白，不自动循环")
    check(
        isinstance(cue.get("vocals", []), list), "vocals 请用歌声起止秒数组，未知时省略"
    )
    vocals = voices(p, cue, source)
    check(vocals is not None, "请先核对歌词时间")
    for a, b in vocals:
        check(0 <= num(a) < num(b) <= duration + 0.001, "歌声时间超出曲目")

    def clear(t):
        return all(not (a + 0.001 < t < b - 0.001) for a, b in vocals)

    def fades_over_lyrics(t):
        end = t + length
        return any(
            b > a and conflicts(a, b, vocals)
            for a, b in (
                (t, t + num(cue["fade_in"])),
                (end - num(cue["fade_out"]), end),
            )
        )

    def chosen(t, reason):
        if fades_over_lyrics(t):
            reason += "，渐变与歌声或歌词重叠，请复听"
        return round(t, 6), reason

    if "in" in cue:
        start = num(cue["in"])
        check(start + length <= duration + 0.001, "选段超出歌曲长度")
        check(
            clear(start) and clear(start + length),
            "计划会切断歌声或歌词，请换源入点或调整段长",
        )
        return chosen(start, "指定选段")
    info = profile_for(p, cue, source)
    sections = info.get("sections", [])
    boundaries = {
        0,
        duration,
        *(s["in"] for s in sections),
        *(s["in"] for s in info.get("form", [])),
        *(f["time"] for f in info.get("phrases", [])),
    }
    starts = (
        boundaries
        | {t - length for t in boundaries}
        | {v for pair in vocals for v in pair}
        | {v - length for pair in vocals for v in pair}
    )
    safe = [
        t
        for t in starts
        if 0 <= t <= duration - length + 1e-6 and clear(t) and clear(t + length)
    ]
    check(safe, "没有足够长的完整选段，请缩短或换曲")

    def level(s):
        return s.get("rms_db", -60)

    low = min(map(level, sections), default=0)
    high = max(map(level, sections), default=0)
    origin = phases[0]["at"]
    targets = [
        (
            s["at"] - origin,
            s["end"] - origin,
            low + (high - low) * (s["intensity"] - 1) / 4,
        )
        for s in phases
    ]

    def cost(t):
        end = t + length
        # Preserve the direction of a rise or fall within a continuous song.
        penalty = sum(
            max(0, min(t + b, s["out"]) - max(t + a, s["in"])) * abs(level(s) - target)
            for a, b, target in targets
            for s in sections
        ) / (length * max(6, high - low))
        edges = sum(min(abs(v - x) for x in boundaries) < 0.12 for v in (t, end))
        return (conflicts(t, end, used), fades_over_lyrics(t), penalty - 0.2 * edges, t)

    start = min(safe, key=cost)
    reason = "按曲内强弱和乐句选段" if sections else "缺少分析，按可用长度排入"
    if conflicts(start, start + length, used):
        reason += "，曲段有重复，请试听"
    return chosen(start, reason)


def score(p, arc, cues, data, total, protect):
    """Compile Codex's contiguous dramatic beats into a disposable full-film mix."""
    check(isinstance(arc, list) and arc, "配乐计划需要从片头到片尾的情绪段数组")
    spans = speech_ranges(p, total, protect)
    at = 0
    phases = []
    bridges = []
    for i, row in enumerate(arc, 1):
        check(
            isinstance(row, dict)
            and set(row) <= {"emotion", "why", "end", "intensity", "music", "bridge"}
            and "music" in row,
            f"第 {i} 段请核对计划字段，留白写 music 为 null",
        )
        end = num(row.get("end", total))
        check(
            end - at >= 0.04 - 1e-7 and end <= total + 0.000001,
            "情绪段结束时间需递增且在成片内",
        )
        check(
            all(
                isinstance(row.get(k), str) and row[k].strip()
                for k in ("emotion", "why")
            ),
            f"第 {i} 段请写情绪和具体动作或声音",
        )
        check(
            type(row.get("intensity")) is int and 1 <= row["intensity"] <= 5,
            "情绪强度用 1 到 5 的整数",
        )
        check(type(row.get("bridge", False)) is bool, "bridge 只接受 true 或 false")
        if row.get("bridge"):
            check(row["music"] is None, "借用环境声请先为这个区间留白")
            bridges.append((at, end))
        phases.append({**row, "at": at, "end": end})
        at = end
    check(abs(at - total) < 1e-6, "配乐计划需覆盖全片，最后一段可省略 end")
    result, points, used = [], [], {}
    i = 0
    while i < len(phases):
        item = phases[i]["music"]
        at = phases[i]["at"]
        j = i + 1
        # A change of emotion within one choice need not restart the song.
        while (
            j < len(phases)
            and item is not None
            and type(phases[j]["music"]) is type(item)
            and phases[j]["music"] == item
        ):
            j += 1
        length = round(phases[j - 1]["end"] - at, 6)
        reason = "只留粗剪原声"
        if item is not None:
            if type(item) is int:
                check(1 <= item <= len(cues), "配乐表段号从 1 开始，请核对段号")
                cue = dict(cues[item - 1])
                check(length <= cue["dur"] + 0.000001, "选段余量不足，请换段或缩短计划")
            else:
                check(
                    isinstance(item, dict)
                    and set(item)
                    <= {
                        "id",
                        "in",
                        "db",
                        "rights",
                        "fade_in",
                        "fade_out",
                        "duck_db",
                        "vocals",
                        "bpm",
                        "first",
                        "beats",
                    },
                    "music 请用配乐表段号、曲目对象或 null",
                )
                cue = dict(item)
            key = cue.get("id")
            check(
                isinstance(key, str)
                and key.strip()
                and isinstance(cue.get("rights"), str)
                and cue["rights"].strip(),
                "每首入片音乐都需要 ID 和使用依据",
            )
            include_tracks(p, data, [key])
            check(data[key]["kind"] == "audio", "配乐请选择本地音频 ID")
            cue.update(at=at, dur=length)
            cue.setdefault("db", -18)
            for key_fade, other, cap in (
                ("fade_in", "fade_out", 1),
                ("fade_out", "fade_in", 1.5),
            ):
                if key_fade not in cue:
                    cue[key_fade] = round(
                        min(length * 0.2, cap, max(0, length - num(cue.get(other, 0)))),
                        6,
                    )
            prior = used.setdefault(key, [])
            start, why = select_start(p, cue, data[key], phases[i:j], prior)
            cue["in"] = start
            prior.append((start, start + length))
            result.append(cue)
            reason = f"{key} · {why}，源 {start:g}–{start + length:g} 秒"
            if "vocals" not in cue:
                reason += "。歌声范围待核"
        for phase in phases[i:j]:
            pair = [phase["at"], phase["end"]]
            note = reason + "。" + phase["why"]
            if item is not None and conflicts(*pair, spans):
                note += "。与保护声或台词重叠，复听是否应撤歌"
            points.append(
                {
                    "name": phase["emotion"],
                    "current": pair,
                    "suggested": pair,
                    "notes": [note],
                    "intensity": phase["intensity"],
                    "music": item is not None,
                }
            )
        i = j
    return result, points, bridges


def bridge_gaps(cues):
    """Use existing gaps or offer a short breath at a free instrumental join."""
    spans = []
    for a, b in pairwise(sorted(cues, key=lambda c: c["at"])):
        if a["id"] == b["id"]:
            continue
        x, y = a["at"] + a["dur"], b["at"]
        if (
            abs(y - x) < 1e-6
            and "fade_out" not in a
            and "fade_in" not in b
            and a.get("vocals") == b.get("vocals") == []
        ):
            side = min(0.75, a["dur"] * 0.2, b["dur"] * 0.2)
            if (
                min(a["dur"] - a.get("fade_in", 0), b["dur"] - b.get("fade_out", 0))
                < side + 0.08
            ):
                continue
            x, y = y - side, y + side
        if y - x >= 1 - 1e-6 and not any(
            c is not a and c is not b and c["at"] < y and c["at"] + c["dur"] > x
            for c in cues
        ):
            spans.append((x, y))
    check(spans, "没有可直接借声的换歌空隙，请用 --rest 指定成片起止秒")
    return spans
