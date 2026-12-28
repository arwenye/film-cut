"""Beat suggestions are notes, never silent changes to picture lock."""

from .core import check, num, read, write
from .library import include_tracks


def analyze(p, key):
    index = p / "edit/catalog.json"
    r = include_tracks(p, read(index) if index.exists() else {}, [key])[key]
    check(r["kind"] == "audio", "请选择曲库音频 ID")
    try:
        import librosa
    except ImportError:
        raise ValueError("自动测拍可选安装 librosa，或在 music.json 手填 beats / bpm")
    samples, sr = librosa.load(r["path"], sr=22050, mono=True)
    tempo, frames = librosa.beat.beat_track(y=samples, sr=sr)
    beats = librosa.frames_to_time(frames, sr=sr).tolist()
    check(len(beats) > 1, "未测出稳定节拍，手工试听标记或留白")
    out = p / "edit" / f"{key}.beats.json"
    write(
        out,
        {
            "signature": r["signature"],
            "bpm": float(tempo.item() if hasattr(tempo, "item") else tempo),
            "beats": beats,
        },
    )
    return {"beats": out.relative_to(p).as_posix()}


def conflicts(a, b, ranges):
    return any(a < y and b > x for x, y in ranges)


def music_notes(p, data, total, cuts, protect):
    cues = read(p / "edit/music.json")["cues"]
    lines = [
        "# 配乐审片单",
        "",
        "秒数均为成片时间。偏移为建议移动切点的量，正值表示延后。",
    ]
    for i, c in enumerate(cues):
        check(c.get("rights", "").strip(), "请逐条记录音乐使用依据")
        a, b = c["at"], c["at"] + c["dur"]
        start = c["in"]
        lines.append(f"\n## {i + 1} · {c['id']} · {a:.3f}–{b:.3f} s · {c['db']} dB")
        side = p / "edit" / f"{c['id']}.beats.json"
        info = read(side) if side.exists() else {}
        if info.get("signature") != data[c["id"]]["signature"]:
            info = {}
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
            lines.append("- 无拍点，仅做混音。")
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
