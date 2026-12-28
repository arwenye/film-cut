---
name: film-picture
description: 核对机位同步、衔接与构图，按电影截图或参考视频统一机位和试色。
---

按任务查 docs/timeline.md。先看动作、视线与画幅，单镜头可覆盖 framing。保护主声连续性，确认黑场与声桥有叙事动机。

多机位只在同一事件有可靠同步点时共用主声。用 audio_id 配合 sync 或 audio_in，核对首中尾唇形和漂移。记录不确定的接点。

调色查 docs/color.md。只看参考用 color analyze，已有镜头直接 color preview。按同场光线和设备分组，可信机位排第一。缺标签视频须经人工核实 SDR 才加 --confirm-sdr。Log、HDR 或广色域先做专业输入转换。

结合可见画面解释偏色可能来自什么，指出一处值得保留的光线。给导演同帧对照，明确选定试色编号和版本后才 apply 或 restore。变更后复核 edit。
