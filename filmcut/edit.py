import importlib.util
import re
import sys

from . import config
from .core import check, num, read, run, stamp, state, write
from .media import catalog
from .music import music_notes


def subtitles(path, duration):
    result = []

    def seconds(value):
        h, m, s, ms = map(int, re.split("[:,]", value))
        check(m < 60 and s < 60, "字幕时间码无效")
        return h * 3600 + m * 60 + s + ms / 1000

    tc = r"(\d{2}:\d{2}:\d{2},\d{3})"
    raw = path.read_text(encoding="utf-8-sig").strip()
    for block in re.split(r"\n\s*\n", raw) if raw else []:
        lines = block.splitlines()
        check(len(lines) >= 3 and lines[0].isdigit(), "需要标准 SRT 编号、时间和正文")
        match = re.fullmatch(tc + r"\s+-->\s+" + tc, lines[1].strip())
        check(match, f"字幕时间码错误 {lines[1]}")
        a, b = map(seconds, match.groups())
        check(
            0 <= a < b <= duration + 0.001 and (not result or a >= result[-1][1]),
            f"字幕 {lines[0]} 重叠或越界",
        )
        result.append((a, b, "\n".join(lines[2:])))
    return result


def region(data, item, kind):
    r = data[item["id"]]
    check(r["kind"] == kind, f"{item['id']} 需要 {kind}")
    start = num(item["in"])
    d = num(item["dur"], 0.04)
    check(start + d <= r["duration"] + 0.001, f"{item['id']} 超出源文件范围")
    return r


def plan(p, finish=False, cfg=None):
    cfg = config.project(p) if cfg is None else cfg
    data = catalog(p)
    tl = read(p / "edit/timeline.json")
    if "preset" in cfg and "fps" in tl:
        check(
            tl["fps"] == cfg["fps"],
            "剪辑单 fps 与工程配置不一致，请核对整帧时长后删除 timeline.json 的 fps，使用工程帧率",
        )
    fps = tl.setdefault("fps", cfg["fps"])
    check(
        fps in (24, 25, 30, 50, 60) and type(fps) == int,
        "当前支持整数 24/25/30/50/60 fps",
    )
    check(tl["shots"], "镜头表为空")
    cuts = []
    notes = []
    frames = 0
    for i, shot in enumerate(tl["shots"]):
        r = region(data, shot, "video")
        count = round(shot["dur"] * fps)
        check(
            abs(count - shot["dur"] * fps) < 0.0001,
            f"镜头 {i + 1} 时长需要整帧，建议 {count / fps:.9f} s",
        )
        check(shot["why"].strip(), "每个镜头需要入选理由")
        num(shot.get("db", 0), -96, 12)
        if "audio_id" in shot:
            audio = data[shot["audio_id"]]
            check(
                audio["audio"]
                and num(shot["audio_in"]) + shot["dur"] <= audio["duration"] + 0.001,
                "外录或主机位声音不足",
            )
        framing = shot.get("framing", cfg["framing"])
        check(framing in ("pad", "crop"), "镜头 framing 仅支持 pad 或 crop")
        if framing == "crop":
            notes.append(f"镜头 {i + 1} 居中裁切，检查人物和画面边缘")
        grade = shot.get("grade", {})
        check(set(grade) <= {"brightness", "contrast", "saturation"}, "未知调色参数")
        num(grade.get("brightness", 0), -0.3, 0.3)
        num(grade.get("contrast", 1), 0.5, 1.5)
        num(grade.get("saturation", 1), 0, 2)
        fade = num(shot.get("fade_black", 0), 0, shot["dur"] / 2)
        if fade:
            notes.append(f"镜头 {i + 1} 带黑场，确认叙事动机")
        if (
            r["transfer"] in ("smpte2084", "arib-std-b67", "log100", "log316")
            or r["primaries"] == "bt2020"
        ):
            raise ValueError(
                f"{shot['id']} 为 HDR/广色域或 Log，请先生成并审核 SDR 工作副本"
            )
        if not r["transfer"]:
            notes.append(f"镜头 {i + 1} 色彩标签缺失，核实是否为 Log 或 HDR")
        frames += count
        cuts.append(frames / fps)
    total = frames / fps
    if "target_seconds" in cfg:
        target = cfg["target_seconds"]
        lo, hi = cfg["shot_seconds"]
        outside = sum(not lo <= shot["dur"] <= hi for shot in tl["shots"])
        notes.insert(0, config.describe(cfg))
        notes.insert(
            1,
            f"实际比目标{'长' if total >= target else '短'} {abs(total - target):.3f} 秒。镜头节奏参考 {lo:g}–{hi:g} 秒，{outside}/{len(tl['shots'])} 个镜头在区间外。仅提醒，不自动改动。",
        )
    protect = []
    for a, b in tl.get("protect", []):
        check(0 <= num(a) < num(b) <= total, "保护区超出时间线")
        protect.append((a, b))

    def layer(c):
        region(data, c, "audio")
        check(num(c["at"]) + c["dur"] <= total + 0.001, "声音超出影片范围")
        num(c["db"], -96, 12)
        check(
            num(c.get("fade_in", 0)) + num(c.get("fade_out", 0)) <= c["dur"],
            "淡入淡出过长",
        )

    for c in tl.get("layers", []):
        layer(c)
        check(c["role"] in ("vo", "sfx", "ambience"), "声音类型应为 vo/sfx/ambience")
        if c["role"] == "vo":
            protect.append((c["at"], c["at"] + c["dur"]))
    cues = []
    if finish:
        subs = subtitles(p / "edit/subtitles.srt", total)
        for a, b, txt in subs:
            if len(txt) / (b - a) > 8 or b - a < 0.7:
                notes.append(f"字幕 {a:.3f} s 阅读时间偏短，复听断句")
        for c in read(p / "edit/music.json")["cues"]:
            layer(c)
            num(c.get("duck_db", cfg["duck_db"]), -60, 0)
        cues = music_notes(p, data, total, cuts[:-1], protect)
        for cue in cues:
            cue.setdefault("duck_db", cfg["duck_db"])
    write(
        p / "edit/checks.md",
        f"# 技术预检 · {frames} 帧 · {total:.3f} s\n\n"
        + "\n".join("- " + n for n in notes),
    )
    return tl, data, total, cues, protect


def transcribe(p, model, language):
    s = state(p)
    from .core import require

    require(p, s, "screen")
    check(importlib.util.find_spec("whisper"), "请先安装 openai-whisper 或导入本地 SRT")
    src = p / s["renders"]["rough"]["file"]
    out = p / "cache" / stamp()
    out.mkdir()
    run(
        p,
        [
            sys.executable,
            "-m",
            "whisper",
            src,
            "--model",
            model,
            "--language",
            language,
            "--word_timestamps",
            "True",
            "--output_dir",
            out,
            "--fp16",
            "False",
        ],
    )
    print(f"请校对 {out} 中的 SRT 和逐词 JSON，确认后写入 edit/subtitles.srt")
