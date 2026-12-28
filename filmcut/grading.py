"""Small, display-referred SDR transforms. No model, external LUT or per-frame adaptation."""

from statistics import median

from .core import check, data_hash, num, write

# Luma percentiles, mean chroma, red/blue offsets from luma in three zones.
NEUTRAL = {"tone": [0, 0, 0], "sat": 1, "red": [0, 0, 0], "blue": [0, 0, 0]}
MATRIX = (0.2126, 0.7152, 0.0722)
SIGNAL_709 = ["-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709"]


def sdr(transfer, primaries, space):
    check(
        transfer in (None, "unknown", "bt709", "iec61966-2-1", "smpte170m", "bt470bg")
        and primaries in (None, "unknown", "bt709", "smpte170m", "bt470bg")
        and space in (None, "unknown", "bt709", "gbr", "bt470bg", "smpte170m"),
        "仅支持常见 SDR。请先确认输入色彩空间，把 Log、HDR 或广色域转换为审核过的 Rec.709 SDR 副本",
    )


def measure(pixels):
    """Sample a scaled RGB frame, rejecting black bars and near-white overlays."""
    rows = []
    for r, g, b in zip(pixels[::3], pixels[1::3], pixels[2::3]):
        if max(r, g, b) <= 9 or min(r, g, b) >= 250:
            continue
        y = (r * MATRIX[0] + g * MATRIX[1] + b * MATRIX[2]) / 255
        rows.append((y, (max(r, g, b) - min(r, g, b)) / 255, r / 255 - y, b / 255 - y))
    if len(rows) < len(pixels) / 30:
        return None
    rows.sort()
    n = len(rows)
    result = {
        "tone": [rows[int(n * q)][0] for q in (0.1, 0.5, 0.9)],
        "sat": sum(x[1] for x in rows) / n,
        "red": [],
        "blue": [],
    }
    # Weight low-chroma objects more than rich colours. A heuristic, not a grey card.
    for zone in (rows[: n // 3], rows[n // 3 : 2 * n // 3], rows[2 * n // 3 :]):
        weights = [1 / (1 + (x[1] / 0.19) ** 2) for x in zone]
        for i, channel in ((2, "red"), (3, "blue")):
            result[channel].append(
                sum(w * x[i] for w, x in zip(weights, zone)) / sum(weights)
            )
    return result


def center(samples):
    check(samples, "没有足够的有效画面，请避开片头黑场、闪白或纯黑参考")
    return {
        key: round(median(s[key] for s in samples), 6)
        if key == "sat"
        else [round(median(v), 6) for v in zip(*(s[key] for s in samples))]
        for key in NEUTRAL
    }


def fit(source, target, strength, *, camera=False):
    """Bound the difference before applying the requested strength."""
    num(strength, 0, 1)

    def delta(x, limit):
        return round(strength * min(limit, max(-limit, x)), 6)

    result = {}
    for k in ("tone", "red", "blue"):
        raw = [b - a for a, b in zip(source[k], target[k])]
        if camera and k != "tone":
            raw = [median(raw)] * 3
        result[k] = [delta(v, 0.10 if k == "tone" else 0.065) for v in raw]
    result["sat"] = round(
        1 + delta((target["sat"] + 0.02) / (source["sat"] + 0.02) - 1, 0.35), 6
    )
    return result


def validate(value):
    check(
        isinstance(value, dict)
        and set(value) == {"version", "match", "look"}
        and value["version"] == 1,
        "镜头配色参数不完整或版本不支持，请重新试色",
    )
    for stage in ("match", "look"):
        t = value[stage]
        check(isinstance(t, dict) and set(t) == set(NEUTRAL), "调色层参数无效")
        num(t["sat"], 0.65, 1.35)
        for k in ("tone", "red", "blue"):
            check(
                isinstance(t[k], list) and len(t[k]) == 3, "调色需要暗、中、亮三段参数"
            )
            limit = 0.10 if k == "tone" else 0.065
            for v in t[k]:
                num(v, -limit, limit)


def transform(rgb, t):
    """Piecewise shifts at Y'=0.15, 0.5, 0.85. Keep black/white and compress gamut."""
    if t == NEUTRAL:
        return rgb
    r, g, b = rgb
    y = r * MATRIX[0] + g * MATRIX[1] + b * MATRIX[2]
    i = 0 if y < 0.5 else 1
    f = max(0, min(1, (y - 0.15) / 0.35 - i))
    edge = max(0, min(1, y / 0.15, (1 - y) / 0.15))

    def shift(k):
        return edge * (t[k][i] * (1 - f) + t[k][i + 1] * f)

    new_y = y + shift("tone")
    dr = (r - y) * t["sat"] + shift("red")
    db = (b - y) * t["sat"] + shift("blue")
    dg = -(dr * MATRIX[0] + db * MATRIX[2]) / MATRIX[1]
    chroma = (dr, dg, db)
    scale = min(
        1, (1 - new_y) / max(1e-9, max(chroma)), new_y / max(1e-9, -min(chroma))
    )
    return tuple(min(1, max(0, new_y + d * scale)) for d in chroma)


def cube(folder, value):
    """Derived LUTs are disposable. The versioned numbers live in the timeline."""
    validate(value)
    name = "color-" + data_hash(value)[:20] + ".cube"
    path = folder / name
    if not path.exists():
        grid = [i / 16 for i in range(17)]
        lines = ["LUT_3D_SIZE 17"]
        for b in grid:
            for g in grid:
                for r in grid:
                    matched = transform((r, g, b), value["match"])
                    out = transform(matched, value["look"])
                    lines.append("{:.7f} {:.7f} {:.7f}".format(*out))
        write(path, "\n".join(lines) + "\n")
    return name


def scale_options(source, rgb=True):
    # YUV matrix conversion for display-referred measurements, no log decoding.
    matrix = "bt601" if source.get("space") in ("bt470bg", "smpte170m") else "bt709"
    output = "out_range=full" if rgb else "out_color_matrix=bt709:out_range=tv"
    return f":in_color_matrix={matrix}:{output}"


def equalizer(shot):
    grade = shot.get("grade", {})
    check(
        isinstance(grade, dict)
        and set(grade) <= {"brightness", "contrast", "saturation"},
        "未知调色参数",
    )
    num(grade.get("brightness", 0), -0.3, 0.3)
    num(grade.get("contrast", 1), 0.5, 1.5)
    num(grade.get("saturation", 1), 0, 2)
    return ["eq=" + ":".join(f"{k}={v}" for k, v in grade.items())] if grade else []
