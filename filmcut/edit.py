import importlib.util
import sys

from . import captions, config, delivery, grading, joins, motion
from .core import check, num, read, run, stamp, state, write
from .library import include_tracks
from .media import catalog
from .music import music_notes

# Retain the original public SRT reader for existing projects.
subtitles = captions.subtitles


def region(data, item, kind):
    r = data[item["id"]]
    check(r["kind"] == kind, f"{item['id']} 需要 {kind}")
    start = num(item["in"])
    d = num(item["dur"], 0.04)
    check(start + d <= r["duration"] + 0.001, f"{item['id']} 超出源文件范围")
    return r


def validate_layer(data, c, total, *, ambience=False):
    r = data[c["id"]]
    if ambience and r["kind"] == "video":
        check(r["audio"], "环境声素材没有音轨")
        region(data, c, "video")
    else:
        region(data, c, "audio")
    check(num(c["at"]) + c["dur"] <= total + 0.001, "声音超出影片范围")
    num(c["db"], -96, 12)
    check(
        num(c.get("fade_in", 0)) + num(c.get("fade_out", 0)) <= c["dur"],
        "淡入淡出过长",
    )


def plan(p, finish=False, cfg=None, *, trial=None, music_only=False):
    cfg = config.project(p) if cfg is None else cfg
    data = catalog(p)
    tl = read(p / "edit/timeline.json") if trial is None else trial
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
        if "sync" in shot:
            points = shot["sync"]
            check(
                "audio_id" in shot
                and "audio_in" not in shot
                and isinstance(points, list)
                and len(points) == 2,
                "sync 需要 audio_id 和 [画面同步秒, 主声同步秒]，与 audio_in 二选一",
            )
            picture = num(points[0], 0, r["duration"])
            sound = num(points[1], 0, data[shot["audio_id"]]["duration"])
            # Resolve on the in-memory timeline only. No drift correction.
            shot["audio_in"] = round(shot["in"] + sound - picture, 9)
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
        grading.equalizer(shot)
        tr = delivery.signal(r)
        if tr:
            check(
                not shot.get("grade") and "color" not in shot,
                f"镜头 {i + 1} 为 HDR，不可套用 SDR 调色。请移除 grade 和 color",
            )
            notes.append(
                f"镜头 {i + 1} · HDR {delivery.CURVES[tr]}，审片版映射至 Rec.709，HDR 交付请用 render final --hdr"
            )
        if "color" in shot:
            grading.validate(shot["color"])
        fade = num(shot.get("fade_black", 0), 0, shot["dur"] / 2)
        if fade:
            notes.append(f"镜头 {i + 1} 带黑场，确认叙事动机")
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

    for c in tl.get("layers", []):
        validate_layer(data, c, total, ambience=c["role"] == "ambience")
        check(c["role"] in ("vo", "sfx", "ambience"), "声音类型应为 vo/sfx/ambience")
        if c["role"] == "vo":
            protect.append((c["at"], c["at"] + c["dur"]))
    notes.extend(joins.inspect(tl["shots"], data, fps, protect))
    if trial is not None:
        return tl, data, total, [], protect
    cues = []
    music_first = cfg.get("music_priority") == "bgm_first"
    if music_first or finish or music_only:
        proposed = read(p / "edit/music.json")["cues"]
        check(
            not music_first or proposed,
            "配乐优先需要先用 music-list 选定本地音乐，并在 edit/music.json 填写有使用依据的选段。也可改用故事优先。",
        )
        include_tracks(p, data, [c["id"] for c in proposed])
        for c in proposed:
            validate_layer(data, c, total)
            num(c.get("duck_db", cfg["duck_db"]), -60, 0)
        cues = music_notes(p, data, total, cuts[:-1], protect, tl)
        for cue in cues:
            cue.setdefault("duck_db", cfg["duck_db"])
        if music_first:
            notes.append(
                "配乐优先，审镜头表前请核对 edit/music-review.md 中的重拍与保护区"
            )
    if finish:
        events, warnings = captions.tracks(p, cfg, cues, total)
        notes.extend(warnings)
        notes.extend(motion.warnings(motion.active(p, fps, total), fps, events, cfg))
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
    return {"transcript": out.relative_to(p).as_posix()}
