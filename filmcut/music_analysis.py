"""Local beat, phrase and tonal evidence in song seconds."""

from itertools import pairwise
from statistics import median

from .core import check, read, write
from .library import include_tracks
from .media import verify_source
from .music_form import song_form
from .music_harmony import NAMES, chords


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
                pulse = round(60 * len(intervals) / sum(intervals), 1)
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
                "brightness": round(float(np.median(bright[a:b])), 4),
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


# Krumhansl–Schmuckler major and minor pitch-class profiles, starting at the tonic.
PROFILES = {
    "大调": [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
    "小调": [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17],
}


def tonality(pitches):
    """Reject weak or ambiguous matches, including flat chroma and a lone pitch."""
    import numpy as np

    pitches = np.asarray(pitches)
    if pitches.std() < 0.14 * pitches.mean() or pitches.sum() <= 0:
        return None
    strong = pitches > pitches.max() * 0.3
    if strong.sum() < 3:
        return None
    if strong.sum() == 3:
        # Keep a clear isolated triad free of adjacent-bin leakage.
        pitches = np.where(strong, pitches, 0)
    centered = pitches - pitches.mean()
    matches = []
    for mode, curve in PROFILES.items():
        # Correlate all twelve rotations at once.
        template = curve - np.mean(curve)
        scores = np.correlate(np.tile(centered, 2), template, "valid")[:12]
        scores /= np.linalg.norm(centered) * np.linalg.norm(template)
        matches.extend((float(v), k, mode) for k, v in enumerate(scores))
    matches.sort(reverse=True)
    best, root, mode = matches[0]
    if best < 0.58 or best - matches[1][0] < 0.06:
        return None
    name = NAMES[root]
    return {
        "root": root,
        "mode": mode,
        "name": name + mode,
        "correlation": round(best, 3),
    }


def structure(chroma, step, profile, beats):
    """Store summaries, not a transcription. Times here are in the source clock."""
    import numpy as np

    power = chroma.sum(axis=0)
    valid = power > max(1e-10, float(power.max()) * 1e-5)
    colors = chroma[:, valid] / power[valid]
    times = np.flatnonzero(valid) * step

    def average(a, b):
        lo, hi = np.searchsorted(times, [a, b])
        # Don't stretch a single pitched transient over a mostly silent interval.
        if hi == lo or (hi - lo) * step < 0.55 * (min(b, end) - max(a, 0)):
            return np.zeros(12)
        return colors[:, lo:hi].mean(axis=1)

    end = profile["sections"][-1]["out"]
    windows = []
    for i in range(0, int(end + 1), 2):
        if i >= end:
            break
        color = average(i, i + 2)
        key = tonality(average(i - 2, i + 4)) if color.sum() else None
        windows.append(
            {
                "in": i,
                "key": key,
                "color": color.round(4).tolist() if color.sum() else None,
            }
        )
    # Look for sustained differences across a pulse, even without a level change.
    # A dip or section boundary gives independent support. Never assume a meter.
    form = song_form(average, profile["sections"], beats)
    divisions = [s["in"] for s in form[1:]]
    boundaries = [s["in"] for s in profile["sections"][1:]]
    dips = profile["valleys"]
    candidates = {}
    # Sample unmetered passages too, without presenting a false beat grid.
    for t in sorted(
        set(beats + divisions + boundaries + dips + list(range(2, int(end))))
    ):
        if t < 1.5 or t > end - 1.5:
            continue
        l, r = average(t - 2, t), average(t, t + 2)
        norm = np.linalg.norm(l) * np.linalg.norm(r)
        change = 1 - float(l @ r) / norm if norm else 0
        reasons = []
        if t in divisions:
            reasons.append("结构分界")
        if any(abs(v - t) <= 0.3 for v in boundaries):
            reasons.append("段落变化")
        if change >= 0.22:
            reasons.append("和声变化")
        if any(abs(v - t) <= 0.28 for v in dips):
            reasons.append("低谷")
        if not reasons or reasons == ["低谷"]:
            continue
        score = len(reasons) + change
        if t in beats:
            reasons.append("拍点")
            score += 0.3
        candidates[t] = score, "、".join(reasons)
    phrases = {}
    for t in sorted(candidates, key=lambda x: candidates[x][0], reverse=True):
        if all(abs(t - v) >= 3 for v in phrases):
            phrases[t] = candidates[t][1]
    return {
        "key": tonality(average(0, end)),
        "tonality": windows,
        "form": form,
        "chords": chords(average, end, beats),
        "phrases": [{"time": round(t, 4), "why": phrases[t]} for t in sorted(phrases)],
    }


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
        chroma = librosa.feature.chroma_stft(
            y=samples,
            sr=sr,
            n_fft=4096,
            hop_length=1024,
            norm=None,
            tuning=0,
            octwidth=None,
        )
        profile.update(structure(chroma, 1024 / sr, profile, beats))
    value = float(tempo.item() if hasattr(tempo, "item") else tempo)
    reliable = [s["bpm"] for s in profile.get("sections", []) if s["bpm"]]
    bpm = (
        round(median(reliable) if reliable else value, 1)
        if len(beats) > 1 and 20 <= value <= 400
        else None
    )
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
