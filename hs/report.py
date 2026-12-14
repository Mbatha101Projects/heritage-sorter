"""report.json (the data contract for the UI team) + a self-contained dashboard.html.
Field names from v1 are kept unchanged; v2 only ADDS fields."""
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

STATUS_LABELS = {"filed": "Filed automatically", "reviewed": "Filed by a person", "review": "Needs review",
                 "unsorted": "Unsorted", "duplicate": "Duplicate", "skipped": "Skipped (system file)"}


def _method(row):
    r = (row["reason"] or "").lower()
    if "registration number" in r:
        return "registration_number"
    if "folder" in r and "file" not in r:
        return "folder_name"
    if row["ai_used"]:
        return "ai"
    if row["read_method"] in ("pdf_ocr", "image_ocr"):
        return "ocr_text"
    if row["read_method"] not in (None, "", "file_name"):
        return "file_text"
    return "file_name"


def build_report(engine, limit=None):
    db, reg, root = engine.db, engine.registry, engine.cfg.archive
    rows = db.q("SELECT * FROM files ORDER BY id DESC" + (f" LIMIT {int(limit)}" if limit else ""))
    records, counts = [], Counter()
    for r in rows:
        status = r["status"]
        if status == "filed" and r["human"]:
            status = "reviewed"
        counts[status] += 1
        if status == "skipped":
            continue
        site = reg.get(r["site_id"]) if r["site_id"] else None
        second = reg.get(r["second_site"]) if r["second_site"] else None
        dest = Path(r["dest_path"]) if r["dest_path"] else None
        try:
            location = str(dest.parent.relative_to(root)).replace("\\", "/") if dest else ""
        except ValueError:
            location = str(dest.parent) if dest else ""
        dup_name = ""
        if r["duplicate_of"]:
            o = db.one("SELECT file_name FROM files WHERE id=?", (r["duplicate_of"],))
            dup_name = o["file_name"] if o else ""
        extra = json.loads(r["site_ids"] or "[]")
        records.append({
            # ---- v1 fields (unchanged) ----
            "id": r["id"], "time": r["time"], "file_name": r["file_name"], "status": status,
            "status_label": STATUS_LABELS.get(status, status),
            "site_id": r["site_id"] or "", "site_name": (site or {}).get("name", "") or "",
            "site_score": r["score"] if status not in ("duplicate",) else None,
            "second_site_id": r["second_site"] or "", "second_score": r["second_score"],
            "doc_type": r["doc_type"] or "", "location": location, "reason": r["reason"] or "",
            "read_method": _method(r), "duplicate_of": dup_name, "human_confirmed": bool(r["human"]),
            # ---- v2 additions ----
            "kind": r["kind"] or "", "district": r["district"] or "",
            "admin_category": r["admin_category"] or "", "person": r["person"] or "",
            "organisation": r["organisation"] or "", "year": r["year"] or "",
            "second_site_name": (second or {}).get("name", "") or "",
            "other_sites": [(reg.get(s) or {}).get("name", s) for s in extra],
            "new_site": bool(r["new_site"]), "site_status": (site or {}).get("status", ""),
            "ai_used": bool(r["ai_used"]), "summary": r["summary"] or "",
            "original_path": r["source_rel"] or "", "photo_set": r["group_name"] or "",
            "similar_to": r["similar_to"],
            "file_path": str(dest) if dest else "",       # v2.1: full path of the sorted file (open / show in folder)
        })
    total = sum(v for k, v in counts.items() if k != "skipped")
    filed = [x for x in records if x["status"] in ("filed", "reviewed")]
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "archive_root": str(root),
        "paused": (engine.cfg.database.parent / "PAUSE").exists(),   # v2.1: sorting is paused
        "summary": {
            "total_files": total, "filed": counts["filed"], "reviewed": counts["reviewed"],
            "needs_review": counts["review"], "unsorted": counts["unsorted"], "duplicates": counts["duplicate"],
            "skipped_system_files": counts["skipped"],
            "auto_file_rate": round(counts["filed"] / total, 3) if total else 0,
            "sites_with_documents": len({x["site_id"] for x in filed if x["site_id"]}),
            "new_sites_to_confirm": sum(1 for s in reg.sites.values() if s["status"] == "new"),
            "administrative": sum(1 for x in filed if x["kind"] == "admin"),
            "district_general": sum(1 for x in filed if x["kind"] == "district"),
            "ai_used": sum(1 for x in records if x["ai_used"]),
        },
        "per_district": [{"district": k, "documents": v} for k, v in
                         Counter(x["district"] or "(unknown)" for x in filed if x["kind"] in ("site", "district")).most_common()],
        "per_site": [{"site_name": k, "documents": v} for k, v in
                     Counter(x["site_name"] for x in filed if x["site_name"]).most_common()],
        "per_type": [{"doc_type": k, "documents": v} for k, v in
                     Counter(x["doc_type"] for x in filed if x["kind"] in ("site", "district")).most_common()],
        "per_admin_category": [{"admin_category": k, "documents": v} for k, v in
                               Counter(x["admin_category"] for x in filed if x["kind"] == "admin").most_common()],
        "records": records,
    }


