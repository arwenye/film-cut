"""Resolve reusable templates once. Existing projects keep their own settings."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from . import captions

LIBRARY = Path(__file__).resolve().parents[1] / "config.json"
SIZES = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
    "4:3": (1440, 1080),
    "2.39:1": (1912, 800),
}
TEXT = ("style", "pacing", "color", "narration", "music", "transitions")
EXTENSIONS = {
    "music_priority": "story_first",
    "music_sources": {"directory": "", "playlist": [], "prompt": ""},
    "lyrics_mode": "off",
    "translation_language": "简体中文",
    "caption_styles": captions.STYLES,
}


def merge(base, update):
    result = base.copy()
    for k, v in update.items():
        result[k] = (
            merge(result[k], v)
            if isinstance(result.get(k), dict) and isinstance(v, dict)
            else v
        )
    return result


GROUPS = {
    "brief": (*TEXT, "target_seconds", "music_priority"),
    "edit": ("aspect_ratio", "framing", "fps", "shot_seconds"),
    "screen": (
        "subtitle_size",
        "duck_db",
        "music_sources",
        "lyrics_mode",
        "translation_language",
        "caption_styles",
    ),
}
# Old projects have no config and no config hashes in their review receipts.
LEGACY = {
    "aspect_ratio": "16:9",
    "framing": "pad",
    "fps": 25,
    "subtitle_size": 52,
    "duck_db": -12,
}


def load(path):
    def unique(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError(f"重复的配置项 {k}")
            result[k] = v
        return result

    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        if not isinstance(obj, dict):
            raise TypeError("配置必须是 JSON 对象")
        return obj
    except (ValueError, TypeError) as e:
        raise ValueError(f"{path} 配置错误，{e}") from e


def validate(cfg):
    keys = {"preset"}.union(*GROUPS.values())
    if mismatch := keys.symmetric_difference(cfg):
        raise ValueError(f"配置项缺失或不支持 {', '.join(sorted(mismatch))}")
    if cfg["music_priority"] not in ("story_first", "bgm_first"):
        raise ValueError("music_priority 请选择 story_first 或 bgm_first")
    if cfg["lyrics_mode"] not in ("off", "original", "translation", "bilingual"):
        raise ValueError("lyrics_mode 请选择 off、original、translation 或 bilingual")
    sources = cfg["music_sources"]
    if not (
        isinstance(sources, dict)
        and set(sources) == {"directory", "playlist", "prompt"}
        and all(isinstance(sources[k], str) for k in ("directory", "prompt"))
        and isinstance(sources["playlist"], list)
        and all(
            isinstance(track, str) and track.strip() for track in sources["playlist"]
        )
    ):
        raise ValueError(
            "music_sources 需要 directory、prompt 字符串和 playlist 字符串数组"
        )
    captions.styles(cfg)
    for k in ("preset", "translation_language", *TEXT):
        if not isinstance(cfg[k], str) or not cfg[k].strip():
            raise ValueError(f"{k} 需要非空文字")
    for k, allowed in (
        ("aspect_ratio", tuple(SIZES)),
        ("framing", ("pad", "crop")),
        ("fps", (24, 25, 30, 50, 60)),
    ):
        if cfg[k] not in allowed or type(cfg[k]) is not type(allowed[0]):
            raise ValueError(f"{k} 请选择 {allowed}")
    for k, lo, hi in (
        ("target_seconds", 1, 86400),
        ("subtitle_size", 16, 120),
        ("duck_db", -60, 0),
    ):
        v = cfg[k]
        if (
            type(v) not in (int, float)
            or not lo <= v <= hi
            or (k == "subtitle_size" and type(v) is not int)
        ):
            raise ValueError(f"{k} 超出允许范围 {lo}–{hi} 或类型错误")
    pair = cfg["shot_seconds"]
    if not (
        isinstance(pair, list)
        and len(pair) == 2
        and all(type(v) in (int, float) for v in pair)
        and 0 < pair[0] <= pair[1] <= 86400
    ):
        raise ValueError("shot_seconds 需要 [最短秒数, 最长秒数]，均为正数")
    return cfg


def template(name=None):
    library = load(LIBRARY)
    if (
        set(library) != {"default_preset", "defaults", "presets"}
        or not isinstance(library["defaults"], dict)
        or not isinstance(library["presets"], dict)
    ):
        raise ValueError("根配置需要 default_preset、defaults 和 presets")
    presets = library["presets"]
    key = library["default_preset"] if name is None else name
    if (
        not isinstance(key, str)
        or key not in presets
        or not isinstance(presets[key], dict)
    ):
        raise ValueError(f"未知预设 {key}，可选 {', '.join(presets)}")
    return validate(
        merge(merge(EXTENSIONS, library["defaults"]), {**presets[key], "preset": key})
    )


def project(p):
    path = p / "config.json"
    if path.exists():
        return validate(merge(EXTENSIONS, load(path)))
    state_path = p / "state.json"
    if state_path.exists() and load(state_path).get("config_required"):
        raise ValueError("缺失工程 config.json，请从 history 或已输出的版本中恢复")
    timeline = p / "edit/timeline.json"
    fps = load(timeline).get("fps", 25) if timeline.is_file() else 25
    return {**LEGACY, "fps": fps}


def review_hash(cfg, stage, *, legacy=False):
    if stage not in GROUPS or "preset" not in cfg:
        return None
    # Keep historical receipts valid when the new options retain their legacy behavior.
    subset = {
        k: cfg[k]
        for k in GROUPS[stage]
        if k not in EXTENSIONS or cfg[k] != EXTENSIONS[k]
    }
    if not legacy:
        # Search preferences do not change an approved cut. Used cues and their
        # actual source records are checked separately in core.input_hashes.
        subset.pop("music_sources", None)
        if cfg["lyrics_mode"] not in ("bilingual", "translation"):
            subset.pop("translation_language", None)
    elif cfg["music_priority"] == "bgm_first" and stage == "edit":
        subset["music_sources"] = cfg["music_sources"]
    return hashlib.sha256(json.dumps(subset, sort_keys=True).encode()).hexdigest()


def size(cfg, final=True, *, uhd=False):
    w, h = SIZES[cfg["aspect_ratio"]]
    if final and uhd:
        return (3840, 1606) if cfg["aspect_ratio"] == "2.39:1" else (2 * w, 2 * h)
    # H.264 4:2:0 requires even dimensions. Keep exact ratios in the proxies.
    if final:
        return w, h
    if cfg["aspect_ratio"] == "4:5":
        return 544, 680
    return w // 2, h // 2


def describe(cfg):
    if "preset" not in cfg:
        return "旧工程 · 16:9 · 帧率沿用剪辑单"
    return (
        ("配乐优先" if cfg["music_priority"] == "bgm_first" else "故事优先")
        + " · "
        + f"{cfg['style']} · 目标 {cfg['target_seconds']:g} 秒 · "
        f"{cfg['aspect_ratio']} · {cfg['framing']} · {cfg['fps']} fps"
    )


def seconds(text):
    unit = text[-1:].lower()
    scale = {"s": 1, "m": 60, "h": 3600}
    try:
        n = float(text[:-1] if unit in scale else text) * scale.get(unit, 1)
    except ValueError as e:
        raise argparse.ArgumentTypeError("时长示例 90、90s、3m、1.5h") from e
    if not math.isfinite(n) or not 1 <= n <= 86400:
        raise argparse.ArgumentTypeError("时长范围 1–86400 秒")
    return int(n) if n.is_integer() else n


def options(cmd, *, existing=False):
    group = cmd.add_mutually_exclusive_group()
    group.add_argument(
        "--preset",
        help="沿用本片个人设置，只换创作风格" if existing else "新建时套用完整预设",
    )
    if existing:
        group.add_argument(
            "--full-preset",
            help="整套重置，包括本片歌单、字幕和画幅。先用 --dry-run 预览",
        )
    cmd.add_argument("--config", type=Path, help="以 JSON 文件覆盖部分参数")
    cmd.add_argument(
        "--duration",
        dest="target_seconds",
        type=seconds,
        help="目标时长，如 90s 或 20m",
    )
    cmd.add_argument("--aspect", dest="aspect_ratio", choices=SIZES)
    cmd.add_argument("--framing", choices=("pad", "crop"))
    cmd.add_argument("--fps", type=int)
    cmd.add_argument("--style", help="本片的风格描述")
    cmd.add_argument("--music-priority", choices=("story_first", "bgm_first"))
    cmd.add_argument("--music-dir", help="本地授权曲库，项目内相对路径或绝对路径")
    cmd.add_argument(
        "--track",
        action="append",
        help="歌名、音频 ID 或本地文件，可重复以替换候选清单",
    )
    cmd.add_argument("--music-prompt", help="本片选曲与使用意图")
    cmd.add_argument(
        "--lyrics-mode", choices=("off", "original", "translation", "bilingual")
    )
    cmd.add_argument("--translation-language")


def resolve(args, p=None):
    overrides = load(args.config.expanduser()) if args.config else {}
    if "preset" in overrides and not isinstance(overrides["preset"], str):
        raise ValueError("preset 必须是预设名称")
    preset = overrides.pop("preset", None)
    flags = {
        k: getattr(args, k)
        for k in (
            "target_seconds",
            "aspect_ratio",
            "framing",
            "fps",
            "style",
            "music_priority",
            "lyrics_mode",
            "translation_language",
        )
        if getattr(args, k) is not None
    }
    sources = {
        k: v
        for k, v in (
            ("directory", args.music_dir),
            ("playlist", args.track),
            ("prompt", args.music_prompt),
        )
        if v is not None
    }
    if sources:
        flags["music_sources"] = sources
    full = getattr(args, "full_preset", None)
    if p is not None and not (
        args.config or args.preset is not None or full is not None or flags
    ):
        return project(p)
    if p is None:
        base = template(args.preset if args.preset is not None else preset)
    elif full is not None:
        base = template(full)
    else:
        base = project(p)
        if "preset" not in base:
            base = {**template(preset), **base}
        if args.preset is not None:
            style = template(args.preset)
            base.update({k: style[k] for k in ("preset", *TEXT, "shot_seconds")})
    if preset is not None and args.preset is None and preset != base["preset"]:
        raise ValueError("切换预设请使用 --preset。局部调整文件中请省略 preset")
    return validate(merge(merge(base, overrides), flags))
