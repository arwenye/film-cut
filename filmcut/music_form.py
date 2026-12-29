"""Find repeated sections before proposing song roles. All times are source seconds."""

from collections import defaultdict
from itertools import pairwise
from statistics import mean


def song_form(average, sections, beats):
    import numpy as np

    end = sections[-1]["out"]
    # Compare four seconds on each side. Penalise a change that also occurs
    # within both sides, such as a continuously repeating accompaniment.
    changes = {s["in"]: 1.0 for s in sections[1:]}
    for t in np.arange(4, end - 3.99, 0.5):
        x, y, z, w = (average(t + i, t + i + 2) for i in (-4, -2, 0, 2))
        contrast = np.linalg.norm(x + y - z - w) - 0.5 * (
            np.linalg.norm(x - y) + np.linalg.norm(z - w)
        )
        if contrast > 0.48:
            changes[float(t)] = max(changes.get(t, 0), float(contrast))
    edges = [0, end]
    for t in sorted(changes, key=changes.get, reverse=True):
        nearest = min(beats, key=lambda b: abs(b - t), default=t)
        if abs(nearest - t) < 0.2:
            t = round(nearest, 4)
        if all(abs(t - b) >= 3.75 for b in edges):
            edges.append(t)

    # Match the order of the harmonic colours, not just a section's mean key.
    parts = []
    groups = defaultdict(list)
    models = []
    levels = []
    for i, (a, b) in enumerate(pairwise(sorted(edges))):
        bounds = np.linspace(a, b, 13)
        colors = np.stack([average(lo, hi) for lo, hi in pairwise(bounds)])
        colors = np.maximum(colors - np.median(colors, axis=1, keepdims=True), 0)
        norm = np.linalg.norm(colors, axis=1, keepdims=True)
        colors /= np.maximum(norm, 0.1)
        area = [
            (min(s["out"], b) - max(s["in"], a), s)
            for s in sections
            if s["in"] < b and s["out"] > a
        ]
        level = sum(d * s.get("rms_db", -60) for d, s in area) / (b - a)
        levels.append(level)
        # Chroma deliberately folds octaves. Retain evidence of a different register/timbre.
        brightness = sum(d * s.get("brightness", 0) for d, s in area) / (b - a)
        group = None
        best = 0.79
        for j, (length, ref, tone) in enumerate(models):
            if (
                brightness
                and tone
                and max(tone, brightness) > 1.6 * min(tone, brightness)
            ):
                continue
            if abs((b - a) / length - 1) > 0.2:
                continue
            similarity = float((colors * ref).sum() / len(colors))
            if similarity > best:
                best = similarity
                group = j
        if group is None:
            group = len(models)
            models.append((b - a, colors, brightness))
        tag = chr(65 + group) if group < 26 else f"S{group + 1}"
        groups[tag].append(i)
        parts.append(
            {"in": a, "out": b, "group": tag, "role": "未定", "why": "缺少重复证据"}
        )
    if len(parts) == 1:
        parts[0].update(role="未分段", why="未找到充分的结构变化")
        return parts
    repeated = {
        k: v for k, v in groups.items() if any(y > x + 1 for x, y in pairwise(v))
    }
    # Repetition is observable. Verse/chorus are hypotheses and require
    # additional evidence from the sections preceding separate returns.
    hooks = {}
    for tag, indices in repeated.items():
        lifts = [
            levels[i] - levels[i - 1]
            for i in indices
            if i and parts[i - 1]["group"] != tag
        ]
        if sum(x >= 3 for x in lifts) >= 2:
            # A quiet intro can give the verse a bigger jump than the chorus.
            # Favour the recurring destination over a jump out of a one-off.
            returns = sum(
                i > 0
                and parts[i - 1]["group"] in repeated
                and parts[i - 1]["group"] != tag
                for i in indices
            )
            hooks[tag] = (returns, mean(levels[i] for i in indices))
    hook = max(hooks, key=hooks.get, default=None)
    for i, part in enumerate(parts):
        tag = part["group"]
        if tag == hook:
            part.update(role="副歌", why="相似段落多次返回，至少两次比前段响 3 dB 以上")
        elif tag in repeated:
            count = sum(
                j + 1 < len(parts) and parts[j + 1]["group"] == hook
                for j in repeated[tag]
            )
            if count >= 2:
                part.update(role="主歌", why="同组段落多次引向副歌候选")
            else:
                part.update(role="重复段", why="长度与音高分布随时间的变化相似")
        elif len(groups[tag]) == 1 and repeated:
            if i == 0:
                part.update(role="前奏", why="重复主体前的独立开场")
            elif i == len(parts) - 1:
                part.update(role="尾奏", why="重复主体后的独立收尾")
            elif (
                parts[i - 1]["group"] in repeated and parts[i + 1]["group"] in repeated
            ):
                part.update(role="间奏", why="两段重复材料之间的独立段落，核对歌声")
    return parts
