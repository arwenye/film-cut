# Film Cut ｜ 导演的剪辑工作台

用 Codex 和本地 FFmpeg 剪观察式纪录片、艺术 Vlog。先找到一个值得停留的动作，把现场声听完整，再决定有没有必要放音乐。

**手里只有一些想法？** 把记得的几件事直接告诉 Codex。默认最多问 3 次，也可以说“先出一版”。你会先拿到[一条故事线和想找的画面、声音](docs/director.md#先聊故事)。接上硬盘后再看找到了什么、有什么意外发现、还缺什么。

> 我爸的小店要关了。我记得钥匙声、门边一把椅子，还有他每天那句“明天见”。不想拍成告别仪式。帮我理一理，最多问我两次。

**想先看片？** 从一个下午的素材里挑 60–90 秒。看到一段安静的画面，可以在[选片页](docs/scenes.md#镜头说明)补一句“这把椅子是他每天等我放学时坐的”。只写说明也行，留不留再商量。

[开始使用](docs/workflow.md) · [全部 18 项配置速查](docs/config.md#全部配置项) · [一场戏怎么剪](docs/director.md) · [剪辑单格式](docs/timeline.md) · [版本计划](docs/roadmap.md) · [开发记录](docs/changes.md)

## 本地试用

**先试选片，无需接硬盘。** 解压本地试用包，在 Codex 中打开含本文件的文件夹。包内 `sample` 有两条合成视频。如果从 GitHub 获取代码，请自备一两段测试视频放入 `sample`。自动分镜已合入 main。

> 先检查 Python、FFmpeg 和 FFprobe。用 sample 里的素材新建 projects/try，按观察式纪录片预设，目标 75 秒，横屏 16:9。盘点后推荐最多六段，保留动作和停顿，告诉我打开哪个选片页。只在本地处理，先别剪，也别通过审核。

**配置改哪里**　[根目录 config.json](config.json) 的 `defaults` 列出所有 18 项。新建后只改 `projects/try/config.json`，推荐用 `config` 命令预览再保存。四种预设、音乐优先级、字幕和调色设置见[配置说明](docs/config.md)。`--limit` 和 `--threshold` 是[本次选片参数](docs/scenes.md)，无需写进配置。

<details>
<summary>手动试用 · Windows PowerShell</summary>

在解压后的 Film-Cut 文件夹中打开 PowerShell。需要 Python 3.12 和带 FFprobe 的 FFmpeg。缺哪个就安装哪个，安装后重开终端。

```powershell
winget install --id Python.Python.3.12 -e
winget install --id Gyan.FFmpeg -e
```

```powershell
py -3.12 -V
ffmpeg -version
ffprobe -version
py -3.12 -m filmcut projects/try init --preset observational --duration 75s --aspect 16:9
py -3.12 -m filmcut projects/try scan sample
py -3.12 -m filmcut projects/try scenes --limit 6
```

想试散文电影预设，先看哪些参数会变。确认后去掉 `--dry-run` 保存。

```powershell
py -3.12 -m filmcut projects/try config --preset essay --dry-run
```

</details>

<details>
<summary>手动试用 · macOS 终端</summary>

在解压后的 Film-Cut 文件夹中打开终端。已安装 Homebrew 时，缺少工具可运行 `brew install python@3.12 ffmpeg-full`，再运行 `export PATH="$(brew --prefix ffmpeg-full)/bin:$PATH"`。

```bash
python3.12 -V
ffmpeg -version
ffprobe -version
python3.12 -m filmcut projects/try init --preset observational --duration 75s --aspect 16:9
python3.12 -m filmcut projects/try scan sample
python3.12 -m filmcut projects/try scenes --limit 6
```

想试散文电影预设，先看哪些参数会变。确认后去掉 `--dry-run` 保存。

```bash
python3.12 -m filmcut projects/try config --preset essay --dry-run
```

</details>

**看到什么算成功**　最后一行 JSON 的 `review` 是相对工程的路径。打开 `projects/try/cache/scenes/本次版本/index.html`。试用包应识别 2 条视频、4 个镜头。点「标记保留」，切到「全部镜头」回看，再重开同一页检查标记。需要交给 Codex 时导出 JSON。

**再试一次**　同一工程跳过 `init`，只调整推荐数量时重跑 `scenes` 即可。想测试自己的素材，先新建另一个工程，把 `scan sample` 中的 `sample` 换成本地视频目录。原片留在原位，详见[硬盘与重连](docs/workflow.md)。

## 只用一句话

在连接硬盘的电脑上打开仓库，按[首次安装](docs/workflow.md)检查工具。把下面的路径换成你的一小批素材。

> 用 E:\旅行\第一天 的画面和现场声，剪 75 秒。想留住大家散场前那一刻。

之后直接说“把 B 机也加进来”“再看看另一首歌，别动已剪的版本”或“继续上次的剪辑”。Codex 根据当前任务调用 [film-cut](.agents/skills/film-cut/SKILL.md)，有取舍时再请你判断。

## 先看值得停留的几秒

> 把下午的素材自动分镜，挑六段让我听听现场声。别漏掉动作结束后安静下来的地方。

[分镜选片](docs/scenes.md)在盘点后按需运行。重复文件只推荐一次，动作和停顿都能入选。切回原片能直接看前后几秒。点「导出修改」交给 Codex 保存。下次说“找车窗上的雨”，能查本片的导演说明和看片记录，重新分镜后仍可回看原段。原片、场记和已审剪辑都保持原样。

## 对齐多机位，只改指定镜头

> 用录音笔做主声，帮我把手机和相机对齐。听听首尾有没有漂移，先别改剪辑。

> 只换第 2 镜的画面，保留原声和字幕。对比上次看过的版本，其他地方变化就停。

[多机位对齐与局部返修](docs/sync-revision.md)支持按共同录音自动找偏移、试听和恢复。用同一个播放器对照多个角度，点画面切机位，导出保留主声的镜头草案。局部返修能指定镜号、锁定轨道，核对两版实际的声画和字幕。保护适用于等长、切点不动的返修。

## 换风格或只调一项

[根配置](config.json) 提供观察式纪录片、散文电影、情绪蒙太奇和竖屏人物短片四套预设。每部片在工程内保存独立的 config.json。可以直接说“沿用散文电影的节奏，改成 3 分钟，横屏 16:9，其他不变”，未提及的设置保持不变。新片可套用完整预设，已有影片默认保留歌单、字幕、画幅与时长。

[查看预设、配置优先级、画幅和审核规则](docs/config.md)。时长和镜头节奏用于规划与检查，实际导出遵循已审剪辑单。

## 用喜欢的画面试色

> 参考这段视频第 8 到 16 秒的暮色。让手机拍的两条先靠近相机，屋里的灯保留暖色。先看效果。

[试色室](docs/color.md)接受本地截图或参考视频。用同一帧比较当前版、统一机位、参考风格。只想统一不同设备的颜色也可以。试色不改原片和剪辑单，采纳后可以恢复。第一版适合已确认的 SDR 素材。

也可以说“检查晚餐这场，标出切机位时脸色突然变化的地方”。[色彩连续性检查](docs/color.md#检查镜头之间有没有突然变色)提供接点对照。通过镜头表审核后可[交给 DaVinci Resolve](docs/color.md#在-davinci-resolve-里继续调色)，用原片时间线继续逐镜调色。

## 找下一镜，试切几帧

> 从推门这一下接到街上，挑几组让我看。选好后试试提前 5 帧，带上声音和字幕。

[主动找接镜](docs/transitions.md#让-codex-主动找两镜)先给最多三组原声短样。排进剪辑单后，可以[按帧调整切点](docs/transitions.md#把切点提前几帧)，也可以单看任意时段的[完整声画](docs/transitions.md#完整声画预览)。确认前保留当前剪辑。

## 把喜欢的转场存起来

> 参考第 8 秒的推镜。在这两个镜头间试一次，下一场街声提前 0.3 秒。喜欢的话，我会叫你存成「末班车」。

[转场与个人库](docs/transitions.md)支持局部参考拆解、21 种画面接法、声音先入或晚退。同一位置切换两版，收藏和采纳可以分开。下次直接说“试一下末班车”。

## 先定故事还是先选歌

默认 `story_first` 可以先靠原声剪好故事。切换到 `bgm_first` 时，先选本地音乐、定乐句和切点。粗剪审片页可在原声和配乐试听之间切换。歌词、译文、对白、旁白有独立位置和样式。

> 这次配乐优先，从我给的歌单里找。歌词放上方，译文用小一号的暖白色。对白在下方正中，旁白靠右。保留所有对话前的呼吸声。

**音乐来得太早、断得太快？** 说“让我对比原声、现在的剪法和建议版，尤其听听他最后一句话”。原声粗剪通过后可直接跳到音乐进出处试听。想在达芬奇里自己调，让 Codex 导出独立音轨。

**想听整片怎么配乐？** 直接说“[按情绪排完整部片](docs/music-captions.md#整片配乐与留白)。告别那一刻只听脚步。两首歌之间，从同场原片里找几秒街声，给我听加和不加的区别。”

[找主副歌和换歌点](docs/music-captions.md#找主副歌和换歌点) · [两首歌怎么接、哪里该撤歌](docs/music-captions.md#让两首歌接得自然) · [试听和达芬奇分轨](docs/music-captions.md#听听音乐为什么突兀) · [选曲与四轨字幕指南](docs/music-captions.md) · [可直接套用的 JSON](examples/music-first.json)

## 加一点动态包装

> 船离岸后再出片名，慢一点。守塔人开口时在左下角放姓名。先让我对照一下加字前后。

[包装试映](docs/motion.md)提供片名、章节、人物、地点、动态数字和片尾。粗剪通过后，在同一帧按 1、2 对照，按方向键逐帧看。采用前不动正片。需要时再安装本地 Remotion，已有工程保持原样。[六种样式示例](examples/motion.json)

> 用船离岸前那一帧试两张封面。先看极简留白和档案章，选好再做四秒片头。

[纸刊封面与片头](docs/motion.md#纸刊封面与片头)有六种版式。素材盘点后可先出 PNG。动态片头在粗剪通过后试映。重录、困难接点和局部返修可看[三种检查](docs/director.md#从-ai-cut-借来的三种检查)。

## 交付 4K 和 HDR

> 导出一版 4K HDR，再留一版 4K SDR。先检查哪些素材可以保留 HDR。

[交付指南](docs/delivery.md)支持分别选择 4K 和 HDR。普通屏幕先看 SDR 审片版。审核通过后，HDR 成片从原片保留 PQ 或 HLG，提供可选字幕轨。每版保存在独立目录。

## 在 ChatCut 继续剪

> 把已经确认的原声粗剪交给本机 ChatCut，保留每个镜头的切点，先别改它的时间线。

[桌面交接](docs/chatcut.md)可以先离线生成交接单。在同一台电脑上核对接收项目后，可将指定版本的 MP4 注册到素材库。排入时间线由 Codex 按桌面端的实时工具完成。真实桌面联调待验证。

## 导演什么时候看

|审核点|你能打开的东西|最重要的问题|
|---|---|---|
|brief 创作方向|brief.md|希望观众记住谁的哪一刻？|
|select 素材筛选|edit/index.html、分镜选片页、selects.md|有被错过的动作或不能用的画面吗？|
|edit 结构|edit/story.md、timeline.json|镜头顺序改变了事情的真实含义吗？|
|rough 原声版|renders/版本/review.html|不听配乐，哪里还想多停一会儿？|
|screen 声画版|同目录的审片页、SRT、技术报告|音乐、字幕和包装是否抢走了人物？|

审片页可跳镜头和记意见，提示尚未导出的条数。关闭前请确认批注已下载。把文件交给 Codex 核对版本，也可以直接说时间码。通过后按源素材和工程画幅重新渲染高清网络版，人工通看后再决定发布。工程只存在本地，GitHub 管代码和匿名任务。新工程在 projects/ 或仓库之外，记得单独备份。

<details>
<summary>进阶索引 · 一个入口与六个专项 Skill</summary>

|技能|负责|
|---|---|
|[film-cut](.agents/skills/film-cut/SKILL.md)|一句话起步、续剪、审片与回退|
|[film-ingest](.agents/skills/film-ingest/SKILL.md)|盘点、自动分镜、精彩片段初筛、抽帧与重连|
|[film-story](.agents/skills/film-story/SKILL.md)|拍摄建议、结构、分镜、选择理由|
|[film-picture](.agents/skills/film-picture/SKILL.md)|主声音轨、波形同步、机位切换、参考调色、转场、纸刊封面与动态包装|
|[film-dialogue](.agents/skills/film-dialogue/SKILL.md)|现场声、配音、逐词复核与字幕|
|[film-bgm](.agents/skills/film-bgm/SKILL.md)|授权曲库选段、节拍建议、歌词冲突与混音|
|[film-deliver](.agents/skills/film-deliver/SKILL.md)|审片输出、局部返修保护、导出与技术检查|

</details>

## 能力边界

Python 3.11+ 标准库配合 FFmpeg、FFprobe 完成基础流程。NumPy 波形同步、Whisper 转写、librosa 测拍和 Remotion 包装为可选项。镜头解读、音乐选择、同步点、事实和审美依靠导演与 Codex 共同确认。CLI 读取剪辑单执行，单独运行不会自动理解整盘视频。

目前面向整数帧率、六种画幅的 SDR 与 HDR、立体声网络放映。照片可盘点并用于封面。Resolve 交接使用 FCPXML 和分层 LUT，实机导入待验证。未集成剪映草稿、院线母版或外部生成 API。粗剪和成片每次重新编码，先评估磁盘和耗时。

流程参考 [vlog-cut](https://github.com/hahadu4520/vlog-cut) 的分段审核和 [vlog-jianying-one-stop](https://github.com/iamcrisiloveyoutoo-commits/vlog-jianying-one-stop/blob/main/references/bgm-auto.md) 的无配乐版与对白保护思路。工程代码和技能独立编写，运行不需要安装这两个项目。
