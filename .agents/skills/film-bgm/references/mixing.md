# 混音

在已审原声粗剪上用 music-preview。对照「原声」「当前」「建议」，有借声时再听「加环境声」。试听页和候选文件在 cache/music/。详见 docs/music-captions.md。

仅在导演选定后核对原表、时间线、素材和歌词未变，备份后只合入选中的改动。配乐写 edit/music.json，借声从 ambience.json 取所选 layer 追加到时间线，回到镜头表和原声粗剪复审。重跑 check --mix，核对接点两侧及字幕，按 status 复审。声音交接才在 render screen 或 render final 加 --stems。
