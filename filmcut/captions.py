"""Role-specific subtitle layout. Song files use the original recording's clock."""

import base64
import re
import sys
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

ROLES = ("dialogue", "narration", "lyrics", "translation")
DIRECTIONS = ("horizontal", "vertical")
POSITIONS = {
    "左下": 1,
    "左下角": 1,
    "bottom_left": 1,
    "下面正中": 2,
    "下方居中": 2,
    "底部居中": 2,
    "下中": 2,
    "bottom_center": 2,
    "右下": 3,
    "右下角": 3,
    "bottom_right": 3,
    "左边": 4,
    "左侧": 4,
    "左侧居中": 4,
    "middle_left": 4,
    "正中": 5,
    "居中": 5,
    "画面中心": 5,
    "center": 5,
    "右边": 6,
    "右侧": 6,
    "右侧居中": 6,
    "middle_right": 6,
    "左上": 7,
    "左上角": 7,
    "top_left": 7,
    "上面正中": 8,
    "上方居中": 8,
    "顶部居中": 8,
    "top_center": 8,
    "右上": 9,
    "右上角": 9,
    "top_right": 9,
}
BASE = {
    "position": "下面正中",
    "font": "Noto Sans CJK SC",
    "size": None,
    "color": "#F2F5F6",
    "bold": False,
    "italic": False,
    "outline": 2,
    "outline_color": "#101010",
    "shadow": 1,
    "margin_x": 6.8,
    "margin_y": 7.4,
    "offset_ms": 0,
    "fade_in_ms": 80,
    "fade_out_ms": 100,
}
STYLES = {
    "base": BASE,
    "dialogue": {},
    "narration": {"position": "右边"},
    "lyrics": {"position": "顶部居中", "size": 48},
    "translation": {
        "position": "顶部居中",
        "size": 40,
        "margin_y": 16,
        "color": "#FFE5B4",
    },
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def valid_font(name):
    return (
        isinstance(name, str)
        and name.strip()
        and not re.search(r"[,{}\\\x00-\x1f]", name)
    )


def valid_shift(value):
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(n) in (int, float) and -100 <= n <= 100 for n in value)
    )


