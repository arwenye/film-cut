"""Score an existing edit. All changes remain audition candidates."""

from itertools import pairwise

from . import rhythm
from .core import check, read, write
from .music_analysis import analyze, dynamics
from .music_harmony import chord_at
from .music_scoring import arrange, breaks, profile_for, speech_ranges, voices, withdraw
from .music_transition import assess, conflicts, grid, transition

__all__ = [
    "analyze",
    "audition",
    "compare",
    "dynamics",
    "music_notes",
    "profile_for",
    "suggest",
]


ATTACK, RELEASE = 0.18, 0.35


def duck_windows(protect, cue):
    return [
        (a, b)
        for a, b in protect
        if b + RELEASE >= cue["at"] and a - ATTACK <= cue["at"] + cue["dur"]
    ]


def compare(p, ids):
    check(len(ids) >= 2, "比较需要至少两个已登记的曲目 ID，单曲分析请用 beats")
    results = [analyze(p, key) for key in ids]
    edges = []
    lines = ["# 曲尾接曲头 · 选定片段后按实际位置复核歌声、调性和节拍", ""]
    for key, result in zip(ids, results):
        info = read(p / result["beats"])
        if not info.get("sections"):
            lines.append(f"- {key} 无有效分段，待试听")
            edges.append(None)
            continue
        c = {"id": key, "in": 0, "dur": info["sections"][-1]["out"]}
        edges.append((c, info))
        name = (info.get("key") or {}).get("name", "待核")
        lines.append(
            f"- {key} · 全曲估计 {name} · 源秒乐句候选 "
            + ("、".join(f"{v['time']:g}" for v in info["phrases"]) or "待核")
        )
        for part in info.get("form", []):
            lines.append(
                f"  - 源 {part['in']:g}–{part['out']:g} 秒 · " + part_label(part)
            )
    for a, b in pairwise(edges):
        if a and b:
            lines.append("- " + assess(a[0], b[0], a[1], b[1])[2])
    write(p / "edit/music-match.md", "\n".join(lines) + "\n")
    return {"match": "edit/music-match.md"}


def part_label(part, *, short=False):
    role = part["role"]
    if role not in ("重复段", "未分段", "未定"):
        role += "候选"
    label = f"{part['group']} · {role}"
    return label if short else f"{label}（{part['why']}）"


