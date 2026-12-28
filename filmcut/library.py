"""Build a separate local-only shortlist without re-scanning picture media."""

import hashlib
from pathlib import Path

from .config import project
from .core import check, read, used_library, write
from .media import AUDIO, record, signature


def shortlist(p):
    cfg = project(p)
    sources = cfg.get("music_sources", {})
    index = p / "edit/catalog.json"
    catalog = read(index) if index.exists() else {}
    choices = {k: r for k, r in catalog.items() if r["kind"] == "audio"}
    seen = {Path(r["path"]): k for k, r in choices.items()}
    directory = sources.get("directory") or "music"
    root = (p / Path(directory).expanduser()).resolve(strict=True)
    check(root.is_dir() and not p.is_relative_to(root), "请指定独立的曲库目录")

    def add(path):
        path = path.resolve(strict=True)
        if path in seen:
            return seen[path]
        check(
            path.is_file() and path.suffix.lower() in AUDIO,
            f"不是支持的音频文件 {path.name}",
        )
        key = hashlib.sha256(str(path).encode()).hexdigest()[:12]
        check(key not in choices and key not in catalog, "曲目 ID 冲突")
        r = record(p, path)
        check(r["kind"] == "audio", "请选择独立音频文件")
        choices[key] = r
        seen[path] = key
        return key

    ranked = []
    unresolved = []
    for path in sorted(root.rglob("*")):
        if (
            path.is_file()
            and path.suffix.lower() in AUDIO
            and path.resolve().is_relative_to(root)
        ):
            add(path)
    for label in sources.get("playlist", []):
        query = label.strip()
        path = Path(query).expanduser()
        if query in choices:
            hits = [query]
        elif path.suffix.lower() in AUDIO and (root / path).is_file():
            hits = [add(root / path)]
        else:
            hits = [
                key
                for key, r in choices.items()
                if query.casefold()
                in (Path(r["path"]).stem.casefold(), Path(r["path"]).name.casefold())
            ]
        if len(hits) == 1:
            ranked.append(hits[0])
        else:
            unresolved.append(
                f"{label} · {'同名，请指定 ID 或路径' if hits else '未找到本地文件'}"
            )
    ordered = list(dict.fromkeys([*ranked, *choices]))
    lines = [
        "# 候选音乐",
        sources.get("prompt", ""),
        "曲目只供选择，写入 music.json 后才能混音。",
    ]
    for key in ordered:
        r = choices[key]
        lines.append(
            f"- {'优先' if key in ranked else '候选'} · {key} · {r['duration']:.2f} s · {r['path']}"
        )
    lines.extend("- 待核实 · " + x for x in unresolved)
    # A new search directory should not silently detach a song already in use.
    selected = used_library(p, read(p / "edit/music.json")["cues"])
    selected.update({k: choices[k] for k in ordered if k not in catalog})
    write(
        p / "edit/music-library.json",
        {k: r for k, r in selected.items() if k not in catalog},
    )
    write(p / "edit/music-list.md", "\n\n".join(lines) + "\n")
    return {
        "tracks": len(ordered),
        "unresolved": len(unresolved),
        "list": "edit/music-list.md",
    }


def include_tracks(p, data, keys):
    library = p / "edit/music-library.json"
    external = read(library) if library.exists() else {}
    for key in keys:
        if key not in data:
            check(key in external, f"曲目 {key} 未登记，请运行 music-list")
            track = external[key]
            check(
                signature(Path(track["path"])) == track["signature"],
                f"曲目 {key} 已更改，请运行 music-list",
            )
            data[key] = track
    return data
