# 从硬盘到第一次审片

## 在哪台电脑工作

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
```

两端安装 Noto Sans CJK SC 中文字体，确认 FFmpeg 包含 libx264 和 AAC。想用合成画面试跑，回到 [本地试用](../README.md#本地试用)。审片页和同目录的 film.mp4 一起保留。浏览器不支持本地播放时直接看 MP4，记录时间码。网页服务器须支持 HTTP Range 才能可靠跳转。

可选功能可用仓库内虚拟环境。Windows 运行 `py -3.12 -m venv .venv`，再用 `.\.venv\Scripts\python.exe -m pip install librosa openai-whisper`。Mac 对应 `python3.12 -m venv .venv` 和 `.venv/bin/python -m pip install librosa openai-whisper`。后续命令也用对应解释器。首次转写需下载模型，曲库和原片无需上传给这些工具。

## 开剪前先聊清楚

**先听这个人想拍什么，再决定第一刀。** 只咨询、找资料、盘点或单独试效果，按指定范围做，到此为止。要实际剪片时，先看本次要求和本片已有的 brief.md、project.md、配置及审核进度。新片不继承其他人或其他片的口味。换人接手、方向改变或原确认失效，先核对沿用哪些决定。同一人续剪只谈变化。单项修改只对齐这次的范围和不能动的部分。

1. **只问会改变剪法的事。** 从最不确定的一件开始。想让谁记住什么，必须留住哪个瞬间，哪些人或声音不能出现？有不同剪法时用一个场景说明区别。沿用已说过的答案，与[故事构思](director.md#先聊故事)合计默认最多三轮，每次一问。够用就停。未明确的偏好给建议，隐私和授权未明的内容先排除。
2. **给一版能改的短方案。** 说清这次要交什么、时长画幅、开头和节奏、原声与音乐谁主导，以及保留与避开的内容。有字幕再问用途、语种和译文，按需[先看字幕字样](music-captions.md#先看字幕字样)。还没定歌可用普通例句，允许把选字留到做字幕前。没有字幕就跳过。
3. **复述后等明确答复。** 例如“给家人看的 90 秒横片。先听钥匙声，再见到人，保留那次停顿，不露门牌。先交六段候选，不加歌。按这个方向开始吗？” 要求跳过提问时直接给方案。默认值、选了字体、问完三轮或没回复都不等于同意。需要修改就只改动有分歧的部分，再确认。

在 brief.md 留下本片方向，明确的参数用本片配置，决定、待核项和下一步记在 project.md。确认本片方向沿用 [brief 审核](#每次只做一阶段)，无需再问一遍。未通过前不编排正式镜头表、批量处理或渲染影片。原方向仍有效时不重复批准。只聊想法无需建工程。

## 开一部片子

在 Codex 中打开仓库根目录。若未发现技能，可指定 [film-cut](../.agents/skills/film-cut/SKILL.md)。新片用新目录，已有工程直接[续剪](#续剪与意见核对)。以下是手动操作示例。Windows 用 PowerShell，Mac 把 py -3.12 换成 python3.12，用 P="projects/pilot" 设置工程路径，素材盘用 /Volumes/盘名/目录。

```powershell
$P = "projects/pilot"
py -3.12 -m filmcut $P init --duration 75s --idea "我想留住那天下午，大家还没散的时候"
```

|位置|用途|
|---|---|
|config.json|[本片参数和审核影响](config.md)，可独立微调|
|brief.md / project.md|创作方向与跨会话笔记|
|references/|授权参考分析，注明来源|
|raw/、music/|可选的本地输入目录，外接盘不必复制|
|edit/|场记、结构、时间线、音乐与字幕|
|edit/motion.json|可选的[动态包装](motion.md)，草案另存，试映在 cache/motion/|
|cache/、logs/|缩略图、转写、执行日志和异常|
|renders/、history/|每次输出、历史审批和输入快照|
|state.json、status.md|机器状态和运行 status 时生成的摘要|

先[聊清本片](#开剪前先聊清楚)，把想找的画面和声音留在 brief.md。每个 approve 都只在本人明确通过之后单独执行。下面是语法示例，切勿串成一键批准脚本。

```powershell
py -3.12 -m filmcut $P approve brief --note "认可试剪方向，保留现场声"
```

## 盘点与重连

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

要先找精彩片段，可选[自动分镜与原声选片](scenes.md)。运行 `py -3.12 -m filmcut $P scenes --limit 6`，打开返回的选片页。支持按 ID 限定素材，需要带到下次时点「导出修改」，交给 Codex 核对并保存。只做盘点时跳过这一步。

盘符从 E: 变为 F: 时，先运行下面命令再用新路径重扫。跨电脑先复制工程文件夹，保留 history 和 renders，Mac 上可把第二个目录改成 /Volumes/素材盘/旅行。每个根目录分别处理。

```powershell
py -3.12 -m filmcut $P relink "E:\旅行" "F:\旅行"
```

子目录结构与名字须保持一致。程序匹配大小及头、中、尾各最多 64 KiB 的摘要，任一失败整批取消。抽查无法证明每一字节相同，关键素材另做完整校验。原 ID 保留。重连会使素材审核过期，需复核。重连会更新已登记的扫描范围，再运行 scan 刷新预览。不要在扫描中途拔盘。

## 每次只做一阶段

按[当前状态](#续剪与意见核对)选择本阶段，只在导演明确通过当前版本时执行该阶段的 approve。按本片 `music_priority` 确定[创作顺序](music-captions.md#选择工作顺序)。配乐优先在确认镜头表前选段，故事优先在原声粗剪通过后选曲。

|看到的阶段|操作和停下来的位置|
|---|---|
|brief|[开剪前先聊清楚](#开剪前先聊清楚)，确认[本片审美方向](director.md#本片审美方向)和隐私边界，再 approve brief|
|select|[检查漏选的停顿](scenes.md#怎么挑)，完成 edit/selects.md。有故事线索时用 `check --story` 核对新发现、暂缺和待核内容。确认隐私和备用段落，再 approve select|
|edit|[设计段落、接镜与节奏](director.md#从选段到镜头表)，完成 edit/story.md 和 [timeline.json](timeline.md)，按需[统一机位和试色](color.md)。执行 check，复看接点，审镜头表，再 approve edit|
|rough|运行 render rough。Codex 先看原声版，再[对照意图复看](director.md#审美复核)，给导演看一处关键取舍。导演满意再 approve rough|
|screen|可选 transcribe，有字幕时先沿用或[确认字样](music-captions.md#先看字幕字样)，校对字幕和[配乐落点](music-captions.md#用音乐带出情绪)，按需[试映包装](motion.md)，更新 mix.md，运行 render screen。需要提前看风险时才单独运行 check --mix。完整试听后 approve screen|
|final|运行 render final，按需选择[4K 与 HDR](delivery.md)，核对实际画幅、字幕、授权及报告，通看后决定是否发布|

声画版和成片可沿用粗剪的复看方法。构思和编排用 film-story，素材用 film-ingest，画面用 film-picture，台词与字幕用 film-dialogue，配乐用 film-bgm，审片与交付用 film-deliver。

通过原声粗剪后，如需转到 ChatCut，先[生成交接单](chatcut.md#codex-操作顺序)并核对接收项目。单纯准备不会改变剪辑进度。

各操作前加 `py -3.12 -m filmcut $P`，approve 结尾加 `--note "本人意见"`。render 内置预检，输出到新版本目录。只给导演当前有效的审片入口，异常查该版 report.md 和[本机日志](#命令与排错)。离开审片页前导出意见，把 JSON 交给 Codex 并说明“只改第二条，其余先讨论”。

## 在画面上拖动字幕

1. 在新生成的**声画审片**页点「调字幕样式与位置」。画面暂停。没有字幕时点「下一句」。
2. 点画面里的字或下方的类别。选字体、拖字号滑杆（也可输入 16–120）、点色块取色或输入六位色号。当前画面即时预览，整类生效。点「还原这一类」撤回。
3. 选「横排」或「竖排」，用手指或鼠标拖动，方向键微调。虚线距边缘 5%。用「上一句」「下一句」复查长句、遮挡和双语重叠。「返回样片」可对照原版。
4. 关闭前点「导出意见」，把 JSON 交给 Codex，说“先按这个排版预览这几秒”。只导出改动，未修改的设置保留。

**四类独立调整。** 对白、旁白、外文原唱、中文歌词或译文分别选字。韩文和高棉文混播时，下拉框列出搭配使用的字体。标为中文原唱的歌沿用译文字样，位置和方向跟原唱主行。

**找不到某款字体时**，先查[字体来源与授权](music-captions.md#先看字幕字样)。审片页保留当前字样，最多另列两套在渲染机上通过试排的候选。缺少候选时仍能调大小与颜色。想指定其他字体，告诉 Codex 字体名，先在渲染机试样。字号按现有字形缩放，换行、换列、描边和淡入淡出要看重排效果。

Codex 用 `status --notes` [核对版本](#续剪与意见核对)。仅当 matches 为真且导演明确要求应用时，用 config 合并 `feedback.caption_styles`，先[预览](transitions.md#完整声画预览)该时段，再复看长句。不会自动批准。旧版批注先重新定位。

旧审片页需重新运行 `render screen`。有字幕的声画版多保存同目录的 `placement.mp4`（无声、无字幕）。字形图保存在网页内，审片机无需安装同款字体。候选越多，生成越慢、网页越大。分享前核对隐私。

## 续剪与意见核对

```powershell
py -3.12 -m filmcut $P status
py -3.12 -m filmcut $P status --notes "E:\审片\版本-notes.json"
```

续剪先看 status 和 project.md。有批注文件时直接用 status --notes 即可。stage 是所处阶段，state 决定下一步。[预览文件](#别把预览当作审核)的路径本身不能说明审核状态。批准或撤回会返回后续状态，无需紧接着再查。status.md 保留可读详情。

|返回状态|含义|
|---|---|
|prepare|准备本阶段内容，尚未有本阶段可看的样片|
|review|样片待看，使用 review 指向的当前版本|
|stale|旧版或输入发生变化，先查 changed 和 status.md，暂不显示失效链接|
|export|已通过声画审片，待导出|
|verify|已导出，待人工通看|

新渲染的审片页默认隐藏剪辑理由。播放中可以点「想保留」或「走神了」，也可以输入感受后点「记一条」。点时间码回看，误点可移除。旧页沿用原界面，已有批注仍能用。

点「对照创作意图」看本片方向、每刀理由和下一镜的声画接法。可搜“椅子”跳到写过它的镜头，清空搜索恢复列表。页面含素材编号和创作信息，外发前核对授权。

有复看线索时展开「接镜与呼吸」，点时间从前 3 秒连看。配乐优先的粗剪点配乐提示会切到试听轨。连续近等长、沿用推荐理由、声画同切、相同效果和连踩拍点都值得听一遍。提示依据剪辑单和已有音乐分析，不能证明听感生硬。保留有意的重复，无需消除提示。

**离开前导出意见并检查下载文件。** 标记暂存在这一页。导出含全部已记批注、版本、时间，支持切换试听时还会记录当时的声轨。导出后若全部移除，在同一页重新导出空列表，交给 Codex 时说明以新文件为准。旧下载文件和已经执行的改动不会自动撤回。「想保留」不锁镜，「走神了」不删镜，两者都不代表通过审核。

`status --notes` 只核对，不改片或审批。匹配时按 JSON 顺序在本次 `status.md` 标出镜号和成片起止秒，切点归后镜，片尾归末镜。「前后连看秒」包括当前镜和两侧各一镜，首尾按实际范围。做[审美复核](director.md#审美复核)时按批注当时的声轨回看这一段，尤其注意声桥和叠化。下一次 status 会刷新表格。旧版或过期批注不映射，先按旧版动作和声音重新定位。

[字幕调整](#在画面上拖动字幕)还会核对轨道和可见时间。

### 别把预览当作审核

`review` 是可打开的文件路径，通常相对工程目录。选片、调色、接镜和配乐试听都可能返回这个字段。只有 `status` 显示 `state=review` 才在等待样片审核。采用试剪方案也不会自动通过阶段审核。

|要做什么|命令|时间或编号|
|---|---|---|
|从原片查动作|inspect|素材 ID、原片起止秒和步长|
|回看当前剪辑|preview|成片起止秒，含已有混音、字幕和包装|
|比较改动前后|transition preview|前镜序号，从 1 开始。移动切点用帧数，[增加片长](transitions.md#给画面和故事留时间)用秒数|
|试色或检查跳色|color preview / color check|试色要参考素材，查跳色只看本片相邻镜头。见[调色](color.md)|
|对齐多机位、选角度|sync preview / sync pick|同步预览编号与主声起止秒，见[同步选片](sync-revision.md#同步选片)|
|试听配乐、试映包装|music-preview / motion preview|已审核的原声粗剪，按成片时间|
|生成正式审片版|render rough / render screen|当前审核阶段，每次产生独立版本|

## 命令与排错

用 `python -m filmcut 工程目录 命令 --help` 查参数。长选项要写全，例如 `config --full-preset` 是整套重置，`transition preview --full` 是试听完整声画。成功返回一行 UTF-8 JSON，失败返回非零退出码和错误提示。config 单独运行返回完整配置，加 --dry-run 只预览变化。下面是预览改时长的结果。

```json
{"changed":{"target_seconds":90},"preview":true,"review_from":"brief"}
```

本地 logs/commands.jsonl 记录外部命令与诊断，logs/render.jsonl 按版本记录镜头进度。render 内置预检和渲染后的输入复核。新版本审批只跟踪实际使用的曲目、相关歌词和设置。改候选歌单、目录或选曲提示不触发重审。配乐优先时换曲、移动入点回到 edit。修改混音、已用字幕、已采用包装、mix.md 回到 screen。旧批准凭据继续按旧规则验证，未重新确认前仍可能因曲库变化失效。素材本身的大小与修改时间在预检、审核和渲染时另查。

## 返工和安全

- 只是提出修改意见时先核对版本。明确要撤回已通过的阶段时，先保存副本，再执行 `py -3.12 -m filmcut $P reopen edit --note "让第二个镜头晚半秒再切"`。撤回只解除本阶段及后续审核，不删除旧输出。想恢复旧剪法，从 history 对应版本复制具体文件，核对素材映射后重新检查和审片。不要覆盖 state.json。
- 每次仅开一个写入会话。长片临时分段和拼接文件可能占用较大空间。失败看 logs/commands.jsonl 及当前输出目录，旧成片仍在，失败目录可能留下临时文件。Git 不备份影片工程，单独备份到第二块盘。
