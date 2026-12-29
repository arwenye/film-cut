import argparse
import json
import sys
from pathlib import Path

from . import (
    captions,
    chatcut,
    color,
    config,
    delivery,
    motion_trial,
    music,
    revision,
    compare,
    scenes,
    still,
    sync,
    transition,
)
from .core import STAGES, configure, decision, init, read, stamp, state, status
from .edit import check_story, plan, transcribe
from .library import shortlist
from .media import inspect_range, relink, scan
from .render import music_preview, render, window


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        # This parser is inherited by subcommands. --full must never reset a preset.
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        raise ValueError(f"{message}。用 {self.prog} --help 核对完整参数")


def main():
    parser = Parser(prog="python -m filmcut", description="Film Cut · 纪录片审片工作台")
    parser.add_argument("project", metavar="工程目录", type=Path)
    commands = parser.add_subparsers(dest="command", metavar="命令", required=True)
    cmd = commands.add_parser("init", help="新建空项目")
    cmd.add_argument("--idea", default="")
    config.options(cmd)
    cmd = commands.add_parser("config", help="查看或更新本片配置")
    config.options(cmd, existing=True)
    cmd.add_argument("--dry-run", action="store_true", help="只查看效果，不保存")
    cmd = commands.add_parser("status", help="检查进度与审批失效")
    cmd.add_argument("--notes", type=Path, help="核对意见版本和时间码，不修改剪辑")
    cmd = commands.add_parser("scan", help="追加素材目录，省略路径时刷新已登记目录")
    cmd.add_argument("roots", nargs="*")
    cmd.add_argument("--fast", action="store_true", help="跳过预览图")
    cmd.add_argument(
        "--replace",
        action="store_true",
        help="明确替换扫描范围，先配合 --dry-run 核对移除项",
    )
    cmd.add_argument("--dry-run", action="store_true", help="仅预览索引范围变化")
    cmd = commands.add_parser("relink", help="外接硬盘换路径后保持 ID 并重连")
    cmd.add_argument("old")
    cmd.add_argument("new")
    cmd = commands.add_parser("inspect", help="按原片起止秒和间隔抽帧")
    cmd.add_argument("id")
    for field in ("start", "end", "step"):
        cmd.add_argument(field, type=float)
    library = commands.add_parser("music-list", help="整理本地曲库或比较两首歌")
    library.add_argument(
        "--compare",
        nargs="+",
        metavar="ID",
        help="分析已登记曲目，按输入顺序比较相邻两首",
    )
    preview = commands.add_parser("music-preview", help="在已审原声粗剪上试听配乐")
    preview.add_argument("--plan", type=Path, help="按整片情绪计划 JSON 试听配乐和留白")
    preview.add_argument(
        "--ambience", nargs="*", metavar="ID", help="找实拍环境声，可限定视频 ID"
    )
    preview.add_argument(
        "--order", type=int, nargs="+", help="按配乐表段号试排，从 1 开始"
    )
    preview.add_argument(
        "--rest",
        type=float,
        nargs=2,
        action="append",
        metavar=("START", "END"),
        help="按成片秒试听撤歌，可重复",
    )
    cmd = commands.add_parser(
        "import-lyrics", help="导入本地逐行 LRC 或 SRT，按歌曲时间保存"
    )
    cmd.add_argument("id")
    cmd.add_argument("file", type=Path)
    cmd.add_argument("--translation", action="store_true")
    cmd = commands.add_parser("caption-sample", help="用例句试排字幕，不改本片")
    cmd.add_argument("--config", type=Path, help="仅试用字幕样式与字号")
    for role in captions.ROLES:
        cmd.add_argument("--" + role, metavar="例句")
    cmd.add_argument("--chinese-lyrics", metavar="例句", help="按中文原唱主行试排")
    commands.add_parser("beats", help="分析本地音乐的节拍、段落与和弦").add_argument(
        "id"
    )
    cmd = commands.add_parser("check", help="检查镜头表，或在选片时核对故事线索")
    cmd.add_argument(
        "--story", action="store_true", help="只核对构想和选片，不需要镜头表"
    )
    cmd.add_argument("--mix", action="store_true", help="连同配乐、字幕和包装一起预检")
    cmd.add_argument("--hdr", action="store_true", help="先检查 HDR 来源、曲线和编码器")
    cmd = commands.add_parser("transcribe", help="可选 Whisper 识别粗剪原声")
    cmd.add_argument("--model", default="small")
    cmd.add_argument("--language", default="zh")
    for name, help_text in (
        ("approve", "记录导演对当前版本的明确通过意见"),
        ("reopen", "撤回指定阶段及后续审核，保留旧输出"),
    ):
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("stage", choices=STAGES)
        cmd.add_argument("--note", required=True)
    cmd = commands.add_parser("preview", help="按影片起止秒试看完整声画，不改工程")
    cmd.add_argument("start", type=float)
    cmd.add_argument("end", type=float)
    cmd = commands.add_parser("render", help="渲染对应版本")
    cmd.add_argument("stage", choices=("rough", "screen", "final"))
    cmd.add_argument(
        "--stems", action="store_true", help="声画版或成片另留画面、主声和独立音轨"
    )
    cmd.add_argument(
        "--4k", dest="uhd", action="store_true", help="按工程画幅导出 4K 档，仅 final"
    )
    cmd.add_argument(
        "--hdr", action="store_true", help="沿用原片 PQ 或 HLG 的 10 位 HDR，仅 final"
    )
    revision.options(commands, cmd)
    handoff = commands.add_parser(
        "resolve", help="交给达芬奇精剪，保留原片和独立声画轨"
    )
    handoff.add_argument("--4k", dest="uhd", action="store_true", help="使用 4K 时间线")
    handoff.add_argument(
        "--sync", metavar="预览编号", help="加入本次同步预览中未选用的机位"
    )
    sync.options(commands)
    compare.options(commands)
    scenes.options(commands)
    color.options(commands)
    transition.options(commands)
    still.options(commands)
    motion_trial.options(commands)
    chatcut.options(commands)
    a = parser.parse_args()
    p = a.project.expanduser().resolve()
    if a.command != "init":
        state(p)
    if a.command == "init":
        return init(p, a.idea, config.resolve(a))
    if a.command == "config":
        if len(sys.argv) == 3:
            return config.project(p)
        return configure(p, config.resolve(a, p), a.dry_run)
    if a.command == "chatcut":
        return chatcut.execute(p, a)
    if a.command == "resolve":
        from .resolve_edit import deliver

        return deliver(p, a.uhd, a.sync)
    if a.command == "motion":
        return motion_trial.execute(p, a)
    if a.command == "transition":
        return transition.transition(p, a)
    if a.command == "still":
        return still.execute(p, a)
    if a.command == "color":
        return color.color(p, a)
    if a.command == "sync":
        return sync.execute(p, a)
    if a.command == "sources":
        return compare.execute(p, a)
    if a.command == "scenes":
        return scenes.execute(p, a)
    if a.command == "scan":
        return scan(p, a.roots, not a.fast, replace=a.replace, dry_run=a.dry_run)
    if a.command == "status":
        return status(p, a.notes)
    if a.command == "relink":
        return relink(p, a.old, a.new)
    if a.command == "inspect":
        return inspect_range(p, a.id, a.start, a.end, a.step)
    if a.command == "music-list":
        return music.compare(p, a.compare) if a.compare else shortlist(p)
    if a.command == "music-preview":
        return music_preview(p, a.order, a.rest, arc=a.plan, ambience=a.ambience)
    if a.command == "import-lyrics":
        return captions.import_lyrics(p, a.id, a.file, a.translation)
    if a.command == "caption-sample":
        return captions.sample(p, a)
    if a.command == "beats":
        return music.analyze(p, a.id)
    if a.command == "check":
        if a.story:
            if a.mix or a.hdr:
                raise ValueError(
                    "--story 在选片时单独使用，混音和 HDR 请在排好镜头后检查"
                )
            return check_story(p)
        tl, data, duration, cues, _ = plan(p, a.mix, check_fonts=a.mix)
        result = {"seconds": duration, "report": "edit/checks.md"}
        if a.hdr:
            result["hdr"] = delivery.CURVES[delivery.choose(p, tl["shots"], data, True)]
        if a.mix or cues:
            result["music"] = "edit/music-review.md"
        return result
    if a.command == "transcribe":
        return transcribe(p, a.model, a.language)
    if a.command == "compare":
        return revision.compare(p, a.before, a.after, a.allow or [], a.lock or [])
    if a.command == "preview":
        return window(
            p,
            p / "cache/preview" / stamp(),
            read(p / "edit/timeline.json"),
            config.project(p),
            a.start,
            a.end,
        )
    if a.command == "render":
        return render(
            p,
            a.stage,
            uhd=a.uhd,
            hdr=a.hdr,
            stems=a.stems,
            against=a.against,
            allow=a.allow or [],
            lock=a.lock or [],
        )
    if a.command in ("approve", "reopen"):
        return decision(p, a.stage, a.note, a.command == "reopen")
    raise ValueError(f"未处理的命令 {a.command}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        print(
            json.dumps(
                main(), ensure_ascii=False, allow_nan=False, separators=(",", ":")
            )
        )
    except KeyError as error:
        sys.exit(f"缺少字段或素材 {error}，请核对剪辑单与当前素材表")
    except (ValueError, OSError, TypeError, IndexError, RuntimeError) as error:
        sys.exit(f"未完成：{error}")
