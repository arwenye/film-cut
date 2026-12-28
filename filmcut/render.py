"""Frame-quantized, local SDR renders. Work in unique folders, never overwrite a cut."""

import json
import shutil
from pathlib import Path

from . import config
from .core import (
    STAGES,
    check,
    digest,
    ff,
    files,
    invalidate,
    probe,
    require,
    run,
    stamp,
    state,
    write,
)
from .edit import plan, subtitles


def segment(p, dst, shot, data, fps, width, height, final, framing):
    source = data[shot["id"]]
    n = round(fps * shot["dur"])
    d = n / fps
    args = ["-ss", shot["in"], "-t", d, "-i", source["path"]]
    if "audio_id" in shot:
        args += ["-ss", shot["audio_in"], "-t", d, "-i", data[shot["audio_id"]]["path"]]
        amap = "1:a:0"
    elif source["audio"]:
        amap = "0:a:0"
    else:
        args += ["-f", "lavfi", "-t", d, "-i", "anullsrc=r=48000:cl=stereo"]
        amap = "1:a:0"
    crop = shot.get("framing", framing) == "crop"
    scale_mode = "increase" if crop else "decrease"
    vf = [
        f"fps={fps}",
        f"scale={width}:{height}:force_original_aspect_ratio={scale_mode}:force_divisible_by=2",
        f"crop={width}:{height}"
        if crop
        else f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black",
        "setsar=1",
        "format=yuv420p",
    ]
    if shot.get("grade"):
        vf.append("eq=" + ":".join(f"{k}={v}" for k, v in shot["grade"].items()))
    fade = shot.get("fade_black", 0)
    if fade:
        vf.extend([f"fade=t=in:d={fade}", f"fade=t=out:st={d - fade}:d={fade}"])
    # Allow rounding at the final frame, never mask a truncated source with a long freeze.
    vf += ["tpad=stop_mode=clone:stop=2", f"trim=end_frame={n}", "setpts=PTS-STARTPTS"]
    af = f"aresample=48000,asetpts=PTS-STARTPTS,volume={shot.get('db', 0)}dB,apad,atrim=end_sample={round(48000 * d)}"
    ff(
        p,
        *args,
        "-map",
        "0:V:0",
        "-map",
        amap,
        "-vf",
        ",".join(vf),
        "-af",
        af,
        "-c:v",
        "libx264",
        "-crf",
        15 if final else 20,
        "-preset",
        "veryfast",
        "-c:a",
        "pcm_s16le",
        "-ac",
        2,
        "-ar",
        48000,
        "-video_track_timescale",
        120000,
        "-map_metadata",
        "-1",
        dst,
    )
    stream = probe(p, dst)["streams"][0]
    check(
        int(stream.get("nb_frames", 0)) == n,
        f"{dst.name} 实际帧数不足，请检查入出点或可变帧率",
    )


def ass(p, folder, total, cfg):
    src = p / "edit/subtitles.srt"
    subs = subtitles(src, total)
    if not subs:
        return False

    def tc(t):
        m, cs = divmod(round(100 * t), 6000)
        return f"{m // 60}:{m % 60:02}:{cs // 100:02}.{cs % 100:02}"

    w, h = config.size(cfg)
    margin = round(w * 0.068)
    bottom = round(h * 0.074)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Film,Noto Sans CJK SC,{cfg["subtitle_size"]},&H00F6F5F2,&H00FFFFFF,&H50101010,&H80000000,0,0,0,0,100,100,1,0,1,2,1,2,{margin},{margin},{bottom},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for a, b, txt in subs:
        safe = txt.translate(str.maketrans({"{": "｛", "}": "｝", "\\": "＼"})).replace(
            "\n", r"\N"
        )
        events.append(
            f"Dialogue: 0,{tc(a)},{tc(b)},Film,,0,0,0,," + r"{\fad(80,100)}" + safe
        )
    write(folder / "captions.ass", header + "\n".join(events) + "\n")
    shutil.copyfile(src, folder / "captions.srt")
    return True


def duck(protect, amount):
    # Piecewise-linear gain, evaluated in the film clock. min() handles overlaps.
    factors = []
    for a, b in protect:
        g = 10 ** (amount / 20)
        factors.append(f"1-{1 - g}*clip(min((t-{a}+0.18)/0.18,({b}+0.35-t)/0.35),0,1)")
    while len(factors) > 1:
        factors = [
            f"min({factors[i]},{factors[i + 1]})"
            if i + 1 < len(factors)
            else factors[i]
            for i in range(0, len(factors), 2)
        ]
    expr = factors[0] if factors else "1"
    return f"volume='{expr}':eval=frame"


