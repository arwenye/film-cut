"""Hand off one reviewed movie to a named, local ChatCut Desktop project."""

import json
import re
import shutil
import subprocess

from .core import check, current, data_hash, digest, probe, read, state, write

CLI = "@chatcut/cli@0.1.5"
STAGES = ("rough", "screen", "final")


def options(commands):
    cmd = commands.add_parser("chatcut", help="交接到本机 ChatCut Desktop")
    cmd.set_defaults(handler=execute)
    sub = cmd.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="检查桌面连接和活动项目，不安装应用")
    sub.add_parser("prepare", help="只生成本地交接单").add_argument(
        "stage", choices=STAGES, nargs="?", default="rough"
    )
    send = sub.add_parser("send", help="将交接单指定的单个 MP4 注册到目标素材库")
    send.add_argument("handoff")
    send.add_argument("--project", required=True, help="已确认的 ChatCut 项目 ID")


def request(p, *args, payload=None):
    """Only fixed CLI verbs. Keep paths and user text off the command line."""
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    check(
        npx,
        "ChatCut 命令行需要 Node.js 22+ 和 npx，也可使用已连接的桌面 MCP，见 docs/chatcut.md",
    )
    cmd = [npx, "--yes", CLI, *args, "--json"]
    if payload is not None:
        cmd.extend(["--args-file", "-", "--timeout", "120"])
    try:
        proc = subprocess.run(
            cmd,
            input=json.dumps(payload) if payload is not None else "",
            capture_output=True,
            encoding="utf8",
            errors="replace",
            check=False,
            timeout=165,
        )
    except subprocess.TimeoutExpired:
        raise ValueError(
            "ChatCut 超时。若已发起导入，先核对目标素材库，不要重复提交"
        ) from None
    try:
        result = json.loads(proc.stdout)
    except ValueError:
        result = {}
    if not isinstance(result, dict):
        result = {}
    if (
        proc.returncode
        or result.get("ok") is not True
        or not isinstance(result.get("result", {}), dict)
        or result.get("result", {}).get("isError")
    ):
        issue = result.get("error")
        error = (
            issue.get("code", "未确认成功") if isinstance(issue, dict) else "未确认成功"
        )
        with (p / "logs/chatcut.jsonl").open("a", encoding="utf8") as log:
            log.write(
                json.dumps(
                    {
                        "command": args,
                        "code": proc.returncode,
                        "error": error,
                        "stderr": proc.stderr[-2000:],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        check(
            error != "unsupported_platform",
            "官方 ChatCut CLI 不支持当前平台，请在 Windows x64 或 Mac 上运行。仍可用 chatcut prepare",
        )
        raise ValueError(
            f"ChatCut {error}。请核对本机桌面版、登录与 logs/chatcut.jsonl。若已发起导入，先查素材库"
        )
    return result


def content(result):
    check(isinstance(result, dict), "无法读取 ChatCut 返回值，先核对本机项目")
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    for part in result.get("content", []):
        if isinstance(part, dict) and part.get("type") == "text":
            try:
                value = json.loads(part["text"])
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return {}


def connection(p):
    report = request(p, "connect", "--no-install")
    active = content(report.get("verification", {}))
    check(active.get("surface") == "desktop", "未确认 ChatCut Desktop，不能交给网页端")
    names = report.get("toolNames", [])
    return {
        "surface": "desktop",
        "projectId": active.get("projectId"),
        "tools": [
            name
            for name in ("push_asset", "edit_item", "preview_timeline")
            if name in names
        ],
    }


def snapshot(p, stage):
    s = state(p)
    gate = current(p, s)
    check(
        stage in STAGES
        and (gate == "final" or (gate == "screen" and stage == "rough")),
        "请先通过所选审片版本，成片另需先完成导出。用 status 核对",
    )
    record = s["renders"].get(stage)
    check(record, "找不到此版，请先渲染")
    movie = (p / record["file"]).resolve()
    check(
        movie.is_relative_to((p / "renders").resolve())
        and movie.name == "film.mp4"
        and movie.parent.name.endswith("-" + stage)
        and movie.is_file(),
        "交接仅限本项目渲染的 film.mp4",
    )
    expected = (
        s["approvals"][stage]["files"].get(record["file"])
        if stage != "final"
        else record["files"].get("film.mp4")
    )
    check(digest(movie) == expected, "交接视频已变化，请重新核对版本")
    tl = read(p / "edit/timeline.json")
    fps = tl.get("fps", record["settings"]["fps"])
    cuts = []
    start = 0
    for shot in tl["shots"]:
        n = round(shot["dur"] * fps)
        cuts.append(
            {
                "startFrame": start,
                "durationFrames": n,
                "sourceIn": round(start * 1000000 / fps),
            }
        )
        start += n
    stream = probe(p, movie)["streams"][0]
    check(
        int(stream["nb_frames"]) == start and stream["avg_frame_rate"] == f"{fps}/1",
        "视频帧数或帧率与剪辑单不符",
    )
    return {
        "stage": stage,
        "movie": movie.relative_to(p.resolve()).as_posix(),
        "sha256": expected,
        "fps": fps,
        "frames": start,
        "width": stream["width"],
        "height": stream["height"],
        "cuts": cuts,
    }


def prepare(p, stage):
    plan = snapshot(p, stage)
    key = data_hash(plan)[:20]
    file = p / "cache/chatcut" / key / "handoff.json"
    write(file, plan)
    return {
        "handoff": key,
        "plan": file.relative_to(p).as_posix(),
        "movie": plan["movie"],
        "shots": len(plan["cuts"]),
    }


def send(p, key, project):
    check(re.fullmatch(r"[0-9a-f]{20}", key), "请使用 prepare 返回的交接编号")
    plan = read(p / "cache/chatcut" / key / "handoff.json")
    check(
        data_hash(plan)[:20] == key and snapshot(p, plan["stage"]) == plan,
        "交接单或版本有变，请重新 prepare",
    )
    check(project.strip(), "需要明确指定目标项目 ID")
    receipt = p / "history/chatcut" / (data_hash([key, project]) + ".json")
    if receipt.exists():
        prior = read(receipt)
        check(
            prior.get("assetId"),
            "上次导入结果待核对，请先查看 ChatCut 素材库，不要重试",
        )
        return {"assetId": prior["assetId"], "sent": False}
    active = connection(p)
    check(active["projectId"] == project, "ChatCut 活动项目与指定 ID 不同，请核对目标")
    check("push_asset" in active["tools"], "此版本未提供 push_asset，未导入")
    schema = (
        request(p, "tools", "describe", "push_asset")
        .get("tool", {})
        .get("inputSchema", {})
    )
    fields = schema.get("properties", {})
    check(
        {"filePath", "projectId"} <= fields.keys()
        and set(schema.get("required", [])) <= {"filePath", "projectId"},
        "当前 push_asset 参数与自动交接不兼容，请按实时 MCP 说明处理",
    )
    file = str((p / plan["movie"]).resolve())
    check(
        digest(p / plan["movie"]) == plan["sha256"], "准备导入时视频已变更，请重新核对"
    )
    payload = {
        "filePath": [file] if fields["filePath"].get("type") == "array" else file,
        "projectId": project,
    }
    receipt.parent.mkdir(parents=True, exist_ok=True)
    entry = {"projectId": project, "handoff": key, "state": "unconfirmed"}
    # A timeout may follow a successful import. Claim the operation before the only write.
    with receipt.open("x", encoding="utf8") as f:
        json.dump(entry, f)
    result = content(
        request(p, "tools", "call", "push_asset", payload=payload)["result"]
    )
    asset = result.get("assetId")
    assets = result.get("assets")
    if (
        not asset
        and isinstance(assets, list)
        and len(assets) == 1
        and isinstance(assets[0], dict)
    ):
        asset = assets[0].get("assetId")
    check(
        isinstance(asset, str)
        and asset
        and result.get("projectId", project) == project
        and result.get("ok") is not False,
        "ChatCut 未返回可确认的素材 ID，请在目标素材库核对，不要重复导入",
    )
    write(receipt, {**entry, "state": "registered", "assetId": asset})
    return {"assetId": asset, "sent": True}


def execute(p, a):
    if a.action == "status":
        return connection(p)
    if a.action == "prepare":
        return prepare(p, a.stage)
    return send(p, a.handoff, a.project)
