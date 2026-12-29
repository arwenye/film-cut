"""Frame-quantized, local renders. Work in unique folders, never overwrite a cut."""

import json
from pathlib import Path

from . import captions, config, delivery, grading, joins, motion, music, revision
from .core import (
    STAGES,
    check,
    current,
    data_hash,
    digest,
    ff,
    files,
    input_hashes,
    invalidate,
    probe,
    read,
    require,
    run,
    stamp,
    state,
    write,
)
from .edit import plan


def picture_filters(
    folder, shot, source, fps, width, height, framing, rec709=False, tr=None
):
    """Shared by short colour comparisons and every resolution of the approved film."""
    n = round(fps * shot["dur"])
    crop = shot.get("framing", framing) == "crop"
    mode = "increase" if crop else "decrease"
    geometry = (
        f"crop={width}:{height}"
        if crop
        else f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black"
    )
    scale = f"scale={width}:{height}:force_original_aspect_ratio={mode}:force_divisible_by=2"
    vf = [f"fps={fps}"]
    eq = grading.equalizer(shot)
    native = source.get("transfer") in delivery.CURVES
    if native:
        if tr:
            vf += delivery.hdr_filters(source, tr, scale)
        else:
            vf += delivery.review_filters(source) + [scale]
        vf += [geometry, "setsar=1"]
    elif "color" in shot and any(
        shot["color"][k] != grading.NEUTRAL for k in ("match", "look")
    ):
        # Convert before padding so the look can never tint generated black bars.
        lut = grading.cube(folder, shot["color"])
        vf += eq + [
            scale + grading.scale_options(source),
            "format=gbrp16le",
            f"lut3d=file={lut}:interp=tetrahedral",
            "scale=iw:ih:out_color_matrix=bt709:out_range=tv",
            "format=yuv420p",
            geometry,
            "setsar=1",
        ]
    else:
        if rec709 or tr:
            # Concatenated shots share one output matrix, even if only one has a look.
            scale += grading.scale_options(source, rgb=False)
        vf += [scale, geometry, "setsar=1"]
        if not tr or eq:
            vf += ["format=yuv420p", *eq]
    if tr:
        if not native:
            vf += delivery.promote(tr)
        vf.append(
            f"setparams=range=limited:color_primaries=bt2020:color_trc={tr}:colorspace=bt2020nc"
        )
    elif rec709:
        vf.append(delivery.REC709)
    fade = shot.get("fade_black", 0)
    if fade:
        vf.extend([f"fade=t=in:d={fade}", f"fade=t=out:st={n / fps - fade}:d={fade}"])
    return vf + [
        "tpad=stop_mode=clone:stop=2",
        f"trim=end_frame={n}",
        "setpts=PTS-STARTPTS",
    ]


def segment(
    p,
    dst,
    shot,
    data,
    fps,
    width,
    height,
    final,
    framing,
    rec709=False,
    prev=None,
    nxt=None,
    tr=None,
    paint=None,
):
    n = round(fps * shot["dur"])
    d = n / fps

    def filters(part, source):
        return picture_filters(
            dst.parent, part, source, fps, width, height, framing, rec709, tr
        )

    joined = (prev and "transition" in prev) or (nxt and "transition" in shot)
    if joined:
        args = joins.graph(
            shot, prev, nxt, data, fps, filters, hdr=bool(tr), paint=paint
        )
    else:
        source = data[shot["id"]]
        inputs = [["-ss", shot["in"], "-t", d, "-i", source["path"]]]
        if "audio_id" in shot:
            inputs.append(
                [
                    "-ss",
                    shot["audio_in"],
                    "-t",
                    d,
                    "-i",
                    data[shot["audio_id"]]["path"],
                ]
            )
            amap = "1:a:0"
        elif source["audio"]:
            amap = "0:a:0"
        else:
            inputs.append(["-f", "lavfi", "-t", d, "-i", "anullsrc=r=48000:cl=stereo"])
            amap = "1:a:0"
        af = f"aresample=48000,asetpts=PTS-STARTPTS,volume={shot.get('db', 0)}dB,apad,atrim=end_sample={round(48000 * d)}"
        vf = ",".join(filters(shot, source))
        if paint:
            graph = [f"[0:V:0]{vf}[picture]"]
            stream = paint(inputs, graph, "picture")
            maps = ["-filter_complex", ";".join(graph), "-map", f"[{stream}]"]
        else:
            maps = ["-map", "0:V:0", "-vf", vf]
        args = [arg for src in inputs for arg in src] + maps + ["-map", amap, "-af", af]
    video = (
        delivery.encoder(tr)
        if tr
        else [
            "-c:v",
            "libx264",
            *(grading.SIGNAL_709 if rec709 else []),
            "-crf",
            15 if final else 20,
            "-preset",
            "veryfast",
        ]
    )
    ff(
        p,
        *args,
        *video,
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
        dst.name,
        cwd=dst.parent,
    )
    stream, audio = probe(p, dst)["streams"][:2]
    if tr:
        check(
            stream.get("pix_fmt") == delivery.PIXEL
            and stream.get("color_transfer") == tr,
            "HDR 分段信号异常",
        )
    if joined:
        check(
            abs(float(audio["duration"]) - d) <= 0.00005,
            "实际声音余量不足，请缩短声音转场",
        )
    check(
        int(stream.get("nb_frames", 0)) == n,
        f"{dst.name} 实际帧数不足，请检查入出点或可变帧率",
    )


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


