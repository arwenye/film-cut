"""Compare all catalog pictures locally, including sources without notes."""

import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import media, scene_notes
from .core import check, data_hash, read, stamp, write

# Recognize companion files for accounting only. They are not scan inputs.
EXTRA = {".arw", ".dng", ".cr2", ".cr3", ".nef", ".raf", ".orf", ".insv", ".insp"}


def options(commands):
    cmd = commands.add_parser("sources", help="全库对照画面，不修改选片")
    cmd.add_argument("--discover", type=Path, action="append", help="另查目录里的漏登文件")
    cmd.add_argument("--frames", action="store_true", help="本机生成小图，含未标注素材")
    cmd.add_argument("--exclude", action="append", default=[], help="不抽帧的素材 ID，可重复")


def day(src):
    name = Path(src["path"]).name
    for value in (name, src.get("created") or ""):
        found = re.search(r"(?<!\d)(20\d\d)[-_.]?([01]\d)[-_.]?([0-3]\d)", value)
        if found:
            try:
                return date(*map(int, found.groups())).isoformat()
            except ValueError:
                pass
    return ""


def discover(roots, sources):
    """Only report files under explicitly supplied roots. Never register or decode."""
    known = {Path(src["path"]).resolve() for src in sources.values()}
    missing = {}
    for folder in roots:
        root = folder.expanduser().resolve()
        check(root.is_dir(), f"请先连接素材目录 {root}")
        for child in root.rglob("*"):
            ext = child.suffix.lower()
            if ext not in media.IMAGE | media.VIDEO | EXTRA or not child.is_file():
                continue
            path = child.resolve()
            if path in known or not path.is_relative_to(root):
                continue
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                continue
            missing[str(path)] = "需另行核对格式" if ext in EXTRA else "待登记"
    return [{"path": key, "status": missing[key]} for key in sorted(missing)]


def usage(timeline):
    uses = defaultdict(set)
    derived = timeline.get("derived", {})

    def add(key, role):
        if key:
            uses[key].add(role)
            for item in derived.get(key, {}).get("inputs", []):
                if item.get("key"):
                    uses[item["key"]].add(role + "关联")

    for shot in timeline.get("shots", []):
        add(shot["id"], "画面")
        add(shot.get("audio_id"), "声音")
    for layer in timeline.get("layers", []):
        add(layer["id"], "声音")
    return uses


def thumbs(p, key, src):
    # Input identity and source signature must both match before reusing frames.
    folder = p / "cache/sources" / data_hash([key, src])
    folder.mkdir(parents=True, exist_ok=True)
    times = [0] if src["kind"] == "image" else [
        src["duration"] * fraction for fraction in (0.1, 0.5, 0.85)
    ]
    images = []
    for i, second in enumerate(times):
        path = folder / f"{i}.jpg"
        try:
            media.frame(p, src["path"], path, second, width=256, source=src)
        except (OSError, ValueError):
            continue
        images.append({"at": round(second, 3), "url": path.as_uri()})
    return images, len(times) - len(images)


def collect(p, sources, excluded, frames):
    timeline = p / "edit/timeline.json"
    used = usage(read(timeline) if timeline.exists() else {})
    notes = defaultdict(list)
    for row in scene_notes.for_page(p, sources):
        notes[row["id"]].append(row)
    rows = []
    for key, src in sources.items():
        if src["kind"] not in ("image", "video"):
            continue
        status = "正常"
        if key in excluded:
            status = "已排除"
        else:
            try:
                media.verify_source(key, src)
            except OSError:
                status = "无法读取"
            except ValueError:
                status = "原件已变"
        valid = status == "正常"
        images, failed = thumbs(p, key, src) if frames and valid else ([], 0)
        rows.append({
            "id": key,
            "name": Path(src["path"]).name,
            "kind": src["kind"],
            "day": day(src),
            "refs": sorted(used[key]),
            "notes": len(notes[key]) if valid else None,
            "status": "抽帧不全" if failed else status,
            "images": images,
            "failed": failed,
        })
    return sorted(rows, key=lambda row: (row["day"] or "z", row["name"], row["id"]))


