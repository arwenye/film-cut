# 用 ChatCut 接着剪

> 把我确认的原声粗剪交给电脑上的 ChatCut。先核对目标项目，按原来的镜头切点拆开，不改现有时间线。

**先选一版。** 只交一份渲染好的 MP4。想在 ChatCut 改节奏、加字和配乐，优先用原声粗剪。想看包装和声音整体效果，选声画审片或已导出的成片。ChatCut 中的后续修改留在那边，Film Cut 保留原始剪辑单和审批记录。

|版本|何时可用|带去的内容|
|---|---|---|
|rough（默认）|原声粗剪已通过|低清画面与原声，没有配乐、字幕或动态包装|
|screen|声画审片已通过|低清 SDR 画面、已合成声音、已采用的字幕与包装|
|final|声画审片已通过且已导出|最近有效的成片 MP4，保留原有规格。HDR 内嵌字幕能否识别需在目标端核实|

三个版本都保留已渲染的画面处理和转场。分切后能调整各段顺序和长度，无法找回切点外的原片余量。混音、调色、包装不会转成独立的可调轨道。交接单供 Codex 调用工具时使用，不能当成 ChatCut 工程直接打开。

## 在连接硬盘的电脑上使用

1. 按 [ChatCut 官方说明](https://chatcut.io/desktop)安装桌面版，打开并完成需要的登录。在希望接收素材的本机项目中操作。云端会话无法连接另一台电脑的本地桌面端。
2. 如果 Codex 已加载 `chatcut_desktop`，先调用 `get_active_project`，确认 surface 为 desktop 和目标 projectId。没有项目时，先确定接收项目。也可用下方的官方 CLI 路径，两条路径只用一条执行导入。
3. 脚本的连接和导入使用 [@chatcut/cli 0.1.5](https://www.npmjs.com/package/@chatcut/cli/v/0.1.5)，面向 Windows x64 或 macOS 13+，需 Node.js 22+。npx 首次会获取 CLI 包。脚本不会自行安装桌面应用、改全局 Codex 设置或注册 MCP。普通剪辑和准备交接单都不需要 Node。

## Codex 操作顺序

先在本地准备交接单。实际导入前[核对目标项目](#在连接硬盘的电脑上使用)，只选一种导入方式。导演另行明确要求时才[按切点排轨](#让-codex-按切点排入时间线)。以下为仓库根目录的 Windows PowerShell 示例，Mac 使用 `python3.12` 和 `P="projects/pilot"`。

```powershell
$P = "projects/pilot"
py -3.12 -m filmcut $P chatcut prepare rough
py -3.12 -m filmcut $P chatcut status
```

- `prepare` 仅在本地核对审核、文件指纹、帧率与帧数，返回交接编号和清单路径。同一版可重复生成。清单保存在 cache/chatcut/ 下，只引用一份已渲染视频，省略原片路径、台词、剪辑理由和审片意见。
- `status` 调用官方 `connect --no-install`，可能打开已安装的桌面应用。根据实际返回识别桌面端、项目 ID 和工具。项目 ID 为空表示尚未确定目标项目。
- 导演已指定版本与目标、同意交给 ChatCut 时，把下方两个占位词换成实际值。只想检查、尚未确认目标时停在上一步。

```powershell
py -3.12 -m filmcut $P chatcut send 交接编号 --project 目标项目ID
```

`send` 核对交接单和版本，检查当前项目、实时 push_asset 参数，通过标准输入传递项目 ID 和本机视频路径。仅注册这一份文件到素材库。项目的同步与储存方式由 ChatCut 设置决定，敏感影片先核实同步范围。工具返回可核实的 assetId 后才登记成功。已交接同版和同一项目时，sent 为 false 并返回以前的编号。它不代表素材仍在目标端。

**超时或未拿到编号**　先看目标素材库和 history/chatcut/ 里的回执。状态为 unconfirmed 时禁止自动重试。已能找到目标文件时沿用其真实编号。确认未导入且确需重试时，先把该笔回执另存到 history 下的独立目录，再重新核对。错误详情在 logs/chatcut.jsonl。

## 让 Codex 按切点排入时间线

导入素材和修改时间线分开执行。后者使用桌面端当前提供的工具，按实时参数操作。先确认目标时间线、轨道和帧率，优先在独立空时间线工作。没有合适的空轨或帧率不一致时，先保留素材库里的文件。不要覆盖原有时间线。

- 从 handoff.json 读取 cuts。每段都引用刚注册的同一个 assetId。startFrame 是成片起始帧，durationFrames 为帧长，sourceIn 是交接视频内的入点微秒。第一帧为 0，结束帧不计入该段。
- 根据实际的 read_project、edit_track、edit_item 等工具说明排入目标轨。明确传 projectId，保持声音与画面关联，避免重复叠音。通过 preview_timeline 或 inspect_item 回读各段起点、总帧数与声画，确认结果后再报告时间线已排好。
- 没有原生 MCP 时可先用 `npx --yes @chatcut/cli@0.1.5 tools describe edit_item --json` 核对参数，再用 `tools call 工具名 --args-file 本地参数文件 --json` 执行已授权的操作。接口变更或权限不足时保留交接单和进度。无需使用网页上传、生成服务或订阅。

## 验证范围

已用合成视频核对本地审核、切点与时间单位，并通过模拟工具响应检查目标错误、参数变动、重复交接和超时保护。官方 CLI 在当前 Linux 云环境返回 unsupported_platform。Windows 和 Mac 的真实素材注册、排轨与播放仍待实机确认。
