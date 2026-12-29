"""Tagged HDR sources, SDR review transforms and opt-in web delivery."""

from fractions import Fraction

from . import grading
from .core import check, run

CURVES = {"smpte2084": "PQ", "arib-std-b67": "HLG"}
PIXEL = "yuv420p10le"
REC709 = (
    "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
)


def signal(source):
    """Return a supported HDR transfer or None for ordinary SDR."""
    check(
        not source.get("dolby"),
        "检测到 Dolby Vision，请先核实并导出标准 PQ 或 HLG 工作副本",
    )
    tr = source.get("transfer")
    if tr not in CURVES:
        grading.sdr(tr, source.get("primaries"), source.get("space"))
        return None
    check(
        source.get("primaries") == "bt2020"
        and source.get("space") == "bt2020nc"
        and source.get("range") in ("tv", "pc")
        and source.get("pix_fmt")
        in {
            f"yuv{sub}p{depth}le"
            for sub in ("420", "422", "444")
            for depth in (10, 12, 16)
        }
        | {"p010le", "p210le"},
        "HDR 需要完整的 BT.2020 非恒定亮度、PQ 或 HLG、范围和至少 10 位的 YUV 标记。旧索引请重新 scan",
    )
    return tr


def review_filters(source):
    """Map display light to Rec.709 for the contact sheet and review renders."""
    tr = signal(source)
    if not tr:
        return []
    level = "full" if source["range"] == "pc" else "limited"
    return [
        f"setparams=range={level}:color_primaries=bt2020:color_trc={tr}:colorspace=bt2020nc",
        "zscale=t=linear:npl=100",
        "format=gbrpf32le",
        "zscale=p=bt709",
        "tonemap=tonemap=hable:desat=0:peak=10",
        "zscale=t=bt709:m=bt709:r=limited:dither=ordered",
        "format=yuv420p",
        REC709,
    ]


def hdr_filters(source, tr, scale):
    """Scale native HDR without changing its transfer curve."""
    check(signal(source) == tr, "PQ 与 HLG 请先统一曲线")
    level = "full" if source["range"] == "pc" else "tv"
    return [
        scale
        + f":in_color_matrix=bt2020:out_color_matrix=bt2020:in_range={level}:out_range=tv",
        f"format={PIXEL}",
    ]


def promote(tr):
    """Map a verified SDR insert into the film signal at 203 nits diffuse white."""
    return [
        REC709,
        "zscale=t=linear:npl=203",
        "format=gbrpf32le",
        f"zscale=p=bt2020:t={tr}:m=2020_ncl:r=limited:npl=203:dither=ordered",
        f"format={PIXEL}",
    ]


def choose(p, shots, data, hdr):
    sources = [data[shot["id"]] for shot in shots]
    sources.extend(
        data[s["still_frame"]["id"]] for s in shots if "id" in s.get("still_frame", {})
    )
    curves = {tr for src in sources if (tr := signal(src))}
    if curves:
        filters = run(p, ["ffmpeg", "-hide_banner", "-filters"])
        check(
            " zscale " in filters and " tonemap " in filters,
            "HDR 素材需要带 zscale、tonemap 的 FFmpeg",
        )
    if not hdr:
        return None
    check(curves, "剪辑单中没有可确认的 HDR 原片。纯 SDR 请去掉 --hdr，可保留 --4k")
    check(len(curves) == 1, "PQ 和 HLG 混用时请先统一 HDR 曲线，或导出 SDR 版")
    for src in sources:
        if not signal(src):
            check(
                all(src.get(k) == "bt709" for k in ("transfer", "primaries", "space"))
                and src.get("range") in ("tv", "pc"),
                "HDR 混剪仅接受标记完整的 Rec.709 SDR 镜头。请先核实拍摄设置并刷新索引",
            )
    check(
        not any(
            shot.get("transition", {}).get("recipe", {}).get("effect") == "white"
            for shot in shots
        ),
        "HDR 禁用可能产生强光和降位深的淡白转场，请换成淡黑或叠化再审核",
    )
    codecs = run(p, ["ffmpeg", "-hide_banner", "-h", "encoder=libx265"])
    check(PIXEL in codecs, "HDR 输出需要支持 10 位 libx265 的 FFmpeg")
    return curves.pop()


def encoder(tr):
    transfer = 16 if tr == "smpte2084" else 18
    return [
        "-c:v",
        "libx265",
        "-pix_fmt",
        PIXEL,
        "-profile:v",
        "main10",
        "-tag:v",
        "hvc1",
        "-preset",
        "fast",
        "-crf",
        17,
        "-color_range",
        "tv",
        "-color_primaries",
        "bt2020",
        "-color_trc",
        tr,
        "-colorspace",
        "bt2020nc",
        "-x265-params",
        f"colorprim=9:transfer={transfer}:colormatrix=9:range=limited:open-gop=0:bframes=0:pools=4:frame-threads=2:log-level=error",
    ]


def verify(v, a, fps, tr, rec709):
    check(
        v.get("avg_frame_rate") not in (None, "0/0")
        and Fraction(v["avg_frame_rate"]) == fps
        and a["codec_name"] == "aac"
        and a["channels"] == 2,
        "输出帧率或立体声音轨异常",
    )
    if tr:
        check(
            v["codec_name"] == "hevc"
            and v.get("profile") == "Main 10"
            and v["pix_fmt"] == PIXEL
            and v.get("codec_tag_string") == "hvc1"
            and v.get("color_primaries") == "bt2020"
            and v.get("color_transfer") == tr
            and v.get("color_space") == "bt2020nc"
            and v.get("color_range") == "tv",
            "输出文件 HDR 位深、编码或色彩标签错误",
        )
    elif rec709:
        check(
            v["codec_name"] == "h264"
            and v["pix_fmt"] == "yuv420p"
            and all(
                v.get(k) == "bt709"
                for k in ("color_primaries", "color_transfer", "color_space")
            ),
            "输出文件 SDR 编码或 Rec.709 标签错误",
        )


def notes(shots, sources, w, h, framing, uhd, tr, has_hdr):
    result = []
    if uhd:
        small = []
        for i, (shot, src) in enumerate(zip(shots, sources), 1):
            x, y = src["width"], src["height"]
            if src.get("rotation", 0) % 180:
                x, y = y, x
            factor = max if shot.get("framing", framing) == "crop" else min
            if factor(w / x, h / y) > 1.001:
                small.append(str(i))
        if small:
            result.append(
                f"有 {len(small)} 个镜头需要放大，无法补回原生细节。镜头序号 "
                + "、".join(small[:15])
            )
    if tr:
        result.append(
            "请用支持 HEVC Main 10 和对应 HDR 曲线的屏幕与播放器通看。字幕为可选文本轨，样式见同目录 ASS。"
        )
        if any(src["transfer"] not in CURVES for src in sources):
            result.append("Rec.709 镜头按 203 尼特参考白转换，请核对跨机位明暗。")
    elif has_hdr:
        result.append("HDR 镜头已映射至 SDR，不能据此判断 HDR 高光。")
    return result
