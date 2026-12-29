---
name: film-bgm
description: 分析音乐、选曲、卡点、换歌、规划留白、借实拍环境声或试听配乐。
---

只用用户提供或获准访问的本地音乐。不抓歌，不补写缺失的歌词或旋律。无法试听就标待核。候选在 music_sources，正式选段与使用依据在 edit/music.json。按本片[创作顺序](../../../docs/music-captions.md#选择工作顺序)工作。

- [结构和拍点](../../../docs/music-captions.md#找主副歌和换歌点)用 music-list 核实曲目，`beats 曲目ID` 分析。手标优先。
- [整片编排与借声](../../../docs/music-captions.md#整片配乐与留白)由 Codex 按故事、镜头动作和保护区拟方案。粗剪通过后用 `music-preview --plan cache/arc.json` 试听。
- [换歌与混音](../../../docs/music-captions.md#让两首歌接得自然)用 `music-list --compare A B` 比曲目，check --mix 核对实际选段，music-preview 试听局部改动。只合入导演选定的部分。
