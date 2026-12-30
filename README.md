# Film Cut ｜ 用 Codex 剪实拍影片

你讲想留下的故事，Codex 帮你找镜头、试剪和改片。每到关键一步，先给你看，再由你决定。原片保留在素材盘上。

|我现在想做什么|从这里开始|
|---|---|
|重新认识 Film Cut，了解它能帮到哪一步|[项目白皮书](docs/whitepaper.md) · [系统架构图](docs/whitepaper.md#系统架构图)|
|开一部片、继续上次的工程，或只改一处|[导演使用手册](docs/guide.md) · [剪辑流程图](docs/guide.md#剪辑流程图)|
|改进工具、找代码、查验证结果|[开发维护手册](docs/roadmap.md) · [变更记录](docs/changes.md)|

**只有想法也能开始。** 试着说“我拍了爸爸最后一次收店。想让人记住他等我放学的样子。最多问我两次，先理故事。”

**忘了上次剪到哪儿。** 在能读取素材盘的电脑上用 Codex 打开本仓库，把下面的工程目录换成你的。

> 继续 projects/pilot。先看本片状态和笔记，给我能看的最新版本，告诉我今天只需要决定哪一件事。先别重新渲染。

## 本地试用

第一次用先看 [Windows 或 Mac 安装说明](docs/workflow.md#在哪台电脑工作)。硬盘还没接，也能在仓库根目录用三段合成画面体验选片和审片。

<details>
<summary>试跑一部 11 秒的短片</summary>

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

第一条创建独立的 `projects/demo`，打开返回的 `review` 看样片。第二条生成选片页，把它返回的 `review` 路径接在 `projects/demo/` 后打开。已有演示工程可直接运行第二条。自动模拟审核只用于合成演示，真实影片另建工程。

</details>

[本片配置](docs/config.md#全部配置项) · [剪辑练习](docs/director.md) · [项目约定](AGENTS.md) · [待验证事项](docs/roadmap.md#接盘后的顺序)
