# Film Cut ｜ 导演的剪辑工作台

用 Codex 和本地 FFmpeg 剪观察式纪录片、艺术 Vlog。先找到一个值得停留的动作，把现场声听完整，再决定有没有必要放音乐。

**第一次使用，建议从硬盘上一个下午的素材里剪 60–90 秒。** 熟悉流程后再开约 20 分钟的长片工程。导演把握故事、情绪与发布，Codex 管理场记、镜头表、执行和返工。

[开始使用](docs/workflow.md) · [全部 18 项配置速查](docs/config.md#全部配置项) · [一场戏怎么剪](docs/director.md) · [剪辑单格式](docs/timeline.md) · [版本计划](docs/roadmap.md) · [开发记录](docs/changes.md)

## 直接交给 Codex

把私有仓库克隆到连接硬盘的电脑，在 Codex 中打开仓库根目录。先读[安装与检查](docs/workflow.md)。将下方路径换成自己的一小批素材。

> $film-cut 帮我新建《第一场戏》试剪工程。原片在 E:\旅行\第一天，只读，工程放在 projects/pilot。现场声和画面主导，少量旁白，先不用音乐。请先问我想留住哪一刻，然后给我看素材表和两个开场方案。每次需要我决定时，只问一个具体问题。未获同意不要把素材发给外部服务。

还没有素材时可以说：

> $film-story 我想拍一个人最后一次关店。给我两种能在现场观察到的开场，列出要等的动作、要录的声音、需要事先征得谁的同意。

## 换风格或只调一项

[根配置](config.json) 提供观察式纪录片、散文电影、情绪蒙太奇和竖屏人物短片四套预设。每部片在工程内保存独立的 config.json。可以直接说“沿用散文电影的节奏，改成 3 分钟，横屏 16:9，其他不变”，也能用命令传参。

```powershell
py -3.12 -m filmcut projects/shore init --preset essay --duration 3m --aspect 16:9
py -3.12 -m filmcut projects/shore config --aspect 9:16 --dry-run
```

[查看预设、配置优先级、画幅和审核规则](docs/config.md)。时长和镜头节奏用于规划与检查，实际导出遵循已审剪辑单。

## 先定故事还是先选歌

默认 `story_first` 可以先靠原声剪好故事。切换到 `bgm_first` 时，先选本地音乐、定乐句和切点。粗剪审片页可在原声和配乐试听之间切换。歌词、译文、对白、旁白有独立位置和样式。

> 这次配乐优先，从我给的歌单里找。歌词放上方，译文用小一号的暖白色。对白在下方正中，旁白靠右。保留所有对话前的呼吸声。

[选曲与四轨字幕指南](docs/music-captions.md) · [可直接套用的 JSON](examples/music-first.json)

## 导演什么时候看

|审核点|你能打开的东西|最重要的问题|
|---|---|---|
|brief 创作方向|brief.md|希望观众记住谁的哪一刻？|
|select 素材筛选|edit/index.html、selects.md|有被错过的动作或不能用的画面吗？|
|edit 结构|edit/story.md、timeline.json|镜头顺序改变了事情的真实含义吗？|
|rough 原声版|renders/版本/review.html|不听配乐，哪里还想多停一会儿？|
|screen 声画版|同目录的审片页、SRT、技术报告|音乐与字幕是否抢走了人物？|

每版审片页能跳镜头、暂停记意见、导出带时间和版本的 JSON。通过后按源素材和工程画幅重新渲染高清网络版，人工通看后再决定发布。工程只存在本地，GitHub 管代码和匿名任务。新工程在 projects/ 或仓库之外，记得单独备份。

## 七个可单独使用的技能

|技能|负责|
|---|---|
|[film-cut](.agents/skills/film-cut/SKILL.md)|一句话起步、续剪、审片与回退|
|[film-ingest](.agents/skills/film-ingest/SKILL.md)|盘点、抽帧、外接盘重连与场记|
|[film-story](.agents/skills/film-story/SKILL.md)|拍摄建议、结构、分镜、选择理由|
|[film-picture](.agents/skills/film-picture/SKILL.md)|主声音轨、机位切换、转场与试色|
|[film-dialogue](.agents/skills/film-dialogue/SKILL.md)|现场声、配音、逐词复核与字幕|
|[film-bgm](.agents/skills/film-bgm/SKILL.md)|授权曲库选段、节拍建议、歌词冲突与混音|
|[film-deliver](.agents/skills/film-deliver/SKILL.md)|审片输出、返工、导出与技术检查|

## 能力边界

Python 3.11+ 标准库配合 FFmpeg、FFprobe 完成基础流程。Whisper 转写、librosa 测拍是可选项。镜头解读、音乐选择、同步点、事实和审美依靠导演与 Codex 共同确认。CLI 读取剪辑单执行，单独运行不会自动理解整盘视频。

目前面向整数帧率、六种画幅的 SDR、立体声网络放映。仅对图片建索引。未集成剪映草稿、自动多机位波形同步、专业调色、院线母版或外部生成 API。粗剪和成片每次重新编码，先评估磁盘和耗时。

流程参考 [vlog-cut](https://github.com/hahadu4520/vlog-cut) 的分段审核和 [vlog-jianying-one-stop](https://github.com/iamcrisiloveyoutoo-commits/vlog-jianying-one-stop/blob/main/references/bgm-auto.md) 的无配乐版与对白保护思路。工程代码和技能独立编写，运行不需要安装这两个项目。
