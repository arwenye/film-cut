---
name: film-deliver
description: 渲染审片版、核对批注、保护返修范围、交付成片、音频分轨或 ChatCut 工程交接。
---

收到批注文件用 `status --notes 文件`，旧版先重新定位。按[当前阶段](../../../docs/workflow.md#每次只做一阶段)用 render rough、render screen 或 render final，已含预检。给出 review 指向的版本。异常查该版 report.md 与本机日志。

- [固定切点返修](../../../docs/sync-revision.md#只改一处保护其余内容)先记基准版本、镜号和锁定轨道。用 `render 阶段 --against 旧版本` 加 --allow 或 --lock。越界时保留保护，已有两版用 compare。
- [交付规格](../../../docs/delivery.md)按需给 render final 加 --4k 或 --hdr。HDR 先 check --hdr，审片用 SDR。核对实际规格、字幕、授权、隐私和播放效果。
- [声音精修](../../../docs/music-captions.md#在-windows-上继续精修声音)用 render screen 或 render final 加 --stems。逐镜调色交给 film-picture。
- [ChatCut](../../../docs/chatcut.md)先用 chatcut prepare 生成交接单。核对版本、目标和授权后只走一种导入路径。状态未知先查库，不自动重试。明确要排轨才操作独立空轨并回读。
