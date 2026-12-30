# Film Cut 开发维护手册

**先确定改动范围。** 只改一部片，改本地[配置](config.md#全部配置项)或[剪辑单](timeline.md)。改工具，先用[演示工程](../README.md#本地试用)复现，再走[迭代流程](#每次迭代)。

## 从哪里改

[Skill 按任务指路](../AGENTS.md)，Codex 做判断，Python 执行固定步骤和校验。[看系统架构图](whitepaper.md#系统架构图)

|任务|Skill|代码入口|
|---|---|---|
|工程与审核|[film-cut](../.agents/skills/film-cut/SKILL.md)|[命令](../filmcut/__main__.py) · [状态](../filmcut/core.py) · [配置](../filmcut/config.py)|
|故事与节奏|[film-story](../.agents/skills/film-story/SKILL.md)|[镜头表](../filmcut/edit.py) · [节奏](../filmcut/rhythm.py)|
|素材整理|[film-ingest](../.agents/skills/film-ingest/SKILL.md)|[索引](../filmcut/media.py) · [分镜](../filmcut/scenes.py) · [笔记](../filmcut/scene_notes.py)|
|画面|[film-picture](../.agents/skills/film-picture/SKILL.md)|[机位](../filmcut/sync.py) · [调色](../filmcut/color.py) · [接镜](../filmcut/transition.py) · [顺延](../filmcut/ripple.py)|
|配乐|[film-bgm](../.agents/skills/film-bgm/SKILL.md)|[分析](../filmcut/music_analysis.py) · [编排](../filmcut/music_scoring.py) · [衔接](../filmcut/music_transition.py)|
|对白与字幕|[film-dialogue](../.agents/skills/film-dialogue/SKILL.md)|[转写](../filmcut/edit.py) · [排版](../filmcut/captions.py)|
|审片与交付|[film-deliver](../.agents/skills/film-deliver/SKILL.md)|[审片页](../filmcut/review.html) · [返修](../filmcut/revision.py) · [渲染](../filmcut/render.py) · [多轨](../filmcut/resolve_edit.py)|

## 每次迭代

1. **核对**　查分支、PR、[变更记录](changes.md)和[云端开发手册](https://chatgpt.com/space/page_d6b828a3a68c81919c10e75c5e000dac)。同一需求沿用开放的 PR，独立需求另开分支。
2. **记录**　功能、默认值、流程或重要修复有变，写明日期、问题、理由、影响、验证、限制和 PR 或提交。同一改动更新原条目，保留历史，区分计划与实现。
3. **提交**　代码和文档改后都要[验证](#怎样验证)，再自动提交、推送并创建或更新 PR。写清影响、验证和回退方法。核对远端提交与检查结果，附上 PR 链接。仅按用户明确要求合并。
4. **同步**　交付前重读云端原页，按 GitHub 实际状态更新「当前版本」「功能速查」「迭代记录」，保留笔记与分享范围，读回核对。合并后更新同一条。无法访问时在仓库记录待同步项，告知用户，恢复后补齐。

只同步产品信息。素材、身份、原始反馈、工程路径和密钥留本地。Issue 按模板匿名填写。

## 怎样验证

- **文档**　先给结论，使用说明先给能照做的一句话。核对首页入口、Skill 链接、示例命令和图表渲染。
- **代码**　按 [CI 环境](../.github/workflows/test.yml)安装依赖，在仓库根运行 `python -m unittest discover -s tests -v`。涉及采纳或恢复时，核对原片不变、旧预览失效、备份可恢复。
- **排错**　命令失败查[日志](workflow.md#命令与排错)，版本异常查[工程状态](workflow.md#续剪与意见核对)。

## 接盘后的顺序

<details>
<summary>待实测清单 · Windows → Mac → 外部软件 → 长片</summary>

1. Windows 外接盘用 5–15 条原片剪 60–90 秒。追加机位、换歌、改旁白，两轮批注可追溯到原片。
2. 核对多机位共同声响、唇形、停录空档、动作方向和漏选的安静镜头。对比局部预览与整片声画。
3. Mac 复制工程，保留原盘目录。重连后核对素材 ID、主声、画面、字幕和歌词时间。
4. [Resolve 多轨](resolve.md)试改剪点、机位和音乐。核对主声、渐变、字幕、转场、透明包装。用备份工程验证 LUT 预检、关联和回退。ChatCut 验证连接、注册、排轨和播放。
5. 20 分钟片测同步漂移、响度、资源和长路径。用 SDR、HDR 屏幕核对 4K。

按实测结果决定是否增加代理缓存、分段再同步、OTIO 或包装模板。暂缓院线母版。

</details>

<details>
<summary>设计参考</summary>

[vlog-cut](https://github.com/hahadu4520/vlog-cut) 的分段审核、[vlog-jianying-one-stop](https://github.com/iamcrisiloveyoutoo-commits/vlog-jianying-one-stop/blob/main/references/bgm-auto.md) 的原声版与对白保护。均无需安装。

</details>

[首页](../README.md) · [项目白皮书](whitepaper.md) · [导演使用手册](guide.md)
