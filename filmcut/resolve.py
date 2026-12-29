"""A picture-only conform with source timecode and independently removable LUTs."""

import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from . import config, grading
from .core import check, probe, stamp, write


def seconds(frames, rate):
    t = Fraction(frames, rate)
    return f"{t}s"


def timecode(text, rate):
    m = re.fullmatch(r"(\d\d):(\d\d):(\d\d)([:;])(\d{2,3})", text)
    check(m, f"不支持的源时码 {text}，请核实相机时码")
    h, minute, s, sep, f = m.groups()
    minutes = int(h) * 60 + int(minute)
    nominal = round(rate)
    check(
        int(minute) < 60 and int(s) < 60 and int(f) < nominal,
        "源时码超过帧率或时间范围",
    )
    frames = (minutes * 60 + int(s)) * nominal + int(f)
    if sep == ";":
        check(
            rate in (Fraction(30000, 1001), Fraction(60000, 1001)),
            "源时码的丢帧标记与帧率不符",
        )
        drop = nominal // 15
        check(minutes % 10 == 0 or int(s) or int(f) >= drop, "无效的丢帧时码")
        frames -= drop * (minutes - minutes // 10)
    return frames


def source_clock(info):
    video = next(
        s
        for s in info["streams"]
        if s["codec_type"] == "video"
        and not s.get("disposition", {}).get("attached_pic")
    )
    try:
        rate = Fraction(video["r_frame_rate"])
        avg = Fraction(video["avg_frame_rate"])
    except (ZeroDivisionError, ValueError):
        raise ValueError("无法确认原片帧率，请先检查原片") from None
    check(0 < rate <= 1000, "请先核实原片帧率")
    tc = next(
        (
            s["tags"]["timecode"]
            for s in (video, info["format"], *info["streams"])
            if s.get("tags", {}).get("timecode")
        ),
        None,
    )
    return rate, tc, timecode(tc, rate) if tc else 0, rate != avg


def export(p, tl, data, cfg, uhd):
    folder = p / "renders" / (stamp() + "-resolve")
    folder.mkdir(parents=True)
    fps = tl["fps"]
    w, h = config.size(cfg, uhd=uhd)
    root = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(root, "resources")
    formats = {}

    def fmt(width, height, rate):
        key = (width, height, rate)
        if key not in formats:
            rid = formats[key] = f"f{len(formats) + 1}"
            ET.SubElement(
                resources,
                "format",
                id=rid,
                width=str(width),
                height=str(height),
                frameDuration=seconds(1, rate),
            )
        return formats[key]

    project = ET.SubElement(
        ET.SubElement(ET.SubElement(root, "library"), "event", name="Film Cut"),
        "project",
        name=folder.name,
    )
    seq = ET.SubElement(
        project, "sequence", format=fmt(w, h, fps), tcStart="0s", tcFormat="NDF"
    )
    spine = ET.SubElement(seq, "spine")
    guide = [
        "# 在 DaVinci Resolve 里逐镜调色",
        f"新建 {fps} fps、{w} × {h} 工程。连接原片盘，从文件菜单导入 timeline.fcpxml 时间线。换盘后可在媒体池重新链接。按下表核对源入点、首尾帧与构图，确认后保存工程。",
        "只交接画面硬切。原片、混音和特效都没有烘焙到交接文件里。请对照审片版重建黑场、转场、字幕与包装。完整原始参数见 handoff.json。表中时间线按帧计，从 0 开始，出点不含。",
        "核实每台相机的输入色彩空间、数据范围与旋转。先处理 Log / HDR 输入。使用本片 SDR 配色时，在 Resolve 色彩管理设置里打开 LUT 目录，复制 LUTs 下的文件并刷新。使用本地调色版本，先按 grade 核对基础调整，再在 Rec.709 显示域用两个串行节点依次加载校色、风格 LUT。空项跳过。可单独旁路或调节点强度。请对照原审片核色，分层插值可能略有差异。",
        "|镜号|时间线帧|素材 ID / 源入秒|校色|风格|复核|",
        "|---|---|---|---|---|---|",
    ]
    assets, rows = {}, []
    offset = 0
    for n, shot in enumerate(tl["shots"], 1):
        key = shot["id"]
        src = data[key]
        path = Path(src["path"])
        if key not in assets:
            rate, tc, origin, variable = source_clock(probe(p, path))
            rid = f"a{len(assets) + 1}"
            assets[key] = rid, rate, tc, origin, variable
            asset = ET.SubElement(
                resources,
                "asset",
                id=rid,
                name=path.name,
                start=seconds(origin, rate),
                duration=seconds(round(src["duration"] * rate), rate),
                hasVideo="1",
                format=fmt(src["width"], src["height"], rate),
            )
            ET.SubElement(
                asset, "media-rep", kind="original-media", src=path.resolve().as_uri()
            )
        rid, rate, tc, origin, variable = assets[key]
        count = round(shot["dur"] * fps)
        first = round(Fraction(str(shot["in"])) * rate)
        clip = ET.SubElement(
            spine,
            "asset-clip",
            ref=rid,
            name=f"{n:03} {key}",
            offset=seconds(offset, fps),
            start=seconds(origin + first, rate),
            duration=seconds(count, fps),
            srcEnable="video",
        )
        framing = shot.get("framing", cfg["framing"])
        ET.SubElement(
            clip, "adjust-conform", type="fill" if framing == "crop" else "fit"
        )
        luts = {}
        if "color" in shot:
            for layer in ("match", "look"):
                transform = shot["color"][layer]
                if transform != grading.NEUTRAL:
                    value = {
                        "version": 1,
                        "match": grading.NEUTRAL,
                        "look": grading.NEUTRAL,
                        layer: transform,
                    }
                    luts[layer] = grading.cube(folder / "LUTs", value)
        notes = [src.get("transfer") or "输入标签待核"]
        if variable:
            notes.append("疑似可变帧率，逐帧核对")
        if rate != fps or first != Fraction(str(shot["in"])) * rate:
            notes.append("源帧取整")
        if src.get("rotation"):
            notes.append("旋转")
        if shot.get("grade"):
            notes.append("手动还原 grade")
        if shot.get("transition") or shot.get("fade_black"):
            notes.append("重建转场或黑场")
        rows.append(
            {
                "number": n,
                "record": [offset, offset + count],
                "source": {
                    k: v
                    for k, v in shot.items()
                    if k != "audio_in" or "sync" not in shot
                },
                "source_frame": first,
                "timecode": tc,
                "fps": str(rate),
                "file": str(path),
                "framing": framing,
                "luts": luts,
                "checks": notes,
                "color_tags": {
                    k: src.get(k) for k in ("primaries", "transfer", "space", "range")
                },
            }
        )
        guide.append(
            f"|{n}|{offset}–{offset + count}|{key} / {shot['in']}|{luts.get('match', '—')}|{luts.get('look', '—')}|{'、'.join(notes)}|"
        )
        offset += count
    seq.set("duration", seconds(offset, fps))
    ET.indent(root)
    xml = ET.tostring(root, encoding="unicode")
    ET.fromstring(xml)
    write(
        folder / "timeline.fcpxml",
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + xml,
    )
    write(folder / "handoff.json", {"fps": fps, "frames": offset, "shots": rows})
    write(
        folder / "README.md",
        "\n\n".join(guide[:4]) + "\n\n" + "\n".join(guide[4:]) + "\n",
    )
    return {
        "timeline": (folder / "timeline.fcpxml").relative_to(p).as_posix(),
        "guide": (folder / "README.md").relative_to(p).as_posix(),
        "shots": len(rows),
    }
