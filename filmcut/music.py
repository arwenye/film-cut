"""Local audio analysis and reversible suggestions on the original film clock."""

from itertools import pairwise
from statistics import median

from . import captions
from .core import check, num, read, write
from .library import include_tracks
from .media import verify_source


def dynamics(y, sr, beats):
    """Compare the two sides of a boundary. Energy is not emotional valence."""
    import numpy as np

    # Quarter-second windows. Compare loudness, brightness and transient density.
    hop = sr // 4
    count = len(y) // hop
    check(count >= 1, "曲目不足四分之一秒，请直接试听")
    frames = y[: count * hop].reshape(count, hop)
    step = hop / sr
    rms = np.sqrt(np.mean(frames**2, axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    check(float(db.max()) > -90, "音频接近静音，请核对曲目")
    high = np.sqrt(np.mean(np.diff(frames, axis=1) ** 2, axis=1))
    bright = high / np.maximum(rms, 1e-4)
    short = frames[:, : hop // 10 * 10].reshape(count, 10, -1)
    env = np.sqrt(np.mean(short**2, axis=2))
    rise = np.diff(env.ravel(), prepend=env[0, 0]).reshape(env.shape)
    hits = rise > np.maximum(0.0005, rms[:, None] * 0.35)
    attacks = hits.sum(axis=1)
    onsets = hits.ravel()
    features = np.stack([np.maximum(db, -70) / 6, bright / 0.25, attacks], axis=1)
    # Sustained changes outrank a single loud hit. Keep sections at least 4s apart.
    jumps = {}
    for i in range(16, count - 15):
        left = features[i - 12 : i].mean(axis=0)
        right = features[i : i + 12].mean(axis=0)
        jumps[i] = float(np.linalg.norm(right - left))
    borders = [0, count]
    for i in sorted(jumps, key=jumps.get, reverse=True):
        if jumps[i] < 1:
            break
        if all(abs(i - b) >= 16 for b in borders):
            borders.append(i)
    borders.sort()
    sections = []
    top = float(np.percentile(db, 90))
    previous = None
    for a, b in pairwise(borders):
        level = float(np.median(db[a:b]))
        start = round(a * step, 3)
        end = round(b * step if b < count else len(y) / sr, 3)
        times = [t for t in beats if start <= t < end]
        intervals = [v - u for u, v in pairwise(times) if v > u]
        pulse = None
        if len(intervals) >= 4:
            gap = median(intervals)

            # A tracker may impose a regular grid even on noise. Check the
            # proposed beats against independent local attacks and offbeats.
            def support(offset, times=times):
                ticks = [round((t + offset) * 10 / step) for t in times]
                return sum(onsets[max(0, i - 3) : i + 4].any() for i in ticks) / len(
                    ticks
                )

            hits_on_beat = support(0)
            if (
                hits_on_beat >= 0.45
                and hits_on_beat >= support(gap / 2) + 0.1
                and sum(abs(x - gap) < gap * 0.15 for x in intervals)
                >= len(intervals) * 0.75
            ):
                pulse = round(60 / gap, 1)
        change = level - previous if previous is not None else 0
        mood = (
            "留白"
            if level < -60
            else "抬升"
            if change >= 4
            else "回落"
            if change <= -4
            else "较强"
            if level >= top - 3
            else "平稳"
        )
        sections.append(
            {
                "in": start,
                "out": end,
                "energy": mood,
                "rms_db": round(level, 1),
                "bpm": pulse,
                "attacks_per_second": round(float(attacks[a:b].mean()) / step, 1),
            }
        )
        previous = level
    # Require a local dip as well as a relative drop. Keep only useful candidates.
    valleys = []
    for i in range(1, count - 1):
        if (
            db[i - 1] > db[i] <= db[i + 1]
            and db[i] < np.median(db[max(0, i - 8) : i + 9]) - 6
        ):
            valleys.append(round((i + 0.5) * step, 3))
    return {"sections": sections, "valleys": valleys}


def analyze(p, key):
    index = p / "edit/catalog.json"
    r = include_tracks(p, read(index) if index.exists() else {}, [key])[key]
    check(r["kind"] == "audio", "请选择曲库音频 ID")
    verify_source(key, r)
    try:
        import librosa
    except ImportError:
        raise ValueError("自动测拍可选安装 librosa，或在 music.json 手填 beats / bpm")
    samples, sr = librosa.load(r["path"], sr=22050, mono=True)
    tempo, frames = librosa.beat.beat_track(y=samples, sr=sr)
    beats = librosa.frames_to_time(frames, sr=sr).tolist()
    check(len(samples) or beats, "音频解码为空")
    profile = dynamics(samples, sr, beats) if len(samples) else {}
    if profile:
        spans = [(s["in"], s["out"]) for s in profile["sections"] if s["bpm"]]
        beats = [t for t in beats if any(a <= t < b for a, b in spans)]
    value = float(tempo.item() if hasattr(tempo, "item") else tempo)
    bpm = round(value, 1) if len(beats) > 1 and 20 <= value <= 400 else None
    verify_source(key, r)
    out = p / "edit" / f"{key}.beats.json"
    write(
        out,
        {
            "signature": r["signature"],
            "bpm": bpm,
            "beats": beats if bpm else [],
            **profile,
        },
    )
    return {"beats": out.relative_to(p).as_posix()}


def conflicts(a, b, ranges):
    return any(a < y and b > x for x, y in ranges)


def profile_for(p, c, source):
    path = p / "edit" / f"{c['id']}.beats.json"
    info = read(path) if path.exists() else {}
    return info if info.get("signature") == source["signature"] else {}


def suggest(p, c, cues, source, protect, info):
    """Trim inwards only, preserving the original song-to-film offset."""
    start, length, at = c["in"], c["dur"], c["at"]
    end = start + length
    candidate, notes = dict(c), []
    vocals = list(c.get("vocals", []))
    for translated in (False, True):
        lyrics = captions.song_path(p, c["id"], translated)
        if lyrics.is_file():
            try:
                vocals.extend(
                    (a, b) for a, b, _ in captions.subtitles(lyrics, source["duration"])
                )
            except (ValueError, KeyError, OSError):
                return candidate, ["歌词时间待核，保留原选段。"]
    sections = info.get("sections", [])
    if not sections:
        notes.append("无有效分段分析，可先运行 beats。仅按选段、对白和已知拍点检查。")
    for section in sections:
        lo, hi = max(start, section["in"]), min(end, section["out"])
        if hi <= lo:
            continue
        pace = f"{section['bpm']} BPM" if section["bpm"] else "拍速待核"
        notes.append(
            f"成片 {at + lo - start:.2f}–{at + hi - start:.2f} 秒 · {section['energy']} · "
            f"{section['rms_db']} dBFS · {pace} · 起音约 {section['attacks_per_second']} 次/秒"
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
        options = [*info.get("valleys", []), *(s["in"] for s in sections)]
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
            for t in sorted(options, key=lambda v: abs(v - edge)):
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


def music_notes(p, data, total, cuts, protect):
    cues = read(p / "edit/music.json")["cues"]
    lines = [
        "# 配乐审片单",
        "",
        "除标注源秒外均为成片时间。抬升和回落描述声音强弱，具体情绪要结合画面试听。切点偏移为正时表示延后。",
    ]
    for i, c in enumerate(cues):
        check(c.get("rights", "").strip(), "请逐条记录音乐使用依据")
        a, b = c["at"], c["at"] + c["dur"]
        start = c["in"]
        lines.append(f"\n## {i + 1} · {c['id']} · {a:.3f}–{b:.3f} s · {c['db']} dB")
        info = profile_for(p, c, data[c["id"]])
        beats = c.get("beats", [] if "bpm" in c else info.get("beats", []))
        bpm = c.get("bpm", info.get("bpm"))
        if bpm is not None:
            num(bpm, 20, 400)
        if beats:
            beats = [
                num(t, 0, data[c["id"]]["duration"])
                for t in beats
                if start <= t < start + c["dur"]
            ]
            lines.append(
                f"- 实测或手标拍点 {len(beats)} 个，BPM {bpm or '未知'}。复听强弱拍。"
            )
        elif bpm and "first" in c:
            first = num(c["first"])
            beats = [
                first + j * 60 / bpm
                for j in range(int((start + c["dur"] - first) * bpm / 60) + 1)
                if first + j * 60 / bpm >= start
            ]
            lines.append(f"- {bpm} BPM 恒速估算，遇变速、自由拍或半拍误判须改用手标。")
        else:
            lines.append("- 无可靠拍点，按乐句和现场声试听。")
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
                    if conflicts(x, y, protect)
                    else "核对歌词含义与动作"
                )
                lines.append(f"- 歌声 {x:.3f}–{y:.3f} s，{risk}。")
        _, advice = suggest(p, c, cues, data[c["id"]], protect, info)
        lines.extend("- " + line for line in advice)
        for t in cuts:
            if not a < t < b or not beats:
                continue
            beat = min((a + v - start for v in beats), key=lambda v: abs(v - t))
            if conflicts(min(t, beat) - 0.04, max(t, beat) + 0.04, protect):
                msg = "保护对白或互动，保留切点"
            elif abs(t - beat) > 0.12:
                msg = "距离超过 120 ms，保留切点"
            else:
                msg = f"候选偏移 {(beat - t) * 1000:+.0f} ms，检查帧边界及两侧动作"
            lines.append(f"- {t:.3f} s → {beat:.3f} s，{msg}。")
        for prev in cues[:i]:
            lo, hi = max(a, prev["at"]), min(b, prev["at"] + prev["dur"])
            if hi > lo:
                lines.append(
                    f"- 与 {prev['id']} 重叠 {hi - lo:.3f} s，核对淡入淡出、低频和双人声。"
                )
    write(p / "edit/music-review.md", "\n".join(lines) + "\n")
    return cues