def execute(p, args):
    index = p / "edit/catalog.json"
    data = read(index) if index.exists() else {}
    check(data or args.discover, "请先 scan 或用 --discover 指定素材目录")
    excluded = set(args.exclude)
    check(excluded <= data.keys(), "排除列表含未知素材 ID，请核对")
    extra = discover(args.discover or [], data)
    rows = collect(p, data, excluded, args.frames)
    counts = {
        "total": len(rows),
        "unmarked": sum(r["notes"] == 0 for r in rows),
        "unreferenced": sum(not r["refs"] for r in rows),
        "outside": len(extra),
        "status": dict(Counter(r["status"] for r in rows)),
    }
    out = p / "cache" / ("sources-" + stamp())
    report = {"counts": counts, "rows": rows, "outside": extra}
    write(out / "index.json", report)
    payload = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c")
    write(out / "index.html", PAGE.replace("__DATA__", payload))
    return {**counts, "sources": (out / "index.html").relative_to(p).as_posix()}


PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>原片对照</title>
<style>
body{margin:auto;padding:1em;max-width:1440px;background:#151718;color:#eee;font:16px/1.6 system-ui}
button,select,input{padding:.55em;margin:3px;font:inherit}
section{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr))}
article{padding:.7em;background:#232728;overflow-wrap:anywhere}
img{object-fit:contain;background:#101112;vertical-align:middle;height:145px}
small{display:block;color:#c2d6ca}details{overflow-wrap:anywhere}
</style>
<h1>原片对照</h1>
<p id="count"></p>
<p>日期取自文件名或创建时间，仅供跨机位查找。未标注指没有匹配的分镜笔记。引用按时间线 ID 追溯，不代表画面已采用或获准使用。抽帧只供定位。</p>
<details><summary>目录里另有的文件 · 未解码</summary><div id="extra"></div></details>
<h2>并排看</h2><section id="pins"></section>
<p>点选同一动作的不同拍法。回原片核对动作前后、遮挡、同期声和使用限制。刷新后清空对照。</p>
<input type="search" id="q" placeholder="日期、文件名、素材 ID" aria-label="搜索">
<select id="mode" aria-label="范围"><option>全部</option><option>未标注</option><option>未引用</option>
<option>有笔记未引用</option><option>视频</option><option>照片</option><option>需核对</option></select>
<button id="prev">上一页</button><span id="page"></span><button id="next">下一页</button>
<section id="grid"></section>
<script>
const data=__DATA__, el=id=>document.getElementById(id), pins=new Set();
let page=0;
const {total,unmarked,unreferenced,outside}=data.counts;
el('count').textContent='画面文件 '+total+' · 未标注 '+unmarked+' · 未引用 '+unreferenced+' · 目录另有 '+outside;
function add(parent,type,text){
 const node=document.createElement(type);
 node.textContent=text;
 parent.append(node);
 return node;
}
for(const item of data.outside) add(el('extra'),'div',item.status+' · '+item.path);
function card(parent,r){
 const a=add(parent,'article','');
 add(a,'strong',r.name);
 add(a,'small',(r.day||'日期待核')+' · '+r.id+' · '+r.status);
 for(const frame of r.images){
  const img=add(a,'img','');
  img.loading='lazy';img.src=frame.url;img.style.width=(100/r.images.length)+'%';
  img.alt=img.title=frame.at+' s';
 }
 add(a,'small',(r.refs.join(' / ')||'未引用')+(r.notes===null?'':' · 笔记 '+r.notes));
 if(r.status==='已排除')return;
 const b=add(a,'button',pins.has(r)?'移出对照':'并排看');
 b.onclick=()=>{if(pins.has(r))pins.delete(r);else pins.add(r);render()};
}
function render(){
 const term=el('q').value.trim().toLowerCase(), mode=el('mode').selectedIndex;
 const rows=data.rows.filter(r=>[true,r.notes===0,!r.refs.length,r.notes>0&&!r.refs.length,
   r.kind==='video',r.kind==='image',r.status!=='正常'][mode]
   &&[r.name,r.id,r.day].join(' ').toLowerCase().includes(term));
 const size=36, last=Math.max(0,Math.ceil(rows.length/size)-1);
 page=Math.min(last,Math.max(0,page));
 el('prev').disabled=!page;el('next').disabled=page===last;
 el('page').textContent=(page+1)+' / '+(last+1)+' · '+rows.length+' 条';
 el('pins').replaceChildren();el('grid').replaceChildren();
 pins.forEach(r=>card(el('pins'),r));
 rows.slice(page*size,(page+1)*size).forEach(r=>card(el('grid'),r));
}
el('q').oninput=el('mode').onchange=()=>{page=0;render()};
el('prev').onclick=()=>{page--;render()};
el('next').onclick=()=>{page++;render()};
render();
</script></html>"""
