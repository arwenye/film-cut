# 从喜欢的音乐开始剪，或等故事成形再选曲

**常用偏好交给工程配置，这次想听的声音直接告诉 Codex。** 例如“这次配乐优先，先听我列的三首。前十秒只留风声，等车门关上再进音乐。歌词原文放上方，中文译文小一号。对白在下面正中，旁白在右边，用浅暖色的宋体。”

Codex 把清晰的设置写入单片配置，把需要试听的意图保存在 music_sources.prompt。更复杂的描述由 Codex 换成可执行的字体、位置和边距，再给你看实际效果。命令行只保存描述，理解内容和作出选择由你和 Codex 完成。

## 选择工作顺序

| 环节 | story_first · 故事优先（默认） | bgm_first · 配乐优先 |
|---|---|---|
| 起点 | 找到故事、动作和现场声 | 拿到本地曲目，听乐句、歌词和声音变化 |
| 镜头表 | 允许不选音乐，先排故事 | 先填配乐选段，再把动作和段落放到对应时间。镜头表通过前检查选段、切点和对白保护区 |
| 粗剪 | 看无音乐版 | 在同一个时间点切换原声与配乐试听，导出意见时记录所听版本 |
| 声画审片 | 按已有剪辑选择曲目与段落 | 微调音量、淡入淡出，检查歌词和动作 |
| 修改 | 后期换音乐通常只需再审声画 | 换曲、移动音乐入点、修改时长或手标节拍会回到镜头表。只改增益、字幕样式或译文会回到声画审片 |

两种方式都保留无配乐的 film.mp4 粗剪，Whisper 始终用这份文件转写。配乐优先另存 audition.mp4 和当次的 audition.json。时间和节拍建议只用于审片，程序不会自动移动所有画面切点。已锁定的事实、完整台词和音乐授权仍需核实。

## 三种选曲输入可以一起用

以下 PowerShell 命令在仓库根执行。Mac 将 py -3.12 换成 python3.12。可将同样参数放在 init 时使用。

```powershell
$P = "projects/shore"
py -3.12 -m filmcut $P config --music-priority bgm_first --music-dir "E:\授权曲库" --track "清晨.wav" --track "候选二" --music-prompt "关门声之后再进歌" --dry-run
```

去掉 --dry-run 保存，再运行 `py -3.12 -m filmcut $P music-list`。打开 edit/music-list.md，看优先曲目、时长、素材 ID、路径和未匹配记录。曲库索引与画面素材表分开，后期增加曲库无需重新盘点画面。

- **directory** 支持本地绝对目录或相对工程的目录，留空时扫描工程内的 music/。music-list 同时列出主素材表中已有的音频。曲库或目录变动后重新运行。只扫描已授权访问的目录。
- **playlist** 是按偏好排列的字符串数组，可写已知素材 ID、文件名、歌名（不带扩展名的文件名）、相对曲库的路径或绝对文件路径。命令行重复 --track 会整体替换清单。多个同名候选请写明路径或 ID。清单是候选顺序，不会自动把每首放入影片。
- **prompt** 保存本片的选曲和叙事要求。没有指定歌曲时，告诉 Codex 想要的气氛即可。只有歌名、没有本地文件时保留待核实项，程序不会联网抓取歌曲或歌词。用到实片前核对音乐、歌词和译文的使用范围。

新审核只关联实际使用的曲目记录与当前显示模式下相关的歌词。换候选目录会保留已用曲目的登记。未入片的歌曲、歌词、歌单和提示变化不需要重审。旧审核沿用原检查范围。

有了素材 ID，按[配乐表格式](timeline.md)填写 edit/music.json 中的 cues。可选运行 `beats 曲目ID` 分析节拍。故事优先可先不填选段，配乐优先需要至少一个有效选段和使用依据。执行 check 后看 edit/music-review.md；故事优先在声画阶段用 check --mix 生成同一份报告。

## 四轨字幕的时间

