"""Standalone, opt-in Resolve adapter copied beside handoff.json. No auto-save."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def connect():
    root = os.getenv("RESOLVE_SCRIPT_API")
    if not root:
        if sys.platform == "win32":
            root = (
                Path(os.environ["PROGRAMDATA"])
                / "Blackmagic Design/DaVinci Resolve/Support/Developer/Scripting"
            )
        elif sys.platform == "darwin":
            root = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
        else:
            root = "/opt/resolve/Developer/Scripting"
    sys.path.append(str(Path(root) / "Modules"))
    import DaVinciResolveScript as api

    app = api.scriptapp("Resolve")
    require(app, "请启动 Resolve，核对本机脚本权限")
    project = app.GetProjectManager().GetCurrentProject()
    require(project, "请先打开新导入的工程")
    return project.GetCurrentTimeline()


def graph(item):
    get = getattr(item, "GetNodeGraph", None)
    return get() if callable(get) else item


def bind(timeline, folder, apply=False):
    spec = json.loads((folder / "handoff.json").read_text(encoding="utf-8"))
    require(
        timeline and timeline.GetName() == spec["timeline"],
        "请切到本包新导入的原名时间线",
    )
    require(
        float(timeline.GetSetting("timelineFrameRate")) == spec["fps"], "时间线帧率不符"
    )
    origin = timeline.GetStartFrame()
    items = sorted(
        timeline.GetItemListInTrack("video", 1) or [], key=lambda item: item.GetStart()
    )
    require(len(items) == len(spec["shots"]), "V1 镜头数量不同，停止套色")
    version = "FilmCut " + spec["timeline"]
    plans = []
    for item, row in zip(items, spec["shots"]):
        label = f"镜头 {row['number']}"
        bounds = [item.GetStart() - origin, item.GetEnd() - origin]
        source = item.GetMediaPoolItem()
        path = source and source.GetClipProperty("File Path")
        require(
            bounds in (row["record"], row["extended"])
            and path
            and Path(path).resolve() == Path(row["file"]).resolve(),
            label + " 原片或切点不符，请核对重连",
        )
        if not row["luts"]:
            continue
        # A slip can leave both the path and the timeline boundaries unchanged.
        # Compare offsets only where source and timeline frames have the same unit.
        left = getattr(item, "GetLeftOffset", None)
        if callable(left) and row["fps"] == str(spec["fps"]):
            expected = row["source_frame"] + bounds[0] - row["record"][0]
            require(left() == expected, label + " 原片入点不同，请核对滑移或转场")
        names = item.GetVersionNameList(0)
        require(
            names and len(names) == 1 and version not in names,
            label + " 需要刚导入的单一本地版本，请勿重复套色",
        )
        g = graph(item)
        count = getattr(g, "GetNumNodes", None)
        n = count() if callable(count) else 1
        require(
            n and callable(getattr(g, "SetLUT", None)),
            label + " 缺少可用的调色节点接口",
        )
        files = [row["luts"][k] for k in ("match", "look") if k in row["luts"]]
        if len(files) > n:
            files = [row["combined"]]
        paths = []
        for name in files:
            lut = (folder / "LUTs" / name).resolve()
            require(
                lut.parent == folder.resolve() / "LUTs"
                and lut.suffix == ".cube"
                and hashlib.sha256(lut.read_bytes()).hexdigest()
                == spec["lut_files"][name],
                label + " LUT 有变，请重新导出",
            )
            paths.append(lut)
        plans.append((item, names[0], label, paths))
    require(plans, "没有可关联的 LUT")
    if apply:
        changed = []
        try:
            for item, prior, label, paths in plans:
                require(item.AddVersion(version, 0), label + " 新建本地版本失败")
                changed.append((item, prior))
                require(item.LoadVersionByName(version, 0), label + " 启用本地版本失败")
                g = graph(item)
                for i, path in enumerate(paths, 1):
                    require(
                        g.SetLUT(i, str(path)),
                        label + " 未能套用 LUT，请检查 LUT 目录与串行节点",
                    )
                    get = getattr(g, "GetLUT", None)
                    if callable(get):
                        require(
                            Path(get(i) or "").name == path.name,
                            label + " LUT 回读不符",
                        )
        except Exception as err:
            failed = 0
            for item, prior in reversed(changed):
                try:
                    if not item.LoadVersionByName(prior, 0):
                        failed += 1
                except Exception:  # noqa: BLE001 - restore the other clips even if the host fails
                    failed += 1
            raise RuntimeError(
                f"{err}。已尝试切回原版本，{failed} 镜需手动切回。新建版本已保留，请检查后再保存。"
            ) from err
    return {
        "applied": apply,
        "shots": len(plans),
        "nodes": sum(len(x[3]) for x in plans),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="预检新导入的 V1，再按镜头关联本包 LUT"
    )
    parser.add_argument("--apply", action="store_true", help="写入新建的本地调色版本")
    args = parser.parse_args()
    try:
        print(json.dumps(bind(connect(), Path(__file__).resolve().parent, args.apply)))
    except ImportError:
        sys.exit(
            "未找到 Resolve 脚本模块，请核对安装目录、Python 版本和 RESOLVE_SCRIPT_API"
        )
    except (
        RuntimeError,
        TypeError,
        ValueError,
        OSError,
        AttributeError,
        LookupError,
    ) as exc:
        sys.exit(f"未完成：{exc}")
