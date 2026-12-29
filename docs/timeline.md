# 工程契约

所有时间用秒，区间左闭右开。源秒从各自媒体开头计，成片秒从第一个画面计。下列 ID 为示意，须替换为 edit/catalog.json 中的真实 ID。只编辑可信项目。运行命令前缀为 `python -m filmcut 工程目录`。

## edit/timeline.json

```json
{
  "shots": [
    {"id":"camA","in":12,"dur":4,"why":"等到动作开始"},
    {"id":"camB","in":18.2,"dur":6,"audio_id":"camA","audio_in":16,"why":"保留 A 机声音，看另一侧的反应","grade":{"saturation":0.94}},
    {"id":"camA","in":22,"dur":5,"why":"回到空间，留出环境声"}
  ],
  "layers":[
    {"id":"room","role":"ambience","in":4,"at":8,"dur":6,"db":-14,"fade_in":0.5,"fade_out":1}
  ],
  "protect":[[3.4,6.7],[10,11.2]]
}
```

- 示例中影片 15 秒，4 秒切 B 机，10 秒返回。音轨始终沿 A 机 12–27 秒。有共同录音时可先[按波形自动同步](sync-revision.md)，再人工核对画面动作。未指定 audio_id 时保留镜头原声，无音轨补静音。可指定有声音的视频或独立录音作主声。音频不足不能靠拉伸讲话解决。
- 已确认同一动作的两个同步点时，可在镜头中用 `"audio_id":"camA","sync":[18.2,16]` 代替直接填写 audio_in。两个数字依次是画面源和主声源的同步秒数。脚本用画面入点加两者的时间差计算声音入点，检查范围，不回写原表。同步点由人确认，首中尾仍需复查漂移。
- 新工程的 [config.json](config.md) 决定画幅和帧率，输出 fps 可选 24、25、30、50、60。dur × fps 应为整数帧。源 VFR 和分数帧率转整数存在节奏变化风险，先试一段。默认按比例缩放补边，单个镜头可指定 framing 为 pad 或 crop。默认硬切，fade_black 表示该镜头首尾各自淡入淡黑秒数，最长为镜头的一半。单独音轨可跨越画面切点。
- grade 为 SDR 试色，brightness 范围 −0.3 到 0.3，contrast 为 0.5 到 1.5，saturation 为 0 到 2。HDR 原片不能套用 grade 或 color。缺少标签不能证明是 SDR。不要直接剪未经确认的广色域素材。
- [参考调色](color.md)由 color apply 在选中镜头中写入 color 对象，含 version、match 和 look。顺序为原有 grade、机位匹配、共同风格、补边和淡黑，最后才合成字幕。配色随镜头保留，换源或改变光线后重新试色。
- [转场](transitions.md)由 transition apply 写在前镜的 transition 字段。to 记录后镜 ID 和源入点，recipe 固化画面、声音与各自时长。程序先处理各镜调色，再以原切点合成画面和主声，最后叠加其他音轨与字幕。重排镜头后需核对接点。
- 有对白或叠加音轨时核对[声音与保护区](#声音与保护区)。执行 check 检查越界、时长、色彩等。edit/checks.md 是技术提醒。

### 静帧

分镜推荐里的 `still` 仅标记原片中相对安静的片段，保留原始运动。只有 `still_frame` 会改变画面。

给一个实拍镜头加可选的 `still_frame`。例如镜头从成片第 10 秒开始，下面的写法在第 12 秒定住画面，12.8 秒回到此刻的实拍。底下的动作和主声一直走，片长、字幕、配乐和后续切点保持不变。包装和字幕仍在上层。

```json
{"id":"camA","in":5,"dur":4,"why":"把旧信递给父亲","still_frame":{"at":12,"dur":0.8,"why":"看清信封上的地址"}}
```

按[故事需要](director.md#让静帧接过画面)选择下面一种。命令前加 `python -m filmcut 工程目录`，示例 ID 换成本片真实 ID。

```text
still preview 12 12.8 --why "看清信封上的地址"
still preview 12 12.8 --source 旧照片ID --saturation 0.92 --why "他说起开店那年"
still preview 12 12.8 --source 视频ID --in 7.4 --framing crop --why "认出开头的椅子"
```

- 两个数字是成片起止秒，命令就近取整帧。手写 `at` 和 `dur` 也按成片秒，须落在整帧。每镜最多一处，不跨剪点、不覆盖画面转场和淡黑。移动剪点后再核对时机。
- 不传素材即定住处理后的起始帧。传 `--source` 对应 `still_frame.id`，照片直接使用，视频另填 `--in` 对应 `still_frame.in` 原片秒。外来画面默认等比补边，同源另取帧沿用本镜调色和画幅。可指定 `--framing pad|crop`，用 `--brightness`、`--contrast`、`--saturation` 写入已有的 SDR `grade`。HDR 限制同原片。
- 返回的页面按 1、2 对照。明确选定后运行 `still apply 预览编号`，撤销用 `still restore 同一编号`。改动从 edit 复核。旧预览过期时重新生成。新审片页在「对照创作意图 → 接镜与呼吸」按时间回看。

### 声音与保护区

在 `edit/timeline.json` 的 `protect` 用成片秒标记需保留的同期声，例如 `[[3.4,6.7]]`。程序会自动保护 `vo`，现场对白需要人工标注。保留原话来源，重录或跨切口的对白要回听。

`layers` 接受独立音频文件，role 可为 vo、sfx、ambience。只有 ambience 也能引用有声视频的 ID，直接使用第一条音轨。可先[从实拍中找环境声](music-captions.md#从原片找环境声)。in 为源秒，at 为上片时间，dur 为使用长度。所有 db 是相对原声增益，范围 −96 至 +12。多轨混音请留足余量。

## edit/music.json

```json
{
  "cues": [{
    "id":"song","in":20,"at":2,"dur":12,"db":-19,
    "fade_in":1.5,"fade_out":2,"duck_db":-10,
    "rights":"请替换为真实授权来源和使用范围",
    "bpm":90,"first":0.1,"vocals":[[23,25]]
  }]
}
```

上例音乐从歌曲第 20 秒开始，在成片 2–14 秒播放。歌曲 23–25 秒的歌声出现在成片 5–7 秒，撞上第一个保护区，应该试听、换段或撤歌。rights 是手填记录，系统只查非空，无法鉴别授权。无音乐时用 `{"cues":[]}`。

1. 调用 beats 音频ID 可生成 edit/ID.beats.json。手标 beats 为歌曲源秒数组。显式 bpm + first 表示第一拍的源秒与恒速估算，优先于侧文件；要使用自动实测值就省略二者。vocals 为空数组表示已听过确认无人声，缺字段表示未知。
2. check --mix 生成 music-review.md。±120 ms 内的拍点可供[按帧试剪](music-captions.md#用音乐带出情绪)，避开保护声、可读取的对白与旁白 SRT 和歌曲交叠。建议不改时间线。SRT 只辅助提醒和试听，正式压低配乐仍按保护区。选段可重叠，自己设置相应淡入淡出。未指定淡入淡出默认 0。保护区前 180 ms 渐降，结束后 350 ms 恢复，衰减量沿用工程 duck_db 或单段覆写值。按成片时间控制，只压配乐。
3. 混音使用立体声、48 kHz、峰值限幅。技术报告通过 FFmpeg ebur128 测量 LUFS 和真峰值。限幅不保证发行响度或编码后峰值达标。成片需按目标平台实测验收。

## 配乐优先与字幕分轨

[选曲与四轨字幕指南](music-captions.md) 列出歌单、目录、对话传参、LRC/SRT 导入、双语、位置及字体设置。bgm_first 在镜头表确认前校验音乐，粗剪另存 audition.mp4 供试听，原声版仍为转写依据。

## 字幕与导出

rough 是带原声和 layers 的无配乐、无字幕版。通过后在 screen 阶段可导入与粗剪同轴的 SRT，或执行 transcribe --model small --language zh，在输出的缓存目录校对逐词时间戳和 SRT，把确认文本分到 edit/subtitles.srt（对白）与 edit/narration.srt（旁白）。UTF-8 标准 SRT 允许一个时间块内分两行，不得重叠或越界。空文件不烧字幕。校对台词、读速、字形与安全区。screen 和 final 将非空字幕转为 ASS，默认使用 80/100 毫秒淡入淡出，可按轨道配置，保留独立 SRT 和 ASS。

输出目录中的 review.html 和 film.mp4 要放在一起。rough 与 screen 的画幅与 final 一致，像素尺寸见 [画幅表](config.md)。默认使用 H.264 8 位与 AAC 立体声。可选 [4K 和 HDR 网络版](delivery.md)，HDR 成片用 HEVC Main 10 和可选字幕轨。