def styles(cfg):
    table = cfg.get("caption_styles", {})
    require(
        isinstance(table, dict) and set(table) <= set(STYLES),
        "caption_styles 仅支持 base、dialogue、narration、lyrics、translation",
    )
    for role, entry in table.items():
        allowed = set(BASE)
        if role in ROLES:
            allowed.update(("shift", "direction"))
        if role == "lyrics":
            allowed.update(("font_ko", "font_km", "chinese_tracks"))
        require(
            isinstance(entry, dict) and set(entry) <= allowed,
            f"caption_styles.{role} 有未知字段或格式错误",
        )
    result = {}
    for role, defaults in STYLES.items():
        s = {**BASE, **table.get("base", {})}
        if role != "base":
            s.update(defaults)
            s.update(table.get(role, {}))
        if s["size"] is None:
            s["size"] = cfg["subtitle_size"]

        def valid(condition, key, role=role):
            require(
                condition,
                f"caption_styles.{role}.{key} 无效，请查阅 docs/music-captions.md",
            )

        valid(isinstance(s["position"], str) and s["position"] in POSITIONS, "position")
        if "shift" in s:
            valid(valid_shift(s["shift"]), "shift")
        if "direction" in s:
            valid(s["direction"] in DIRECTIONS, "direction")
        for k in ("font", "font_ko", "font_km"):
            if k in s:
                valid(valid_font(s[k]), k)
        for k in ("color", "outline_color"):
            valid(isinstance(s[k], str) and re.fullmatch(r"#[0-9a-fA-F]{6}", s[k]), k)
        for k in ("bold", "italic"):
            valid(type(s[k]) is bool, k)
        for k, a, b in (
            ("size", 16, 120),
            ("fade_in_ms", 0, 5000),
            ("fade_out_ms", 0, 5000),
            ("offset_ms", -3600000, 3600000),
        ):
            valid(type(s[k]) is int and a <= s[k] <= b, k)
        for k in ("outline", "shadow", "margin_x", "margin_y"):
            valid(
                type(s[k]) in (int, float)
                and 0 <= s[k] <= (45 if k.startswith("margin") else 12),
                k,
            )
        if role != "base":
            result[role] = s
    # Track IDs select the visual style, not a new input file or a fifth track.
    keys = result["lyrics"].pop("chinese_tracks", [])
    require(
        isinstance(keys, list)
        and all(
            isinstance(k, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", k) for k in keys
        ),
        "caption_styles.lyrics.chinese_tracks 需要中文原唱的曲目 ID 数组",
    )
    ink = (
        "font",
        "size",
        "color",
        "bold",
        "italic",
        "outline",
        "outline_color",
        "shadow",
    )
    result["lyrics_zh"] = {
        **result["lyrics"],
        **{k: result["translation"][k] for k in ink},
    }
    return result


def subtitles(path, duration):
    result = []

    def seconds(value):
        h, m, s, ms = map(int, re.split("[:,]", value))
        require(m < 60 and s < 60, "字幕时间码无效")
        return h * 3600 + m * 60 + s + ms / 1000

    tc = r"(\d{2}:\d{2}:\d{2},\d{3})"
    raw = path.read_text(encoding="utf-8-sig").strip()
    for block in re.split(r"\n\s*\n", raw) if raw else []:
        lines = block.splitlines()
        require(len(lines) >= 3 and lines[0].isdigit(), "需要标准 SRT 编号、时间和正文")
        match = re.fullmatch(tc + r"\s+-->\s+" + tc, lines[1].strip())
        require(match, f"字幕时间码错误 {lines[1]}")
        a, b = map(seconds, match.groups())
        require(
            0 <= a < b <= duration + 0.001 and (not result or a >= result[-1][1]),
            f"字幕 {lines[0]} 重叠或越界",
        )
        result.append((a, b, "\n".join(lines[2:])))
    return result


def song_path(p, key, translated):
    require(bool(re.fullmatch(r"[a-zA-Z0-9_-]+", key)), "歌词文件应按素材 ID 命名")
    name = key + (".translation" if translated else "")
    return p / "edit/lyrics" / (name + ".srt")


def song_roles(cfg, key):
    mode = cfg.get("lyrics_mode", "off")
    if mode == "off":
        return ()
    if key in cfg.get("caption_styles", {}).get("lyrics", {}).get("chinese_tracks", ()):
        return ("lyrics_zh",)
    return (
        ("lyrics", "translation")
        if mode == "bilingual"
        else ("lyrics" if mode == "original" else "translation",)
    )


def tracks(p, cfg, cues, total):
    """Return visible role events and layout warnings without rewriting source text."""
    layout = styles(cfg)
    events = {role: [] for role in ROLES}
    notes = []

    def add(role, a, b, text, left=0, right=total):
        shift = layout[role]["offset_ms"] / 1000
        start = max(left, a + shift)
        end = min(right, b + shift)
        if round(100 * start) < round(100 * end):
            events.setdefault(role, []).append((start, end, text))
        else:
            notes.append(f"{role} 在 {a:.3f} 秒的字幕偏移后无可见时长")

    for role, name in (("dialogue", "subtitles"), ("narration", "narration")):
        path = p / f"edit/{name}.srt"
        if path.exists():
            for line in subtitles(path, total):
                add(role, *line)
    mode = cfg.get("lyrics_mode", "off")
    if mode != "off":
        for cue in cues:
            key = cue["id"]
            src = song_path(p, key, False)
            trans = song_path(p, key, True)
            if not src.exists() and not trans.exists():
                notes.append(f"{key} 无歌词文件，确认是否为纯音乐")
                continue
            origin = cue["in"]
            left = cue["at"]
            right = left + cue["dur"]
            texts = {}
            for role in song_roles(cfg, key):
                path = trans if role == "translation" else src
                require(path.is_file(), f"缺少 {path.name}，请提供字幕或切换显示模式")
                rows = subtitles(path, 86400 * 100)
                texts[role] = [(a, b) for a, b, _ in rows]
                for a, b, text in rows:
                    if a < origin + cue["dur"] and b > origin:
                        add(
                            role,
                            left + a - origin,
                            left + b - origin,
                            text,
                            left,
                            right,
                        )
            if len(texts) == 2:
                require(
                    texts["lyrics"] == texts["translation"],
                    f"{key} 原文和译文需逐条使用相同的歌曲时间码",
                )
        if events["translation"]:
            notes.append(
                f"译文目标语言为 {cfg['translation_language']}，请核对翻译与人名"
            )
        require(
            events["lyrics"] or events["translation"] or events.get("lyrics_zh"),
            "已开启歌词，但所选配乐区间没有可见字幕。检查歌曲源时间、偏移或设为 off",
        )
    for role, rows in events.items():
        rows.sort()
        for a, b, txt in rows:
            if len(txt) / (b - a) > 8 or b - a < 0.7:
                notes.append(f"{role} {a:.3f} 秒阅读时间偏短，复核断句")
    # Warn about coincident anchors. Exact glyph extents depend on font fallback.
    active = []
    for a, b, role in sorted(
        (a, b, r) for r, rows in events.items() for a, b, _ in rows
    ):
        active = [(end, r) for end, r in active if end > a]
        for _, other in active:
            s, t = layout[role], layout[other]
            align = POSITIONS[s["position"]]
            if align == POSITIONS[t["position"]] and (
                4 <= align <= 6 or abs(s["margin_y"] - t["margin_y"]) < 5
            ):
                notes.append(f"{a:.3f} 秒 {other} 与 {role} 同位置，检查遮挡")
        active.append((b, role))
    return events, notes


def ass_color(value):
    return "&H00" + (value[5:7] + value[3:5] + value[1:3]).upper()


def ass_time(t):
    m, cs = divmod(round(100 * t), 6000)
    return f"{m // 60}:{m % 60:02}:{cs // 100:02}.{cs % 100:02}"


def srt_time(t):
    m, ms = divmod(round(1000 * t), 60000)
    return f"{m // 60:02}:{m % 60:02}:{ms // 1000:02},{ms % 1000:03}"


def format_srt(rows):
    return (
        "\n\n".join(
            f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{txt}"
            for i, (a, b, txt) in enumerate(rows, 1)
        )
        + "\n"
    )


# Keep Khmer clusters intact. Nonzero ASS spacing breaks subscript consonants
# and dependent vowels even when the font and complex shaper are available.
SCRIPT = re.compile(
    r"(?P<km>[\u1780-\u17ff\u19e0-\u19ff][\u1780-\u17ff\u19e0-\u19ff\u200b-\u200d]*)"
    r"|(?P<ko>[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7ff\uffa0-\uffdc]+)"
)


def ass_text(txt, style):
    safe = txt.translate(str.maketrans({"{": "｛", "}": "｝", "\\": "＼"})).replace(
        "\n", r"\N"
    )

    def select(match):
        lang = match.lastgroup
        font = style.get("font_" + lang)
        if lang == "km" and not font and style["font"] == BASE["font"]:
            font = "Noto Sans Khmer"
        tags = rf"\fn{font}" if font else ""
        if lang == "km":
            tags += r"\fsp0"
        return "{" + tags + "}" + match[0] + r"{\r}" if tags else match[0]

    return SCRIPT.sub(select, safe)


def export(p, folder, total, cfg, cues):
    events, _ = tracks(p, cfg, cues, total)
    return write_tracks(folder, cfg, events)


def write_tracks(folder, cfg, events):
    from .core import write

    if not any(events.values()):
        return False
    plain = dict(events)
    if "lyrics_zh" in plain:
        plain["lyrics"] = sorted(plain["lyrics"] + plain.pop("lyrics_zh"))
    for role, rows in plain.items():
        if rows:
            name = "captions" if role == "dialogue" else role
            write(folder / f"{name}.srt", format_srt(rows))
    write_ass(folder, cfg, events)
    return True


def vertical_columns(text, limit):
    """Break before ASS escaping, preserving combining marks and Khmer subscripts."""
    for line in text.splitlines():
        cells = []
        for char in unicodedata.normalize("NFC", line.strip()):
            if cells and (
                unicodedata.category(char).startswith("M")
                or char in "\u200c\u200d"
                or cells[-1].endswith(("\u17d2", "\u200d"))
                or "\U0001f3fb" <= char <= "\U0001f3ff"
            ):
                cells[-1] += char
            elif char != "\u200b":
                cells.append(char)
        start = 0
        while start < len(cells):
            end = min(start + limit, len(cells))
            if (
                end < len(cells)
                and end - start > 1
                and (
                    cells[end] in "，。！？、；：”’）》】」』"
                    or cells[end - 1] in "“‘（《【「『"
                )
            ):
                end -= 1
            yield cells[start:end]
            start = end


def layout_text(txt, style, w, h, mx, my, *, alternate=False):
    align = POSITIONS[style["position"]] - 1
    dx, dy = (0, 0) if alternate else style.get("shift", (0, 0))
    x = (mx, w / 2, w - mx)[align % 3] + dx * w / 100
    y = (h - my, h / 2, my)[align // 3] + dy * h / 100
    vertical = style.get("direction") == "vertical"
    if vertical == alternate:
        point = rf"{{\pos({x:.2f},{y:.2f})}}" if dx or dy else ""
        yield point + ass_text(txt, style)
        return

    # One upright ASS event per column. Keep manual breaks and read right to left.
    size = style["size"]
    cols = list(vertical_columns(txt, max(1, (h - 2 * my) // size)))
    if not cols:
        return
    pitch = size * 1.15
    x += (len(cols) - 0.5 - align % 3 * len(cols) / 2) * pitch
    y -= (2 - align // 3) * max(map(len, cols)) * size / 2
    for col in cols:
        body = r"\N".join(ass_text(c, style) if not c.isspace() else r"\h" for c in col)
        yield rf"{{\an8\q2\pos({x:.2f},{y:.2f})}}" + body
        x -= pitch


def write_ass(folder, cfg, events, *, alternate_at=None):
    from .config import size
    from .core import write

    w, h = size(cfg)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
"""
    entries = []
    for role, s in styles(cfg).items():
        rows = events.get(role)
        if not rows:
            continue
        mx, my = round(w * s["margin_x"] / 100), round(h * s["margin_y"] / 100)
        if alternate_at:
            # Review masks only. Red = face, green = border, black = shadow.
            s.update(color="#FF0000", outline_color="#00FF00")
        header += (
            f"Style: {role},{s['font']},{s['size']},{ass_color(s['color'])},&H00FFFFFF,"
            f"{ass_color(s['outline_color'])},&H80000000,{-int(s['bold'])},{-int(s['italic'])},"
            f"0,0,100,100,1,0,1,{s['outline']},{s['shadow']},{POSITIONS[s['position']]},{mx},{mx},{my},1\n"
        )
        for a, b, txt in rows:
            half = round((b - a) * 500)
            fin = min(s["fade_in_ms"], half)
            fout = min(s["fade_out_ms"], half)
            fade = rf"{{\fad({fin},{fout})}}"
            for offset in (0, alternate_at) if alternate_at else (0,):
                prefix = f"Dialogue: 0,{ass_time(a + offset)},{ass_time(b + offset)},{role},,0,0,0,,{fade}"
                for line in layout_text(txt, s, w, h, mx, my, alternate=bool(offset)):
                    entries.append((a + offset, prefix + line))
    header += "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    write(
        folder / "captions.ass",
        header
        + "\n".join(line for _, line in sorted(entries, key=lambda e: e[0]))
        + "\n",
    )


def proof(p, folder, cfg, events, *, frames=None, layers=False):
    """Render a still or test one frame per cue with the actual ASS renderer."""
    from .config import size
    from .core import run

    write_ass(folder, cfg, events, alternate_at=frames if layers else None)
    w, h = size(cfg) if frames is None else (320, 180)
    output = ["-frames:v", "1", "sample.png"] if frames is None else ["-f", "null", "-"]
    if layers:
        w, h = size(cfg, False)
        output = ["-fps_mode", "passthrough", "-start_number", 0, "line-%d.png"]
    source = f"color=c=0x18292b:s={w}x{h}:r=1:d={frames or 1}"
    if layers:
        source = f"color=c=black@0:s={w}x{h}:r=1:d={frames * 2},format=rgba"
    log = run(
        p,
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-n",
            "-loglevel",
            "info",
            "-f",
            "lavfi",
            "-i",
            source,
            "-filter_threads",
            1,
            "-vf",
            "settb=1/1000,setpts=PTS+500,ass=captions.ass:alpha=1,setpts=PTS-500",
            *output,
        ],
        cwd=folder,
        stderr=True,
    )
    missing = re.search(
        r"Glyph (0x[0-9A-F]+) not found|failed to find any fallback with glyph (0x[0-9A-F]+)",
        log,
        re.IGNORECASE,
    )
    if missing:
        code = int(missing[1] or missing[2], 16)
        role = next(
            (
                role
                for role, rows in events.items()
                if any(chr(code) in txt for _, _, txt in rows)
            ),
            "字幕",
        )
        lang = SCRIPT.match(chr(code))
        hint = {"ko": "Noto Sans CJK KR", "km": "Noto Sans Khmer"}.get(
            lang.lastgroup if lang else None, BASE["font"]
        )
        raise ValueError(
            f"{role} 缺字 U+{code:04X}，可试 {hint}。请核对本机字体和授权，与导演确认替代字样。详见 logs/commands.jsonl"
        )
    require(
        "fontselect: failed" not in log,
        "本机未找到可用字幕字体，检查 logs/commands.jsonl 后重试",
    )
    if any(
        re.search(r"[\u1780-\u17ff]", text)
        for rows in events.values()
        for _, _, text in rows
    ):
        require(
            "(COMPLEX)" in log,
            "高棉文需要支持 HarfBuzz 复杂排版的 FFmpeg/libass，请更换后试样",
        )
    return log


def review_faces(role, style, text):
    """Offer a small set of script-aware alternatives, preserving unrelated overrides."""
    families = [
        ("Noto Sans CJK SC", "Noto Sans CJK KR", "Noto Sans Khmer"),
        ("Noto Serif CJK SC", "Noto Serif CJK KR", "Noto Serif Khmer"),
        ("LXGW WenKai", "Nanum Pen", "Freehand"),
    ]
    keys = {"font"}
    if role == "lyrics":
        keys.update("font_" + m.lastgroup for m in SCRIPT.finditer(text))
        if len(keys) > 1 and not re.search(r"\w", SCRIPT.sub("", text)):
            keys.remove("font")
    if keys == {"font"}:
        system = {
            "win32": ("Microsoft YaHei", "SimSun", "KaiTi"),
            "darwin": ("PingFang SC", "Songti SC", "Kaiti SC"),
        }
        families.extend((name,) for name in system.get(sys.platform, ()))
    original = {k: style.get(k, style["font"]) for k in sorted(keys)}
    if "font_km" in keys and "font_km" not in style and style["font"] == BASE["font"]:
        original["font_km"] = "Noto Sans Khmer"
    yield original
    for family in families:
        choice = dict(zip(("font", "font_ko", "font_km"), family))
        patch = {k: choice[k] for k in original if choice[k] != original[k]}
        if patch:
            yield patch


def face_matches(log, patch):
    # libass can silently substitute a different family. Require positive evidence.
    def key(name):
        return re.sub(r"[^a-z0-9]", "", name.lower())

    selected = re.findall(r"fontselect: \(([^,]+),[^\n]*? -> ([^\n]+)", log)
    return all(
        any(
            key(name) == key(request)
            and key(result.rsplit(",", 1)[-1]).startswith(key(name))
            for request, result in selected
        )
        for name in patch.values()
    )


def put_masks(target, folder, i, count):
    for key, index in (("png", i), ("alternate", i + count)):
        image = (folder / f"line-{index}.png").read_bytes()
        target[key] = base64.b64encode(image).decode("ascii")


def font_options(p, cfg, rows, samples, layout):
    from .config import merge

    for role in ROLES:
        # Chinese originals use the translation ink and the lyrics anchor.
        group = [
            (r, i, text)
            for r, track in rows.items()
            for i, _, text in track
            if samples[i]["ink"] == role
        ]
        if not group:
            continue
        text = "\n".join(t for _, _, t in group)
        faces = review_faces(role, layout[role], text)
        original = next(faces)
        events = {}
        for j, (r, i, t) in enumerate(group):
            events.setdefault(r, []).append((j, j + 1, t))
            samples[i]["font"] = original
            samples[i]["options"] = []
        for patch in faces:
            trial = merge(cfg, {"caption_styles": {role: patch}})
            with TemporaryDirectory(dir=p / "cache") as tmp:
                folder = Path(tmp)
                try:
                    # Reject an unavailable family before encoding a long film's masks.
                    probe = {role: [(0, 1, "".join(dict.fromkeys(text)))]}
                    if not face_matches(
                        proof(p, folder, trial, probe, frames=1), patch
                    ):
                        continue
                    proof(p, folder, trial, events, frames=len(group), layers=True)
                except ValueError:
                    # An optional alternative must never block the approved font.
                    continue
                for j, (_, i, _) in enumerate(group):
                    variant = {"patch": patch}
                    put_masks(variant, folder, j, len(group))
                    samples[i]["options"].append(variant)
            if len(samples[group[0][1]]["options"]) == 2:
                break


def check_fonts(p, cfg, events, *, layers=False):
    # Skip silent gaps, but test every visible line, including very short cues.
    samples = []
    rows = {}
    for role, track in events.items():
        rows[role] = []
        for start, end, text in track:
            count = len(samples)
            rows[role].append((count, count + 1, text))
            samples.append(
                {
                    "role": "lyrics" if role == "lyrics_zh" else role,
                    "ink": "translation" if role == "lyrics_zh" else role,
                    "start": start,
                    "end": end,
                }
            )
    if not samples:
        return []
    with TemporaryDirectory(dir=p / "cache") as tmp:
        proof(p, Path(tmp), cfg, rows, frames=len(samples), layers=layers)
        if layers:
            layout = styles(cfg)
            for i, sample in enumerate(samples):
                style = layout[sample["role"]]
                ink = layout[sample["ink"]]
                sample.update(
                    size=ink["size"],
                    color=ink["color"],
                    border=ink["outline_color"],
                    align=POSITIONS[style["position"]],
                )
                sample["shift"] = style.get("shift", [0, 0])
                sample["direction"] = style.get("direction", "horizontal")
                put_masks(sample, Path(tmp), i, len(samples))
            font_options(p, cfg, rows, samples, layout)
    return samples if layers else []


def sample(p, args):
    from . import config
    from .core import stamp

    cfg = config.project(p)
    if args.config:
        patch = config.load(args.config.expanduser())
        require(
            set(patch) <= {"caption_styles", "subtitle_size"},
            "试字样只接受字幕样式与字号",
        )
        cfg = config.validate(config.merge(cfg, patch))
    events = {
        role: [(0, 1, text)]
        for role in ROLES
        if (text := getattr(args, role)) and text.strip()
    }
    if args.chinese_lyrics is not None:
        require(
            args.chinese_lyrics.strip()
            and not ({"lyrics", "translation"} & events.keys()),
            "中文原唱请单独试，不与外文歌词或译文同时试排",
        )
        events["lyrics_zh"] = [(0, 1, args.chinese_lyrics)]
    require(events, "请指定至少一句试样文字，如 --dialogue 试映")
    folder = p / "cache" / "captions" / stamp()
    folder.mkdir(parents=True)
    proof(p, folder, cfg, events)
    return {"review": (folder / "sample.png").relative_to(p).as_posix()}


def lrc_rows(text, duration):
    """Import standard line timestamps. Empty timed lines end an earlier line."""
    tag = re.compile(r"\[(\d+):([0-5]\d)(?:[.:](\d{1,3}))?\]")
    rows = []
    offset = 0
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        shift = re.fullmatch(r"\[offset:([+-]?\d+)\]", line, re.IGNORECASE)
        if shift:
            offset = int(shift[1]) / 1000
            continue
        if not line or re.fullmatch(r"\[[a-zA-Z]+:[^\]]*\]", line):
            continue
        starts = []
        while match := tag.match(line):
            starts.append(
                int(match[1]) * 60
                + int(match[2])
                + int((match[3] or "").ljust(3, "0")) / 1000
            )
            line = line[match.end() :].strip()
        require(
            starts and not re.search(r"<\d+:\d+", line),
            f"LRC 第 {no} 行需要普通逐行时间码，逐字歌词请先转为 SRT",
        )
        rows.extend((start, line) for start in starts)
    rows.sort()
    result = []
    for i, (start, line) in enumerate(rows):
        right = rows[i + 1][0] if i + 1 < len(rows) else None
        require(right != start, "同一时间出现多行，双语请拆成原文和译文两个文件")
        a = max(0, start - offset)
        b = duration if right is None else min(duration, right - offset)
        if line and b > a:
            result.append((a, b, line))
    require(result, "没有落在该曲目内的歌词")
    return result


def import_lyrics(p, key, source, translation=False):
    from .core import read, stamp, write
    from .library import include_tracks

    dest = song_path(p, key, translation)
    index = p / "edit/catalog.json"
    song = include_tracks(p, read(index) if index.exists() else {}, [key])[key]
    require(song["kind"] == "audio", "歌词只用于独立的音频文件")
    source = source.expanduser().resolve(strict=True)
    require(source != dest.resolve(), "请选择工程外的源歌词，避免改写原件")
    if source.suffix.lower() == ".lrc":
        events = lrc_rows(source.read_text(encoding="utf-8-sig"), song["duration"])
    else:
        require(source.suffix.lower() == ".srt", "请提供 UTF-8 的 LRC 或 SRT")
        events = subtitles(source, song["duration"])
    require(events, "源文件没有字幕")
    if dest.exists():
        import shutil

        backup = p / "history" / stamp() / "lyrics"
        backup.mkdir(parents=True)
        shutil.copyfile(dest, backup / dest.name)
    write(dest, format_srt(events))
    return {"lyrics": dest.relative_to(p).as_posix()}
