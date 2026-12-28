import argparse
import sys
from pathlib import Path

from . import captions, config
from .core import STAGES, configure, decision, init, state, status
from .edit import plan, transcribe
from .library import shortlist
from .media import inspect_range, relink, scan
from .music import analyze
from .render import render


def main():
    parser = argparse.ArgumentParser(description="Film Cut · 纪录片审片工作台")
    parser.add_argument("project", type=Path, help="独立的影片工作目录")
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("init", help="新建空项目")
    cmd.add_argument("--idea", default="")
    config.options(cmd)
    cmd = commands.add_parser("config", help="查看或更新本片配置")
    config.options(cmd, existing=True)
    cmd.add_argument("--dry-run", action="store_true", help="只查看效果，不保存")
    commands.add_parser("status", help="检查进度与审批失效")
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
    cmd = commands.add_parser("inspect", help="局部加密抽帧")
    cmd.add_argument("id")
    for field in ("start", "end", "step"):
        cmd.add_argument(field, type=float)
    commands.add_parser("music-list", help="整理配置中的本地候选音乐和未匹配歌名")
    cmd = commands.add_parser(
        "import-lyrics", help="导入本地逐行 LRC 或 SRT，按歌曲时间保存"
    )
    cmd.add_argument("id")
    cmd.add_argument("file", type=Path)
    cmd.add_argument("--translation", action="store_true")
    commands.add_parser("beats", help="可选 librosa 测拍").add_argument("id")
    cmd = commands.add_parser("check", help="检查镜头表，加 --mix 后也检查配乐字幕")
    cmd.add_argument("--mix", action="store_true")
    cmd = commands.add_parser("transcribe", help="可选 Whisper 识别粗剪原声")
    cmd.add_argument("--model", default="small")
    cmd.add_argument("--language", default="zh")
    for name in ("approve", "reopen"):
        cmd = commands.add_parser(name, help="记录导演通过或撤回的意见")
        cmd.add_argument("stage", choices=STAGES)
        cmd.add_argument("--note", required=True)
    commands.add_parser("render", help="渲染对应版本").add_argument(
        "stage", choices=("rough", "screen", "final")
    )
    a = parser.parse_args()
    p = a.project.expanduser().resolve()
    if a.command != "init":
        state(p)
    if a.command == "init":
        init(p, a.idea, config.resolve(a))
    elif a.command == "config":
        configure(p, config.resolve(a, p), a.dry_run)
    elif a.command == "scan":
        scan(p, a.roots, not a.fast, replace=a.replace, dry_run=a.dry_run)
    elif a.command == "status":
        status(p)
    elif a.command == "relink":
        relink(p, a.old, a.new)
    elif a.command == "inspect":
        inspect_range(p, a.id, a.start, a.end, a.step)
    elif a.command == "music-list":
        shortlist(p)
    elif a.command == "import-lyrics":
        captions.import_lyrics(p, a.id, a.file, a.translation)
    elif a.command == "beats":
        analyze(p, a.id)
    elif a.command == "check":
        _, _, d, _, _ = plan(p, a.mix)
        print(
            f"{d:.3f} s · {config.describe(config.project(p))} · 见 edit/checks.md"
            + (" 和 edit/music-review.md" if a.mix else "")
        )
    elif a.command == "transcribe":
        transcribe(p, a.model, a.language)
    elif a.command == "render":
        render(p, a.stage)
    else:
        decision(p, a.stage, a.note, a.command == "reopen")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError, IndexError) as error:
        sys.exit(f"未完成：{error}")