def mix(
    p,
    folder,
    data,
    layers,
    cues,
    protect,
    d,
    caption,
    final,
    output="film.mp4",
    *,
    tr=None,
    rec709=False,
    picture="picture.mov",
    stems=False,
):
    args = ["-i", picture]
    graph, tracks = [], []
    for i, c in enumerate([*layers, *cues], 1):
        args += ["-ss", c["in"], "-t", c["dur"], "-i", data[c["id"]]["path"]]
        chain = [
            "aresample=48000",
            "asetpts=PTS-STARTPTS",
            "aformat=channel_layouts=stereo",
        ]
        prefix = f"[{i}:a:0]"
        if stems:
            # Dry clips on a shared clock. Leave gain, fades and ducking editable.
            role = c["role"] if i <= len(layers) else "bgm"
            name = f"{i:03}-{role}.wav"
            tracks.append(name)
            graph.append(prefix + ",".join(chain) + f",asplit=2[dry{i}][wet{i}]")
            graph.append(
                f"[dry{i}]atrim=end_sample={round(c['dur'] * 48000)},"
                f"adelay={round(c['at'] * 48000)}S:all=1,apad,"
                f"atrim=end_sample={round(d * 48000)}[track{i}]"
            )
            prefix = f"[wet{i}]"
            chain = []
        chain.append(f"volume={c['db']}dB")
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
        graph.append(prefix + ",".join(chain) + f"[s{i}]")
    count = len(layers) + len(cues)
    inputs = "[0:a:0]" + "".join(f"[s{i}]" for i in range(1, count + 1))
    graph.append(
        inputs
        + f"amix=inputs={count + 1}:duration=first:normalize=0,alimiter=limit=0.85:level=0:latency=1,apad,atrim=duration={d}[mix]"
    )
    script = "mix.ffgraph" if output == "film.mp4" else "audition.ffgraph"
    write(folder / script, ";".join(graph))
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
            *(grading.SIGNAL_709 if rec709 else []),
        ]
        if caption and not tr
        else ["-c:v", "copy"]
    )
    if tr:
        video += ["-tag:v", "hvc1"]
        # Preserve HDR pixels and supply independently selectable text tracks.
        if caption:
            for j, track in enumerate(sorted(folder.glob("*.srt"))):
                args += ["-i", track.name]
                video += [
                    "-map",
                    f"{count + 1 + j}:s:0",
                    f"-metadata:s:s:{j}",
                    f"handler_name={track.stem}",
                ]
            video += ["-c:s", "mov_text", "-disposition:s", "0"]
    ff(
        p,
        *args,
        "-filter_complex_script",
        script,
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
        output,
        *(
            arg
            for i, name in enumerate(tracks, 1)
            for arg in (
                "-map",
                f"[track{i}]",
                "-map_metadata",
                "-1",
                "-c:a",
                "pcm_s24le",
                "-rf64",
                "auto",
                name,
            )
        ),
        cwd=folder,
    )
    for name in tracks:
        audio = probe(p, folder / name)["streams"][0]
        check(
            int(audio["sample_rate"]) == 48000
            and audio["channels"] == 2
            and int(audio["duration_ts"]) == round(d * 48000),
            f"{name} 分轨长度异常",
        )
    return tracks


