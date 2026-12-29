"""A source-linked Resolve handoff. No changes to the film or to a running NLE."""

import math
import shutil
import xml.etree.ElementTree as ET
from bisect import bisect_right
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (
    captions,
    config,
    grading,
    joins,
    media,
    motion,
    multicam,
    music,
    resolve,
    still,
    trials,
)
from .core import check, current, digest, ff, probe, read, stamp, state, write
from .edit import plan

HZ = 48000
ROLES = {
    "main": "dialogue.Main",
    "vo": "dialogue.VO",
    "ambience": "effects.Ambience",
    "sfx": "effects.SFX",
    "bgm": "music.BGM",
}


def sample(t):
    return Fraction(round(t * HZ), HZ)


def main_sound(shots, fps):
    """Move each sound boundary once. A J cut advances it, an L cut delays it."""
    start = nominal = 0
    for i, shot in enumerate(shots):
        key, source = joins.sound(shot)
        entry = nominal
        nominal += round(shot["dur"] * fps)
        tr = joins.at(shot)
        shift = {"j": -1, "l": 1, "cut": 0}[tr["sound"]] * tr["audio_seconds"]
        end = sample(nominal / fps + shift)
        yield {
            "role": "main",
            "shot": i + 1,
            "id": key,
            "at": float(start),
            "dur": float(end - start),
            "in": max(0, source + float(start) - entry / fps),
            "db": shot.get("db", 0),
            "fade_in": 0.005 if start != Fraction(entry, fps) else 0,
            "fade_out": 0.005 if shift else 0,
        }
        start = end


def duck_curve(cue, protect):
    """Transfer the render envelope in film time, including partially covered cues."""
    windows = music.duck_windows(protect, cue)
    if not windows or not cue["duck_db"]:
        return []
    attack, release = music.ATTACK, music.RELEASE
    begin, end = cue["at"], cue["at"] + cue["dur"]
    points = {begin, end}
    last = None
    for a, b in sorted(windows):
        points.update((a - attack, a, b, b + release))
        if last is not None and 0 < a - last < attack + release:
            points.add(last + (a - last) * release / (attack + release))
        last = max(last or b, b)
    floor = 10 ** (cue["duck_db"] / 20)
    keys = {}
    for t in sorted(points):
        if begin <= t <= end:
            weight = max(
                min(1, (t - a + attack) / attack, (b + release - t) / release)
                for a, b in windows
            )
            db = cue["db"] + 20 * math.log10(1 - (1 - floor) * max(0, weight))
            keys[round((t - begin) * HZ)] = round(db, 5)
    return list(keys.items())


def fades(param, head, tail):
    for tag, d in (("fadeIn", head), ("fadeOut", tail)):
        if d > 0:
            ET.SubElement(param, tag, type="linear", duration=f"{d}s")


