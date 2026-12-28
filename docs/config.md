# 换一种剪法，保留自己的习惯

想换个风格时，在仓库根目录告诉 Codex：

> 用散文电影的预设新建《岸边》。时长改成 3 分钟，画幅 4:3，保留长镜头的节奏。旁白只在开尾各说一句，其他沿用预设。先给我看看这部片子的参数。

> 既有工程只调整画幅为 9:16，先预览哪些审核会过期。别改旁白、节奏和原片，对可能裁掉人物的镜头单独标记。

## 从四套预设起步

|名称|创作方向|目标时长|画幅|单镜头参考|
|---|---|---|---|---|
|observational（默认）|观察式纪录片，现场声为主|20 分钟|16:9|4–14 秒|
|essay|散文电影，反复出现的意象与片段独白|6 分钟|4:3|5–12 秒|
|rhythm|情绪蒙太奇，强弱节奏变化|90 秒|16:9|1–4 秒|
|portrait|竖屏人物短片，人物原话带出故事|60 秒|9:16|2–6 秒|

仓库根目录的 [config.json](../config.json) 是模板库。修改 default_preset 选默认风格，defaults 放共用参数，presets 内的同名字段可覆盖它们。想保存自己的风格，复制一个预设并换个名字，建议用短英文名。模板随代码共享，别写私人路径和人物信息。

新建时，程序将合并后的完整配置复制到**影片工程根目录的 config.json**。只修改工程内的文件就能单独调整这支片。更新模板、切换仓库分支不会重新套用到旧片。工程中的 preset 记录来源，改这个名字不会替换参数。需要整体换风格时请用 --preset。

## 用命令操作

在 Windows PowerShell 进入仓库，Mac 把 py -3.12 换成 python3.12。以下选择符合你需要的操作，项目目录只初始化一次。

```powershell
# 基于散文电影新建工程，目标 3 分钟，4:3
py -3.12 -m filmcut projects/shore init --idea "岸边" --preset essay --duration 3m

# 查看实际配置
py -3.12 -m filmcut projects/shore config

# 只预览换整套风格的效果，保留当前文件
py -3.12 -m filmcut projects/shore config --preset rhythm --dry-run

# 只微调时长与画幅，其余字段不变
py -3.12 -m filmcut projects/shore config --duration 150s --aspect 16:9
py -3.12 -m filmcut projects/shore status
```

init 和 config 都支持 --style、--duration、--aspect、--framing、--fps、--config 和 --preset。--style 只改文字描述。--preset 会重新载入整套参数，建议先在 config 加 --dry-run 预览。时长可写 90、90s、3m 或 1.5h。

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

## 哪些参数实际生效

|字段|作用|回到哪一步复核|
|---|---|---|
|style、pacing、color、narration、music、transitions|Codex 据此给出选镜、声音、色彩与剪辑建议。只改文字不会自动改动镜头表或套滤镜|brief|
|target_seconds|目标秒数，允许 1 至 86400。预检报告差值，保留动作与对白完整性，不截断或拉伸|brief|
|shot_seconds|参考时长区间，预检统计过短或过长的镜头数量|edit|
|aspect_ratio、framing|决定所有视频画布和构图，单个镜头可覆写 framing|edit|
|fps|24、25、30、50、60 的整数帧率。变更后需检查每个镜头是否整帧|edit|
|subtitle_size|ASS 字号，整数 16–120。审片与成片按同一坐标比例排版|screen|
|duck_db|对白保护区配乐衰减量，−60 至 0 dB。music.json 中单个 cue 的 duck_db 优先|screen|

修改多个字段按最早受影响阶段复核。每个新版本携带当时的 config.json，已有输出不删除。只改字段顺序和缩进不会让审核过期。

## 画幅和构图

|aspect_ratio|审片版|成片|
|---|---|---|
|16:9|960×540|1920×1080|
|9:16|540×960|1080×1920|
|1:1|540×540|1080×1080|
|4:5|544×680|1080×1350|
|4:3|720×540|1440×1080|
|2.39:1|956×400|1912×800|

所有内置预设默认使用 pad，完整保留画面并在两侧或上下补黑边。crop 居中裁切铺满画布，未做主体追踪。比如竖屏片中的横屏双人对话可以给该镜头加 `"framing": "pad"`，即使工程选择 crop 也不会切掉站在两边的人。画幅变化后复查人物、字幕安全区和构图。

## 旧工程

没有 config.json 的旧工程继续使用原先的横屏和 timeline.json 帧率。首次使用 config 加参数会生成完整项目配置，需从 brief 复核。若旧表显式写了 fps，先确认整帧时长，再把帧率交给项目配置管理。两处不一致时 check 会提示。新版工程若误删配置，请从 history 或已导出版本恢复。
