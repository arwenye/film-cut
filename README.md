# Film Cut ｜ 用 Codex 剪实拍影片

**你讲故事，Codex 找镜头、剪样片。每一步由你确认。**

用本机 Codex 打开 `film-cut` 文件夹，试着说一句话。

> 我拍了爸爸最后一次收店。想让人记住他等我放学的样子。先帮我理清故事。

|我想…|看这里|
|---|---|
|开始剪片，或接着上次剪|[导演使用手册](docs/guide.md) · [剪辑流程图](docs/guide.md#剪辑流程图)|
|了解能做什么，谁来决定|[项目白皮书](docs/whitepaper.md) · [系统架构图](docs/whitepaper.md#系统架构图)|
|改工具，查版本|[开发维护手册](docs/roadmap.md) · [变更记录](docs/changes.md)|

## 本地试用

[Windows / Mac 安装说明](docs/workflow.md#在哪台电脑工作)

<details>
<summary>没接硬盘？用演示素材试剪 11 秒</summary>

在 `film-cut` 文件夹运行对应的两条命令。

**Windows PowerShell**

```powershell
py -3.12 -m filmcut.demo
py -3.12 -m filmcut projects/demo scenes --limit 6
```

**macOS**

```bash
python3.12 -m filmcut.demo
python3.12 -m filmcut projects/demo scenes --limit 6
```

第一条返回的 `review` 是审片页。第二条的 `review` 在 `projects/demo/` 下，打开它选片。已有演示工程可跳过第一条。演示会自动通过审核，真实影片请另建工程。

</details>
