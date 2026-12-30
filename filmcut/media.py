"""Read-only ingest. Stable IDs use source paths, never camera basenames alone."""

import hashlib
import html
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import delivery
from .core import check, ff, num, probe, read, stamp, state, write

VIDEO = {
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
    ".mts",
    ".m2ts",
    ".webm",
    ".mxf",
    ".m4v",
    ".3gp",
}
AUDIO = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".aiff", ".opus"}
IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".tif", ".tiff"}


def fingerprint(path):
    # Three short samples avoid a full read of every camera card.
    h = hashlib.sha256()
    size = path.stat().st_size
    with path.open("rb") as f:
        for offset in (0, max(size // 2 - 32768, 0), max(size - 65536, 0)):
            f.seek(offset)
            h.update(f.read(65536))
    return h.hexdigest()


def relink(p, old, new):
    target = Path(new).expanduser().resolve(strict=True)
    check(target.is_dir(), "目标不是目录")
    origin = PureWindowsPath(old) if PureWindowsPath(old).drive else PurePosixPath(old)
    check(origin.is_absolute(), "旧路径须为绝对路径")
    out = p / "edit/catalog.json"
    records = read(out)
    replaced = 0
    for key, r in records.items():
        src = type(origin)(r["path"])
        if not src.is_relative_to(origin):
            continue
        path = target.joinpath(*src.relative_to(origin).parts).resolve(strict=True)
        check(path.is_file() and path.is_relative_to(target), "重连目标无效")
        check(
            signature(path)[0] == r["signature"][0]
            and fingerprint(path) == r["sample"],
            f"{key} 大小或抽样不一致，取消整批重连",
        )
        r.update(path=str(path), signature=signature(path))
        replaced += 1
    check(replaced, "未匹配到旧目录")
    check(
        len({Path(r["path"]) for r in records.values()}) == len(records),
        "多条素材指向同一文件",
    )
    s = state(p)
    roots = []
    for name in s.get("scan_roots", []):
        root = type(origin)(name)
        if root.is_relative_to(origin):
            name = str(target.joinpath(*root.relative_to(origin).parts))
        elif origin.is_relative_to(root):
            roots.append(str(target))
        roots.append(name)
    write(p / "history" / stamp() / "catalog-before.json", read(out))
    write(out, records)
    if roots:
        s["scan_roots"] = list(dict.fromkeys(roots))
        write(p / "state.json", s)
    return {"relinked": replaced, "next": "scan"}


def signature(path):
    st = path.stat()
    return [st.st_size, st.st_mtime_ns]


def verify_source(key, src):
    check(
        signature(Path(src["path"])) == src["signature"],
        f"{key} 的源文件已变化，需重新 scan",
    )


def catalog(p):
    data = read(p / "edit/catalog.json")
    check(data, "素材表为空")
    for key, r in data.items():
        verify_source(key, r)
    return data


def frame(p, src, out, t, width=320, source=None):
    if not out.is_file():
        tmp = out.with_suffix(".part.jpg")
        tmp.unlink(missing_ok=True)
        filters = (
            delivery.review_filters(source)
            if source and source.get("transfer") in delivery.CURVES
            else []
        )
        ff(
            p,
            "-ss",
            f"{t:.6f}",
            "-i",
            src,
            "-frames:v",
            "1",
            "-vf",
            ",".join([*filters, f"scale={width}:-2"]),
            "-q:v",
            "4",
            tmp,
        )
        check(tmp.is_file(), f"{src} {t} 秒无画面")
        tmp.replace(out)


def inspect_range(p, key, start, end, step):
    r = read(p / "edit/catalog.json")[key]
    verify_source(key, r)
    check(
        r["kind"] == "video" and 0 <= start < end <= r["duration"],
        "需要有效的视频时间范围",
    )
    num(step, 0.05)
    check((end - start) / step <= 200, "一次最多 200 张，请缩短范围或加大步长")
    folder = p / "cache" / stamp()
    folder.mkdir()
    for i in range(200):
        t = start + step * i
        if t >= end:
            break
        frame(p, r["path"], folder / f"{key}-{t:010.3f}.jpg", t, 640, r)
    return {"frames": folder.relative_to(p).as_posix()}


def video_stream(info):
    return next(
        (
            s
            for s in info["streams"]
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        {},
    )


def record(p, path):
    info = probe(p, path)
    v = video_stream(info)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    kind = "image" if path.suffix.lower() in IMAGE else "video" if v else "audio"
    check(v or a, "无音视频流")
    fmt = info.get("format", {})
    d = float((v or a).get("duration") or fmt.get("duration") or 0)
    check(kind == "image" or d > 0, "无有效时长")
    return {
        "path": str(path),
        "signature": signature(path),
        "sample": fingerprint(path),
        "kind": kind,
        "duration": d,
        "audio": bool(a),
        "sample_rate": a.get("sample_rate"),
        "width": v.get("width"),
        "height": v.get("height"),
        "fps": v.get("avg_frame_rate"),
        "codec": (v or a).get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
        "range": v.get("color_range"),
        "dolby": any("dv_profile" in side for side in v.get("side_data_list", [])),
        "transfer": v.get("color_transfer"),
        "primaries": v.get("color_primaries"),
        "space": v.get("color_space"),
        "rotation": next(
            (s["rotation"] for s in v.get("side_data_list", []) if "rotation" in s), 0
        ),
        "created": fmt.get("tags", {}).get("creation_time"),
    }


def scan(p, roots, pictures=True, *, replace=False, dry_run=False):
    s = state(p)
    index = p / "edit/catalog.json"
    prior = read(index) if index.exists() else {}
    previous = s.get("scan_roots", [])
    check(not replace or roots, "替换范围时请提供完整的素材目录")
    check(
        roots or previous or not prior,
        "旧工程没有扫描范围，请先指定原来的全部目录，不会推测扫描上级文件夹",
    )
    requested = [Path(x).expanduser().resolve() for x in roots]
    saved = [] if replace else [Path(x) for x in previous]
    roots = list(dict.fromkeys([*saved, *requested])) or [p / "raw"]
    for root in roots:
        check(
            root.is_dir() and root.resolve() == root,
            f"目录离线或已改变，请先重连 {root}。旧索引保留",
        )
        check(
            root.is_dir() and not (p == root or p.is_relative_to(root)),
            "请指定源素材文件夹，不要扫描项目根或上层目录",
        )
        check(
            not root.is_relative_to(p)
            or root.is_relative_to(p / "raw")
            or root.is_relative_to(p / "music"),
            "项目内仅扫描 raw、music 或其子目录",
        )
    paths = sorted(
        {
            x.resolve()
            for root in roots
            for x in root.rglob("*")
            if x.suffix.lower() in VIDEO | AUDIO | IMAGE
            and x.is_file()
            and x.resolve().is_relative_to(root)
        }
    )
    known = {Path(r["path"]): key for key, r in prior.items()}
    missing = set(known).difference(paths)
    check(
        not missing or replace,
        f"有 {len(missing)} 条旧素材未找到，索引保留。请重连、补齐目录或用 --replace --dry-run 核对范围",
    )
    if dry_run:
        return {
            "preview": True,
            "added": len(set(paths).difference(known)),
            "removed": len(missing),
            "removed_roots": [x for x in previous if Path(x) not in roots],
            "removed_ids": sorted(known[x] for x in missing),
        }
    result, errors, rows = {}, [], []
    folder = p / "cache/stills"
    folder.mkdir(exist_ok=True)
    for src in paths:
        key = known.get(src, hashlib.sha256(str(src).encode()).hexdigest()[:12])
        check(key not in result, "素材 ID 冲突")
        try:
            old = prior.get(key)
            if (
                requested
                and old
                and not any(src.is_relative_to(x) for x in requested)
                and signature(src) == old["signature"]
            ):
                r = old
            else:
                r = record(p, src)
        except (OSError, ValueError, KeyError) as e:
            errors.append(f"{src} {e}")
            if key in prior:
                write(p / "logs/scan.txt", "\n".join(errors))
                raise ValueError(
                    f"无法读取既有素材 {key}，保留旧索引。见 logs/scan.txt"
                ) from e
            continue
        result[key] = r
        thumbs = ""
        if pictures and r["kind"] == "video":
            for i in (1, 5, 9):
                t = r["duration"] * i / 10
                tag = "-sdr" if r.get("transfer") in delivery.CURVES else ""
                out = folder / f"{key}-{r['sample'][:12]}-{i}{tag}.jpg"
                try:
                    frame(p, src, out, t, source=r)
                    thumbs += f'<figure><img loading="lazy" src="../cache/stills/{out.name}"><figcaption>{t:.2f}s</figcaption></figure>'
                except (ValueError, OSError) as e:
                    errors.append(str(e))
        detail = " · ".join(
            str(k) + " " + str(r[k])
            for k in (
                "kind",
                "created",
                "fps",
                "width",
                "height",
                "transfer",
                "rotation",
                "audio",
            )
            if r[k] != None
        )
        rows.append(f"""<article><b>{key}</b>　{html.escape(src.name)}　{r["duration"]:.2f}s
        <small>{html.escape(str(src.parent))}<br>{html.escape(detail)}</small><section>{thumbs}</section></article>""")
    write(p / "logs/scan.txt", "\n".join(errors))
    check(result, "未发现可用素材，原有索引保留。见 logs/scan.txt")
    if prior and prior != result:
        write(p / "history" / stamp() / "catalog-before.json", prior)
    write(index, result)
    s["scan_roots"] = list(map(str, roots))
    write(p / "state.json", s)
    write(
        p / "edit/index.html",
        """<!doctype html><html lang="zh"><meta charset="utf-8">
<title>Film Cut · 素材盘点</title><style>
body{background:#141618;color:#ede6d9;font:16px/1.65 system-ui;margin:5% auto;width:min(1100px,90%)}
h1{font:36px Georgia,serif}small{display:block;color:#bbb}b{color:#e9b67e;font:15px monospace}
article{border-top:1px solid #555;padding:24px 0;overflow-wrap:anywhere}
section{display:flex;gap:1%}figure{width:32%;margin:1% 0;color:#bbb}img{width:100%;height:clamp(110px,20vw,260px);object-fit:contain;background:black}
input{background:#25282b;color:white;border:1px solid #777;padding:12px;width:75%;margin:0 0 24px}
</style><h1>Film Cut　/　素材盘点</h1>"""
        + f"<p>{len(rows)} 项 · {len(errors)} 条异常，详见 logs/scan.txt · 抽帧仅供初筛</p>"
        + """<input placeholder="搜索文件、目录、机位、ID 或格式" oninput="for(const a of document.querySelectorAll('article'))a.hidden=!a.textContent.toLowerCase().includes(this.value.toLowerCase())">"""
        + "".join(rows)
        + "</html>",
    )
    summary = {
        "total": len(result),
        "added": len(result.keys() - prior.keys()),
        "removed": len(missing),
        "index": "edit/index.html",
    }
    if errors:
        summary.update(warnings=len(errors), log="logs/scan.txt")
    return summary