def suggest(p, c, cues, source, protect, info):
    """Trim inwards only, preserving the original song-to-film offset."""
    start, length, at = c["in"], c["dur"], c["at"]
    end = start + length
    candidate, notes = dict(c), []
    vocals = voices(p, c, source)
    if vocals is None:
        return candidate, ["歌词时间待核，保留原选段。"]
    sections = info.get("sections", [])
    if not sections:
        notes.append("无有效分段分析，可先运行 beats。仅按选段、对白和已知拍点检查。")
    for part in info.get("form", []):
        lo, hi = max(start, part["in"]), min(end, part["out"])
        if hi > lo:
            label = part_label(part)
            if part["role"] in ("前奏", "间奏", "尾奏") and conflicts(lo, hi, vocals):
                label += "，有歌声或歌词，复核段落用途"
            notes.append(
                f"成片 {at + lo - start:.2f}–{at + hi - start:.2f} 秒 · " + label
            )
    for section in sections:
        lo, hi = max(start, section["in"]), min(end, section["out"])
        if hi <= lo:
            continue
        pace = f"{section['bpm']} BPM" if section["bpm"] else "拍速待核"
        notes.append(
            f"成片 {at + lo - start:.2f}–{at + hi - start:.2f} 秒 · {section['energy']} · "
            f"{section['rms_db']} dBFS · {pace} · 起音约 {section['attacks_per_second']} 次/秒"
        )
    phrases = [f for f in info.get("phrases", []) if start < f["time"] < end]
    for f in phrases:
        t = f["time"]
        if not conflicts(t - 0.05, t + 0.05, vocals):
            notes.append(
                f"乐句候选 · 成片 {at + t - start:.3f} 秒（源 {t:.3f} 秒，{f['why']}），复听是否收句。"
            )
    trims = []
    for incoming in (True, False):
        sign = 1 if incoming else -1
        label, fade = ("进入", "fade_in") if incoming else ("退出", "fade_out")
        edge = start if incoming else end
        time = at if incoming else at + length
        # A continuous track split into adjacent cues must remain gapless.
        if any(
            other["id"] == c["id"]
            and abs(other["at"] + (other["dur"] if incoming else 0) - time) < 1e-6
            and abs(other["in"] + (other["dur"] if incoming else 0) - edge) < 1e-6
            for other in cues
        ):
            trims.append(0)
            continue
        hazards = []
        if conflicts(edge - 0.001, edge + 0.001, vocals):
            hazards.append("歌声或歌词边界")
        speech = [(a, b) for a, b in protect if time - 0.18 < b and time + 0.18 > a]
        if speech:
            hazards.append("对白保护区")
        if not c.get(fade):
            hazards.append("直接切入" if incoming else "直接切断")
        note = f"{label} {time:.3f} 秒 · 源 {edge:.3f} 秒 · " + (
            "、".join(hazards) or "已有渐变"
        )
        if "chords" in info:
            chord = chord_at(info, edge + sign * 0.01)
            note += " · 局部和弦 " + (chord["name"] if chord else "待核")
        if fade in c:
            notes.append(note + f"。保留指定的 {c[fade]:g} 秒渐变。")
            trims.append(0)
            continue
        local = next(
            (s for s in sections if s["in"] <= edge + sign * 0.01 < s["out"]), {}
        )
        tempo = c.get("bpm") or local.get("bpm") or (None if local else info.get("bpm"))
        seconds = (
            (2 if incoming else 4) * 60 / tempo if tempo else (1 if incoming else 2)
        )
        # Search only near this edge. Do not cut away words, fill deliberate silence
        # or remove an overlap designed for two songs.
        limit = min(length * 0.15, 2.5)
        trim = 0
        overlapping = any(
            other is not c
            and other["at"] < time + 0.001
            and other["at"] + other["dur"] > time - 0.001
            for other in cues
        )
        boundaries = [f["time"] for f in phrases]
        options = [*boundaries, *info.get("valleys", []), *(s["in"] for s in sections)]
        # When the boundary sits inside dialogue, also try leaving a breath
        # after the line or getting out before it, without moving later sync.
        options.extend(
            edge - time + (b + 0.2 if incoming else a - 0.2) for a, b in speech
        )
        if (
            not overlapping
            and edge > 0.01
            and edge < source.get("duration", end) - 0.01
        ):
            for t in sorted(
                options, key=lambda v: (v not in boundaries, abs(v - edge))
            ):
                delta = sign * (t - edge)
                if not 0.08 <= delta <= limit:
                    continue
                if conflicts(min(edge, t) - 0.01, max(edge, t) + 0.01, vocals):
                    continue
                if not conflicts(
                    time + t - edge - 0.18, time + t - edge + 0.18, protect
                ):
                    trim = delta
                    break
        trims.append(trim)
        if speech and not trim:
            notes.append("未找到避开对白的安全边界，复听后考虑换段或撤歌。")
        room = length - sum(trims) - c.get("fade_in", 0) - c.get("fade_out", 0)
        duration = round(min(seconds, 3, length * 0.2, room / 2), 3)
        if duration <= 0 or room < 0.04:
            trims[-1] = 0
            notes.append(note + "。余量不足，保留原处理。")
            continue
        candidate[fade] = duration
        notes.append(
            note + f"。试听 {time + sign * trim:.3f} 秒{label}，渐变 {duration:g} 秒。"
        )
    if any(trims):
        candidate.update(at=round(at + trims[0], 6), dur=round(length - sum(trims), 6))
        candidate["in"] = round(start + trims[0], 6)
    return candidate, notes


