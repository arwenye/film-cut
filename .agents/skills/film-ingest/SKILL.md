---
name: film-ingest
description: 盘点或重连原片、自动分镜、检索选段、保存看片记录、核对故事缺口。
---

[盘点与重连](../../../docs/workflow.md#盘点与重连)用 scan，省略路径刷新，大批量加 --fast。盘符变化用 relink。局部看原片用 inspect。缩略图和抽样摘要只供初筛。

[分镜选片](../../../docs/scenes.md)用 scenes。查旧记录用 scenes --find，断盘也能查。用 `scenes 素材ID --describe 起秒 止秒 描述` 只记核实的事实。导出文件先用 scenes --marks 核对，明确要保存才加 --save。导演说明、看片事实、保留标记分别处理。

选片时也回看未标记的安静镜头。按事件填 edit/selects.md，标出未看范围。有 [故事线索](../../../docs/director.md#接上硬盘之后) 时用 check --story 核对，分清新发现、暂缺和待核。
