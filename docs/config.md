# 换一种剪法，保留自己的习惯

通常只要说风格、时长、画幅或是否先选音乐。都可以省略。节奏、旁白等按需说明，排版、帧率和衰减等技术参数见下表。

> 用散文电影的预设新建《岸边》。时长改成 3 分钟，画幅 4:3，保留长镜头的节奏。旁白只在开尾各说一句，其他沿用预设。先给我看看这部片子的参数。

> 既有工程只调整画幅为 9:16，先预览哪些审核会过期。别改旁白、节奏和原片，对可能裁掉人物的镜头单独标记。

第一次本地测试从 [README 的本地试用](../README.md#本地试用) 开始。分镜选片数量、切分灵敏度和标记核对只在 [scenes](scenes.md) 命令中传入。

## 全部配置项

打开仓库根目录的 [config.json](../config.json)，在 `defaults` 里能看到全部 **18 项**。只改一部片时，编辑该影片工程里的 `config.json`。想把几项偏好用到多部片上，参考 [quiet.json](../examples/quiet.json)。

| 字段 | 用来调整 | 出厂默认值 | 可选值或填写规则 | 复核起点 |
|---|---|---|---|---|
| `style` | 整体风格 | 观察式纪录片，文艺、优雅、克制 | 非空文字，例如「夏日散文，带一点幽默」 | brief |
| `pacing` | 剪辑节奏 | 等一个动作自然结束，保留人物反应与安静的空镜 | 非空文字，例如「开头快，后半段放慢」 | brief |
| `shot_seconds` | 单镜头参考时长 | `[4, 14]` | 两个数字，0 < 最短秒数 ≤ 最长秒数 ≤ 86400，可含小数 | edit |
| `color` | 色彩方向 | 先匹配机位，让肤色和自然光保持真实 | 非空文字，例如「偏暖，保留夜景暗部」。[本场试色与强度](color.md)单独设置 | brief |
| `narration` | 旁白密度与口吻 | 现场原声和画面主导，只在必要处补一句旁白 | 非空文字，例如「全片无旁白」 | brief |
| `music` | 配乐策略 | 先听无配乐版，让环境声带出情绪，允许整场留白 | 非空文字，例如「仅在片尾进入」 | brief |
| `transitions` | 转场方式 | 以硬切、视线衔接和声音先行为主 | 非空文字，例如「章节间淡黑，其余硬切」。[每个接点与个人库](transitions.md)独立设置 | brief |
| `target_seconds` | 目标片长 | `1200`（20 分钟） | 1–86400 秒，可含小数。JSON 用数字，命令行可用 `--duration 3m` | brief |
| `aspect_ratio` | 输出画幅 | `"16:9"` | `16:9`、`9:16`、`1:1`、`4:5`、`4:3`、`2.39:1` | edit |
| `framing` | 素材与画幅不一致时如何处理 | `"pad"` | `pad` 保留全画面并补黑边，`crop` 居中裁切铺满 | edit |
| `fps` | 每秒帧数 | `25` | 整数 24、25、30、50、60，镜头时长乘帧率须为整数 | edit |
| `subtitle_size` | ASS 字幕字号 | `52` | 16–120 的整数，审片与成片按同一比例排版 | screen |
| `duck_db` | 对白保护区内的配乐衰减 | `-12` | −60 至 0 dB，可含小数。0 表示不降低，越负越轻 | screen |
| `music_priority` | 故事或配乐先行 | `"story_first"` | `story_first` 先剪故事，`bgm_first` 先确认配乐选段 | brief |
| `music_sources` | 本片的选曲来源 | 空目录、空清单、空提示 | directory 指本地文件夹，playlist 是候选列表，prompt 记录这次的意图 | 新审核中只改候选不返工 |
| `lyrics_mode` | 歌词显示 | `"off"` | off 关闭、original 原文、translation 译文、bilingual 双语 | screen |
| `translation_language` | 目标语言 | 简体中文 | 非空文字。由 Codex 按要求翻译已提供的文字，渲染器读取译文文件 | screen |
| `caption_styles` | [对白、旁白、外文歌词、中文歌词或译文](music-captions.md#先看字幕字样) | 见 [四轨设置](music-captions.md#四轨独立排版) | base 提供共用样式。dialogue、narration、lyrics、translation 可独立指定字体与位置。[审片时](workflow.md#在画面上拖动字幕)用 direction 切换横竖排，shift 微调位置。lyrics 可选 font_ko、font_km 和中文原唱清单 chinese_tracks | screen |

**看懂生效范围。** 六个创作描述字段指导 Codex 做创作判断。修改文字不会自动套滤镜、插入配乐或改写镜头表。两个时长字段用于规划和预检，程序报告偏差，保留真实动作和对白。画幅、帧率、构图、字号和衰减量控制渲染或混音。详见[配乐与四轨字幕](music-captions.md)。

**看懂复核起点。** `brief` 对应创作方向，`edit` 对应镜头表，`screen` 对应声画审片。修改多项时从最早受影响的阶段复核。调整字段顺序或缩进不影响审核。新工程的每个渲染版本都附带当时的配置。

### 预设与局部调整

- **仓库根目录**　`default_preset` 选择新工程默认预设，出厂值为 `observational`。`defaults` 列出完整参数，`presets` 中每套预设只写要覆盖的值。`"observational": {}` 表示继承全部默认值。比如将 `defaults.fps` 改成 24，所有没有单独指定帧率的预设在下次新建时都会用 24。
- **影片工程**　`preset` 记录预设来源。新建项目的 `init --preset` 套用整套模板，已有影片的 `config --preset` 只切换创作方向。运行 `py -3.12 -m filmcut projects/shore config` 查看这一部片实际采用的所有值。
- **单镜头与单曲**　[镜头表和配乐表](timeline.md) 可分别覆盖 `framing` 与 `duck_db`。源片段、单镜头试色、音轨、保护区、曲目入点、拍点和歌词区间都随具体素材变化，填写在各自的剪辑单里。

## 从四套预设起步

|名称|创作方向|目标时长|画幅|单镜头参考|
|---|---|---|---|---|
|observational（默认）|观察式纪录片，现场声为主|20 分钟|16:9|4–14 秒|
|essay|散文电影，反复出现的意象与片段独白|6 分钟|4:3|5–12 秒|
|rhythm|情绪蒙太奇，强弱节奏变化|90 秒|16:9|1–4 秒|
|portrait|竖屏人物短片，人物原话带出故事|60 秒|9:16|2–6 秒|

想保存自己的风格，可在 `presets` 里添加一个名字，只填写与 `defaults` 不同的项目。模板随代码共享，别写私人路径和人物信息。

新建时，程序将合并后的完整配置复制到**影片工程根目录的 config.json**。只修改工程内的文件就能单独调整这支片。更新模板、切换仓库分支不会重新套用到旧片。

## 用命令操作

用 `config` 查看本片实际设置，[配置表](#全部配置项)列出默认值和可选范围。只沿用导演点名的往期偏好。切换风格先用 `--dry-run` 看影响，再核对[本片审美方向](director.md#本片审美方向)。以下示例在仓库根目录的 Windows PowerShell 执行，Mac 把 py -3.12 换成 python3.12。项目目录只初始化一次。

```powershell
# 基于散文电影新建工程，目标 3 分钟，4:3
py -3.12 -m filmcut projects/shore init --idea "岸边" --preset essay --duration 3m

# 查看实际配置
py -3.12 -m filmcut projects/shore config

# 预览更换创作风格，保留个人设置
py -3.12 -m filmcut projects/shore config --preset rhythm --dry-run

# 只有希望重置全部参数时，先检查歌单、字幕等将发生的变化
py -3.12 -m filmcut projects/shore config --full-preset rhythm --dry-run

# 只微调时长与画幅，其余字段不变
py -3.12 -m filmcut projects/shore config --duration 150s --aspect 16:9
py -3.12 -m filmcut projects/shore status
```

- 只改一句描述用 `--style`，调整时长用 `--duration 90s`，也支持 3m、1.5h。局部配置优先于预设。
- 已有影片用 `config --preset` 切换风格、节奏、镜头参考时长、色彩、旁白、配乐描述和转场。片长、画幅、帧率、构图、音乐优先级、歌单、歌词、字幕、衰减量不变。如只想借用一项节奏，用局部覆盖。
- **迁移提醒**　此前在已有工程整套套用预设的脚本须改用 `config --full-preset 名称`。先加 `--dry-run` 核对，明确同意后去掉它才保存。已使用的曲目选段表与原片都不会被删除。
- 修改和预览只返回变化字段与最早受影响的审核阶段。比如 `caption_styles.narration.color` 只涉及旁白颜色。没有变化时返回空的 changed。单独运行 `config` 可看完整值。历史审批沿用原版本的复核范围。

### 把几项改动留作下次复用

用仓库里的 [examples/quiet.json](../examples/quiet.json) 在任意风格上叠加相同的旁白、节奏和字幕偏好。想做自己的版本，可以复制到本地 projects/quiet.json 再修改。

```json
{
  "narration": "只有开头和结尾各一句，中间保留现场声",
  "shot_seconds": [6, 18],
  "subtitle_size": 48
}
```

```powershell
py -3.12 -m filmcut projects/shore config --config examples/quiet.json
```

优先顺序从低到高为**当前工程值或新选的模板 → --config 文件 → 同次调用的单项参数**。局部调整文件省略 preset。工程内的完整 config.json 必须保留全部字段。CLI 保存前后版本在 history 中。直接编辑 JSON 前请自行备份，保存后再运行 status。配置文件使用 UTF-8、双引号，无注释和尾逗号。

## 画幅和构图

|aspect_ratio|审片版|默认成片|加 --4k|
|---|---|---|---|
|16:9|960×540|1920×1080|3840×2160|
|9:16|540×960|1080×1920|2160×3840|
|1:1|540×540|1080×1080|2160×2160|
|4:5|544×680|1080×1350|2160×2700|
|4:3|720×540|1440×1080|2880×2160|
|2.39:1|956×400|1912×800|3840×1606|

[导出选项](delivery.md)按本次任务生效。render final 可单独或同时加 `--4k` 和 `--hdr`，不改工程配置。横竖屏使用 UHD 尺寸，其他画幅保留构图，宽银幕按偶数像素取整。

所有内置预设默认使用 pad，完整保留画面并在两侧或上下补黑边。crop 居中裁切铺满画布，未做主体追踪。比如竖屏片中的横屏双人对话可以给该镜头加 `"framing": "pad"`，即使工程选择 crop 也不会切掉站在两边的人。画幅变化后复查人物、字幕安全区和构图。

## 旧工程

没有 config.json 的旧工程继续使用原先的横屏和 timeline.json 帧率。首次使用 config 加参数会生成完整项目配置，需从 brief 复核。若旧表显式写了 fps，先确认整帧时长，再把帧率交给项目配置管理。两处不一致时 check 会提示。新版工程若误删配置，请从 history 或已导出版本恢复。
