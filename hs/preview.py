"""Illustrated folder structure for the client (Structure_Preview/index.html + structure.txt).
Built from the REAL archive every time, so it always shows the current state."""
import html
import os
from datetime import datetime
from pathlib import Path

SPECIAL = {"_Administrative": "Documents not about one site, by category",
           "_Review": "The system was unsure - a person decides (in the review screen)",
           "_Unsorted": "No site, district or category found - a person decides",
           "_Not_related": "Not heritage work (posters, adverts, slides) - check, then keep or delete",
           "_Duplicates": "Exact copies set aside (never deleted)",
           "_Unpacked_archives": "Original .zip/.rar files (their contents were sorted separately)"}


def scan(root):
    """Return nested dict {name: {"_files": n, "_examples": [...], child: {...}}}."""
    tree = {"_files": 0, "_examples": []}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        rel = Path(dirpath).relative_to(root).parts
        node = tree
        for p in rel:
            node = node.setdefault(p, {"_files": 0, "_examples": []})
        files = sorted(f for f in filenames)
        node["_examples"] = files[:3]
        n = len(files)
        cur = tree
        cur["_files"] += n
        for p in rel:
            cur = cur[p]
            cur["_files"] += n
    return tree


def render(name, node, depth, labels):
    kids = [k for k in node if k not in ("_files", "_examples")]
    kids.sort(key=lambda k: (k.startswith("_"), k))
    desc = labels.get(name) or SPECIAL.get(name, "")
    new = " <span class='new'>new site - to confirm</span>" if name.endswith("[NEW]") else ""
    head = (f"<span class='nm'>{html.escape(name)}</span>{new} <span class='cnt'>{node['_files']} files</span>"
            + (f" <span class='desc'>{html.escape(desc)}</span>" if desc else ""))
    ex = ""
    if node["_examples"] and not kids:
        ex = "<ul class='ex'>" + "".join(f"<li>{html.escape(e)}</li>" for e in node["_examples"]) + \
             (f"<li>... and {node['_files'] - len(node['_examples'])} more</li>" if node["_files"] > 3 else "") + "</ul>"
    if not kids:
        return f"<div class='leaf d{depth}'>📄 {head}{ex}</div>"
    inner = "".join(render(k, node[k], depth + 1, labels) for k in kids)
    if node["_examples"]:
        inner = f"<div class='leaf d{depth + 1}'>📄 <span class='desc'>files directly here: " \
                f"{html.escape(', '.join(node['_examples']))}</span></div>" + inner
    opened = " open" if depth < 1 else ""
    return f"<details class='d{depth}'{opened}><summary>📁 {head}</summary>{inner}</details>"


def text_tree(name, node, prefix="", out=None, depth=0, max_depth=4):
    out = out if out is not None else []
    out.append(f"{prefix}{name}/  ({node['_files']} files)")
    if depth >= max_depth:
        return out
    kids = sorted((k for k in node if k not in ("_files", "_examples")), key=lambda k: (k.startswith("_"), k))
    for k in kids:
        text_tree(k, node[k], prefix + "    ", out, depth + 1, max_depth)
    return out


def build_preview(engine):
    cfg = engine.cfg
    root, out = cfg.archive, cfg.preview
    out.mkdir(parents=True, exist_ok=True)
    tree = scan(root) if root.exists() else {"_files": 0, "_examples": []}
    labels = {t["folder"]: t["label"] for t in cfg.site_types}
    labels.update({c["folder"]: c["label"] for c in cfg.admin_categories})
    labels[cfg.name("district_general")] = "Documents about the district in general (no single site)"
    body = "".join(render(k, tree[k], 0, labels) for k in sorted((k for k in tree if k not in ("_files", "_examples")),
                                                                    key=lambda k: (k.startswith("_"), k)))
    districts = [k for k in tree if k not in ("_files", "_examples") and not k.startswith("_")]
    sites = sum(len([s for s in tree[d] if s not in ("_files", "_examples") and not s.startswith("_")]) for d in districts)
    new_sites = sum(1 for s in engine.registry.sites.values() if s["status"] == "new")
    page = f"""<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>Archive structure - preview</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#f7f7f5;color:#1f2430}}
header{{background:#fff;border-bottom:1px solid #e5e7eb;padding:20px 32px}}h1{{margin:0;font-size:22px}}
main{{max-width:1100px;margin:0 auto;padding:24px 32px}}.cards{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:20px}}
.card{{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:14px 18px;min-width:150px}}.card b{{font-size:26px;display:block}}
.box{{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:16px 20px;margin-bottom:20px}}
details{{margin:3px 0 3px 18px}}summary{{cursor:pointer;padding:3px 0}}.d0>summary{{font-weight:600;font-size:15px}}
.leaf{{margin:3px 0 3px 36px}}.cnt{{color:#2457c5;font-size:12px;margin-left:6px}}.desc{{color:#6b7280;font-size:12px;margin-left:6px}}
.new{{background:#f9eeda;color:#a15c00;border-radius:4px;padding:0 6px;font-size:11px}}ul.ex{{margin:2px 0 4px 18px;color:#6b7280;font-size:12px}}
code{{background:#f0efec;padding:1px 5px;border-radius:4px}}</style></head><body>
<header><h1>Proposed archive structure (draft for review)</h1>
<div style="color:#6b7280;font-size:13px">Generated {datetime.now():%d.%m.%Y %H:%M} from the current sorted archive. Folder names and categories can be changed.</div></header>
<main><div class="cards"><div class="card"><b>{tree['_files']}</b>files sorted</div><div class="card"><b>{len(districts)}</b>districts</div>
<div class="card"><b>{sites}</b>site folders</div><div class="card"><b>{new_sites}</b>new sites to confirm</div></div>
<div class="box"><b>How the archive is organised</b><br>
<code>District</code> → <code>Village / town</code> → <code>Heritage site</code> → <code>Document type</code> (ownership, inspection reports, photos ...)<br>
<code>District</code> → <code>_District_General</code> → documents about the district as a whole<br>
<code>_Administrative</code> → <code>Category</code> → <code>person / organisation / year</code> - documents not about one site<br>
<code>_Review</code>, <code>_Unsorted</code> - waiting for a person · <code>_Duplicates</code> - extra copies (kept, not deleted)<br>
Sites marked <span class="new">new site - to confirm</span> were discovered by the system and are not yet in the official register.</div>
<div class="box">{body or 'The archive is empty - run the sorter first.'}</div></main></body></html>"""
    (out / "index.html").write_text(page, encoding="utf-8")
    lines = []
    for k in sorted((k for k in tree if k not in ("_files", "_examples")), key=lambda k: (k.startswith("_"), k)):
        text_tree(k, tree[k], "", lines)
    (out / "structure.txt").write_text("\n".join(lines), encoding="utf-8")
    return out / "index.html"