class Tracks:
    def __init__(self, doc, report):
        self.doc = doc
        self.report = report
        self.parents = list(doc.spine)
        self.starts = [Fraction(row["record"][0], doc.fps) for row in report["shots"]]
        self.origin = [Fraction(node.get("start")[:-1]) for node in self.parents]
        self.ends = {}

    def connect(self, kind, at, duration, lane, **attrs):
        # An anchored offset uses its parent's source clock, not the film clock.
        i = bisect_right(self.starts, at) - 1
        check(
            i >= 0
            and duration > 0
            and at + duration <= Fraction(self.report["frames"], self.doc.fps),
            "交接片段超出影片范围",
        )
        offset = self.origin[i] + at - self.starts[i]
        return ET.SubElement(
            self.parents[i],
            kind,
            lane=str(lane),
            offset=f"{offset}s",
            duration=f"{duration}s",
            **attrs,
        )

    def lane(self, role, at, duration, audio=False):
        # Reuse a lane only for disjoint clips of the same role.
        for lane, (name, end) in self.ends.items():
            if name == role and end <= at:
                break
        else:
            n = sum((k < 0) == audio for k in self.ends) + 1
            lane = -n if audio else n
        self.ends[lane] = (role, at + duration)
        return lane

    def audio(self, tl, data, cues, protect):
        tracks = self.report["audio"] = []
        clips = (
            list(main_sound(tl["shots"], self.doc.fps))
            + tl.get("layers", [])
            + [dict(c, role="bgm") for c in cues]
        )
        for c in sorted(clips, key=lambda c: (list(ROLES).index(c["role"]), c["at"])):
            role, key = c["role"], c["id"]
            src = data[key]
            if not src["audio"]:
                continue
            asset = self.doc.asset(key, src)
            at = sample(c["at"])
            d = min(
                sample(c["dur"]), Fraction(self.report["frames"], self.doc.fps) - at
            )
            source = Fraction(asset.origin, asset.rate) + sample(c["in"])
            lane = self.lane(role, at, d, True)
            node = self.connect(
                "asset-clip",
                at,
                d,
                lane,
                name=f"{role} · {Path(src['path']).name}",
                ref=asset.ref,
                start=f"{source}s",
                srcEnable="audio",
                audioRole=ROLES[role],
            )
            gain = ET.SubElement(node, "adjust-volume", amount=f"{c['db']}dB")
            curve = duck_curve(c, protect) if role == "bgm" else []
            if curve or c.get("fade_in") or c.get("fade_out"):
                param = ET.SubElement(
                    gain, "param", name="amount", value=f"{c['db']}dB"
                )
                fades(param, sample(c.get("fade_in", 0)), sample(c.get("fade_out", 0)))
                if curve:
                    keys = ET.SubElement(param, "keyframeAnimation")
                    for tick, db in curve:
                        ET.SubElement(
                            keys,
                            "keyframe",
                            time=f"{source + min(d, Fraction(tick, HZ))}s",
                            value=f"{db}dB",
                            curve="linear",
                        )
            tracks.append(
                dict(c, lane=lane, file=src["path"], gain_keys_samples_db=curve)
            )

    def subtitles(self, p, folder, cfg, cues, duration):
        events, _ = captions.tracks(p, cfg, cues, duration)
        if not captions.write_tracks(folder, cfg, events):
            return
        self.report["caption_styles"] = captions.styles(cfg)
        fps = self.doc.fps
        for role, rows in events.items():
            name = "lyrics" if role == "lyrics_zh" else role
            for a, b, text in rows:
                start = min(round(a * fps), self.report["frames"] - 1)
                at = Fraction(start, fps)
                d = Fraction(max(1, round(b * fps) - start), fps)
                lane = self.lane("caption." + name, at, d)
                node = self.connect(
                    "caption", at, d, lane, name=name, role="iTT." + name, start="0s"
                )
                ET.SubElement(node, "text").text = text

    def cards(self, p, folder, target, cards, w, h):
        if not cards:
            return
        fps = self.doc.fps
        write(folder / "motion.json", read(p / motion.TRACK))
        with motion.frames(
            p, folder, cards, fps, self.report["frames"] / fps, w, h
        ) as job:
            for i, c in enumerate(cards, 1):
                name = f"overlay-{i:03}.mov"
                path = folder / name
                ff(
                    p,
                    "-framerate",
                    fps,
                    "-start_number",
                    c["start"],
                    "-i",
                    folder / job / "%d.png",
                    "-frames:v",
                    c["count"],
                    "-an",
                    "-c:v",
                    "prores_ks",
                    "-profile:v",
                    4,
                    "-pix_fmt",
                    "yuva444p10le",
                    "-alpha_bits",
                    16,
                    "-threads",
                    2,
                    path,
                )
                stream = probe(p, path)["streams"][0]
                check(
                    int(stream["nb_frames"]) == c["count"]
                    and stream["pix_fmt"].startswith("yuva"),
                    "透明包装帧数或 Alpha 通道异常",
                )
                self.visual(
                    target,
                    name,
                    f"overlay{i}",
                    "motion",
                    c["title"],
                    c["start"],
                    c["count"],
                )

    def visual(self, target, name, ref, role, title, start, count):
        fps = self.doc.fps
        at, d = Fraction(start, fps), Fraction(count, fps)
        asset = ET.SubElement(
            self.doc.resources,
            "asset",
            id=ref,
            name=name,
            hasVideo="1",
            start="0s",
            duration=f"{d}s",
            format=self.doc.seq.get("format"),
        )
        ET.SubElement(
            asset,
            "media-rep",
            kind="original-media",
            src=(target / name).resolve().as_uri(),
        )
        lane = self.lane(role, at, d)
        self.connect(
            "asset-clip",
            at,
            d,
            lane,
            name=title,
            ref=ref,
            srcEnable="video",
            start="0s",
        )
        self.report.setdefault("overlays" if role == "motion" else "stills", []).append(
            {
                "file": name,
                "lane": lane,
                "start": start,
                "frames": count,
            }
        )

    def stills(self, p, folder, target, tl, data, cfg):
        """Make a removable, silent insert with the same framing and grade as review."""
        from .render import assemble

        fps = self.doc.fps
        for i, shot in enumerate(tl["shots"], 1):
            if "still_frame" not in shot:
                continue
            item = shot["still_frame"]
            a, b = still.span(item, fps)
            name = f"still-{i:03}.mov"
            with TemporaryDirectory(dir=folder) as temp:
                work = Path(temp)
                origin = assemble(
                    p,
                    work,
                    tl,
                    data,
                    cfg,
                    [],
                    self.report["frames"] / fps,
                    self.report["width"],
                    self.report["height"],
                    True,
                    True,
                    None,
                    (a, b),
                )
                ff(
                    p,
                    "-i",
                    work / "picture.mov",
                    "-an",
                    "-vf",
                    f"trim=start_frame={a - origin}:end_frame={b - origin},settb=1/{fps},setpts=N",
                    "-r",
                    fps,
                    "-c:v",
                    "prores_ks",
                    "-profile:v",
                    2,
                    "-pix_fmt",
                    "yuv422p10le",
                    "-threads",
                    2,
                    folder / name,
                )
            stream = probe(p, folder / name)["streams"][0]
            check(
                int(stream["nb_frames"]) == b - a
                and Fraction(stream["avg_frame_rate"]) == fps
                and abs(float(stream["duration"]) - (b - a) / fps) < 0.0001,
                "静帧交接时长异常",
            )
            if "id" in item:
                media.verify_source(item["id"], data[item["id"]])
            self.visual(target, name, f"still{i}", "still", f"静帧 {i}", a, b - a)

    def cameras(self, p, shots, data, sync):
        # Only explicit sync relationships are evidence. A borrowed sound is not.
        groups = {}
        for shot in shots:
            if "sync" not in shot:
                continue
            a, b = shot["sync"]
            group = groups.setdefault(shot["audio_id"], {})
            key = shot["id"]
            lag = b - a
            check(
                key not in group or abs(group[key][0] - lag) < 1 / self.doc.fps,
                f"{key} 同一机位有多组同步偏移，请先核对同步点",
            )
            group[key] = (lag, 0, data[key]["duration"])
        if sync:
            trial = trials.load_trial(p, "sync", sync)
            check("master" in trial, "旧同步记录没有主声编号，请重新运行 sync preview")
            master = trial["master"]
            angles = {k: r for k, r in trial["results"].items() if "offset" in r}
            multicam.verify(p, {**trial, "angles": angles})
            check(angles, "本次预览没有可靠的同步偏移，请核对后重新预览")
            group = groups.setdefault(master, {})
            for key, r in angles.items():
                check(
                    key not in group
                    or abs(group[key][0] - r["offset"]) < 1 / self.doc.fps,
                    "同步预览与已采用的同步点不一致",
                )
                group[key] = (r["offset"], *r["overlap"])
        fps = self.doc.fps
        extras = self.report["angles"] = []
        for master, group in groups.items():
            if data[master]["kind"] == "video":
                group[master] = (0, 0, data[master]["duration"])
            for i, shot in enumerate(shots):
                key = shot["id"]
                if "sync" in shot and shot["audio_id"] == master:
                    clock = shot["audio_in"]
                elif key in group and "audio_id" not in shot:
                    clock = shot["in"] + group[key][0]
                else:
                    continue
                for cam, (lag, lo, hi) in group.items():
                    if key == cam:
                        continue
                    # Never fill a recording gap by repeating or stretching a frame.
                    start = clock - lag
                    a = max(0, math.ceil((lo - start) * fps - 1e-6))
                    b = min(
                        round(shot["dur"] * fps), math.floor((hi - start) * fps + 1e-6)
                    )
                    if b <= a:
                        continue
                    src = data[cam]
                    asset = self.doc.asset(cam, src)
                    at = self.starts[i] + Fraction(a, fps)
                    d = Fraction(b - a, fps)
                    lane = self.lane("camera." + cam, at, d)
                    t = max(0, start + a / fps)
                    self.connect(
                        "asset-clip",
                        at,
                        d,
                        lane,
                        name="ALT " + cam,
                        ref=asset.ref,
                        srcEnable="video",
                        enabled="0",
                        start=f"{asset.video_time(t)}s",
                    )
                    extras.append(
                        {
                            "shot": i + 1,
                            "id": cam,
                            "master": master,
                            "offset": lag,
                            "lane": lane,
                            "at": float(at),
                            "in": t,
                            "dur": float(d),
                        }
                    )
        if sync:
            check(
                any(x["master"] == trial["master"] for x in extras),
                "同步预览没有可叠加的机位，请核对主声、时间和覆盖范围",
            )

    def transitions(self, shots):
        fps = self.doc.fps
        rows = self.report["shots"]
        lead = 0
        for i, shot in enumerate(shots):
            tr = joins.at(shot)
            effect = tr["effect"]
            before, after = joins.frames(tr, fps)
            row = rows[i]
            a, b = row["record"]
            tail = 0
            if effect == "fade":
                if self.doc.resources.find("effect[@id='dissolve']") is None:
                    ET.SubElement(
                        self.doc.resources,
                        "effect",
                        id="dissolve",
                        name="Cross Dissolve",
                        uid="FFCrossDissolve",
                    )
                node = ET.Element(
                    "transition",
                    name="Cross Dissolve",
                    offset=resolve.seconds(b - before, fps),
                    duration=resolve.seconds(before + after, fps),
                )
                ET.SubElement(
                    node, "filter-video", ref="dissolve", name="Cross Dissolve"
                )
                # A transition overlaps both clips; expand into the original handles.
                self.doc.spine.insert(
                    list(self.doc.spine).index(self.parents[i]) + 1, node
                )
                tail = after
                row["checks"].append(f"叠化 {before + after} 帧")
            elif effect not in ("cut", "black"):
                label = f"重建{joins.EFFECTS[effect]} {before + after} 帧"
                row["checks"].append(label)
                ET.SubElement(
                    self.parents[i],
                    "marker",
                    start=f"{self.origin[i] + Fraction(b - a - before, fps)}s",
                    duration=resolve.seconds(before, fps),
                    value=label,
                )
            previous = joins.at(shots[i - 1] if i else None)
            dip = sample(shot.get("fade_black", 0))
            fade_in = (
                Fraction(joins.frames(previous, fps)[1], fps)
                if previous["effect"] == "black"
                else dip
            )
            fade_out = Fraction(before, fps) if effect == "black" else dip
            clip = self.parents[i]
            if fade_in or fade_out:
                blend = ET.Element("adjust-blend")
                fades(
                    ET.SubElement(blend, "param", name="amount", value="1"),
                    fade_in,
                    fade_out,
                )
                clip.insert(1, blend)
                row["checks"].append("核对淡黑")
            row["extended"] = [a - lead, b + tail]
            clip.set("offset", resolve.seconds(a - lead, fps))
            clip.set("duration", resolve.seconds(b - a + lead + tail, fps))
            source = self.origin[i] - Fraction(lead, fps)
            check(source >= 0, "叠化余量取整后不足，请逐帧核对切点")
            clip.set("start", f"{source}s")
            lead = before if effect == "fade" else 0


