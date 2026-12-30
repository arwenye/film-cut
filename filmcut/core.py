"""Local project, immutable review receipts and a small, explicit state machine."""

import hashlib
import json
import math
import shutil
import subprocess
import uuid
from bisect import bisect_right
from datetime import UTC, datetime
from itertools import accumulate
from pathlib import Path

from . import captions, config

STAGES = {
    "brief": ("brief.md",),
    "select": ("edit/catalog.json", "edit/selects.md"),
    "edit": ("edit/story.md", "edit/timeline.json"),
    "rough": (),
    "screen": ("edit/music.json", "edit/subtitles.srt", "edit/mix.md"),
}
TITLES = dict(
    zip(
        STAGES,
        ["创作方向", "素材与隐私", "故事与镜头表", "无配乐粗剪", "混音与字幕审片"],
    )
)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def num(x, low=0, high=1e9):
    check(
        type(x) in (int, float) and math.isfinite(x) and low <= x <= high,
        f"数值 {x} 应在 {low} 到 {high} 之间",
    )
    return x


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    tmp.write_text(value, encoding="utf8")
    tmp.replace(path)


def html_template(name):
    return Path(__file__).with_name(name).read_text(encoding="utf8")


def write_page(path, template, data):
    # A note or filename containing </script> must stay inside the data block.
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    write(path, template.replace("__DATA__", payload))


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def stamp():
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def run(p, args, cwd=None, *, stderr=False):
    cmd = list(map(str, args))
    with (p / "logs/commands.jsonl").open("a", encoding="utf8") as log:
        log.write(
            json.dumps(
                {"at": stamp(), "cwd": str(cwd or Path.cwd()), "cmd": cmd},
                ensure_ascii=False,
            )
            + "\n"
        )
        result = subprocess.run(
            cmd,
            check=False,
            cwd=cwd,
            capture_output=True,
            encoding="utf8",
            errors="replace",
        )
        log.write(
            json.dumps(
                {"code": result.returncode, "stderr": result.stderr},
                ensure_ascii=False,
            )
            + "\n"
        )
    check(
        not result.returncode,
        f"{cmd[0]} 失败，见 logs/commands.jsonl\n{result.stderr.strip().splitlines()[-1][:200] if result.stderr.strip() else result.returncode}",
    )
    return result.stderr if stderr else result.stdout


def ff(p, *args, cwd=None, level="error"):
    return run(
        p, ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", level, "-n", *args], cwd
    )


def probe(p, path):
    return json.loads(
        run(
            p,
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                path,
            ],
        )
    )


def init(p, idea, cfg=None):
    cfg = config.template() if cfg is None else config.validate(cfg)
    check(not p.exists(), "项目目录已存在，请另取名称，或对旧项目运行 status")
    for folder in (
        "references",
        "raw",
        "music",
        "edit",
        "edit/lyrics",
        "renders",
        "logs",
        "history",
        "cache",
    ):
        (p / folder).mkdir(parents=True, exist_ok=True)
    write(p / ".gitignore", "*\n")
    write(p / "config.json", cfg)
    write(
        p / "brief.md",
        f"""# {idea or "未命名影片"}

一句话想法：{idea}
观众与观看场合：待定
看完想留下的一个感受：待定
哪个动作或声音能让人感到它？想保留什么、避免什么？
不能公开的人、地点和声音：待核实
这次先交什么、剪到哪里停？
谁的声音带故事？需要哪些字幕和译文？
本片的风格、节奏、声音与交付参数见 [工程配置](config.json)。
本片独有的叙事线索与需要破例的地方：待定
""",
    )
    write(
        p / "project.md",
        "# 导演工作笔记\n\n记录本片决定、待核事项和下次起点。审核记录见 history/。\n"
        "确认的偏好写清具体做法、适用风格和段落，标上版本与时间码。\n",
    )
    write(
        p / "edit/selects.md",
        """# 候选段落（按源时间填写，记录未看范围）

|素材 ID|入–出秒|具体动作与声音|景别/机位|情绪变化|技术与隐私|取舍理由|
|---|---|---|---|---|---|---|
""",
    )
    write(
        p / "edit/story.md",
        """# 结构与分镜

开头提出什么问题？哪一个动作改变了理解？结尾留给谁？
备选剪法、删掉的好镜头及理由：

|成片时间|章节任务|源 ID 与入出点|动作衔接|声音主角|剪切理由|待核实|
|---|---|---|---|---|---|---|
""",
    )
    write(p / "edit/timeline.json", {"shots": [], "layers": [], "protect": []})
    write(p / "edit/music.json", {"cues": []})
    write(p / "edit/subtitles.srt", "")
    write(p / "edit/narration.srt", "")
    write(
        p / "edit/mix.md",
        "# 审片记录\n\n现场声、曲目授权与范围、对白可懂度、歌词冲突、字幕人名、肤色、隐私、交付规格：待核对\n",
    )
    write(p / "state.json", {"approvals": {}, "renders": {}, "config_required": True})
    return {"project": str(p), "stage": "brief"}