def music_notes(
    p, data, total, cuts, protect, tl=None, *, trial=None, moments=None, speech=None
):
    fps = (tl or {}).get("fps")
    if speech is None:
        speech = speech_ranges(p, total, protect)
    if trial is None:
        cues = read(p / "edit/music.json")["cues"]
        folder = p / "edit"
    else:
        cues, folder, phases = trial
    lines = [
        "# 配乐审片单",
        "",
        "除标注源秒外均为成片时间。抬升和回落描述声音强弱，具体情绪要结合画面试听。切点偏移为正时表示延后。",
    ]
    if trial is not None:
        lines.extend(["", "## 整片计划", ""])
        for phase in phases:
            a, b = phase["current"]
            action = "配乐" if phase["music"] else "留白"
            lines.append(
                f"- {a:g}–{b:g} 秒 · {phase['name']} {phase['intensity']}/5 · {action} · {phase['notes'][0]}"
            )
    for i, c in enumerate(cues):
        check(c.get("rights", "").strip(), "请逐条记录音乐使用依据")
        a, b = c["at"], c["at"] + c["dur"]
        start = c["in"]
        lines.append(f"\n## {i + 1} · {c['id']} · {a:.3f}–{b:.3f} s · {c['db']} dB")
        info = profile_for(p, c, data[c["id"]])
        beats = grid(c, info, start, start + c["dur"])
        bpm = c.get("bpm", info.get("bpm"))
        if beats and "bpm" in c and "beats" not in c:
            lines.append(f"- {bpm} BPM 恒速估算，遇变速、自由拍或半拍误判须改用手标。")
        elif beats:
            lines.append(
                f"- 实测或手标拍点 {len(beats)} 个，BPM {bpm or '未知'}。复听强弱拍。"
            )
        else:
            lines.append("- 无可靠拍点，按乐句和现场声试听。")
        if info.get("key"):
            lines.append(f"- 全曲调性估计 {info['key']['name']}，交界处另看局部。")
        if "vocals" not in c:
            lines.append("- 歌声区间未知，需试听。")
        for lo, hi in c.get("vocals", []):
            check(
                0 <= lo < hi <= data[c["id"]]["duration"], "歌声区间应按歌曲源时间标注"
            )
            x, y = max(a, a + lo - start), min(b, a + hi - start)
            if y > x:
                risk = (
                    "与保护声冲突，换段或撤歌"
                    if conflicts(x, y, speech)
                    else "核对歌词含义与动作"
                )
                lines.append(f"- 歌声 {x:.3f}–{y:.3f} s，{risk}。")
        _, advice = suggest(p, c, cues, data[c["id"]], speech, info)
        lines.extend("- " + line for line in advice)
        if fps:
            for point in rhythm.music(c, info, cuts, beats, fps, speech):
                lines.append(f"- {point['at']:.3f} 秒 · {point['note']}")
                if moments is not None:
                    moments.append(point)
        for n, t in enumerate(cuts, 1):
            if not a < t < b or not beats:
                continue
            beat = min((a + v - start for v in beats), key=lambda v: abs(v - t))
            if conflicts(min(t, beat) - 0.04, max(t, beat) + 0.04, speech):
                msg = "保护对白或互动，保留切点"
            elif abs(t - beat) > 0.12 + 1e-9:
                msg = "距离超过 120 ms，保留切点"
            else:
                msg = f"候选偏移 {(beat - t) * 1000:+.0f} ms，检查帧边界及两侧动作"
                if fps:
                    shift = round(beat * fps) - round(t * fps)
                    if not shift:
                        msg = "已落在拍点帧，也可让镜内动作应拍"
                    elif any(
                        other is not c
                        and other["at"] <= max(t, beat)
                        and other["at"] + other["dur"] >= min(t, beat)
                        for other in cues
                    ):
                        msg = "交叠处先选听哪一首，不跟两条拍线挪刀"
                    elif tl.get("shots") and not rhythm.room(
                        *tl["shots"][n - 1 : n + 1], data, shift / fps
                    ):
                        msg = "镜头或主声余量不足，保留切点"
                    else:
                        msg += f"。动作合适再试第 {n} 刀 {shift:+d} 帧"
            lines.append(f"- {t:.3f} s → {beat:.3f} s，{msg}。")
        for prev in cues[:i]:
            lo, hi = max(a, prev["at"]), min(b, prev["at"] + prev["dur"])
            if hi > lo:
                lines.append(
                    f"- 与 {prev['id']} 重叠 {hi - lo:.3f} s，核对淡入淡出、低频和双人声。"
                )
    if cues:
        lines.extend(["", "## 换歌与留白", ""])
        for a, b in pairwise(sorted(cues, key=lambda c: c["at"])):
            if a["id"] != b["id"]:
                profiles = [profile_for(p, c, data[c["id"]]) for c in (a, b)]
                lines.append(f"- {b['at']:.3f} 秒 · " + assess(a, b, *profiles)[2])
                if "vocals" not in a or "vocals" not in b:
                    lines.append("- 歌声未标全，先核对交界处。")
        lines.extend("- " + note for _, _, note in breaks(cues, tl or {}, speech))
    write(folder / "music-review.md", "\n".join(lines) + "\n")
    return cues


