"""Conservative, opt-in protection for equal-length revisions of a local cut."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from . import captions, joins
from .core import check, data_hash, digest, ff, read, stamp, write

TRACKS = ("picture", "audio", "subs")


def options(commands, render):
    render.add_argument("--against", help="以同阶段旧版本为基准，检查通过才登记新版")
    compare = commands.add_parser("compare", help="核对两次实际渲染的差异")
    compare.add_argument("before")
    compare.add_argument("after")
    for cmd in (render, compare):
        cmd.add_argument(
            "--allow", type=int, nargs="+", help="只允许这些镜头修改，从 1 开始"
        )
        cmd.add_argument("--lock", choices=TRACKS, nargs="+", help="全片锁定指定轨道")


def titles(folder):
    return {f.name: digest(f) for ext in ("*.srt", "*.ass") for f in folder.glob(ext)}


def capture(p, tl, cfg, cues, cards, total, spec, stage):
    """Describe effective inputs per shot, not the explanation or the editing history."""
    fps = tl["fps"]
    events = captions.tracks(p, cfg, cues, total)[0] if stage != "rough" else {}
    styles = captions.styles(cfg) if events else {}
    sources = [*tl.get("layers", []), *cues]
    shots = []
    first = 0
    for shot in tl["shots"]:
        last = first + round(shot["dur"] * fps)
        a, b = first / fps, last / fps
        join = joins.at(shot)
        title = [
            c for c in cards if c["start"] < last and c["start"] + c["count"] > first
        ]
        image = [
            shot["id"],
            float(shot["in"]),
            shot.get("framing", cfg["framing"]),
            shot.get("grade"),
            shot.get("color"),
            float(shot.get("fade_black", 0)),
            join["effect"],
            float(join["seconds"]),
            title,
        ]
        if "still_frame" in shot:
            image.append({k: v for k, v in shot["still_frame"].items() if k != "why"})
        # One whole source second may come from JSON (1) or a resolved sync point (1.0).
        sound_id, sound_in = joins.sound(shot)
        audio = [
            sound_id,
            float(sound_in),
            float(shot.get("db", 0)),
            join["sound"],
            float(join["audio_seconds"]),
            [s for s in sources if s["at"] < b and s["at"] + s["dur"] > a],
            [(x, y) for x, y in tl.get("protect", []) if x < b and y > a],
        ]
        subs = [
            (role, styles[role], x, y, text)
            for role, rows in events.items()
            for x, y, text in rows
            if x < b and y > a
        ]
        shots.append(
            {
                "id": shot["id"],
                "in": shot["in"],
                "end": last,
                "picture": data_hash(image),
                "audio": data_hash(audio),
                "subs": data_hash(subs),
            }
        )
        first = last
    return {"stage": stage, "spec": spec, "fps": fps, "shots": shots}


def verify(folder, record):
    rev = record.get("revision")
    check(rev, "该版本没有返修记录，请先用当前版本重新渲染基准样片")
    check(
        rev["version"] == folder.name and data_hash(rev) == record["revision_hash"],
        "返修记录已改变或不属于这个版本",
    )
    check(
        "file" in record
        and rev["audition"] == ("audition" in record)
        and folder.name.endswith("-" + rev["stage"]),
        "返修清单缺少输出或版本不符",
    )
    for key in ("file", "audition"):
        if key not in record:
            continue
        path = record[key]
        filename = "film.mp4" if key == "file" else "audition.mp4"
        check(
            path.replace("\\", "/") == f"renders/{folder.name}/{filename}",
            "清单与版本不符",
        )
        movie = folder / filename
        expected = record["files"].get(filename if rev["stage"] == "final" else path)
        check(
            movie.is_file() and digest(movie) == expected,
            f"{folder.name} 的 {filename} 已改变或缺失",
        )
    check(rev["titles"] == titles(folder), "字幕附件已改变或缺失")
    return rev


def load(p, version):
    check(
        re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{6}-(rough|screen|final)", version),
        "请填写 renders 下的完整版本编号",
    )
    folder = p / "renders" / version
    check(folder.resolve().parent == (p / "renders").resolve(), "版本不在本片中")
    record = read(folder / "manifest.json")
    return verify(folder, record)


def differences(old, new, allow):
    check(
        all(old[k] == new[k] for k in ("stage", "spec", "fps")),
        "请对比同阶段、相同画幅规格和帧率的两版",
    )
    check(
        [s["end"] for s in old["shots"]] == [s["end"] for s in new["shots"]],
        "镜头数量或切点变化，请按结构重剪处理，不能按原镜号局部返修",
    )
    check(all(1 <= i <= len(old["shots"]) for i in allow), "允许改动的镜头编号越界")
    return {
        k: [
            i
            for i, (a, b) in enumerate(zip(old["shots"], new["shots"]), 1)
            if a[k] != b[k]
        ]
        for k in TRACKS
    }


def violations(changes, allow, lock):
    errors = []
    for name, indices in changes.items():
        if indices and name in lock:
            errors.append(f"{name} 已锁定，镜头 {indices[:8]} 发生变化")
        outside = sorted(set(indices) - set(allow))
        if allow and outside:
            errors.append(f"{name} 在许可范围外改变了镜头 {outside[:8]}")
    return errors


def preflight(p, against, new, allow, lock):
    if against is None:
        check(not (allow or lock), "返修保护需要 --against 旧版本编号")
        return
    check(allow or lock, "请用 --allow 指定镜号或用 --lock 指定锁定轨道")
    old = load(p, against)
    errors = violations(differences(old, new, allow), allow, lock)
    check(not errors, "返修预检未通过，" + "，".join(errors))


def frame_hashes(p, movie, fps, out):
    # Decode at native precision. Split PCM at the same 48 kHz boundaries as a cut.
    ff(
        p,
        "-copyts",
        "-i",
        movie,
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-map",
        "0:s?",
        "-c:v",
        "rawvideo",
        "-threads:v",
        1,
        "-vsync",
        0,
        "-c:a",
        "pcm_s32le",
        "-af",
        f"asetnsamples=n={48000 // fps}:p=0",
        "-c:s",
        "copy",
        "-f",
        "framehash",
        "-hash",
        "sha256",
        out,
    )
    rows = [[], [], []]
    with out.open(encoding="utf8") as f:
        for line in f:
            if not line.startswith("#"):
                rows[min(2, int(line.split(",", 1)[0]))].append(line.strip())
    check(rows[0] and rows[1], "无法核对成片声画")
    return rows


def ranges(a, b):
    """Half-open frame intervals, including extra samples in the final AAC packet."""
    result = []
    for i in range(max(len(a), len(b))):
        if i < len(a) and i < len(b) and a[i] == b[i]:
            continue
        if not result or result[-1][1] != i:
            result.append([i, i + 1])
        else:
            result[-1][1] += 1
    return result


def compare(p, before, after, allow=(), lock=(), *, candidate=None):
    old = load(p, before)
    new = candidate if candidate is not None else load(p, after)
    plan = differences(old, new, allow)
    changes = {k: set(plan[k]) for k in TRACKS}
    details = {}
    folder = p / "cache/compare" / stamp()
    folder.mkdir(parents=True)
    ends = [s["end"] for s in new["shots"]]

    def changed_output(track):
        changes[track].update(range(1, len(ends) + 1))

    for name in ("film.mp4", "audition.mp4"):
        files = [p / "renders" / v / name for v in (before, after)]
        if name == "audition.mp4":
            if not old["audition"] and not new["audition"]:
                continue
            if old["audition"] != new["audition"]:
                changed_output("audio")
                details[name] = "配乐试听版增减"
                continue
        with TemporaryDirectory(dir=folder) as temp:
            a, b = [
                frame_hashes(p, f, new["fps"], Path(temp) / f"{i}.txt")
                for i, f in enumerate(files)
            ]
        check(len(a[0]) == len(b[0]) == ends[-1], "解码帧数与版本不符")
        for i, track in enumerate(("picture", "audio")):
            spans = ranges(a[i], b[i])
            if spans:
                details[f"{name} {track}"] = spans
            cursor = 0
            for j, end in enumerate(ends, 1):
                if any(lo < end and hi > cursor for lo, hi in spans):
                    changes[track].add(j)
                cursor = end
            if spans and spans[-1][1] > ends[-1]:
                changes[track].add(len(ends))
        if a[2] != b[2]:
            details[f"{name} subs"] = "内嵌字幕变化"
            if not plan["subs"]:
                changed_output("subs")
    if old["titles"] != new["titles"]:
        details["titles"] = "字幕附件变化"
        if not plan["subs"]:
            changed_output("subs")
    changes = {k: sorted(v) for k, v in changes.items()}
    errors = violations(changes, allow, lock)
    report = folder / "diff.json"
    write(
        report,
        {
            "before": before,
            "after": after,
            "fps": new["fps"],
            "plan": plan,
            "decoded": details,
            "changed": changes,
            "allow": allow,
            "lock": lock,
            "errors": errors,
        },
    )
    path = report.relative_to(p).as_posix()
    check(not errors, "返修保护未通过，" + "，".join(errors) + f"。详见 {path}")
    return {"changed": changes, "report": path}