| 内容 | 样式名 | 工程输入 | 时间基准 |
|---|---|---|---|
| 现场对白 | dialogue | edit/subtitles.srt | 成片时间 |
| 旁白 | narration | edit/narration.srt | 成片时间 |
| 歌词 | lyrics | edit/lyrics/曲目ID.srt | 整首歌曲的源时间 |
| 歌词译文 | translation | edit/lyrics/曲目ID.translation.srt | 整首歌曲的源时间 |

先按声音来源把对白与旁白分轨，避免同一句重复显示。歌词按歌曲源秒存一份。假设从歌曲第 20 秒开始用，在成片第 8 秒进入，歌曲第 23 秒的词就会出现在成片第 11 秒。换入点或重复使用选段时自动换算，只显示落在选段内的部分。

使用自己提供的 UTF-8 逐行 LRC 或标准 SRT 文件。把示例里的 TRACK_ID 换成 music-list 中的 ID。

```powershell
py -3.12 -m filmcut $P import-lyrics TRACK_ID "E:\歌词\原文.lrc"
py -3.12 -m filmcut $P import-lyrics TRACK_ID "E:\歌词\译文.srt" --translation
py -3.12 -m filmcut $P config --lyrics-mode bilingual --translation-language 简体中文
py -3.12 -m filmcut $P check --mix
```

- lyrics_mode 可选 off（默认关闭）、original（原文）、translation（译文）、bilingual（原文和译文）。双语需要两份字幕逐条时间码一致。开启后无可见歌词会提示检查选段，纯音乐项目可设为 off。
- translation_language 指导 Codex 翻译你提供的文字。没有现成译文时可说“请把我提供的原文逐条翻译成简体中文，保留时间码，先给我校对”。渲染器仅读取实际文件，切换目标语言后需更新译文。
- LRC 以后一行起点为上一行终点，最后一行到曲尾。空时间行可提前结束字幕。支持同一行多个时间标签与 offset 毫秒标签。逐字卡拉 OK、同时间码的多行双语文件需先拆分。重新导入会把已有工程字幕备份在 history/。
- 输出版本中保留有内容的独立 SRT 和合成 captions.ass。声画审片和最终导出烧录可见字幕，粗剪不烧录。

## 四轨独立排版

[完整示例文件](../examples/music-first.json) 演示如何同时设置四轨。只改几项时可以把下面的内容存为工程内的偏好文件，用 config --config 载入。嵌套字段会合并，未写的字体、颜色等保留原值。直接编辑工程 config.json 时只改对应字段，不要用局部示例覆盖整份文件。

```json
{
  "caption_styles": {
    "dialogue": {"position": "下面正中", "color": "#FFFFFF"},
    "narration": {"position": "右边", "font": "Noto Serif CJK SC", "size": 46, "italic": true},
    "lyrics": {"position": "顶部居中", "size": 52, "bold": true},
    "translation": {"position": "顶部居中", "margin_y": 16, "color": "#FFE5B4", "size": 40}
  }
}
```

| 字段 | 可选值与用途 |
|---|---|
| base | 共用设置。dialogue、narration、lyrics、translation 分别覆盖对应字段 |
| position | 左上、顶部居中、右上、左边、正中、右边、左下、下面正中、右下。右边表示靠右对齐的横排文字 |
| font、size | 本机字体名称和 16–120 的整数字号。size 为 null 时继承 subtitle_size。请核实中文字体实际安装和字幕字形 |
| color、outline_color | 字色和描边色，使用 #RRGGBB，例如 #FFE3B6 |
| bold、italic | true 或 false，控制粗体、斜体 |
| outline、shadow | 描边与阴影宽度，0–12，0 为关闭 |
| margin_x、margin_y | 画幅宽高的百分比，0–45。水平边距对靠左或靠右的文字生效，垂直边距对顶部或底部文字生效 |
| offset_ms | −3600000 到 3600000 的整数，正数延后，负数提前。歌词和译文分别调整，仍限制在所选歌曲片段内 |
| fade_in_ms、fade_out_ms | 各 0–5000 毫秒，整数。设为 0 可关闭。短句会限制到该句时长的一半 |

check --mix 在 edit/checks.md 提醒同一位置的字幕重叠和阅读时间不足。提示只检查时间与锚点，仍需在真实画面上确认遮脸、长句、字体回退和平台按钮遮挡。