def state(p):
    check((p / "state.json").is_file(), "找不到项目 state.json，请核对项目路径")
    return read(p / "state.json")


def differences(before, after, prefix=""):
    result = {}
    for key in sorted(before.keys() | after.keys()):
        name = prefix + key
        old, new = before.get(key), after.get(key)
        if isinstance(old, dict) and isinstance(new, dict):
            result.update(differences(old, new, name + "."))
        elif key not in before or key not in after or old != new:
            result[name] = new
    return result


def configure(p, cfg, dry_run=False):
    s = state(p)
    before = config.project(p)
    result = {"changed": differences(before, cfg)}
    if dry_run:
        result["preview"] = True
    if cfg != before:
        config.validate(cfg)
        for stage in config.GROUPS:
            rec = s["approvals"].get(stage) or s["renders"].get(stage)
            legacy = bool(rec and rec.get("scope") != 2)
            if config.review_hash(before, stage, legacy=legacy) != config.review_hash(
                cfg, stage, legacy=legacy
            ):
                result["review_from"] = stage
                break
        if not dry_run:
            folder = p / "history" / stamp()
            if (p / "config.json").exists():
                write(folder / "config-before.json", before)
            write(folder / "config-after.json", cfg)
            write(p / "config.json", cfg)
            if not s.get("config_required"):
                s["config_required"] = True
                write(p / "state.json", s)
    return result


LIBRARY = "edit/music-library.json"
MUSIC = "edit/music.json"


def used_library(p, cues):
    library = read(p / LIBRARY) if (p / LIBRARY).is_file() else {}
    keys = {c["id"] for c in cues}
    return {k: library[k] for k in sorted(keys) if k in library}


def stage_inputs(p, stage, cfg, *, legacy=False):
    paths = list(STAGES[stage])
    if stage == "edit" and cfg.get("music_priority") == "bgm_first":
        paths.append(MUSIC)
    if stage == "screen":
        from .motion import TRACK

        if (p / TRACK).exists():
            paths.append(TRACK)
        if (p / "edit/narration.srt").exists():
            paths.append("edit/narration.srt")
        mode = cfg.get("lyrics_mode", "off")
        if mode != "off":
            if legacy:
                lyrics = sorted((p / "edit/lyrics").glob("*.srt"))
            else:
                keys = (
                    sorted({c["id"] for c in read(p / MUSIC)["cues"]})
                    if (p / MUSIC).is_file()
                    else []
                )
                lyrics = [
                    captions.song_path(p, key, role == "translation")
                    for key in keys
                    for role in captions.song_roles(cfg, key)
                ]
            paths.extend(f.relative_to(p).as_posix() for f in lyrics if f.is_file())
    if legacy and MUSIC in paths and (p / LIBRARY).is_file():
        paths.append(LIBRARY)
    return paths


def data_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def input_hashes(p, stage, cfg, *, legacy=False):
    """Review and render must agree on the sources that contribute to this version."""
    paths = stage_inputs(p, stage, cfg, legacy=legacy)
    if any(not (p / name).is_file() for name in paths):
        return None
    result = {name: digest(p / name) for name in paths}
    if stage == "screen":
        from . import motion

        if motion.TRACK in paths:
            result["motion#engine"] = motion.version()
    if MUSIC in paths:
        cues = read(p / MUSIC)["cues"]
        if not legacy and (tracks := used_library(p, cues)):
            result[LIBRARY] = data_hash(tracks)
        if stage == "edit":
            anchors = [
                {
                    k: c.get(k)
                    for k in ("id", "at", "in", "dur", "bpm", "first", "beats")
                }
                for c in cues
            ]
            result[MUSIC] = data_hash(anchors)
    if sha := config.review_hash(cfg, stage, legacy=legacy):
        result["config.json#" + stage] = sha
    return result


def files(p, s, stage, *, legacy=False):
    result = input_hashes(p, stage, config.project(p), legacy=legacy)
    if result is None:
        return None
    if stage in ("rough", "screen"):
        rec = s["renders"].get(stage)
        if not rec:
            return None
        for name in (rec["file"], rec.get("audition")):
            if name:
                if not (p / name).is_file():
                    return None
                result[name] = digest(p / name)
    return result


