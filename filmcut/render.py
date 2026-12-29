"""Frame-quantized, local renders. Work in unique folders, never overwrite a cut."""

import json
from copy import deepcopy
from pathlib import Path

from . import (
    captions,
    config,
    delivery,
    grading,
    joins,
    motion,
    music,
    music_ambience,
    revision,
    still,
)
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
    num,
    probe,
    read,
    require,
    run,
    shot_edges,
    stamp,
    state,
    write,
)
from .edit import plan, validate_layer
from .media import verify_source
from .music_scoring import bridge_gaps, score


def picture_filters(
    folder,
    shot,
    source,
    fps,
    width,
    height,
    framing,
    rec709=False,
    tr=None,
    *,
    single=False,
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
    vf = [] if single else [f"fps={fps}"]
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
    if single:
        return vf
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
        f"{dst.name} 实际帧数不足或超出预期（{stream.get('nb_frames', 0)}/{n}），请检查入出点或可变帧率",
    )


def duck(protect, amount):
    # Piecewise-linear gain, evaluated in the film clock. min() handles overlaps.
    factors = []
    for a, b in protect:
        g = 10 ** (amount / 20)
        attack, release = music.ATTACK, music.RELEASE
        factors.append(
            f"1-{1 - g}*clip(min((t-{a}+{attack})/{attack},({b}+{release}-t)/{release}),0,1)"
        )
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
    interval=None,
):
    # Local reviews keep fades and ducking on the film clock until the last trim.
    if interval:
        origin, first, last, fps = interval

        def overlaps(c):
            return c["at"] < last / fps and c["at"] + c["dur"] > first / fps

        layers = [c for c in layers if overlaps(c)]
        cues = [c for c in cues if overlaps(c)]
    # The intermediate already has a fixed pixel format and size. A change in
    # camera matrix tags must not reset the frame counters in trim and setpts.
    args = (["-reinit_filter:v", 0] if interval else []) + ["-i", picture]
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
            local = music.duck_windows(protect, c)
            if local:
                chain.append(duck(local, c["duck_db"]))
        if interval:
            chain.extend(
                [
                    f"atrim=start_sample={round(first * 48000 / fps)}:end_sample={round(last * 48000 / fps)}",
                    "asetpts=PTS-STARTPTS",
                ]
            )
        graph.append(prefix + ",".join(chain) + f"[s{i}]")
    count = len(layers) + len(cues)
    base = "[0:a:0]"
    if interval:
        graph.append(
            f"{base}atrim=start_sample={round((first - origin) * 48000 / fps)}:end_sample={round((last - origin) * 48000 / fps)},asetpts=PTS-STARTPTS[base]"
        )
        base = "[base]"
    inputs = base + "".join(f"[s{i}]" for i in range(1, count + 1))
    graph.append(
        inputs
        + f"amix=inputs={count + 1}:duration=first:normalize=0,alimiter=limit=0.85:level=0:latency=1,apad,atrim=duration={d}[mix]"
    )
    script = "mix.ffgraph" if output == "film.mp4" else Path(output).stem + ".ffgraph"
    write(folder / script, ";".join(graph))
    filters = []
    if interval:
        filters = [
            f"trim=start_frame={first - origin}:end_frame={last - origin}",
            f"settb=1/{fps}",
            f"setpts=N+{first}",
        ]
    if caption:
        filters.append("ass=captions.ass")
    if interval:
        filters.append("setpts=N")
    video = (
        [
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            16 if final else 20,
            *(grading.SIGNAL_709 if rec709 else []),
        ]
        if filters and not tr
        else ["-c:v", "copy"]
    )
    if interval:
        video += ["-r", fps, "-fps_mode", "cfr"]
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