def color_files(folder, report):
    files = {}
    for row in report["shots"]:
        layers = row["luts"]
        if len(layers) == 2:
            row["combined"] = grading.cube(folder / "LUTs", row["source"]["color"])
        for name in [*layers.values(), row.get("combined")]:
            if name and name not in files:
                files[name] = digest(folder / "LUTs" / name)
    if files:
        report["lut_files"] = files
        shutil.copyfile(
            Path(__file__).with_name("resolve_luts.py"), folder / "resolve_luts.py"
        )


def guide(report):
    lines = [
        "# 达芬奇精剪交接",
        "声画版已确认。" if report["reviewed"] else "**草案**　声画版待确认。",
        f"新建 {report['fps']} fps、{report['width']} × {report['height']} 工程，连接原片盘。导入 timeline.fcpxml，保留时间线名称。总长 {report['frames']} 帧。先备份工程，核对画面、波形、同步和音量。",
        "主画面引用原片。ALT 是默认停用的同步备选机位，先确认导入后没有遮住主画面。字幕丢失时用同目录各类 SRT 补导，样式参考 captions.ass。透明包装按段导出，可独立移动，改字请回 motion.json。",
        "音轨带原始入点和增益。交叉处分别调节重叠的两条音轨。请复听淡入淡出、对白避让及主声 J/L 接点。总线限幅需重建。导入器可能忽略轨名、字幕或关键帧，原参数见 handoff.json。",
        "## 轨道索引",
        "按交接文件的层次列出，导入后的轨号和分组以 Resolve 为准。",
        *(f"- {lane} · {role}" for lane, role in report["lanes"].items()),
    ]
    if report.get("stills"):
        lines.append(
            "still 轨单独交接无声静帧，已含构图和调色。停用可回看原镜，勿重复套 LUT。取帧时间或照片 ID 见 handoff.json 对应镜头的 source.still_frame。"
        )
    if report.get("lut_files"):
        lines.extend(
            [
                "## 自动关联调色",
                "先核实输入色域与数据范围。只在新导入、未改动的本地调色版本上操作。将本包 LUTs 加入 Resolve 可用 LUT 路径，刷新后打开该时间线。在交接目录运行 python resolve_luts.py 预检，核对后加 --apply。按镜号建立新本地版本，优先使用两个现有串行节点，只有一个节点时加载合并 LUT。基础 grade 参照表格手调。不可用时请按表手动加载。",
            ]
        )
    return (
        "\n\n".join(
            lines
            + [
                "## 逐镜核对",
                "时间线帧从零开始，出点不含。短转场和标记请对照审片版复查。",
                "\n".join(resolve.shot_table(report)),
            ]
        )
        + "\n"
    )


