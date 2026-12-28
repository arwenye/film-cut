"""Optional Remotion overlays. Time is always relative to the edited film."""

import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from . import captions, config
from .core import check, data_hash, digest, num, run, write

ENGINE = Path(__file__).resolve().parents[1] / "motion"
TRACK = "edit/motion.json"
ANCHORS = {"title": 5, "chapter": 5, "person": 1, "place": 7, "stat": 4, "credits": 5}
STYLE = {"theme", "accent", "font", "scale", "color", "speed"}
# Largest photo window (x, y, width, height) on landscape and upright paper.
LAYOUTS = {
    "minimal": ((0.23, 0.27, 0.32, 0.46), (0.20, 0.23, 0.60, 0.34)),
    "line": ((0.12, 0.22, 0.46, 0.56), (0.13, 0.16, 0.74, 0.43)),
    "travel": ((0.065, 0.10, 0.53, 0.80), (0.07, 0.08, 0.86, 0.53)),
    "stamp": ((0, 0, 0.60, 1), (0, 0, 1, 0.63)),
    "abstract": ((0.05, 0.09, 0.52, 0.82), (0.07, 0.07, 0.86, 0.50)),
    "tear": ((0, 0, 0.61, 1), (0, 0, 1, 0.63)),
}


def window(layout, w, h, aspect=None):
    """Keep a whole photo inside the aperture. Moving footage stays in place."""
    x, y, a, b = LAYOUTS[layout][w <= h]
    x, y, a, b = x * w, y * h, a * w, b * h
    if aspect:
        rw, rh = min(a, b * aspect), min(b, a / aspect)
        x, y = x + (a - rw) / 2, y + (b - rh) / 2
        a, b = rw, rh
    return [round(v / 2) * 2 for v in (x, y, a, b)]


def version():
    return data_hash(
        [digest(Path(__file__))]
        + [
            digest(ENGINE / name)
            for name in ("cards.jsx", "zine.jsx", "render.mjs", "package-lock.json")
        ]
    )


