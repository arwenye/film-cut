---
name: film-cut
description: 新建或续剪整部影片、调整本片配置，或协调多个剪辑阶段。
---

只聊构想用 film-story。确定建片后用 `init --idea "想法"`，路径须为新目录。换风格先看 [本片设置](../../../docs/config.md)，用 `config --preset 名称 --dry-run` 预览，只沿用导演指定的往期偏好。

按 [当前阶段](../../../docs/workflow.md#每次只做一阶段) 推进。film-ingest 整理原片，film-story 排故事，film-picture 处理画面，film-dialogue 管对白与字幕，film-bgm 管配乐，film-deliver 管审片和交付。

以本片 music_priority 为准。bgm_first 在镜头表前选段，story_first 在原声粗剪通过后选段。按 status 的 state 判断进度。review 路径也可能是试剪页，不能据此推进审核。
