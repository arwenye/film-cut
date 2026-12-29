---
name: film-deliver
description: 审片、局部返修保护与导出，包括 4K、HDR、ChatCut 交接和播放检查。
---

沿用最新状态，未知时运行 status。遇到批注文件用 status --notes 文件，版本不符先重新定位。局部返修查 docs/sync-revision.md。改前记下基准版本、镜号和锁定轨道，固定切点用 render --against 加 --allow 或 --lock。越界先核对，不能撤掉保护重跑。已有两版用 compare。批注不算批准。

在允许的阶段运行 render rough、render screen 或 render final，内置预检。需要提前看风险才单独 check。交付当前有效审片页。技术问题查该版 report.md 与本地 logs/，返工查 docs/workflow.md。

粗剪保留原声，配乐优先可原位试听。4K 或 HDR 查 docs/delivery.md。HDR 先 check --hdr，审片用 SDR。final 按需加 --4k、--hdr。报告实际规格、放大风险和字幕接法。包装直接叠进画面，查 docs/motion.md。核对授权、隐私和最终播放效果。

达芬奇精修声音查 docs/music-captions.md，按需给 screen 或 final 加 --stems。说明磁盘开销、画面已合成和 WAV 尚未加渐变。

ChatCut 查 docs/chatcut.md。先 prepare 已审版本，核对目标与授权。用本机桌面 MCP 或 CLI 单路导入。只有明确要排轨时才按 cuts 和实时参数操作独立空轨，回读核对。导入状态未知时先查库，禁止自动重试。
