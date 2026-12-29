# Film Cut ｜ 用 Codex 剪实拍影片

用一句话告诉 Codex 你想让观众记住什么。它会[先和你聊清楚](docs/workflow.md#开剪前先聊清楚)，给一版简短方案，等你点头再剪。续剪只核对变化。

**只有零散想法**　直接聊，不用接盘或建工程。[先聊故事](docs/director.md#先聊故事)

> 我爸的小店要关了。我记得钥匙声、门边的椅子和他每天那句“明天见”。不想拍成告别仪式。最多问我两次，给我一条故事线。

**手里已有素材**　在接硬盘的电脑上用 Codex 打开仓库根目录，把例子里的路径换成你自己的。

> 用 E:\旅行\第一天 的素材，剪 75 秒，横屏 16:9。先帮我选六段，保留散场后的安静镜头。让我看过再剪。

**接着剪**　告诉 Codex 本片的工程目录，比如“继续 projects/pilot，先告诉我上次看到哪一版”。它会核对当前状态和上次的笔记。[续剪与审片](docs/workflow.md#续剪与意见核对)

## 本地试用

第一次使用先按 [Windows 或 Mac 安装说明](docs/workflow.md#在哪台电脑工作) 检查 Python、FFmpeg、FFprobe 和中文字体。日常剪片可以直接用自然语言。想先试运行，在仓库根目录按系统选一组命令。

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

第一条命令创建独立的 `projects/demo`，用三条合成视频模拟审核，返回 11 秒样片的审片页。第二条用同一批素材生成选片页，把返回的 `review` 路径接在 `projects/demo/` 后打开。试试「标记保留」和「导出修改」。已有演示工程可直接运行第二条。真实影片另建工程，勿用演示脚本审批。

## 剪到哪一步就看哪一行

|想解决的问题|可以直接说|操作说明|
|---|---|---|
|定风格、片长、画幅|换成散文电影，保留歌单和字幕，先给我看改动|[18 项配置](docs/config.md#全部配置项)|
|看剪得好不好|我想拍出等人的感觉。把空椅子出现的两处连起来看，删掉第二次会少什么？先别改|[本片方向](docs/director.md#本片审美方向) · [审美复核](docs/director.md#审美复核)|
|找素材|找回上次标过的雨中车窗，再看看没注意到的安静镜头|[分镜和看片记录](docs/scenes.md) · [硬盘重连](docs/workflow.md#盘点与重连)|
|理故事|对照构想，告诉我哪些拍到了，哪些还没看完|[线索核对](docs/director.md#接上硬盘之后) · [镜头表](docs/timeline.md)|
|切机位|用录音笔做主声，给我看开门时两台相机的画面|[同步选片](docs/sync-revision.md#同步选片)|
|接镜和节奏|我想拍出他舍不得走。你来找切点，给我对比一处最影响情绪的接法|[怎么设计](docs/director.md#从选段到镜头表) · [按动机找接法](docs/transitions.md#按动机找接法) · [局部精剪](docs/transitions.md#把切点提前几帧)|
|照片和定格|他说起老店时，可以穿插相册里的照片。什么时候出现、留多久你来定，保留他说话的声音|[怎么选时机](docs/director.md#让静帧接过画面) · [对照与撤回](docs/timeline.md#静帧)|
|调色|按这张截图试色，先检查两个机位切换时脸色有没有跳变|[调色与连续性](docs/color.md)|
|配乐与留白|等他说完再进音乐，换歌时试试同场的脚步声|[整片配乐](docs/music-captions.md#整片配乐与留白) · [换歌](docs/music-captions.md#让两首歌接得自然)|
|字幕与包装|先给我两套字样。韩文和高棉文要清楚，译文试手写体|[先看字样](docs/music-captions.md#先看字幕字样) · [四轨字幕](docs/music-captions.md#四轨字幕的时间) · [封面和动态包装](docs/motion.md)|
|想边看边调字幕|旁白换成手写体、调大一点，对白保持原样|[试字体、字号、字色，切换横竖排和拖动字幕](docs/workflow.md#在画面上拖动字幕)|
|局部复核|只看 42 到 48 秒，带上音乐和字幕|[完整声画预览](docs/transitions.md#完整声画预览) · [固定切点返修](docs/sync-revision.md#只改一处保护其余内容)|
|交接或导出|让我在达芬奇里换镜头、推迟音乐，现场声保持不动|[达芬奇多轨精剪](docs/resolve.md) · [只交画面](docs/color.md#在-davinci-resolve-里继续调色) · [独立 WAV](docs/music-captions.md#在-windows-上继续精修声音) · [ChatCut](docs/chatcut.md) · [4K 与 HDR](docs/delivery.md)|

## 什么时候需要你决定

创作方向 → 素材与隐私 → 故事与镜头表 → 原声粗剪 → 混音与字幕。每一步都等你明确通过。批注可以直接说时间码，也可以从审片页导出后交给 Codex。导出成片后请通看，再决定是否发布。[五个审核点](docs/workflow.md#每次只做一阶段)

每部片放在 `projects/` 或仓库外，配置只改工程里的 `config.json`。原片只读，工程和素材另做备份。当前支持整数帧率、立体声和网络交付。按需安装波形同步、转写、音乐分析与动态包装的依赖。Windows、Mac、Resolve 实际导入、ChatCut 联调与实拍长片仍待验证。

[剪辑入口](.agents/skills/film-cut/SKILL.md) · [项目约定](AGENTS.md) · [待验证事项](docs/roadmap.md) · [变更记录](docs/changes.md)

流程参考 [vlog-cut](https://github.com/hahadu4520/vlog-cut) 的分段审核和 [vlog-jianying-one-stop](https://github.com/iamcrisiloveyoutoo-commits/vlog-jianying-one-stop/blob/main/references/bgm-auto.md) 的无配乐版与对白保护思路。运行无需安装这两个项目。
