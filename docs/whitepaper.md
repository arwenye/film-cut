# Film Cut 项目白皮书

**Film Cut 帮你把散落的实拍素材剪成一部片。** Codex 提供可对比的样片，你决定故事怎么讲、哪一版留下。

## 能解决什么问题

|你的问题|可以拿到什么|
|---|---|
|拍了很多，故事从哪开始？|[故事线和缺失的镜头](director.md#先聊故事)、[按场景整理的候选片段](scenes.md)|
|几台设备拍的，怎么接起来？|[同步的机位画面](sync-revision.md#同步选片)、[统一色彩前后的对照](color.md#在试色室做一个选择)|
|什么时候跟着音乐，什么时候安静？|[动作卡点建议](music-captions.md#用音乐带出情绪)、[换歌与保留现场声的方案](music-captions.md#整片配乐与留白)|
|剪得太赶，怎么判断哪版更好？|[两种接法的对照](transitions.md#给画面和故事留时间)、[标出时间点的复看意见](director.md#审美复核)|

## 系统架构图

```mermaid
flowchart TB
    director["导演<br/>提想法，选版本"] <--> codex["Codex<br/>安排试剪"]
    skills["Skill<br/>按需提供操作说明"] -.-> codex
    codex --> tools["本机工具<br/>Python 与 FFmpeg"]
    source["素材盘<br/>只读原片"] --> tools
    tools <--> project["影片工程<br/>剪辑单与审核记录"]
    tools --> view["审片页与成片"]
    classDef people fill:#183f3a,stroke:#183f3a,color:#fff
    classDef work fill:#e7f2ee,stroke:#427166,color:#16362e
    classDef file fill:#faf1df,stroke:#99703c,color:#49331c
    class director,view people
    class codex,tools work
    class source,skills,project file
```

## 使用边界

- **保存**　GitHub 保存工具。请另行备份[影片工程](workflow.md#开一部片子)、原片和音乐。
- **隐私**　交给 Codex 的内容可能发往模型服务。只提供获准的内容。事实、授权和发布由你把关。
- **交付**　支持[网络成片](delivery.md)和[达芬奇多轨交接](resolve.md)。多机位需有共同声音，HDR 需合格片源。[实机验证仍待完成](roadmap.md#接盘后的顺序)。

[首页](../README.md) · [导演使用手册](guide.md) · [开发维护手册](roadmap.md)