def mix(p, folder, data, layers, cues, protect, d, caption, final):
    args = ["-i", "picture.mov"]
    graph = []
    for i, c in enumerate([*layers, *cues], 1):
        args += ["-ss", c["in"], "-t", c["dur"], "-i", data[c["id"]]["path"]]
        chain = [
            "aresample=48000",
            "asetpts=PTS-STARTPTS",
            "aformat=channel_layouts=stereo",
            f"volume={c['db']}dB",
        ]
        if c.get("fade_in"):
            chain.append(f"afade=t=in:d={c['fade_in']}")
        if c.get("fade_out"):
            chain.append(f"afade=t=out:st={c['dur'] - c['fade_out']}:d={c['fade_out']}")
        chain.append(f"adelay={round(c['at'] * 48000)}S:all=1")
        if i > len(layers):
            local = [
                (a, b)
                for a, b in protect
                if b + 0.35 >= c["at"] and a - 0.18 <= c["at"] + c["dur"]
            ]
            if local:
                chain.append(duck(local, c["duck_db"]))
        graph.append(f"[{i}:a:0]" + ",".join(chain) + f"[s{i}]")
    count = len(layers) + len(cues)
    inputs = "[0:a:0]" + "".join(f"[s{i}]" for i in range(1, count + 1))
    graph.append(
        inputs
        + f"amix=inputs={count + 1}:duration=first:normalize=0,alimiter=limit=0.85:level=0:latency=1,apad,atrim=duration={d}[mix]"
    )
    write(folder / "mix.ffgraph", ";".join(graph))
    video = (
        [
            "-vf",
            "ass=captions.ass",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            16 if final else 20,
        ]
        if caption
        else ["-c:v", "copy"]
    )
    ff(
        p,
        *args,
        "-filter_complex_script",
        "mix.ffgraph",
        "-map",
        "0:v:0",
        "-map",
        "[mix]",
        *video,
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-ar",
        48000,
        "-map_metadata",
        "-1",
        "-movflags",
        "+faststart",
        "film.mp4",
        cwd=folder,
    )


def qc(p, folder, total, fps, w, h):
    movie = folder / "film.mp4"
    info = probe(p, movie)
    v, a = info["streams"][:2]
    check(
        (v["width"], v["height"]) == (w, h)
        and int(v["nb_frames"]) == round(total * fps),
        "输出分辨率或帧数错误",
    )
    check(a["codec_type"] == "audio" and a["sample_rate"] == "48000", "音轨错误")
    for s in (v, a):
        check(
            abs(float(s["duration"]) - total) <= max(1 / fps, 0.03),
            "输出时长误差超过容差",
        )
    # loudnorm normally prints to stderr. Use ffprobe on a lavfi meter instead.
    stats = run(
        p,
        [
            "ffprobe",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "amovie=film.mp4,ebur128=metadata=1:peak=true",
            "-show_entries",
            "frame_tags=lavfi.r128.I,lavfi.r128.true_peak",
            "-of",
            "csv=p=0",
        ],
        cwd=folder,
    )
    rows = [line.split(",") for line in stats.splitlines() if line.strip()]
    import math

    loudness, peak = "过短", "过短"
    if rows and len(rows[-1]) == 2:
        loudness, linear = rows[-1]
        peak = round(20 * math.log10(max(1e-9, float(linear))), 2)
    write(folder / "probe.json", info)
    write(
        folder / "report.md",
        f"""# 放映检查

{w} × {h} · {fps} fps · {v["nb_frames"]} 帧 · {total:.3f} 秒 · H.264 / AAC 48 kHz

综合响度 {loudness} LUFS，真峰值约 {peak} dBTP（静音与极短片段不作参考）。
仅测量。请按发行方规格判断是否返混，检查手机、耳机、音箱和字幕安全区。
未验证授权、人物同意或创作效果，未发布。
""",
    )


def render(p, stage):
    s = state(p)
    require(p, s, stage)
    final = stage == "final"
    finish = stage != "rough"
    cfg = config.project(p)
    tl, data, d, cues, protect = plan(p, finish, cfg)
    snapshot = {
        name: digest(p / name)
        for st in STAGES
        if finish or st != "screen"
        for name in STAGES[st]
    }
    folder = p / "renders" / (stamp() + "-" + stage)
    folder.mkdir()
    fps = tl["fps"]
    w, h = config.size(cfg, final)
    listing = []
    for i, shot in enumerate(tl["shots"]):
        name = f"{i:05}.mov"
        print(f"{i + 1}/{len(tl['shots'])} · {shot['id']}", flush=True)
        segment(p, folder / name, shot, data, fps, w, h, final, cfg["framing"])
        listing.append(f"file '{name}'\nduration {round(fps * shot['dur']) / fps:.9f}")
    write(folder / "list.txt", "\n".join(listing) + "\n")
    ff(
        p,
        "-f",
        "concat",
        "-safe",
        "1",
        "-i",
        "list.txt",
        "-c",
        "copy",
        "picture.mov",
        cwd=folder,
    )
    mix(
        p,
        folder,
        data,
        tl.get("layers", []),
        cues,
        protect,
        d,
        finish and ass(p, folder, d, cfg),
        final,
    )
    qc(p, folder, d, fps, w, h)
    check(
        s == state(p)
        and cfg == config.project(p)
        and all(digest(p / name) == val for name, val in snapshot.items()),
        "渲染时工程发生变化，请重新渲染",
    )
    plan(p, finish)
    require(p, s, stage)
    if not final:
        invalidate(s, stage)
    if "preset" in cfg:
        write(folder / "config.json", cfg)
    item = {
        "settings": cfg,
        "file": str((folder / "film.mp4").relative_to(p)),
        "inputs": snapshot,
    }
    s["renders"][stage] = item
    item["files"] = (
        files(p, s, stage) if not final else {"film.mp4": digest(folder / "film.mp4")}
    )
    frames = 0
    shots = []
    for shot in tl["shots"]:
        shots.append({**shot, "start": frames / fps})
        frames += round(shot["dur"] * fps)
    payload = json.dumps(
        {
            "shots": shots,
            "version": folder.name,
            "fps": fps,
            "summary": config.describe(cfg),
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    page = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    write(
        folder / "review.html",
        page.replace("__RATIO__", f"{w}/{h}").replace("__PAYLOAD__", payload),
    )
    write(folder / "manifest.json", item)
    write(p / "state.json", s)
    for path in folder.glob("*.mov"):
        path.unlink()
    print(folder / "review.html")
