"""Timecoded questions for the editor. Never change a cut or score its quality."""

from bisect import bisect_right
from itertools import groupby, pairwise

from . import joins, scenes
from .music_transition import conflicts


def runs(values, minimum):
    """Return inclusive indices for adjacent, nonempty repetitions."""
    first = 0
    for value, items in groupby(values):
        size = sum(1 for _ in items)
        if value and size >= minimum:
            yield first, first + size - 1, value
        first += size


def timing(shots, fps):
    # Compare against the run's first shot so a gradual acceleration can escape.
    group = None
    for shot in shots:
        n = round(shot["dur"] * fps)
        if group is None or abs(group - n) > max(1, group * 0.05):
            group = n
        yield group


def listen(left, right, data, t, speech):
    """Source handles are evidence to listen to, not permission to replace sound."""
    if not conflicts(t - 0.12, t + 0.12, speech):
        key, start = joins.sound(left)
        if (
            left.get("db", 0) > -96
            and data[key]["audio"]
            and data[key]["duration"] - start - left["dur"] >= 0.02
        ):
            return "前镜出点后还有原声，让尾音留到下镜会怎样？"
        key, start = joins.sound(right)
        if right.get("db", 0) > -96 and data[key]["audio"] and start >= 0.02:
            return "下镜入点前还有原声，能否先听见下一个空间？"
    return "听空间有没有被切碎，动作是否需要在这一镜结束？"


def picture(tl, data, cuts, speech=()):
    """Describe what the timeline actually does, including off-camera sound."""
    shots, fps = tl["shots"], tl["fps"]
    labels, changes, effects = [], [], []
    for t, (left, right) in zip(cuts, pairwise(shots)):
        recipe = joins.at(left)
        effect, sound = recipe["effect"], recipe["sound"]
        dip = left.get("fade_black") or right.get("fade_black")
        visual = "镜头淡黑" if dip else joins.EFFECTS[effect]
        effects.append(visual if dip or effect != "cut" else None)
        has_a, has_b = (
            data[joins.sound(s)[0]]["audio"] and s.get("db", 0) > -96
            for s in (left, right)
        )
        continuous = has_a and has_b and joins.continuous(left, right)
        if sound != "cut":
            audio = f"{joins.SOUNDS[sound]} {recipe['audio_seconds']:g} 秒"
        elif not (has_a or has_b):
            audio = "无主声"
        elif continuous:
            audio = "主声源连续"
        else:
            audio = (
                "主声换段" if has_a and has_b else ("主声进入" if has_b else "主声结束")
            )
        bed = any(
            c["role"] == "ambience"
            and c["db"] > -96
            and c["at"] < t < c["at"] + c["dur"]
            for c in tl.get("layers", [])
        )
        changes.append(
            not effects[-1]
            and sound == "cut"
            and (has_a or has_b)
            and not continuous
            and not bed
        )
        labels.append(f"{visual} · {audio}" + (" · 环境声跨切" if bed else ""))

    groups = {}

    def mark(a, b, fact, question):
        groups.setdefault((a, b), []).append((fact, question))

    for a, b, _ in runs(timing(shots, fps), 4):
        durations = [round(s["dur"] * fps) for s in shots[a : b + 1]]
        if not all(x > y for x, y in pairwise(durations)) and not all(
            x < y for x, y in pairwise(durations)
        ):
            mark(a, b, "时长接近", "等距在积累期待，还是截断了反应？")
    reasons = ["".join(s["why"].split()) for s in shots]
    for a, b, _ in runs(reasons, 3):
        mark(a, b, "理由重复", "抽掉中间一镜，观众少知道了什么？")
    copied = [set(r.split("、")) <= scenes.PICK_LABELS for r in reasons]
    for a, b, _ in runs(copied, 2):
        mark(a, b, "沿用分镜推荐理由", "推荐区间外还有起势或余音吗？")
    for a, b, _ in runs(changes, 3):
        mark(
            a,
            b + 1,
            "连续声画同切",
            listen(shots[a], shots[a + 1], data, cuts[a], speech),
        )
    for a, b, effect in runs(effects, 3):
        mark(a, b + 1, f"连续{effect}", "去掉中间一次，时间或空间关系还清楚吗？")
    return labels, [
        {
            "at": cuts[a],
            "note": f"第 {a + 1}–{b + 1} 镜 · "
            + "、".join(f for f, _ in lines)
            + "。"
            + lines[-1][1],
        }
        for (a, b), lines in sorted(groups.items())
    ]


def room(left, right, data, delta):
    """Check raw picture and master handles. Preview still checks effect collisions."""
    if min(left["dur"] + delta, right["dur"] - delta) < 0.04 - 1e-7:
        return False
    if delta < 0:
        return min(right["in"], joins.sound(right)[1]) + delta >= -1e-7
    key, start = joins.sound(left)
    return (
        min(data[left["id"]]["duration"] - left["in"], data[key]["duration"] - start)
        >= left["dur"] + delta - 1e-7
    )


def music(cue, info, cuts, beats, fps, speech):
    """Map reliable song events into the film. A held shot is also a choice."""
    start, stop = cue["in"], cue["in"] + cue["dur"]
    offset = cue["at"] - start
    on_beat = {round((offset + t) * fps) for t in beats}
    for a, b, _ in runs(
        (cue["at"] < t < stop + offset and round(t * fps) in on_beat for t in cuts), 4
    ):
        yield {
            "at": cuts[a],
            "music": True,
            "note": f"连续 {b - a + 1} 刀落在拍点帧。齐切在积蓄力量，还是让人预知了下一刀？",
        }

    events = {
        row["in"]: row["energy"]
        for row in info.get("sections", [])
        if row.get("energy") in ("抬升", "回落")
    }
    for part in info.get("form", []):
        if part["role"] == "副歌":
            events.setdefault(part["in"], "副歌候选")
    for t, name in sorted(events.items()):
        if not start < t < stop:
            continue
        at = round(t + offset, 9)
        index = bisect_right(cuts, at)
        near = [x for x in cuts[max(0, index - 1) : index + 1] if abs(x - at) <= 0.12]
        if conflicts(at - 0.12, at + 0.12, speech):
            text = "先听完对白或保护声，比较撤歌。"
        elif near:
            text = "附近有切点。画面跟着变，还是让观众先听见变化？"
        else:
            text = f"第 {index + 1} 镜内。保持画面，让声音先转折，能否留出反应的时间？"
        yield {"at": at, "music": True, "note": f"曲中{name} · {text}"}
