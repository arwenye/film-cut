"""Role-specific subtitle layout. Song files use the original recording's clock."""

import re

ROLES = ("dialogue", "narration", "lyrics", "translation")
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


def styles(cfg):
    table = cfg.get("caption_styles", {})
    require(
        isinstance(table, dict) and set(table) <= set(STYLES),
        "caption_styles 仅支持 base、dialogue、narration、lyrics、translation",
    )
    for role, entry in table.items():
        require(
            isinstance(entry, dict) and set(entry) <= set(BASE),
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
        valid(
            isinstance(s["font"], str)
            and s["font"].strip()
            and not re.search(r"[,\x00-\x1f]", s["font"]),
            "font",
        )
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
            events[role].append((start, end, text))
        else:
            notes.append(f"{role} 在 {a:.3f} 秒的字幕偏移后无可见时长")

    for role, name in (("dialogue", "subtitles"), ("narration", "narration")):
        path = p / f"edit/{name}.srt"
        if path.exists():
            for line in subtitles(path, total):
                add(role, *line)
    mode = cfg.get("lyrics_mode", "off")
    if mode in ("bilingual", "translation"):
        notes.append(f"译文目标语言为 {cfg['translation_language']}，请核对翻译与人名")
    if mode != "off":
        found = False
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
            for role, path in (("lyrics", src), ("translation", trans)):
                if (mode == "original" and role == "translation") or (
                    mode == "translation" and role == "lyrics"
                ):
                    continue
                require(path.is_file(), f"缺少 {path.name}，请提供字幕或切换显示模式")
                rows = subtitles(path, 86400 * 100)
                texts[role] = [(a, b) for a, b, _ in rows]
                for a, b, text in rows:
                    if a < origin + cue["dur"] and b > origin:
                        found = True
                        add(
                            role,
                            left + a - origin,
                            left + b - origin,
                            text,
                            left,
                            right,
                        )
            if mode == "bilingual":
                require(
                    texts["lyrics"] == texts["translation"],
                    f"{key} 原文和译文需逐条使用相同的歌曲时间码",
                )
        require(
            found and (events["lyrics"] or events["translation"]),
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


def export(p, folder, total, cfg, cues):
    from .config import size
    from .core import write

    events, _ = tracks(p, cfg, cues, total)
    if not any(events.values()):
        return False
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
        rows = events[role]
        if not rows:
            continue
        name = "captions" if role == "dialogue" else role
        write(folder / f"{name}.srt", format_srt(rows))
        mx, my = round(w * s["margin_x"] / 100), round(h * s["margin_y"] / 100)
        header += (
            f"Style: {role},{s['font']},{s['size']},{ass_color(s['color'])},&H00FFFFFF,"
            f"{ass_color(s['outline_color'])},&H80000000,{-int(s['bold'])},{-int(s['italic'])},"
            f"0,0,100,100,1,0,1,{s['outline']},{s['shadow']},{POSITIONS[s['position']]},{mx},{mx},{my},1\n"
        )
        for a, b, txt in rows:
            safe = txt.translate(
                str.maketrans({"{": "｛", "}": "｝", "\\": "＼"})
            ).replace("\n", r"\N")
            half = round((b - a) * 500)
            fin = min(s["fade_in_ms"], half)
            fout = min(s["fade_out_ms"], half)
            fade = rf"{{\fad({fin},{fout})}}"
            entries.append(
                (
                    a,
                    f"Dialogue: 0,{ass_time(a)},{ass_time(b)},{role},,0,0,0,,{fade}{safe}",
                )
            )
    header += "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    write(
        folder / "captions.ass",
        header + "\n".join(line for _, line in sorted(entries)) + "\n",
    )
    return True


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
