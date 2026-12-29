# 从硬盘到第一次审片

## 1　在哪台电脑工作

优先在硬盘接入的 Windows 上使用本地 Codex。云端会话看不到电脑的 E 盘。把仓库和缓存放在空间充足的本机 SSD，保持素材盘目录不变。关闭自动休眠，备份不可替代的拍摄文件。程序不需要整理原片文件名。Codex 读取的文本与图片可能发往模型服务，敏感项目先只在本地运行命令，分享去标识化的摘要。

**Windows PowerShell** 可先检查已有安装。缺什么再装什么。使用已登录、可访问私有仓库的 Git 客户端。

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e
winget install --id Gyan.FFmpeg -e
```

重开终端，进入想保存工具的目录。已经克隆的直接进入仓库。

```powershell
git clone https://github.com/arwenye/film-cut.git
cd film-cut
py -3.12 -V
ffprobe -version
ffmpeg -hide_banner -filters | Select-String ' ass |ebur128|alimiter|lut3d|zscale|tonemap|xfade'
py -3.12 -m filmcut.demo
```

**macOS** 有 Homebrew 时可执行以下命令。使用带 libass 的 FFmpeg。若已装普通版且两个版本冲突，优先切换当前终端 PATH。

```bash
brew install python@3.12 ffmpeg-full
export PATH="$(brew --prefix ffmpeg-full)/bin:$PATH"
git clone https://github.com/arwenye/film-cut.git
cd film-cut
python3.12 -V
ffprobe -version
ffmpeg -hide_banner -filters | grep -E ' ass |ebur128|alimiter|lut3d|zscale|tonemap|xfade'
python3.12 -m filmcut.demo
```

两端安装 Noto Sans CJK SC 中文字体，确保 ffmpeg 还包含 libx264 和 AAC。demo 创建全新 projects/demo，用测试图和轻微噪声演示审片，不读取你的盘。再次练习请加一个全新目录参数。打开输出目录的 review.html，点第二个镜头，记一条意见并导出。浏览器若阻止本地视频，直接播放同目录 film.mp4 并记时间。不要用不支持 HTTP Range 的文件服务器审片，跳转可能回到零秒。

可选功能可用仓库内虚拟环境。Windows 运行 `py -3.12 -m venv .venv`，再用 `.\.venv\Scripts\python.exe -m pip install librosa openai-whisper`。Mac 对应 `python3.12 -m venv .venv` 和 `.venv/bin/python -m pip install librosa openai-whisper`。后续命令也用对应解释器。首次转写需下载模型，曲库和原片无需上传给这些工具。

## 2　开一部片子

通常让 Codex 读根目录 AGENTS.md 并运行。若技能未列出，重新从仓库根开启会话，或直接指定 .agents/skills/film-cut/SKILL.md。以下为手动等效步骤。命令实例用 PowerShell；在 Mac 把 py -3.12 换成 python3.12，把 $P 设为本地路径，素材盘用 /Volumes/盘名/目录。

```powershell
$P = "projects/pilot"
py -3.12 -m filmcut $P init --duration 75s --idea "我想留住那天下午，大家还没散的时候"
py -3.12 -m filmcut $P status
```

|位置|用途|
|---|---|
|config.json|[本片参数和审核影响](config.md)，可独立微调|
|brief.md / project.md|创作方向与跨会话笔记|
|references/|授权参考分析，注明来源|
|raw/、music/|可选的本地输入目录，外接盘不必复制|
|edit/|场记、结构、时间线、音乐与字幕|
|edit/motion.json|可选的[动态包装](motion.md)，草案另存，试映在 cache/motion/|
|hyperframes/|旧预留目录，Remotion 不读写这里|
|cache/、logs/|缩略图、转写、执行日志和异常|
|renders/、history/|每次输出、历史审批和输入快照|
|state.json、status.md|机器状态和运行 status 时生成的摘要|

先填写 brief.md。思路还散时可以[先聊故事](director.md#先聊故事)，把想找的画面和声音留在同一份构想里。每个 approve 都只在本人明确通过之后单独执行。下面是语法示例，切勿串成一键批准脚本。

```powershell
py -3.12 -m filmcut $P approve brief --note "认可试剪方向，保留现场声"
```

## 3　盘点与重连

```powershell
py -3.12 -m filmcut $P scan "E:\旅行\第一天" "E:\录音"
py -3.12 -m filmcut $P scan "F:\B机"
py -3.12 -m filmcut $P scan
```

- 第一次可指定一个或多个素材目录，省略时只扫工程 raw。独立曲库交给 `music-list`。素材 ID、扫描范围和完整路径留在本机。
- 再给新目录会追加，无参数刷新已登记范围。目录离线、旧素材缺失或无法读取时保留原索引。旧工程没有范围记录时，请核实后明确提供原有的全部目录。系统不会推断父目录。
- 只在希望缩减范围时用 `scan "E:\旅行\第一天" --replace --dry-run`。预览列出将移出索引的目录和 ID，新增数按文件路径估计。明确确认后去掉 --dry-run 执行。仅修改工程索引，原片留在原处。旧索引有变化会备份到 history。
- 大批素材先加 `--fast` 跳过抽图。查看 edit/index.html，异常数量非零时查 logs/scan.txt。对关键片段按源秒补抽帧。

```powershell
py -3.12 -m filmcut $P inspect 真实ID 12 18 0.5
```

要先找精彩片段，可选[自动分镜与原声选片](scenes.md)。运行 `py -3.12 -m filmcut $P scenes --limit 6`，打开返回的选片页。支持按 ID 限定素材，关闭前导出保留标记。只做盘点时跳过这一步。

盘符从 E: 变为 F: 时，先运行下面命令再用新路径重扫。跨电脑先复制工程文件夹，保留 history 和 renders，Mac 上可把第二个目录改成 /Volumes/素材盘/旅行。每个根目录分别处理。

```powershell
py -3.12 -m filmcut $P relink "E:\旅行" "F:\旅行"
```

子目录结构与名字须保持一致。程序匹配大小及头、中、尾各最多 64 KiB 的摘要，任一失败整批取消。抽查无法证明每一字节相同，关键素材另做完整校验。原 ID 保留。重连会使素材审核过期，需复核。重连会更新已登记的扫描范围，再运行 scan 刷新预览。不要在扫描中途拔盘。

## 4　每次只做一阶段

需要选歌或字幕时查[音乐与字幕](music-captions.md)。配乐优先时在 edit 前选择本地配乐和时间锚点，在 rough 同一时刻切换原声与试听；故事优先沿用下表。

|看到的阶段|操作和停下来的位置|
|---|---|
|select|完成 selects.md。有故事线索时用 `check --story` 核对新发现、暂缺和待核内容。确认隐私、漏选和备用段落，再 approve select|
|edit|完成 story.md 和 [timeline.json](timeline.md)，可按场景[统一机位和试色](color.md)、[试剪转场](transitions.md)，执行 check，审镜头表，再 approve edit|
|rough|运行 render rough，先看无配乐、无字幕的低清版，满意再 approve rough|
|screen|可选 transcribe，校对字幕和音乐，按需[试映包装](motion.md)，更新 mix.md，运行 render screen。需要提前看风险时才单独运行 check --mix。完整试听后 approve screen|
|final|运行 render final，按需选择[4K 与 HDR](delivery.md)，核对实际画幅、字幕、授权及报告，通看后决定是否发布|

通过原声粗剪后，如需转到 ChatCut，先[生成交接单](chatcut.md)并核对接收项目。单纯准备不会改变剪辑进度。

各操作前加 `py -3.12 -m filmcut $P`，approve 结尾加 `--note "本人意见"`。影片输出在新版本目录。每版审片页导出的意见要在关页前保存。把 JSON 交给 Codex 并说明“只改第二条，其余先讨论”。没有意见也无需上传任何文件。

## 5　续剪与意见核对

```powershell
py -3.12 -m filmcut $P status
py -3.12 -m filmcut $P status --notes "E:\审片\版本-notes.json"
```

status 只列当前步骤、上次通过的阶段和适用的入口。status.md 保留可读详情。批准和撤回会直接返回后续状态。

|返回状态|含义|
|---|---|
|prepare|准备本阶段内容，尚未有本阶段可看的样片|
|review|样片待看，使用 review 指向的当前版本|
|stale|旧版或输入发生变化，先查 changed 和 status.md，暂不显示失效链接|
|export|已通过声画审片，待导出|
|verify|已导出，待人工通看|

批注的时间、原声或配乐标记随版本保存。输入后点「记一条」，导出包含全部已记批注。离开提醒受浏览器限制，导出后请检查下载文件。status --notes 只核对，不会改片或审批。旧版与当前版本不匹配时，先按旧镜头和声音重新定位。

## 6　命令与排错

各子命令成功时标准输出只含一行 UTF-8 JSON，路径通常相对本片根目录。独立运行 config 返回完整配置。失败时退出码非零，错误提示走标准错误。调用脚本需要从之前的文字输出切换为 JSON 解析。示例为仅预览改时长的结果。

```json
{"changed":{"target_seconds":90},"preview":true,"review_from":"brief"}
```

本地 logs/commands.jsonl 记录外部命令与诊断，logs/render.jsonl 按版本记录镜头进度。render 内置预检和渲染后的输入复核。新版本审批只跟踪实际使用的曲目、相关歌词和设置。改候选歌单、目录或选曲提示不触发重审。配乐优先时换曲、移动入点回到 edit。修改混音、已用字幕、已采用包装、mix.md 回到 screen。旧批准凭据继续按旧规则验证，未重新确认前仍可能因曲库变化失效。素材本身的大小与修改时间在预检、审核和渲染时另查。

## 7　返工和安全

- 想改一版时先保存副本，可执行 `py -3.12 -m filmcut $P reopen edit --note "让第二个镜头晚半秒再切"`。撤回只解除本阶段及后续审核，不删除旧输出。想恢复旧剪法，从 history 对应版本复制具体文件，核对素材映射后重新检查和审片。不要覆盖 state.json。
- 每次仅开一个写入会话。长片临时分段和拼接文件可能占用较大空间。失败看 logs/commands.jsonl 及当前输出目录，旧成片仍在，失败目录可能留下临时文件。Git 不备份影片工程，单独备份到第二块盘。