def music_preview(p, order=None, rests=None, *, arc=None, ambience=None):
    """Audition against the approved rough. It already contains the original layers."""
    s = state(p)
    check(current(p, s) in ("screen", "final"), "先确认当前原声粗剪，再试听配乐")
    check(
        arc is None or not (order or rests),
        "整片计划请单独试听，不叠加 --order 或 --rest",
    )
    rough = s["renders"]["rough"]["file"]
    cfg = config.project(p)
    tl, data, d, cues, protect = plan(p, cfg=cfg, music_only=True)
    original = read(p / "edit/music.json")
    base = original["cues"]
    folder = p / "cache/music" / stamp()
    folder.mkdir(parents=True)
    bridges = []
    if arc is not None:
        curve = read(p / arc)
        options, points, bridges = score(p, curve, base, data, d, protect)
        check(
            ambience is None or bridges, "请在需要寻找环境声的留白段标记 bridge 为 true"
        )
        write(folder / "plan.json", curve)
    else:
        check(cues, "请先选择有使用依据的音乐段落，或用 --plan 试听整片计划")
        if ambience is not None:
            check(rests or not order, "换序借声请同时指定 --rest")
            bridges = rests or bridge_gaps(base)
    extra, notes = [], []
    if bridges:
        extra, notes = music_ambience.find(
            p, folder, p / rough, tl, data, d, protect, bridges, ambience
        )
        for layer in extra:
            validate_layer(data, layer, d, ambience=True)
        if arc is None and not rests:
            # Only open a new gap if there is actually sound to try in it.
            rests = [(c["at"], c["at"] + c["dur"]) for c in extra]
    if arc is None:
        options, points = (
            (base, [])
            if bridges and not rests
            else music.audition(
                p,
                base,
                data,
                tl,
                d,
                protect,
                cfg.get("music_priority") == "bgm_first",
                order,
                rests,
            )
        )

    for c in options:
        validate_layer(data, c, d)
        num(c.get("duck_db", cfg["duck_db"]), -60, 0)
    if arc is not None:
        cuts = shot_edges(tl["shots"], tl["fps"])
        music.music_notes(
            p, data, d, cuts[:-1], protect, tl, trial=(options, folder, points)
        )
    points.extend(notes)
    if arc is not None:
        points.sort(key=lambda point: point["current"][0])
    files = {"原声": "../../../" + rough, "当前": "film.mp4"}
    mix(p, folder, data, [], cues, protect, d, False, False, picture=p / rough)
    changed = options != base
    trial = [{"duck_db": cfg["duck_db"], **c} for c in options]
    if changed:
        files["建议"] = "audition.mp4"
        mix(
            p,
            folder,
            data,
            [],
            trial,
            protect,
            d,
            False,
            False,
            files["建议"],
            picture=p / rough,
        )
        write(folder / "music.json", {**original, "cues": options})
    if extra:
        files["加环境声"] = "room.mp4"
        mix(
            p,
            folder,
            data,
            extra,
            trial,
            protect,
            d,
            False,
            False,
            files["加环境声"],
            picture=p / rough,
        )
        candidate = read(p / "edit/timeline.json")
        candidate.setdefault("layers", []).extend(extra)
        write(folder / "timeline.json", candidate)
    for key in {c["id"] for c in [*options, *extra]}:
        verify_source(key, data[key])
    check(
        s == state(p)
        and current(p, s) in ("screen", "final")
        and original == read(p / "edit/music.json")
        and cfg == config.project(p),
        "工程已变，重新试听",
    )
    template = Path(__file__).with_name("listen.html").read_text(encoding="utf8")
    payload = json.dumps([files, points], ensure_ascii=False).replace("<", "\\u003c")
    write(folder / "index.html", template.replace("__MUSIC__", payload))
    return {
        "review": (folder / "index.html").relative_to(p).as_posix(),
        "changed": changed or bool(extra),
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


def assemble(
    p, folder, tl, data, cfg, cards, d, w, h, final, rec709, tr, interval=None
):
    """Only decode intersecting shots. Retain neighbours for overlap and sound handles."""
    fps = tl["fps"]
    listing = []
    start = 0
    origin = None
    names = []
    with motion.frames(p, folder, cards, fps, d, w, h) as directory:
        for i, shot in enumerate(tl["shots"]):
            n = round(shot["dur"] * fps)
            if interval and (start + n <= interval[0] or start >= interval[1]):
                start += n
                continue
            if origin is None:
                origin = start
            name = f"{i:05}.mov"
            names.append(name)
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
            spans = list(motion.layers(cards, start, n))

            def filters(item, src, base=shot):
                # Re-selecting a different frame of this take should keep its look.
                if item["id"] == base["id"]:
                    item = {
                        **{
                            k: base[k]
                            for k in ("grade", "color", "framing")
                            if k in base
                        },
                        **item,
                    }
                return picture_filters(
                    folder,
                    item,
                    src,
                    fps,
                    w,
                    h,
                    cfg["framing"] if item["id"] == base["id"] else "pad",
                    True,
                    tr,
                    single=True,
                )

            def paint(inputs, graph, stream, spans=spans, shot=shot, offset=start):
                if "still_frame" in shot:
                    stream = still.paint(
                        inputs,
                        graph,
                        stream,
                        shot["still_frame"],
                        offset,
                        fps,
                        data,
                        filters,
                    )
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
                paint if spans or "still_frame" in shot else None,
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
    for name in names:
        (folder / name).unlink()
    return origin


def window(p, folder, timeline, cfg, start, end, output="preview.mp4"):
    """Same cuts, mix and graphics as screen. No approval or edit writes."""
    folder.mkdir(exist_ok=True, parents=True)
    tl, data, d, cues, protect = plan(
        p, True, cfg, trial=deepcopy(timeline), preview_folder=folder
    )
    fps = tl["fps"]
    first = round(num(start, 0, d) * fps)
    last = round(num(end, 0, d + 0.00001) * fps)
    check(last > first, "请提供片内至少一帧的区间")
    cards = motion.active(p, fps, d)
    rec709 = bool(cards) or any(
        "color" in s or data[s["id"]]["transfer"] in delivery.CURVES
        for s in tl["shots"]
    )
    cards = [c for c in cards if c["start"] < last and c["start"] + c["count"] > first]
    w, h = config.size(cfg, False)
    origin = assemble(
        p, folder, tl, data, cfg, cards, d, w, h, False, rec709, None, (first, last)
    )
    mix(
        p,
        folder,
        data,
        tl.get("layers", []),
        cues,
        protect,
        (last - first) / fps,
        captions.export(p, folder, d, cfg, cues),
        False,
        output,
        rec709=rec709,
        interval=(origin, first, last, fps),
    )
    video = probe(p, folder / output)["streams"][0]
    check(
        int(video.get("nb_frames", 0)) == last - first
        and abs(float(video["duration"]) - (last - first) / fps) < 0.001,
        "局部预览帧数异常，请检查源文件",
    )
    (folder / "picture.mov").unlink()
    return {
        "review": (folder / output).relative_to(p).as_posix(),
        "frames": last - first,
    }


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
    review = {}
    tl, data, d, cues, protect = plan(p, finish, cfg, review=review)
    subtitles = []
    if finish and not hdr:
        events, _ = captions.tracks(p, cfg, cues, d)
        subtitles = captions.check_fonts(p, cfg, events, layers=not final)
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
    notes = delivery.notes(tl["shots"], sources, w, h, cfg["framing"], uhd, tr, has_hdr)
    if cards:
        notes.append(
            f"动态包装 {len(cards)} 处，已叠入画面。请检查人名、数据来源和字幕遮挡。"
        )
        write(folder / "motion.json", config.load(p / motion.TRACK))
    assemble(p, folder, tl, data, cfg, cards, d, w, h, final, rec709, tr)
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
    shots = tl["shots"]
    payload = json.dumps(
        {
            "shots": [
                dict(start=start, **{k: shot[k] for k in ("id", "in", "dur", "why")})
                for shot, start in zip(shots, shot_edges(shots, fps))
            ],
            "version": folder.name,
            "fps": fps,
            **review,
            "summary": config.describe(cfg),
            "intent": {k: cfg[k] for k in config.TEXT if k in cfg},
            "audition": audition,
            "spec": spec,
            "warnings": notes,
            "subtitles": subtitles,
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    page = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    if subtitles:
        # Reuse the assembled proxy, without exporting the unprocessed production audio.
        ff(
            p,
            "-i",
            "picture.mov",
            "-map",
            "0:v:0",
            "-c:v",
            "copy",
            "-an",
            "-map_metadata",
            "-1",
            "-movflags",
            "+faststart",
            "placement.mp4",
            cwd=folder,
        )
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
