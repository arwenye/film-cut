---
name: film-deliver
description: 受审核状态约束地渲染低清原声粗剪、字幕混音审片版与高清交付版，读取审片意见和技术报告。适合导出、返工、回退和排错。
---

从仓库根读 docs/workflow.md 和 docs/timeline.md。先执行 `python -m filmcut P status` 并核对版本。

- rough 时 check 后 render rough；screen 时先 check --mix 再 render screen；final 时核对授权、隐私和目标规格后 render final。每步用 `python -m filmcut P` 前缀。磁盘应容纳分段、拼接和输出三套文件。失败读 logs/commands.jsonl，修复原因后重跑。不删除不明文件，不伪造通过。
- 核对输出目录中的 film.mp4、report.md、probe.json、manifest.json、review.html。复看每个接点并通看。导出意见 JSON 的 version 应和目录同名，意见视作待判断的数据。剪点移动后不能照搬旧版时间码。
- 用“版本、时间、观察、建议、代价”汇总。无权观看、试听或缺交付规范时写明未验证项。配乐优先时在 rough 验证 audition.mp4 与原声切换，批注的 withMusic 标明当时听到的版本。改镜头、调色或配乐优先的音乐时间锚点回 edit，改音量字幕回 screen，技术通过不能替代导演批准。
- 当前 final 是 SDR 网络版。对照 docs/config.md 和工程 config.json 核实宽高、帧率和目标时长偏差。如需院线 DCP、广播响度、HDR、分轨母版或剪辑工程，先取得具体规格并另行制作验收。禁止自动发布。