def music_preview(p):
    """Use the approved rough cut, which already contains the non-music layers."""
    s = state(p)
    check(current(p, s) in ("screen", "final"), "先确认当前原声粗剪，再试听配乐")
    rough = s["renders"]["rough"]["file"]
    cfg = config.project(p)
    _, data, d, cues, protect = plan(p, cfg=cfg, music_only=True)
    check(cues, "请先在 edit/music.json 选择有使用依据的音乐段落")
    original = read(p / "edit/music.json")
    options, points = [], []
    for cue in cues:
        src = data[cue["id"]]
        info = music.profile_for(p, cue, src)
        candidate, notes = music.suggest(p, cue, cues, src, protect, info)
        options.append(candidate)
        points.append(
            {
                "current": [cue["at"], cue["at"] + cue["dur"]],
                "suggested": [candidate["at"], candidate["at"] + candidate["dur"]],
                "notes": notes,
            }
        )
    folder = p / "cache/music" / stamp()
    folder.mkdir(parents=True)
    mix(p, folder, data, [], cues, protect, d, False, False, picture=p / rough)
    changed = options != cues
    if changed:
        mix(
            p,
            folder,
            data,
            [],
            options,
            protect,
            d,
            False,
            False,
            "audition.mp4",
            picture=p / rough,
        )
    check(
        s == state(p)
        and current(p, s) in ("screen", "final")
        and original == read(p / "edit/music.json")
        and cfg == config.project(p),
        "工程已变，重新试听",
    )
    files = {"原声": "../../../" + rough, "当前": "film.mp4"}
    if changed:
        files["建议"] = "audition.mp4"
        for before, after in zip(original["cues"], options):
            if "duck_db" not in before:
                after.pop("duck_db", None)
        write(folder / "music.json", {**original, "cues": options})
    template = Path(__file__).with_name("listen.html").read_text(encoding="utf8")
    payload = json.dumps([files, points], ensure_ascii=False).replace("<", "\\u003c")
    write(folder / "index.html", template.replace("__MUSIC__", payload))
    return {
        "review": (folder / "index.html").relative_to(p).as_posix(),
        "changed": changed,
    }


