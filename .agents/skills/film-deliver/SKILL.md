---
name: film-deliver
description: 生成审片版或成片，核对批注、返工和排查导出错误。
---

沿用最新状态，未知时运行 status。遇到批注文件用 status --notes 文件，版本不符先重新定位。记录需解决的意见，不能把批注当作批准。

在允许的阶段运行 render rough、render screen 或 render final，内置预检。需要提前看风险才单独 check。交付当前有效审片页。技术问题查该版 report.md 与本地 logs/，返工查 docs/workflow.md。

粗剪保留原声，配乐优先可原位试听。最终导出为 SDR 网络版，仍需核对规格、授权、隐私和完整放映效果。
