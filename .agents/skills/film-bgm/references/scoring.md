# 编排

整片配乐由 Codex 起草。读本片方向、edit/story.md、镜头 why 与保护区，听原声粗剪和授权曲目。按动作或声音转折写情绪和强度。检查安静镜头和对白前后的呼吸，情绪最强处也可撤歌。听不到就注明依据和待核项。不要让导演填表。

原声粗剪通过后，按 docs/music-captions.md「整片配乐与留白」在 cache/ 写临时计划。每段写到成片第几秒、情绪、强度、具体理由和选曲或留白。先用 music-list 核实 ID 与使用依据，按需跑 beats。配乐优先保留已定同步点，改动另行说明。换歌缺现场声时，主动把适合借声的短留白标为 bridge，按[过渡](transition.md)核实。

用 `music-preview --plan cache/arc.json` 听完整方案。只试局部可用 `music-preview --order 2 1 --rest 32 36`，按原表从 1 开始列全段号，再按成片秒撤歌。复听歌词、对白、接点和恢复音乐的动作。导演选定的理由和未决项记入 edit/mix.md。