def progress(p, s):
    for stage in STAGES:
        rec = s["approvals"].get(stage)
        if not rec:
            return stage, []
        actual = files(p, s, stage, legacy=rec.get("scope") != 2) or {}
        old = rec["files"]
        if actual != old:
            return stage, sorted(
                k for k in actual.keys() | old.keys() if actual.get(k) != old.get(k)
            )
    return "final", []


def current(p, s):
    return progress(p, s)[0]


def require(p, s, target):
    actual = current(p, s)
    check(actual == target, f"目前应处理 {actual}，无法执行 {target}。请查看 status")


def invalidate(s, stage):
    for name in list(STAGES)[list(STAGES).index(stage) :]:
        s["approvals"].pop(name, None)
        s["renders"].pop(name, None)
    s["renders"].pop("final", None)


def shot_edges(shots, fps):
    """Return the film clock, including the end, without accumulating fractions."""
    frames = (round(shot["dur"] * fps) for shot in shots)
    return [n / fps for n in accumulate(frames, initial=0)]


def feedback_positions(shots, fps, notes, stage):
    # The page exports milliseconds. Resolve a cut by the same displayed clock.
    edges = [round(t, 3) for t in shot_edges(shots, fps)]
    rows = [
        "|批注|成片秒|版本|镜号|镜头起止秒|前后连看秒|",
        "|---|---|---|---|---|---|",
    ]
    for number, note in enumerate(notes, 1):
        at = note["at"]
        i = min(bisect_right(edges, at), len(shots))
        label = "配乐试听" if note.get("withMusic") else TITLES.get(stage, "成片")
        rows.append(
            f"|{number}|{at:.3f}|{label}|{i}|{edges[i - 1]:.3f}–{edges[i]:.3f}|"
            f"{edges[max(0, i - 2)]:.3f}–{edges[min(len(shots), i + 1)]:.3f}|"
        )
    return "\n".join(rows)


def check_feedback(p, data, result, item):
    check(
        isinstance(data, dict)
        and isinstance(data.get("version"), str)
        and isinstance(data.get("notes"), list),
        "需要审片页导出的版本和意见列表",
    )
    count = len(data["notes"])
    if not result.get("version") or data["version"] != result["version"]:
        return {
            "count": count,
            "matches": False,
            "action": "先按旧版镜头和声音重新定位",
        }
    probe_file = (p / item["file"]).with_name("probe.json")
    duration = float(read(probe_file)["format"]["duration"])
    changes = {}
    tracks = None
    for i, n in enumerate(data["notes"], 1):
        check(
            isinstance(n, dict)
            and isinstance(n.get("text"), str)
            and n["text"].strip(),
            f"第 {i} 条意见缺少内容",
        )
        num(n.get("at"), 0, duration + 0.001)
        check(
            type(n.get("withMusic", False)) is bool
            and (not n.get("withMusic") or item.get("audition")),
            f"第 {i} 条意见的配乐标记与样片不符",
        )
        if "caption" in n:
            move = n["caption"]
            role = move.get("role") if isinstance(move, dict) else None
            check(
                result["stage"] == "screen"
                and role in captions.ROLES
                and role not in changes
                and len(move) > 1
                and set(move)
                <= {
                    "role",
                    "shift",
                    "direction",
                    "font",
                    "font_ko",
                    "font_km",
                    "size",
                    "color",
                }
                and move.get("size", 0) is not None,
                f"第 {i} 条字幕设置无效或重复",
            )
            if tracks is None:
                cfg = config.project(p)
                tracks, _ = captions.tracks(p, cfg, read(p / MUSIC)["cues"], duration)
            patch = {k: v for k, v in move.items() if k != "role"}
            captions.styles(config.merge(cfg, {"caption_styles": {role: patch}}))
            visible = tracks[role]
            if role == "lyrics" or (
                role == "translation" and not {"shift", "direction"}.intersection(patch)
            ):
                visible = visible + tracks.get("lyrics_zh", [])
            check(
                any(a <= n["at"] < b for a, b, _ in visible),
                f"第 {i} 条意见对应的字幕不在画面中",
            )
            changes[role] = patch
    feedback = {"count": count, "matches": True}
    if changes:
        feedback["caption_styles"] = changes
    return feedback