def deliver(p, uhd=False, sync=None):
    cfg = config.project(p)
    s = state(p)
    stage = current(p, s)
    check(stage in ("screen", "final"), "请先确认当前原声粗剪 rough，再交接完整声画")
    snapshot = trials.screen_context(p)
    tl, data, total, cues, protect = plan(p, True, cfg)
    fps = tl["fps"]
    w, h = config.size(cfg, uhd=uhd)
    target = p / "renders" / (stamp() + "-edit")
    with TemporaryDirectory(dir=p / "renders") as temp:
        folder = Path(temp) / target.name
        folder.mkdir()
        doc = resolve.Timeline(p, target.name, fps, w, h, editable=True)
        report = resolve.picture(doc, folder, tl, data, cfg)
        report.update(
            timeline=target.name,
            width=w,
            height=h,
            protect=protect,
            reviewed=stage == "final",
        )
        tracks = Tracks(doc, report)
        tracks.audio(tl, data, cues, protect)
        tracks.cameras(p, tl["shots"], data, sync)
        tracks.stills(p, folder, target, tl, data, cfg)
        tracks.cards(p, folder, target, motion.active(p, fps, total), w, h)
        tracks.subtitles(p, folder, cfg, cues, total)
        tracks.transitions(tl["shots"])
        report["lanes"] = {
            "V1": "picture",
            **{
                ("A" + str(-n) if n < 0 else "V" + str(n + 1)): role
                for n, (role, _) in tracks.ends.items()
            },
        }
        color_files(folder, report)
        doc.save(folder, report, guide(report))
        check(
            state(p) == s
            and current(p, s) == stage
            and snapshot == trials.screen_context(p)
            and cfg == config.project(p),
            "交接期间审片输入已改变，请核对工程后重试",
        )
        for key in doc.assets:
            media.verify_source(key, data[key])
        folder.rename(target)
    return {
        "timeline": (target / "timeline.fcpxml").relative_to(p).as_posix(),
        "guide": (target / "README.md").relative_to(p).as_posix(),
        "reviewed": report["reviewed"],
    }
