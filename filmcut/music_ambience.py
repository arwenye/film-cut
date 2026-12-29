"""Local-only room-tone search. A stable waveform is not evidence of what is heard."""

from collections import defaultdict
from math import ceil, isfinite, log10
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from . import joins
from .core import check, data_hash, ff, read, write
from .media import signature, verify_source
from .music_scoring import speech_ranges
from .music_transition import conflicts
from .scenes import metadata


def levels(p, path, stamp):
    """Cache quarter-second summaries only. Keep missing or partial samples unusable."""
    cache = p / "cache/ambience" / (data_hash([2, stamp]) + ".json")
    if cache.is_file():
        return read(cache)
    cache.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache.parent) as tmp:
        ff(
            p,
            "-xerror",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-af",
            "aresample=16000:async=1:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=mono,"
            "asetnsamples=n=4000:p=0,asettb=AVTB,astats=metadata=1:reset=1:"
            "measure_perchannel=none:measure_overall=RMS_level+Peak_level+Number_of_samples+RMS_difference,"
            "ametadata=print:file=audio.txt",
            "-f",
            "null",
            "-",
            cwd=tmp,
        )
        rows = []
        for r in metadata(Path(tmp) / "audio.txt"):
            if r["Number_of_samples"] != 4000:
                continue
            rms, peak = r["RMS_level"], r["Peak_level"]
            diff = r["RMS_difference"]
            if not all(map(isfinite, (rms, peak, diff))) or diff <= 0:
                continue
            # Relative high-frequency content helps match the sound on both sides.
            brightness = 20 * log10(diff) - rms
            rows.append(
                [r["time"], round(rms, 1), round(peak, 1), round(brightness, 1)]
            )
    write(cache, rows)
    return rows


def occupied(tl, data):
    """Exclude already heard audio, including sync offsets and J/L handles."""
    used = defaultdict(list)
    shots = tl["shots"]
    for i, s in enumerate(shots):
        key, start = joins.sound(s)
        prev = joins.at(shots[i - 1] if i else None)
        curr = joins.at(s)
        lead = prev["audio_seconds"] if prev["sound"] == "j" else 0
        tail = curr["audio_seconds"] if curr["sound"] == "l" else 0
        used[data[key]["sample"]].append((start - lead, start + s["dur"] + tail))
    for c in tl.get("layers", []):
        used[data[c["id"]]["sample"]].append((c["in"], c["in"] + c["dur"]))
    return used


