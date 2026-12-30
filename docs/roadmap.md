# Film Cut 开发维护手册

[首页](../README.md) · [项目白皮书](whitepaper.md) · [导演使用手册](guide.md)

**先分清改动范围。** 只影响一部片的要求，改本片的[配置](config.md#全部配置项)或[剪辑单](timeline.md)，不提交到 Git。多部片都遇到的工具问题，先用合成工程复现，再按[迭代约定](#每次迭代)改仓库。

## 从哪里改

[系统架构图](whitepaper.md#系统架构图)说明分工。[项目约定](../AGENTS.md)管协作边界。整片或跨阶段任务从 film-cut 开始，单项任务直接进对应 Skill。Skill 只指向要读的小节，判断交给 Codex，固定操作和校验由 Python 负责。

|要改的行为|先读哪个 Skill|从哪个文件跟进去|
|---|---|---|
|命令、配置和审核|[film-cut](../.agents/skills/film-cut/SKILL.md)|[命令入口](../filmcut/__main__.py) → [工程状态](../filmcut/core.py) 或 [配置](../filmcut/config.py)|
|构思、镜头动机和节奏|[film-story](../.agents/skills/film-story/SKILL.md)|[编排方法](director.md#从选段到镜头表) · [镜头表预检](../filmcut/edit.py) · [复看提示](../filmcut/rhythm.py)|
|盘点、分镜和看片记录|[film-ingest](../.agents/skills/film-ingest/SKILL.md)|[素材索引](../filmcut/media.py) · [分镜](../filmcut/scenes.py) · [记录](../filmcut/scene_notes.py)|
|机位、色彩和接镜|[film-picture](../.agents/skills/film-picture/SKILL.md)|[同步](../filmcut/sync.py) · [试色](../filmcut/color.py) · [接点](../filmcut/transition.py) · [时长顺延](../filmcut/ripple.py)|
|配乐和留白|[film-bgm](../.agents/skills/film-bgm/SKILL.md)|[曲目分析](../filmcut/music_analysis.py) · [编排](../filmcut/music_scoring.py) · [衔接](../filmcut/music_transition.py)|
|转写和字幕|[film-dialogue](../.agents/skills/film-dialogue/SKILL.md)|[语音转写](../filmcut/edit.py) · [字幕排版](../filmcut/captions.py)|
|审片、返修和导出|[film-deliver](../.agents/skills/film-deliver/SKILL.md)|[审片页](../filmcut/review.html) · [返修保护](../filmcut/revision.py) · [渲染](../filmcut/render.py) · [多轨交接](../filmcut/resolve_edit.py)|

例如“这场太赶”由 Codex 看动作和余音、选择试剪位置。若多留一秒后字幕没跟上，先查时长顺延和[转场测试](../tests/test_transition.py)。如果只是新用户找不到入口，改导演手册即可。

## 怎样验证

- **文档**　从首页按任务走一遍，核对相对链接、Skill 指向的标题和示例命令。图用 GitHub 支持的 Mermaid 编写，改完要实际渲染。
- **代码**　对照 [GitHub 检查环境](../.github/workflows/test.yml)准备 Python 3.12、NumPy、FFmpeg、中文字体和[包装依赖](motion.md#首次使用)。在仓库根运行 `python -m unittest discover -s tests -v`，解释器用已装依赖的版本。
- **定位问题**　用[合成演示](../README.md#本地试用)复现。命令出错先查[本机日志](workflow.md#命令与排错)，版本不对先看[当前状态](workflow.md#续剪与意见核对)。涉及采纳或恢复时，检查原片不变、旧预览失效、备份可回退。测试通过不能代替导演看片。

## 接盘后的顺序

|环境|先验证什么|
|---|---|
|Windows 外接盘|用 5–15 条原片剪 60–90 秒。追加机位、换配乐、改一句旁白，两轮批注都能追溯到源镜头|
|多机位与接镜|核对共同声响、唇形、停录空档、动作方向和安静镜头漏选。比较局部预览与整片相同时间的声画|
|Mac 重连|复制工程，保持原盘目录不变。重连后核对素材 ID、主声、画面、字幕和歌词时间|
|桌面交接|在 Resolve [导入多轨时间线](resolve.md)，试挪剪点、换机位、推迟音乐，核对主声、渐变、字幕、转场和透明包装。在备份工程实测 LUT 预检、关联与失败切回。ChatCut 验证连接、注册、排轨和播放|
|长片和设备|20 分钟工程测漂移、响度、资源开销和长路径。分别在 SDR 与 HDR 屏幕核对 4K 输出|

## 后续取舍

先记录实拍遇到的问题，再决定是否需要代理缓存、分段再同步、OTIO 多轨交接或更多包装模板。暂不安排院线母版。

## 设计参考

[vlog-cut](https://github.com/hahadu4520/vlog-cut) 的分段审核和 [vlog-jianying-one-stop](https://github.com/iamcrisiloveyoutoo-commits/vlog-jianying-one-stop/blob/main/references/bgm-auto.md) 的无配乐版与对白保护提供了思路。运行无需安装这两个项目。

## 每次迭代

只在开发工具时执行。影片工作记录保留在本地。若使用 Issue，按模板写匿名片号、版本、时间点、预期和验收条件。

1. 开发前核对分支、PR 合并状态、[仓库记录](changes.md)和[云端开发手册原页](https://chatgpt.com/space/page_d6b828a3a68c81919c10e75c5e000dac)。同一需求有开放的 PR 就沿用其分支。独立需求另开分支。
2. 功能、默认值、工作流或重要修复有变时，先在 docs/changes.md 记录日期、问题、理由、影响、验证、限制和对应 PR 或提交。同一变更更新原条目，保留已发生的历史，设想与实现分开。
3. 每轮修改（含文档）验证后，Codex 自动提交本次改动、推送并创建或更新 PR，写清影响、验证和回退方法。核对远端最新提交和检查结果，交付时附 PR 链接。用户明确要求合并后才执行合并。
4. 交付前重读云端原页，就地同步「当前版本」「功能速查」「迭代记录」，保留用户笔记并读回核对。以 GitHub 实际状态和测试为准。合并后更新同一条记录，勿把试用分支当主线。
5. 无法访问原页时，在仓库记录待同步范围并告知用户，恢复访问后补齐。只同步产品信息，禁止外发素材、身份、原始反馈、工程路径或密钥。保持分享范围不变。
