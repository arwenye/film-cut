# Film Cut 导演使用手册

## 第一次开剪

[装好工具](workflow.md#在哪台电脑工作)，接上硬盘，用本机 Codex 打开 `film-cut` 文件夹。把下面的路径和故事换成你的。

> 素材在「E:\收店」。以前爸爸等我放学，今天换我等他下班。保留现场声，别露门牌。先给我看方案，等我确认再剪。

## 接着上次剪

> 继续剪《收店》。给我看最新一版，告诉我今天只需要决定哪件事。

## 只改一处

> 当前这版 00:38 切得太急。关门后多留一会儿，让脚步声走远。先看前后对比，其他地方别动。

## 剪辑流程图

满意就说 **“通过这一步”**。想改就说哪里不对。局部改好后，整版仍要单独确认。

```mermaid
flowchart TB
    A["01　创作方向<br/>想让人记住什么？"] --> B["02　素材与隐私<br/>哪些能用？"]
    B --> C["03　故事与镜头表<br/>先看见什么？"]
    C --> D["04　原声粗剪<br/>画面切得太急吗？"]
    D --> E["05　混音与字幕<br/>音乐或文字抢戏吗？"]
    E --> F["导出成片<br/>通看后决定是否发布"]
    D -.-> G["可选<br/>交给达芬奇精剪"]
    classDef review fill:#e7f2ee,stroke:#427166,color:#16362e
    classDef finish fill:#183f3a,stroke:#183f3a,color:#fff
    classDef option fill:#faf1df,stroke:#99703c,color:#49331c
    class A,B,C,D,E review
    class F finish
    class G option
```

## 按需查看

[先选音乐](music-captions.md#选择工作顺序) · [拖动字幕](workflow.md#在画面上拖动字幕) · [硬盘换了盘符](workflow.md#盘点与重连) · [导出成片](delivery.md#挑选版本)

[首页](../README.md) · [项目白皮书](whitepaper.md) · [开发维护手册](roadmap.md)
