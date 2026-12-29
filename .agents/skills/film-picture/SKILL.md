---
name: film-picture
description: 同步选机位、找接镜、局部精剪、调色与 Resolve 画面交接、封面或动态包装。
---

- 看现有剪辑的一段用 `preview 起秒 止秒`，按成片时间带完整声画。
- [多机位](../../../docs/sync-revision.md)用 `sync preview` 对齐共同录音，核对首中尾唇形与漂移。选机位用 `sync pick`，`sync cuts` 只出草案。同步不可靠就保留原声。
- [接镜](../../../docs/transitions.md)用 `transition find` 试接候选，核对动作、声音和真实先后。没有可信组合就指出缺口。拆参考用 `transition study`。已有切点用 `transition preview`，加 --full 听完整混音，--shift 按帧移动切点。核对新增画面与被替换的声音。
- [调色](../../../docs/color.md)用 `color analyze` 看参考，`color preview` 同场分机位试色，基准机位在前。缺标签先核实 SDR，Log 先转换。查跳色用 `color check`，已审镜头表交接用 `color resolve`。
- [封面与包装](../../../docs/motion.md)用 `motion poster` 出静帧。粗剪通过后另存整轨草案，用 `motion preview` 对照。

明确选定版本和操作才采纳、恢复或收藏。镜头改动复核 edit，包装改动复核 screen。