def status(p, notes=None):
    s = state(p)
    now, changed = progress(p, s)
    past = list(STAGES)[: list(STAGES).index(now)] if now != "final" else list(STAGES)
    result = {"stage": now, "state": "export" if now == "final" else "prepare"}
    if past:
        result["last_approved"] = past[-1]
    item = s["renders"].get(now)
    if item and not changed:
        movie = p / item["file"]
        if now == "final":
            changed = [
                name
                for name, sha in item["files"].items()
                if not (movie.parent / name).is_file()
                or digest(movie.parent / name) != sha
            ]
            valid = not changed and "film.mp4" in item["files"]
            if valid and item.get("delivery"):
                result["delivery"] = item["delivery"]
        else:
            actual = files(p, s, now, legacy=item.get("scope") != 2)
            valid = actual == item["files"]
            if actual and not valid:
                changed = sorted(differences(item["files"], actual))
        if valid:
            page = movie.with_name("review.html")
            result.update(
                state="verify" if now == "final" else "review",
                version=movie.parent.name,
                review=(page if page.is_file() else movie).relative_to(p).as_posix(),
            )
        elif not changed:
            changed = [
                item["file"]
                if not movie.is_file() or now == "final"
                else "样片或输入文件"
            ]
    if changed:
        result.update(state="stale", changed=changed[:3], details="status.md")
    if notes:
        feedback = read(notes.expanduser())
        result["feedback"] = check_feedback(p, feedback, result, item)
    labels = {
        "prepare": "待准备",
        "review": "样片待审",
        "stale": "原版本已过期",
        "export": "待导出",
        "verify": "成片待通看",
    }
    title = TITLES.get(now, "高清交付")
    cfg = config.project(p)
    lines = [
        "# 审片台",
        f"## {title} · {labels[result['state']]}",
        config.describe(cfg),
        "",
    ]
    if now == "brief":
        lines.append(
            "先与导演对齐本片意图、边界与第一版范围。复述方案，等明确确认后再剪。"
        )
    if "review" in result:
        lines.append(f"[打开当前版本 {result['version']}]({result['review']})")
    if notes and result["feedback"]["matches"] and feedback["notes"]:
        shots = read(p / "edit/timeline.json")["shots"]
        lines.extend(
            [
                "### 批注定位 · 按导出顺序，切点两边都要回看",
                feedback_positions(shots, cfg["fps"], feedback["notes"], now),
            ]
        )
    if changed:
        lines.append("请从本阶段复核。变更涉及 " + "、".join(changed))
    for stage in STAGES:
        rec = s["approvals"].get(stage)
        mark = "通过" if stage in past else "已过期" if rec else "待处理"
        lines.append(
            f"- {TITLES[stage]} · {mark}" + (f" · {rec['note']}" if rec else "")
        )
    lines.append("旧版保留在 renders/，通看成片后由导演决定是否发布。")
    write(p / "status.md", "\n\n".join(lines) + "\n")
    return result


def render_matches(p, s, stage, snapshot):
    item = s["renders"].get(stage)
    if not item or snapshot is None:
        return False
    if item.get("scope") != 2:
        snapshot = files(p, s, stage, legacy=True)
    return item["files"] == snapshot


def decision(p, stage, note, undo=False):
    from .edit import plan
    from .media import catalog

    s = state(p)
    check(note.strip(), "需要记录导演意见")
    folder = p / "history" / stamp()
    if undo:
        check(stage in s["approvals"], "没有可撤回的确认")
        invalidate(s, stage)
    else:
        require(p, s, stage)
        if stage != "brief":
            catalog(p)
        if stage in ("edit", "rough", "screen"):
            plan(p, stage == "screen")
        snapshot = files(p, s, stage)
        check(snapshot, "缺少审核文件或样片")
        if stage in ("rough", "screen"):
            check(render_matches(p, s, stage, snapshot), "样片或输入已变更，请重新渲染")
        for name in stage_inputs(p, stage, config.project(p)):
            dest = (
                folder
                / ("lyrics" if name.startswith("edit/lyrics/") else "")
                / Path(name).name
            )
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p / name, dest)
        if LIBRARY in snapshot:
            write(folder / Path(LIBRARY).name, used_library(p, read(p / MUSIC)["cues"]))
        if (p / "config.json").is_file():
            write(folder / "config.json", config.project(p))
        saved = s["renders"].get(stage)
        invalidate(s, stage)
        if saved:
            s["renders"][stage] = saved
        s["approvals"][stage] = {
            "scope": 2,
            "id": folder.name,
            "note": note,
            "files": snapshot,
        }
    write(
        folder / "decision.json",
        {"stage": stage, "undo": undo, "note": note, "state": s},
    )
    write(p / "state.json", s)
    return status(p)
