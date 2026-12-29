# 分析

用 music-list 核实本地曲目。选曲前可用 `music-list --compare A B` 看 edit/music-match.md 的曲尾接曲头。确定选段后以 check --mix 的 edit/music-review.md 为准。手标拍点优先。选段格式见 docs/timeline.md。

听候选点两侧的实际声音，区分乐句收尾、呼吸、停顿和突然断句。edit/ID.beats.json 的 phrases 是源秒候选。无可靠拍速或调性时保留未知。歌声按源秒标 vocals，听过确认无人声才填空数组。