def write_outputs(engine, live=False):
    report = build_report(engine)
    out = engine.cfg.database.parent
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    page = DASHBOARD.replace("__DATA__", json.dumps(report, ensure_ascii=False).replace("</", "<\\/"))
    page = page.replace("__REFRESH__", "")   # the page now reloads itself (see the script), whatever wrote it
    (out / "dashboard.html").write_text(page, encoding="utf-8")
    # the open dashboard re-reads THIS small file every few seconds (no page reload: search, filter, scroll stay)
    data_js = "window.HS_DATA=" + json.dumps(report, ensure_ascii=False).replace("</", "<\\/") + ";"
    tmp = out / "dashboard_data.js.tmp"
    tmp.write_text(data_js, encoding="utf-8")
    os.replace(tmp, out / "dashboard_data.js")
    return report["summary"]


DASHBOARD = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">__REFRESH__
<title>Heritage Sorter - Dashboard</title>
<style>
:root{--ink:#1f2430;--muted:#6b7280;--line:#e5e7eb;--bg:#f7f7f5;--card:#fff;--green:#1f8a4c;--greenbg:#e5f4e4;
--amber:#a15c00;--amberbg:#f9eeda;--red:#b42318;--redbg:#fbebeb;--grey:#4b5563;--greybg:#f0efec;--blue:#2457c5;--bluebg:#e7f1fb}
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:var(--card);border-bottom:1px solid var(--line);padding:18px 28px;display:flex;justify-content:space-between;align-items:center}
h1{font-size:20px;margin:0}.sub{color:var(--muted);font-size:13px}main{padding:24px 28px;max-width:1280px;margin:0 auto}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:20px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}.stat .n{font-size:30px;font-weight:700}
.stat .l{color:var(--muted);font-size:13px}.b{border-top:4px solid var(--blue)}.g{border-top:4px solid var(--green)}
.a{border-top:4px solid var(--amber)}.r{border-top:4px solid var(--red)}.d{border-top:4px solid var(--grey)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:20px}
.panel h2{font-size:15px;margin:0 0 12px}.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.controls button{border:1px solid var(--line);background:#fff;border-radius:999px;padding:6px 12px;cursor:pointer;font-size:13px}
.controls button.on{background:var(--ink);color:#fff}.controls input{flex:1;min-width:200px;border:1px solid var(--line);border-radius:8px;padding:7px 10px}
.wrap{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px}th{text-align:left;color:var(--muted);border-bottom:1px solid var(--line);padding:8px}
td{border-bottom:1px solid var(--line);padding:8px;vertical-align:top}td.file{min-width:200px}td.where{max-width:360px}
.badge{display:inline-block;border-radius:999px;padding:3px 9px;font-size:12px;font-weight:600;white-space:nowrap}
.filed{background:var(--greenbg);color:var(--green)}.reviewed{background:var(--bluebg);color:var(--blue)}
.review{background:var(--amberbg);color:var(--amber)}.unsorted{background:var(--redbg);color:var(--red)}.duplicate{background:var(--greybg);color:var(--grey)}
.why{color:var(--muted);font-size:12px;overflow-wrap:anywhere}.loc{font-family:Consolas,monospace;font-size:12px;overflow-wrap:anywhere}
.tag{display:inline-block;background:var(--amberbg);color:var(--amber);border-radius:4px;padding:0 5px;font-size:11px;margin-left:4px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:20px}@media(max-width:900px){.cols{grid-template-columns:1fr}}
.bar{height:10px;background:var(--bluebg);border-radius:5px;overflow:hidden;min-width:80px}.bar span{display:block;height:100%;background:var(--blue)}
</style></head><body>
<header><div><h1>Heritage Sorter</h1><div class="sub">Automatic sorting of heritage site documents</div></div><div class="sub"><span id="upd"></span>
<label style="margin-left:12px;cursor:pointer"><input type="checkbox" id="auto" checked> Auto-refresh</label></div></header>
<main><div class="stats" id="stats"></div>
<div class="panel"><h2>Latest files</h2><div class="controls" id="filters"></div>
<div class="wrap"><table><thead><tr><th>Result</th><th>File</th><th>Placed in</th><th>Why</th><th>Score</th></tr></thead><tbody id="rows"></tbody></table></div></div>
<div class="cols"><div class="panel"><h2>Documents per district</h2><table id="dist"></table></div>
<div class="panel"><h2>Administrative documents</h2><table id="adm"></table></div></div></main>
<script>
let D=__DATA__,S=D.summary;const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function stats(){document.getElementById("stats").innerHTML=[["b",S.total_files,"Files processed"],["g",S.filed+S.reviewed,"Filed"],
["a",S.needs_review,"Need review"],["r",S.unsorted,"Unsorted"],["d",S.duplicates,"Duplicates"],
["b",S.sites_with_documents,"Sites with documents"],["a",S.new_sites_to_confirm,"New sites to confirm"]]
.map(([c,n,l])=>`<div class="stat ${c}"><div class="n">${n}</div><div class="l">${l}</div></div>`).join("")}
stats();
const F=[["all","All"],["filed","Filed"],["reviewed","By a person"],["review","Needs review"],["unsorted","Unsorted"],["duplicate","Duplicates"]];
let cur="all",q="";const f=document.getElementById("filters");
f.innerHTML=F.map(([k,l])=>`<button data-k="${k}" class="${k==cur?"on":""}">${l}</button>`).join("")+`<input id="q" placeholder="Search file, site, district...">`;
document.getElementById("q").value=q;
f.onclick=e=>{if(e.target.dataset.k){cur=e.target.dataset.k;f.querySelectorAll("button").forEach(b=>b.classList.toggle("on",b.dataset.k==cur));draw()}};
document.getElementById("q").oninput=e=>{q=e.target.value.toLowerCase();draw()};
function draw(){const rows=D.records.filter(r=>(cur=="all"||r.status==cur)&&(!q||(r.file_name+" "+r.site_name+" "+r.district+" "+r.original_path).toLowerCase().includes(q))).slice(0,500);
document.getElementById("rows").innerHTML=rows.map(r=>{const sc=r.site_score==null?"–":Math.round(r.site_score*100)+"%";
const why=r.status=="duplicate"?"Copy of "+esc(r.duplicate_of):esc(r.reason);const nw=r.site_status=="new"?'<span class="tag">new site</span>':"";
return `<tr><td><span class="badge ${r.status}">${esc(r.status_label)}</span></td><td class="file">${esc(r.file_name)}<div class="why">from ${esc(r.original_path)}</div></td>
<td class="where"><div class="loc">${esc(r.location)}</div>${nw}</td><td class="why">${why}${r.ai_used?" · AI":""}</td><td>${sc}</td></tr>`}).join("")||`<tr><td colspan=5 class="why">No files</td></tr>`}
draw();
function bars(id,list,key){const m=Math.max(1,...list.map(x=>x.documents));document.getElementById(id).innerHTML=list.map(x=>
`<tr><td>${esc(x[key])}</td><td><div class="bar"><span style="width:${x.documents/m*100}%"></span></div></td><td>${x.documents}</td></tr>`).join("")||"<tr><td class='why'>None yet</td></tr>"}
function allbars(){bars("dist",D.per_district,"district");bars("adm",D.per_admin_category,"admin_category")}
allbars();
// live updates: every 5 s re-read dashboard_data.js (written next to this page) and redraw IN PLACE -
// your filter, search text and scroll position stay. Paused while you are selecting text.
const A=document.getElementById("auto");try{A.checked=localStorage.getItem("hs_auto")!=="off"}catch(e){}
A.onchange=()=>{try{localStorage.setItem("hs_auto",A.checked?"on":"off")}catch(e){}};
function stamp(){const ago=Math.round((Date.now()-new Date(D.generated_at))/1000);
document.getElementById("upd").textContent="Updated "+D.generated_at.slice(11)+(ago<3600?` (${ago<60?ago+" s":Math.round(ago/60)+" min"} ago)`:"")+(D.paused?"  ·  ⏸ PAUSED":"")}
stamp();setInterval(stamp,1000);
function pull(){if(!A.checked||String(window.getSelection())!=="")return;
const old=document.getElementById("hsdata");if(old)old.remove();
const sc=document.createElement("script");sc.id="hsdata";sc.src="dashboard_data.js?t="+Date.now();
sc.onload=()=>{const N=window.HS_DATA;if(N&&N.generated_at!==D.generated_at){D=N;S=D.summary;stats();draw();allbars();stamp()}};
document.body.appendChild(sc)}
setInterval(pull,5000);
</script></body></html>"""
