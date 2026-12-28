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
ffmpeg -hide_banner -filters | Select-String ' ass |ebur128|alimiter'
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
ffmpeg -hide_banner -filters | grep -E ' ass |ebur128|alimiter'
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
|hyperframes/|预留给章节标题等包装，当前不调用|
|cache/、logs/|缩略图、转写、执行日志和异常|
|renders/、history/|每次输出、历史审批和输入快照|
|state.json、status.md|机器状态和运行 status 时生成的摘要|

先填写 brief.md。每个 approve 都只在本人明确通过之后单独执行。下面是语法示例，切勿串成一键批准脚本。

```powershell
py -3.12 -m filmcut $P approve brief --note "认可试剪方向，保留现场声"
```

## 3　盘点与重连

```powershell
py -3.12 -m filmcut $P scan "E:\旅行\第一天" "E:\录音" "E:\授权音乐"
```

只写存在的目录。省略目录会扫描工程的 raw 和 music。明确指定目录时每次都列出全部要保留的目录。大批素材先加 --fast 跳过抽图。索引为全量重建，旧索引有变化时另存到 history。盘点影片还会记录完整绝对路径，不要提交。检查 logs/scan.txt 后再看 edit/index.html。通过目录名、机位、日期、格式或 ID 搜索。三张图只供初筛；对有价值的部分按源秒加密抽帧，例如：

```powershell
py -3.12 -m filmcut $P inspect 真实ID 12 18 0.5
```

盘符从 E: 变为 F: 时，先运行下面命令再用新路径重扫。跨电脑先复制工程文件夹，保留 history 和 renders，Mac 上可把第二个目录改成 /Volumes/素材盘/旅行。每个根目录分别处理。

```powershell
py -3.12 -m filmcut $P relink "E:\旅行" "F:\旅行"
```

子目录结构与名字须保持一致。程序匹配大小及头、中、尾各最多 64 KiB 的摘要，任一失败整批取消。抽查无法证明每一字节相同，关键素材另做完整校验。原 ID 保留。重连会使素材审核过期，需复核。重新 scan 刷新路径。不要在扫描中途拔盘。

## 4　每次只做一阶段

先读[音乐顺序与四轨字幕](music-captions.md)。配乐优先时在 edit 前选择本地配乐和时间锚点，在 rough 同一时刻切换原声与试听；故事优先沿用下表。

|看到的阶段|操作和停下来的位置|
|---|---|
|select|完成 selects.md，确认隐私、漏选和备用段落，再 approve select|
|edit|完成 story.md 和 [timeline.json](timeline.md)，执行 check，审镜头表，再 approve edit|
|rough|运行 render rough，先看无配乐、无字幕的低清版，满意再 approve rough|
|screen|可选 transcribe，校对字幕和音乐，更新 mix.md，运行 check --mix 与 render screen。完整试听后 approve screen|
|final|运行 render final，核对实际画幅与输出、授权及报告，通看后人工决定是否发布|

各操作前加 `py -3.12 -m filmcut $P`，approve 结尾加 `--note "本人意见"`。影片输出在新版本目录。每版审片页导出的意见要在关页前保存。把 JSON 交给 Codex 并说明“只改第二条，其余先讨论”。没有意见也无需上传任何文件。

## 5　返工和安全

- `status` 重新计算已批文件摘要。改镜头表会回到 edit，改音乐、字幕或 mix.md 会回到 screen。只写 project.md 不影响版本。源文件大小与修改时间在剪辑预检、审核和渲染时另查。
- 想改一版时先保存副本，可执行 `py -3.12 -m filmcut $P reopen edit --note "让第二个镜头晚半秒再切"`。撤回只解除本阶段及后续审核，不删除旧输出。想恢复旧剪法，从 history 对应版本复制具体文件，核对素材映射后重新检查和审片。不要覆盖 state.json。
- 每次仅开一个写入会话。长片临时分段和拼接文件可能占用较大空间。失败看 logs/commands.jsonl 及当前输出目录，旧成片仍在，失败目录可能留下临时文件。Git 不备份影片工程，单独备份到第二块盘。