def qc(p, folder, total, fps, w, h, tr, rec709, notes):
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
    delivery.verify(v, a, fps, tr, rec709)
    if tr:
        subs = [x for x in info["streams"] if x["codec_type"] == "subtitle"]
        check(
            len(subs) == len(list(folder.glob("*.srt")))
            and all(x["codec_name"] == "mov_text" for x in subs),
            "HDR 字幕轨数量或格式错误",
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
    codec = f"HEVC Main 10 · BT.2020 {delivery.CURVES[tr]}" if tr else "H.264 · SDR"
    memo = "\n".join(f"- {text}" for text in notes)
    write(
        folder / "report.md",
        f"""# 放映检查

{w} × {h} · {fps} fps · {v["nb_frames"]} 帧 · {total:.3f} 秒 · {codec} / AAC 48 kHz

{memo}

综合响度 {loudness} LUFS，真峰值约 {peak} dBTP（静音与极短片段不作参考）。
仅测量。请按发行方规格判断是否返混，检查手机、耳机、音箱和字幕安全区。
未验证授权、人物同意或创作效果，未发布。
""",
    )


def render(
    p, stage, *, uhd=False, hdr=False, stems=False, against=None, allow=(), lock=()
):
    check(not stems or stage != "rough", "分轨请使用 render screen 或 final --stems")
    check(
        stage == "final" or not (uhd or hdr),
        "--4k 和 --hdr 仅用于 render final，审片版保留低清 SDR",
    )
    s = state(p)
    original_state = data_hash(s)
    require(p, s, stage)
    final = stage == "final"
    finish = stage != "rough"
    cfg = config.project(p)

    def inputs():
        result = {}
        for st in STAGES:
            if finish or st != "screen":
                hashes = input_hashes(p, st, cfg)
                check(hashes is not None, f"缺少 {st} 审核输入，请核对工程")
                result.update(hashes)
        return result

    snapshot = inputs()
    tl, data, d, cues, protect = plan(p, finish, cfg)
    sources = [data[x["id"]] for x in tl["shots"]]
    has_hdr = any(x["transfer"] in delivery.CURVES for x in sources)
    tr = delivery.choose(p, tl["shots"], data, hdr)
    fps = tl["fps"]
    cards = motion.active(p, fps, d) if finish else []
    rec709 = not tr and (
        uhd or has_hdr or bool(cards) or any("color" in shot for shot in tl["shots"])
    )
    folder = p / "renders" / (stamp() + "-" + stage)
    w, h = config.size(cfg, final, uhd=uhd)
    spec = f"{w}×{h} · " + (f"HDR {delivery.CURVES[tr]}" if tr else "SDR")
    rev = revision.capture(p, tl, cfg, cues, cards, d, spec, stage)
    revision.preflight(p, against, rev, allow, lock)
    folder.mkdir()
    listing = []
    notes = delivery.notes(tl["shots"], sources, w, h, cfg["framing"], uhd, tr, has_hdr)
    if cards:
        notes.append(
            f"动态包装 {len(cards)} 处，已叠入画面。请检查人名、数据来源和字幕遮挡。"
        )
        write(folder / "motion.json", config.load(p / motion.TRACK))
    start = 0
    with motion.frames(p, folder, cards, fps, d, w, h) as directory:
        for i, shot in enumerate(tl["shots"]):
            name = f"{i:05}.mov"
            with (p / "logs/render.jsonl").open("a", encoding="utf8") as log:
                log.write(
                    json.dumps(
                        {
                            "version": folder.name,
                            "shot": i + 1,
                            "total": len(tl["shots"]),
                            "id": shot["id"],
                        }
                    )
                    + "\n"
                )
            n = round(fps * shot["dur"])
            spans = list(motion.layers(cards, start, n))

            def paint(inputs, graph, stream, spans=spans):
                return motion.overlay(inputs, graph, stream, spans, directory, fps, tr)

            segment(
                p,
                folder / name,
                shot,
                data,
                fps,
                w,
                h,
                final,
                cfg["framing"],
                rec709,
                tl["shots"][i - 1] if i else None,
                tl["shots"][i + 1] if i + 1 < len(tl["shots"]) else None,
                tr,
                paint if spans else None,
            )
            start += n
            listing.append(
                f"file '{name}'\nduration {round(fps * shot['dur']) / fps:.9f}"
            )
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
    for i in range(len(listing)):
        (folder / f"{i:05}.mov").unlink()
    tracks = mix(
        p,
        folder,
        data,
        tl.get("layers", []),
        cues if finish else [],
        protect,
        d,
        finish and captions.export(p, folder, d, cfg, cues),
        final,
        tr=tr,
        rec709=rec709,
        stems=stems,
    )
    audition = not finish and bool(cues)
    if audition:
        mix(
            p,
            folder,
            data,
            tl.get("layers", []),
            cues,
            protect,
            d,
            False,
            False,
            "audition.mp4",
        )
        write(folder / "audition.json", {"cues": cues})
    qc(p, folder, d, fps, w, h, tr, rec709, notes)
    check(
        s == state(p) and cfg == config.project(p) and snapshot == inputs(),
        "渲染时工程发生变化，请重新渲染",
    )
    plan(p, finish)
    require(p, s, stage)
    if not final:
        invalidate(s, stage)
    if "preset" in cfg:
        write(folder / "config.json", cfg)
    item = {
        "scope": 2,
        "settings": cfg,
        "file": str((folder / "film.mp4").relative_to(p)),
        "inputs": snapshot,
    }
    if audition:
        item["audition"] = str((folder / "audition.mp4").relative_to(p))
    s["renders"][stage] = item
    item["files"] = (
        files(p, s, stage) if not final else {"film.mp4": digest(folder / "film.mp4")}
    )
    if final:
        item["delivery"] = spec
        if cards:
            item["files"]["motion.json"] = digest(folder / "motion.json")
        if tr:
            for pattern in ("*.srt", "*.ass"):
                item["files"].update({x.name: digest(x) for x in folder.glob(pattern)})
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
            "audition": audition,
            "spec": spec,
            "warnings": notes,
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    page = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    if stems:
        write(
            folder / "handoff.json",
            {
                "fps": fps,
                "seconds": d,
                "timeline": tl,
                "music": cues,
                "tracks": dict(zip(tracks, [*tl.get("layers", []), *cues])),
            },
        )
        write(
            folder / "handoff.md",
            f"# 声音精修 · {fps} fps\n\n把 picture.mov 和本目录的 WAV 分轨在同一起点对齐。"
            "MOV 自带剪好的主声，WAV 含头尾留白，未加音量、渐变或对白避让。"
            "先降低推子再试听，film.mp4 只用于对照，避免叠音。\n\n"
            "原片与工程请一起保管。换长选段时按 handoff.json 的素材 ID 在原工程找源文件。\n",
        )
    else:
        (folder / "picture.mov").unlink()
    rev.update(version=folder.name, titles=revision.titles(folder), audition=audition)
    manifest = {**item, "revision": rev, "revision_hash": data_hash(rev)}
    if against:
        audit = revision.compare(p, against, folder.name, allow, lock, candidate=rev)
        revision.verify(folder, manifest)
        check(
            cfg == config.project(p) and snapshot == inputs(),
            "比对期间工程发生变化，请重新渲染",
        )
        manifest["comparison"] = audit
    check(data_hash(state(p)) == original_state, "工程状态已改变，未登记本次渲染")
    write(
        folder / "review.html",
        page.replace("__RATIO__", f"{w}/{h}").replace("__PAYLOAD__", payload),
    )
    write(folder / "manifest.json", manifest)
    write(p / "state.json", s)
    result = {
        "stage": stage,
        "review": (folder / "review.html").relative_to(p).as_posix(),
    }
    if against:
        result["comparison"] = audit
    if stems:
        result["handoff"] = (folder / "handoff.md").relative_to(p).as_posix()
    if uhd or hdr:
        result.update(
            delivery=spec,
            file=item["file"],
            report=(folder / "report.md").relative_to(p).as_posix(),
        )
    return result