def audition(p, cues, data, tl, total, protect, locked=False, order=None, rests=None):
    """Keep directed revisions isolated from automatic suggestions."""
    plan = arrange(cues, order)
    points = []

    def voice(c):
        return voices(p, c, data[c["id"]])

    def point(name, current, suggested, notes):
        points.append(
            {"name": name, "current": current, "suggested": suggested, "notes": notes}
        )

    def span(c):
        return [c["at"], c["at"] + c["dur"]]

    if order or rests:
        if order:
            for i, (index, c) in enumerate(zip(order, plan), 1):
                point(
                    f"原第 {index} 段 → 第 {i} 段",
                    span(cues[index - 1]),
                    span(c),
                    [c["id"] + " · 保持选段长度和间隔，复听画面、歌词和对白。"],
                )
            for a, b in pairwise(plan):
                if a["id"] != b["id"]:
                    profiles = [profile_for(p, c, data[c["id"]]) for c in (a, b)]
                    point(
                        "换歌",
                        [b["at"]],
                        [b["at"]],
                        [assess(a, b, *profiles)[2] + "。仅比较新顺序。"],
                    )
        if rests:
            plan = withdraw(plan, rests, total, voice)
            for a, b in rests:
                point(
                    "撤歌",
                    [a, b],
                    [a, b],
                    ["只留原声。恢复时沿用原声画对应，复听是否切句。"],
                )
        return plan, points

    info = {c["id"]: profile_for(p, c, data[c["id"]]) for c in plan}
    speech = speech_ranges(p, total, protect)
    timeline = sorted(plan, key=lambda c: c["at"])
    for a, b in pairwise(timeline):
        if a["id"] == b["id"]:
            continue
        t = b["at"]
        if any(
            c is not a
            and c is not b
            and c["at"] < t + 2.5
            and c["at"] + c["dur"] > t - 2.5
            for c in plan
        ):
            continue
        note = transition(
            a,
            b,
            info[a["id"]],
            info[b["id"]],
            data[b["id"]]["duration"],
            tl.get("layers", []),
            speech,
            locked
            or any(
                c["id"] == b["id"] and abs(c["at"] - t - b["dur"]) < 1e-6 for c in plan
            ),
            voice(a),
            voice(b),
        )
        point("换歌", [t], [b["at"]], [note])
    options = []
    for i, c in enumerate(plan):
        candidate, notes = suggest(p, c, plan, data[c["id"]], speech, info[c["id"]])
        options.append(candidate)
        point(f"第 {i + 1} 段", span(cues[i]), span(candidate), notes)
        old = cues[i]
        # The same source boundary can move when the second song is aligned.
        jumps = []
        for part in info[c["id"]].get("form", []):
            t = part["in"]
            if not old["in"] < t < old["in"] + old["dur"]:
                continue
            current = old["at"] + t - old["in"]
            label = part_label(part, short=True)
            if candidate["in"] <= t < candidate["in"] + candidate["dur"] - 1e-6:
                proposed = candidate["at"] + t - candidate["in"]
            else:
                proposed = current
                label += " · 仅当前"
            jumps.append([current, proposed, label])
        points[-1]["form"] = jumps
    for a, b, note in breaks(cues, tl, speech):
        point("对比原声", [a, b], [a, b], [note])
    return options, points
