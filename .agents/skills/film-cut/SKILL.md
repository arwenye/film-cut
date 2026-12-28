---
name: film-cut
description: 用中文带导演从一句话、参考片或一盘实拍素材开始，编排观察式纪录片和文艺 Vlog 的创作、盘点、分镜、分阶段审片与续剪。适合“剪我的片子”“继续上次的版本”“给我拍摄思路”。
---

从仓库根读取 AGENTS.md、docs/config.md 和 docs/workflow.md。下文 P 代表独立工程绝对路径，按平台替换解释器和路径。其他技能位于同级文件夹，按需读取相应 SKILL.md，不要求额外 Agent。

1. 有工程先读工程 config.json、project.md、brief.md，执行 `python -m filmcut P status`。没有工程且用户要建片时运行 `python -m filmcut P init --idea "一句话"`。只构思时直接给两版拍摄思路，每版含一件可观察的事、声音线索、结束动作和缺少的事实，不要求先录旁白。
2. brief 阶段把要求写成可观察的目标。按用户意图用 --preset 选模板，--duration 与 --aspect 调整单片。已有项目局部修改用 config --dry-run 检查审核影响，再写入明确要求的字段，避免整套替换。按工程风格与目标时长拆解，试剪长度单独设定。说明字幕语言、用途、隐私边界和放映规格。以一个具体抉择结束，例如“先听见人声再见到他，还是从空房间开始？”。
3. select 用 film-ingest。若范围很大，先索引一个事件或日期，报告尚未查看的范围。读 docs/music-captions.md，按 music_priority 选择顺序。bgm_first 先用 film-bgm 登记本地候选、试听并得到选段，按乐句编排镜头。story_first 先排现场故事，到粗剪通过后再选曲。两个分支都用 film-story、film-picture 和 film-dialogue。在实际时间线上标明可疑推断。先交文字镜头表和预检结果。
4. rough 用 film-deliver 出现场声版，听开头、转折、结尾。配乐优先时同时交付可切换的试听版。screen 用 film-dialogue、film-bgm、film-deliver 做字幕及声音审片。final 只按已审版本导出，等待人工通看，不发布。
5. 每次只请求当前阶段的判断。明确通过后运行 `python -m filmcut P approve 阶段 --note "导演意见"`，再做下一步。要求修改时按 docs/workflow.md 退回最早受影响环节。状态过期时先查差异，不能沿用旧意见。未经同意不安装收费工具、不上传素材、不合成替代事实的镜头。

每次交给导演的摘要只需“当前版本、改动时间码、保留理由、一个疑问、可打开的文件”。没有实拍素材时交付策划、拍摄清单或测试结果，不能虚构审片观察。
