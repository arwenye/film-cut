---
name: film-ingest
description: 盘点实拍素材、自动分镜、筛选精彩片段或重连外接盘。
---

在已授权范围内用 scan 追加目录，省略目录刷新。大量素材先 --fast。离线先 relink，独立曲库用 music-list。替换范围和旧工程处理见 docs/workflow.md。

用 edit/index.html 初筛，异常查 logs/scan.txt。inspect 按源秒局部抽帧。缩略图无法证明动作连续、声音可用或两段为同一事件。抽样相同仅提示疑似重复。

找精彩段落用 scenes，按机位或目录限定素材 ID。给导演选片页和未分析范围，收到标记用 scenes --marks 核对。结合本片风格回看动作和留白，不能用声画变化推断情绪或事实。详见 docs/scenes.md。

按事件把片段 ID、源入出点、动作与声音、机位、隐私风险和取舍写入 edit/selects.md。标明未看范围，交导演核对。
