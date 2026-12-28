---
name: film-cut
description: 开始或继续剪一部实拍影片，处理审片反馈和返工。
---

只聊创意时直接回应。新片用 `python -m filmcut P init --idea "想法"`，P 是独立工程。续剪先看 `status` 和 project.md，按需核对 brief.md 与本片 config.json。只做单项就直接进入该项。

- 拍摄和结构找 film-story，盘点和分镜选片找 film-ingest，画面、封面和动态包装找 film-picture，声音与字幕找 film-dialogue，音乐找 film-bgm，审片、导出与 ChatCut 交接找 film-deliver。
- 改单片用 config 局部覆盖。切换风格或有返工风险时用 --dry-run 预览，完整重置仅在明确要求时使用 --full-preset。参数查 docs/config.md。
- 先确认创作方向和素材范围。配乐优先先定选段，故事优先在粗剪通过后选曲。交镜头表后等确认，再做原声粗剪和声画审片。审批规则见 AGENTS.md。

给导演当前结果和一个有效入口。有取舍才问，反馈落在具体版本和时间码上。
