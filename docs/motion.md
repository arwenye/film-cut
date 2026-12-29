# 动态包装 · 先看一小段

> 等船离开码头再出片名《潮汐手记》，字慢一点出来，停四秒。守塔人第一次说话时，在左下角标出姓名和身份。别挡住对白，先让我看有字和没字两版。

试动态包装先审原声粗剪。[单独做封面](#纸刊封面与片头)只需先盘点素材。Codex 把你的要求写成一份本地包装单，只渲染需要的时段。试映页按 **1、2** 比较同一时刻的画面，用 **←、→** 逐帧看进场和退场。点片段只切换预览。满意后可以说“采用刚才那版，再给我看带声音和字幕的完整版本”。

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

## 纸刊封面与片头

> 用渡船快离岸的那一帧，做一版留白封面、一版档案章。片名《渡口来信》，别加地名。先只看图。

先用 `scan` 盘点，再选一张照片或视频中的一帧。没有审过粗剪也可以出静态 PNG。只讨论参考图时，指出能沿用的留白、照片与文字的比例、强调色和这张图独有的细节即可。先分清哪张是要保留的原片，哪张只用来参考。

### 版式表

|说出风格或参考 Skill|Film Cut 本地版式|原 Skill 另有的能力|
|---|---|---|
|[gc-minimal-zine-poster-v0-3](https://github.com/LiamGvchi/gc-minimal-zine-poster) 极简留白|`minimal` 小幅照片、纸纹和单个色点，适合安静的片名|从文字或参考图提炼规则、写生图提示词、出图|
|[zine-composition-beauty](https://github.com/ink7011/zine-composition-beauty) 构图延伸|`line` 从画框延伸细线。适合岸线、桥、屋檐，先看方向合不合|按照片里实际的几何形状续画，保留不规则纸边|
|[travel-memory-card-duo](https://github.com/carolinaaafy/travel-memory-card-duo) 旅行卡|`travel` 明信片、虚线和邮戳，适合地点或旅行章节|从同一照片衍生一张手绘卡和一组对应的六枚透明贴纸|
|[make-photo-stamp-archive](https://github.com/Chaosnap/skill-make-photo-stamp-archive) 档案章|`stamp` 照片拼纸，印片名首字。横版 2–6 个常用汉字可竖排|从实物轮廓设计印章、印泥与纸面|
|[photo-abstract-editorial](https://github.com/ZzzLc0405/photo-abstract-editorial) 抽象对页|`abstract` 原图搭配几何色块，可从原片挑一处颜色给 accent|根据具体照片提炼形状，设计抽象对页与诗性标题|
|[scenes-gathered-zine-v1-3](https://github.com/Zeejay0/gathered-scenes-zine-skill) 撕边拼贴|`tear` 用撕纸边把照片和标题连起来，边缘会遮一小部分照片|按场景简化插画。同仓的 scenes-gathered-zine-live-flow-v1-0 另做 Apple Live Photo|

**按需使用外部 Skill。** 上表是独立编写的本地版式。说“邮票风片头”就用本地版。明确点名要原 Skill、透明贴纸或定制插画时，先检查当前会话里可用的同名 Skill 和输出能力，再按对应说明处理。需要独立印刷海报或 PDF 可找 [canvas-design](https://github.com/anthropics/skills/tree/main/skills/canvas-design)。开发新动画时可查 [remotion-best-practices](https://github.com/remotion-dev/skills)，预设渲染只用本地 Remotion。

外部能力不可用时说明缺少的具体输出，可以先给构图或提示词。不要自动安装、把替代版当成原 Skill 结果，或把素材发给外部服务。若需外发，先说清服务、文件与范围并取得授权。外部图片先独立审看，现有包装单不加载任意图片路径、代码、PDF 或 Live Photo。合成图仅用于设计，不替代现场事实。

### 试同一张图

完成[首次安装](#首次使用)后，在仓库根运行。先从 `edit/index.html` 或素材表取得真实 ID。示例取原视频第 7.8 秒，照片省略 `--at`。Mac 把 `py -3.12` 换成 `python3.12`。

```powershell
py -3.12 -m filmcut projects/pilot motion poster 素材ID examples/zine.json --at 7.8
```

[六版同题示例](../examples/zine.json)一次出六张。只想要两版时，用下面的内容另存为本片的 `edit/posters.json`，将命令中的示例路径换成 `projects/pilot/edit/posters.json`。

```json
{"cards":[
  {"title":"渡口来信", "layout":"minimal"},
  {"title":"渡口来信", "layout":"stamp", "accent":"#953920"}
]}
```

- 每次 1–6 张，存在工程 `renders` 的独立目录。返回的 `posters` 是相对工程的 PNG 路径。原图按比例放入图窗，沿用工程画幅和普通高清档。取自原始素材，不叠时间线调色、字幕或混音。已识别的 PQ、HLG 转成普通屏幕预览。不会采用包装或改变审核。
- **从封面到片头**　把选中的一项放进完整包装草稿，补上 `"kind":"title", "at":2, "dur":4`，再按下节试映。也可用于 chapter 和 place。静态仅看 `--at` 原片秒数，忽略条目时间。动态按成片时间，照片位置变成取景窗，窗下的实拍继续播放。核对进场、中间和退场，主体走出窗口就换大窗或普通字卡。
- 图文位置随版式固定，不能同时填 position。默认深墨色字和朱红强调色，scale 控制文字，speed 控制动画。沿用包装单的字体和颜色时注意浅色字与米白纸面的对比度。模板不自动辨认轮廓、跟踪人脸或生成新景物。

## 试映、采用与恢复

原声粗剪通过后，把完整的[包装单](#包装单)另存为草案，保留未改的条目。以下以 Windows PowerShell 为例。Mac 把 `py -3.12` 换成 `python3.12`，设置 `P="projects/pilot"`。每次只执行当前需要的一步。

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
