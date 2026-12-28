# 动态包装 · 先看一小段

> 等船离开码头再出片名《潮汐手记》，字慢一点出来，停四秒。守塔人第一次说话时，在左下角标出姓名和身份。别挡住对白，先让我看有字和没字两版。

先审原声粗剪。Codex 把你的要求写成一份本地包装单，只渲染需要的时段。试映页按 **1、2** 比较同一时刻的画面，用 **←、→** 逐帧看进场和退场。点片段只切换预览。满意后可以说“采用刚才那版，再给我看带声音和字幕的完整版本”。

## 能做什么

|想放的信息|类型|默认位置与效果|
|---|---|---|
|片名、外文副题|title|正中，字距舒展，散文主题有潮线标记|
|时间、地点|place|左上，圆点扩散，地名和补充说明先后进入|
|章节|chapter|正中，细线展开，章名逐渐揭开|
|姓名、身份|person|左下，竖线引出人物信息|
|数据、单位|stat|左侧，数字从零滚到给定值，横线同步生长|
|片尾、致谢|credits|正中，三行文字依次上移、淡出|

同一条包装可以跨镜头和转场，按成片时间连续播放。每条占用已有画面，不会插入额外黑场或移动音乐。人物名、数据、地点与时间由导演确认。要让片名落在某个鼓点，先在已选配乐上听准时间，再指定是开始显现还是完整出现。局部试映只听粗剪原声，配乐对点回声画版复听。

## 首次使用

普通剪辑无需这一步。使用动态包装的电脑需有 Node.js 22 或更新版本、本机 Chrome 或 Edge、可用中文字体。在仓库根运行一次，依赖锁在 motion/package-lock.json。更换电脑后重新安装，保持两端字体一致。

```sh
npm ci --prefix motion
```

- 推荐安装思源宋体或 Noto Serif CJK SC 和 Noto Sans CJK SC。浏览器按本机字体回退，换电脑要复核字形。自定义字体需确认授权。
- 找不到浏览器时，将环境变量 `FILMCUT_CHROME` 设为可执行文件的完整路径。Mac 可以指向 `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`。Windows 默认也查找 Edge。
- 动画使用 [Remotion](https://www.remotion.dev/docs/) 本地渲染，组织使用前核对[授权条款](https://www.remotion.dev/license)。只将排版参数和文字传入浏览器。媒体由本机 FFmpeg 合成。无需云渲染或 API 密钥。

## 包装单

[六种样式示例](../examples/motion.json)中的地点、人物和数字为虚构演示，要求成片至少 21.2 秒。短片可以只取一条。另存为工程里的 `edit/motion-draft.json`。有已采用的包装时，以 `edit/motion.json` 为底稿复制并改动，预览和采用的单位是整条包装轨。

```json
{
  "theme": "poem",
  "accent": "#FFD299",
  "cards": [
    {"at": 0.4, "dur": 4, "kind": "title", "title": "潮汐手记", "sub": "NOTES ON THE TIDE", "speed": 0.8},
    {"at": 6, "dur": 3, "kind": "person", "title": "林海生", "sub": "守塔人", "position": "左下"}
  ]
}
```

|字段|设置|
|---|---|
|cards|按出现顺序填写。每条必填 kind、at、dur 和 title|
|at、dur|从成片开头计秒。时长 1–30 秒，两者各自吸附到最近整帧。条目不可重叠或越过片尾|
|title、label、sub|主标题、可选眉题和补充说明，各为单行，分别最多 28、36、48 个字符。长文字会缩小|
|position|可选，沿用[字幕九宫格](music-captions.md)位置，例如左下、正中、右上。定位整个文字组，窄画幅会限制左右移动|
|value、unit|只用于 stat。数值必填，范围 ±9999999，最多一位小数。单位可省略，最多 8 字|
|theme|poem 为宋体与暖金色，journal 为黑体与青绿色|
|font、color、accent|主标题字体名、主文字色、强调色。默认主色 #FFFBEF，默认强调色依主题为 #FFD299 或 #98DDCF。颜色采用 #RRGGBB|
|scale、speed|整组缩放 0.7–1.25，出入场速度 0.5–2，均默认 1。速度越大动作越快，短片段优先保证停留时间|

最后三行的样式设置可放在根层，也可在单条里覆盖。包装不占用全片的 18 项配置。需要新增模板时，在 motion/cards.jsx 增加画法，在 filmcut/motion.py 注册类型和允许的字段，补一份样例和测试。包装单只接受数据。

## 试映、采用与恢复

以下以 Windows PowerShell 为例。Mac 把 `py -3.12` 换成 `python3.12`，设置 `P="projects/pilot"`。每次只执行当前需要的一步。

```powershell
$P = "projects/pilot"
py -3.12 -m filmcut $P motion preview "$P/edit/motion-draft.json"
```

打开返回的 review。页面显示本次试映编号，原声来自已审粗剪，两边都保留当前字幕。画面遮挡按同时段的上、中、下区域提醒，仍需看脸部、字形和画面边角。若浏览器无法播放本地文件，可直接打开同目录 0a.mp4 和 0b.mp4，后续条目依次编号。

**确认采用后**，把以下编号换成本次返回的 trial。应用后复核 screen，原来的镜头表和粗剪审核保持有效。

```powershell
py -3.12 -m filmcut $P motion apply 试映编号
py -3.12 -m filmcut $P render screen
```

要撤销此次采用，用 `motion restore 试映编号` 恢复此前的包装轨。首次添加后恢复会移除本次生效的包装单，历史备份留在 history/。粗剪、配置、声画输入、包装引擎或当前方案变化时，旧试映可能失效。保留试映目录，按最新工程重新预览。

- `check --mix` 和渲染都会检查时间范围与字幕遮挡。技术详情见 edit/checks.md。渲染进度见 logs/render.jsonl，motion 指已生成的动画帧数，随后按镜头合成。失败原因见 logs/commands.jsonl。
- 审片和成片按各自尺寸生成临时透明帧，退出后清理。4K 需要更多临时空间与时间，先试一个标题。画面先调色、转场，再叠包装，最后处理字幕。音频沿用原有混音。
- [HDR 成片](delivery.md)把图形按 203 尼特参考白转换到目标 PQ 或 HLG 信号域后叠加。包装直接进入画面，HDR 对白和歌词仍为可开关字幕。请用 HDR 屏幕核对亮度和字幕位置。