def best(rows, length, avoid, target, anchor, brightness=None):
    """Reject dropouts, abrupt level changes, clipping and very tonal steady signals."""
    n = ceil(length * 4 - 1e-6)
    winner = None
    for i in range(0, len(rows) - n + 1, max(1, n // 16)):
        t = rows[i][0]
        if (
            conflicts(t, t + length, avoid)
            or abs(rows[i + n - 1][0] - t - (n - 1) / 4) > 0.001
        ):
            continue
        block = rows[i : i + n]
        rms = [x[1] for x in block]
        spread = max(rms) - min(rms)
        if (
            min(rms) < -55
            or max(rms) > -10
            or spread > 9
            or max(x[2] for x in block) > -1
        ):
            continue
        level = median(rms)
        crest = median(x[2] - x[1] for x in block)
        if crest < 4 or crest > 22:
            continue
        cost = spread + abs(level - target) * 0.3 + min(6, abs(t - anchor) / 20)
        if brightness is not None:
            cost += 0.5 * abs(median(x[3] for x in block) - brightness)
        candidate = (cost, t, level, spread)
        if winner is None or candidate < winner:
            winner = candidate
    return winner


def find(p, folder, rough, tl, data, total, protect, intervals, ids):
    sources = {k: r for k, r in data.items() if r["kind"] == "video" and r["audio"]}
    if ids:
        check(all(k in sources for k in ids), "环境声范围只接受已盘点且有声音的视频 ID")
        sources = {k: sources[k] for k in ids}
    guarded = speech_ranges(p, total, protect, strict=True)
    beds = [
        (c["at"], c["at"] + c["dur"])
        for c in tl.get("layers", [])
        if c["role"] == "ambience"
    ]
    reserved = occupied(tl, data)
    anchors = []
    cursor = 0
    for shot in tl["shots"]:
        anchors.append((cursor, shot))
        cursor += shot["dur"]
    proposal = []
    points = []
    report = []
    baseline = None
    failed = set()
    for number, (a, b) in enumerate(sorted(intervals), 1):
        check(
            0 <= a < b <= total and b - a >= 1 - 1e-6,
            "环境声至少留一秒，请核对成片时间",
        )
        check(
            not conflicts(a, b, [(x["at"], x["end"]) for x in report]),
            "环境声区间不能重叠",
        )
        note = "只试听，需核实说话声、背景音乐、地点和隐私。"
        entry = {"at": a, "end": b, "candidates": []}
        report.append(entry)
        point = {
            "name": "环境声",
            "current": [a, b],
            "suggested": [a, b],
            "notes": [],
            "clips": [],
        }
        points.append(point)
        if conflicts(a, b, guarded) or conflicts(a, b, beds):
            entry["reason"] = "已有环境声或与保护声、台词重叠，保留原声。"
            point["notes"].append(entry["reason"])
            continue
        if baseline is None:
            baseline = levels(
                p,
                rough,
                ["rough", rough.name, signature(rough), str(rough.parent.name)],
            )
        around = [
            x
            for x in baseline
            if (a - 1 <= x[0] <= a - 0.25 or b <= x[0] < b + 1) and x[1] > -60
        ]
        target = max(-36, min(-25, median(x[1] for x in around) - 4)) if around else -32
        brightness = median(x[3] for x in around) if around else None
        nearby = {
            s["id"]: s["in"] + a - at
            for at, s in anchors
            if at < b + 0.5 and at + s["dur"] > a - 0.5
        }
        parents = {Path(data[k]["path"]).parent for k in nearby}
        ranking = []
        length = round(b - a, 6)
        for k, src in sources.items():
            if k in failed or src["duration"] < length:
                continue
            verify_source(k, src)
            sample = src["sample"]
            try:
                rows = levels(p, src["path"], [k, src["signature"], sample])
            except (OSError, ValueError):
                failed.add(k)
                continue
            verify_source(k, src)
            winner = best(
                rows, length, reserved[sample], target, nearby.get(k, 0), brightness
            )
            if not winner:
                continue
            cost, start, level, spread = winner
            if start + length > src["duration"] + 0.001:
                continue
            proximity = (
                0 if k in nearby else 1 if Path(src["path"]).parent in parents else 2
            )
            ranking.append((cost + 5 * proximity, k, start, level, spread, proximity))
        seen = set()
        for _, key, start, level, spread, proximity in sorted(ranking):
            src = sources[key]
            if src["sample"] in seen:
                continue
            seen.add(src["sample"])
            fade = min(0.6, length / 4)
            layer = {
                "id": key,
                "role": "ambience",
                "in": start,
                "at": a,
                "dur": length,
                "db": round(min(6, target - level), 1),
                "fade_in": fade,
                "fade_out": fade,
            }
            name = f"room-{number}-{len(seen)}.wav"
            ff(
                p,
                "-ss",
                start,
                "-t",
                length,
                "-i",
                src["path"],
                "-map",
                "0:a:0",
                "-ar",
                48000,
                "-ac",
                2,
                "-af",
                f"volume={layer['db']}dB",
                "-map_metadata",
                "-1",
                folder / name,
            )
            verify_source(key, src)
            where = ("相邻镜头的原片", "同目录原片", "其他原片")[proximity]
            label = f"{where} {Path(src['path']).name}（{key}） · 源 {start:g}–{start + length:g} 秒 · 电平起伏 {spread:.1f} dB"
            entry["candidates"].append(
                {
                    "layer": layer,
                    "clip": name,
                    "label": label,
                    "signature": src["signature"],
                }
            )
            point["clips"].append([name, label])
            if len(seen) == 1:
                proposal.append(layer)
                reserved[src["sample"]].append((start, start + length))
            if len(seen) == 3:
                break
        entry["reason"] = (
            "「加环境声」使用第一条。" + note
            if seen
            else "未找到可用的连续录音，保留原声。"
        )
        point["notes"].append(entry["reason"])
    if failed:
        points[-1]["notes"][0] += f" 有 {len(failed)} 条原片分析失败，详见本地记录。"
    write(folder / "ambience.json", {"bridges": report, "failed": sorted(failed)})
    return proposal, points
