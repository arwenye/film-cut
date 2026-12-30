# 换一种剪法，保留自己的习惯

> 把《岸边》改成 3 分钟，保留原来的画幅和旁白。先让我看哪些步骤需要重审。

改一部片用[本片配置](#用命令操作)。想换风格先看[四套预设](#从四套预设起步)。选片数量和分镜灵敏度在 [scenes](scenes.md#需要手动运行时) 中调整。

## 全部配置项

[根配置](../config.json)的 `defaults` 列出全部 18 项。新建时把完整设置复制到影片工程的 `config.json`，之后独立保存。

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
| `caption_styles` | [对白、旁白、外文歌词、中文歌词或译文](music-captions.md#先看字幕字样) | 见 [四轨设置](music-captions.md#四轨独立排版) | base 提供共用样式。dialogue、narration、lyrics、translation 可在[审片页](workflow.md#在画面上拖动字幕)独立调字体、字号、字色、横竖排与位置。lyrics 可选 font_ko、font_km 和中文原唱清单 chinese_tracks | screen |

六项创作描述供 Codex 判断，时长用于规划和预检。修改这些值不会直接改写镜头表。

复核从最早受影响的阶段开始。`brief` 是创作方向，`edit` 是镜头表，`screen` 是声画审片。调整字段顺序和缩进不触发复核。

### 预设与局部调整

- **新片**　`default_preset` 指定默认预设。自定义风格只在 `presets` 写与 `defaults` 不同的值。模板随仓库共享，勿写个人信息。
- **本片**　`preset` 记录来源。更新模板不影响已有工程，渲染版本保留当时的配置。
- **局部**　在[剪辑单](timeline.md)里按镜头覆盖 `framing`，按曲目覆盖 `duck_db`。

## 从四套预设起步

|名称|创作方向|目标时长|画幅|单镜头参考|
|---|---|---|---|---|
|observational（默认）|观察式纪录片，现场声为主|20 分钟|16:9|4–14 秒|
|essay|散文电影，反复出现的意象与片段独白|6 分钟|4:3|5–12 秒|
|rhythm|情绪蒙太奇，强弱节奏变化|90 秒|16:9|1–4 秒|
|portrait|竖屏人物短片，人物原话带出故事|60 秒|9:16|2–6 秒|

## 用命令操作

先查本片 `config`，只沿用导演点名的偏好。切换风格先用 `--dry-run` 核对变化和[审美方向](director.md#本片审美方向)，确认后去掉它保存。Windows 示例见下，Mac 用 `python3.12`。

```powershell
# 仅新建时运行
py -3.12 -m filmcut projects/shore init --idea "岸边" --preset essay --duration 3m

# 已有影片
py -3.12 -m filmcut projects/shore config
py -3.12 -m filmcut projects/shore config --preset rhythm --dry-run
py -3.12 -m filmcut projects/shore config --duration 150s --aspect 16:9
```

- `--preset` 新建时套用整套预设。已有影片只换风格、节奏、色彩、旁白、配乐描述、转场与 `shot_seconds`，保留片长、画幅、歌单等设置。
- `--full-preset rhythm --dry-run` 预览整套重置。旧脚本要整套重置也用此选项。原片和已选曲目表保留。
- 单项可用 `--style`、`--duration 90s`（也支持 `3m`、`1.5h`）。修改和预览返回变化字段与复核起点，未变则 `changed` 为空。旧审核沿用原规则。

### 把几项改动留作下次复用

把[局部配置示例](../examples/quiet.json)复制到本地修改，省略 `preset`。以下命令只覆盖旁白、镜头时长和字幕字号。

```powershell
py -3.12 -m filmcut projects/shore config --config examples/quiet.json
```

优先级由低到高为 **工程或预设 → `--config` 文件 → 单项参数**。命令自动备份到 `history/`。手改前先备份，保留完整工程字段，使用 UTF-8、双引号，无注释和尾逗号。改后查 `status`。

## 画幅和构图

|aspect_ratio|审片版|默认成片|加 --4k|
|---|---|---|---|
|16:9|960×540|1920×1080|3840×2160|
|9:16|540×960|1080×1920|2160×3840|
|1:1|540×540|1080×1080|2160×2160|
|4:5|544×680|1080×1350|2160×2700|
|4:3|720×540|1440×1080|2880×2160|
|2.39:1|956×400|1912×800|3840×1606|

[4K 和 HDR](delivery.md#挑选版本)按次导出，配置不变。`pad` 补黑边保留全画面，`crop` 居中裁切，不跟踪人物。改画幅后复核构图与字幕，双人镜头可单独设 `"framing":"pad"`。

## 旧工程

没有 config.json 的旧工程继续使用原先的横屏和 timeline.json 帧率。首次使用 config 加参数会生成完整项目配置，需从 brief 复核。若旧表显式写了 fps，先确认整帧时长，再把帧率交给项目配置管理。两处不一致时 check 会提示。新版工程若误删配置，请从 history 或已导出版本恢复。
