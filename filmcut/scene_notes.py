"""Local observations. Key by original seconds, never by a transient shot number."""

from pathlib import Path

from .core import check, num, read, stamp, write
from .media import verify_source

FILE = "edit/scene-notes.json"


def span(row):
    return (
        row["id"],
        row["in"],
        round(row["out"] if "out" in row else row["in"] + row["dur"], 9),
    )


def load(p):
    path = p / FILE
    return read(path) if path.exists() else []


def matches(row, src):
    return src and all(row[k] == src[k] for k in ("sample", "signature"))


def for_page(p, sources):
    # The previous range stays playable even if the new analysis split it in two.
    return [
        {**{k: v for k, v in r.items() if k not in ("sample", "signature")}, "scene": 0}
        for r in load(p)
        if matches(r, sources.get(r["id"]))
    ]


def find(p, data, ids, query, limit):
    terms = query.casefold().split()
    hits = []
    status = {}
    for row in load(p):
        key = row["id"]
        if ids and key not in ids:
            continue
        src = data.get(key)
        if not matches(row, src):
            continue
        name = Path(src["path"]).name
        haystack = " ".join(
            [key, name, row.get("text", ""), row.get("description", "")]
        ).casefold()
        if not all(t in haystack for t in terms):
            continue
        if key not in status:
            try:
                verify_source(key, src)
                status[key] = {}
            except OSError:
                status[key] = {"offline": True}
            except ValueError:
                status[key] = {"changed": True}
        if not status[key].get("changed"):
            hits.append(
                {k: v for k, v in row.items() if k not in ("signature", "sample")}
                | {"name": name}
                | status[key]
            )
    hits.sort(key=lambda r: (r["id"], r["in"], r["out"]))
    result = {"total": len(hits), "clips": hits[:limit]}
    if any(s.get("changed") for s in status.values()):
        result["warning"] = "原片已变，已跳过，请重新 scan"
    return result


def save(p, data, changes, baseline=None):
    rows = load(p)
    current = {span(r): r for r in rows if matches(r, data.get(r["id"]))}
    touched = set()
    seen = set()
    for (key, a, b), field, value in changes:
        check((key, a, b, field) not in seen, "同一选段有重复修改，请核对")
        seen.add((key, a, b, field))
        src = data[key]
        check(0 <= a < b <= src["duration"] + 1e-7, "选段超出原片范围")
        if value is not None and field != "kept":
            check(
                isinstance(value, str) and value.strip() and len(value) <= 500,
                "说明需要 1–500 字",
            )
        if (key, a, b) not in current:
            row = {
                "id": key,
                "in": a,
                "out": b,
                "sample": src["sample"],
                "signature": src["signature"],
            }
            current[key, a, b] = row
            rows.append(row)
        row = current[key, a, b]
        if row.get(field) == value:
            continue
        if baseline is not None:
            check(
                row.get(field) == baseline.get((key, a, b), {}).get(field),
                "这段记录已更新，请重新打开新版选片页核对",
            )
        if value is None:
            del row[field]
        else:
            row[field] = value
        touched.add((key, a, b))
    if touched:
        for key in {k for k, _, _ in touched}:
            verify_source(key, data[key])
        if (p / FILE).exists():
            write(p / "history" / stamp() / "scene-notes.json", load(p))
        write(p / FILE, [r for r in rows if r.keys() & {"kept", "text", "description"}])
    return {"saved": len(touched)}


def describe(p, data, key, notes):
    verify_source(key, data[key])
    changes = [
        ((key, num(float(a)), round(num(float(b)), 9)), "description", text.strip())
        for a, b, text in notes
    ]
    return save(p, data, changes)