def style(obj):
    theme = obj.get("theme", "poem")
    check(theme in ("poem", "journal"), "包装主题请选择 poem 或 journal")
    accent = obj.get("accent", "#FFD299" if theme == "poem" else "#98DDCF")
    ink = obj.get("color", "#FFFBEF")
    font = obj.get("font", "")
    check(
        all(
            isinstance(x, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", x)
            for x in (accent, ink)
        ),
        "包装颜色请用 #RRGGBB",
    )
    check(
        isinstance(font, str) and re.fullmatch(r"[\w .-]{0,64}", font),
        "请填写本机字体名称",
    )
    return {
        "theme": theme,
        "accent": accent,
        "font": font,
        "color": ink,
        "speed": num(obj.get("speed", 1), 0.5, 2),
        "scale": num(obj.get("scale", 1), 0.7, 1.25),
    }


def normalize(spec, fps, total, *, poster=False):
    check(
        isinstance(spec, dict)
        and set(spec) <= STYLE | {"cards"}
        and isinstance(spec.get("cards"), list),
        "包装文件需要 cards 列表，请核对 docs/motion.md",
    )
    defaults = {k: v for k, v in spec.items() if k in STYLE}
    style(defaults)
    cards = []
    end = 0
    for i, c in enumerate(spec["cards"], 1):
        desc = f"包装第 {i} 项"
        if poster:
            check(isinstance(c, dict) and "layout" in c, desc + " 需要纸刊版式 layout")
            c = {"kind": "title", **c, "at": i - 1, "dur": 1}
        check(
            isinstance(c, dict)
            and isinstance(c.get("kind"), str)
            and c["kind"] in ANCHORS,
            desc + " 类型需为 " + "/".join(ANCHORS),
        )
        kind = c["kind"]
        allowed = STYLE | {"kind", "title", "label", "sub", "position", "at", "dur"}
        fields = {}
        colors = {}
        if "layout" in c:
            check(
                kind in ("title", "chapter", "place"),
                desc + " 纸刊只用于片名、章节或地点",
            )
            check(
                isinstance(c["layout"], str) and c["layout"] in LAYOUTS,
                desc + " 版式请选择 " + "/".join(LAYOUTS),
            )
            check(
                "position" not in c, desc + " 纸刊版式已固定图文位置，请移除 position"
            )
            allowed.add("layout")
            fields["layout"] = c["layout"]
            colors = {"color": "#232820", "accent": "#C34025"}
        if kind == "stat":
            allowed |= {"value", "unit"}
            v = num(c["value"], -9999999, 9999999)
            check(v == round(v, 1), desc + " 数字最多一位小数，不自动改值")
            fields["value"] = v
        check(set(c) <= allowed, desc + " 存在未知字段，请核对 docs/motion.md")
        anchor = (
            captions.POSITIONS.get(str(c["position"]))
            if "position" in c
            else ANCHORS[kind]
        )
        check(anchor, desc + " 请选用字幕支持的位置")
        for key, limit in (("title", 28), ("label", 36), ("sub", 48), ("unit", 8)):
            value = c.get(key, "")
            check(
                isinstance(value, str)
                and value.isprintable()
                and len(value) <= limit
                and (key != "title" or value.strip()),
                f"{desc} {key} 需要单行文字，最多 {limit} 字，主标题必填",
            )
            fields[key] = value.strip()
        start = round(num(c["at"]) * fps)
        count = round(num(c["dur"], 1, 30) * fps)
        check(start >= end, desc + " 时间倒序或重叠，请按出现顺序分开")
        end = start + count
        check(end <= round(total * fps), desc + " 超出成片时长")
        cards.append(
            dict(
                kind=kind,
                anchor=anchor,
                start=start,
                count=count,
                **fields,
                **style({**colors, **defaults, **c}),
            )
        )
    return cards


def active(p, fps, total):
    path = p / TRACK
    return normalize(config.load(path), fps, total) if path.exists() else []


def warnings(cards, fps, events, cfg):
    layout = captions.styles(cfg)
    for c in cards:
        a, b = c["start"] / fps, (c["start"] + c["count"]) / fps
        label = f"包装 {a:.3f}–{b:.3f} 秒 · {c['title']}"
        yield label
        if "layout" in c:
            yield label + " 纸面会遮住取景窗外的画面，请核对人物、动作和字幕对比度"
        if len(c["title"] + c["sub"]) > 8 * (b - a):
            yield label + " 阅读时间偏短"
        for role, rows in events.items():
            pos = captions.POSITIONS[layout[role]["position"]]
            if ("layout" in c or (pos - 1) // 3 == (c["anchor"] - 1) // 3) and any(
                x < b and y > a for x, y, _ in rows
            ):
                yield label + f" 与 {role} 同时出现，检查遮挡"


@contextmanager
def frames(p, folder, cards, fps, duration, width, height):
    """Prepare sparse film-clock PNGs in a private, disposable render directory."""
    if not cards:
        yield None
        return
    check(
        shutil.which("node") and (ENGINE / "node_modules/@remotion/renderer").is_dir(),
        "动态包装需要 Node.js 22+ 和 Remotion。在仓库根运行 npm ci --prefix motion，详见 docs/motion.md",
    )
    with TemporaryDirectory(dir=folder) as temp:
        job = Path(temp).resolve()
        prepared = [
            {**c, "window": window(c["layout"], width, height)}
            if "layout" in c and "window" not in c
            else c
            for c in cards
        ]
        write(
            job / "job.json",
            {
                "cards": prepared,
                "fps": fps,
                "frames": round(duration * fps),
                "width": width,
                "height": height,
            },
        )
        run(
            p,
            ["node", "render.mjs", job, (p / "logs/render.jsonl").resolve()],
            cwd=ENGINE,
        )
        check(
            all(
                (job / f"{i}.png").is_file()
                for c in cards
                for i in range(c["start"], c["start"] + c["count"])
            ),
            "包装帧缺失，请核对 Remotion 版本与磁盘空间",
        )
        yield job.name


def layers(cards, start, count):
    """Visible spans as (film frame, shot frame, duration in frames)."""
    for c in cards:
        a = max(c["start"], start)
        b = min(c["start"] + c["count"], start + count)
        if a < b:
            yield a, a - start, b - a


def overlay(inputs, graph, stream, spans, directory, fps, tr=None):
    # The plate is already graded and joined. Never round-trip the picture through RGB.
    if tr:
        color = (
            "format=gbrap16le,zscale=pin=709:tin=iec61966-2-1:min=gbr:rin=full:"
            f"p=bt2020:t={tr}:m=2020_ncl:r=limited:npl=203,format=yuva420p10le"
        )
    else:
        color = "scale=out_color_matrix=bt709:out_range=tv,format=yuva420p"
    for frame, offset, n in spans:
        idx = len(inputs)
        inputs.append(
            [
                "-framerate",
                fps,
                "-start_number",
                frame,
                "-start_number_range",
                1,
                "-t",
                f"{n / fps:.9f}",
                "-i",
                f"{directory}/%d.png",
            ]
        )
        graph.append(
            f"[{idx}:v]trim=end_frame={n},setpts=PTS-STARTPTS+{offset},{color}[card{idx}]"
        )
        fmt = "yuv420p10" if tr else "yuv420"
        graph.append(
            f"[{stream}][card{idx}]overlay=format={fmt}:eof_action=pass:repeatlast=0:"
            f"enable='between(n,{offset},{offset + n - 1})'[paint{idx}]"
        )
        stream = f"paint{idx}"
    return stream
