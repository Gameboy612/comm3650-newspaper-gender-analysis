#!/usr/bin/env python3
"""Local labelling webpage.

    python -m pipeline.labelapp --port 8765 --pack corpus/work/labels

Serves a one-page labelling UI over the crops in a pack directory.
Labels are appended to labels_progress.jsonl as you go, so it is safe to stop.
Binds 0.0.0.0 so you can port-forward it.
"""
from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "corpus" / "work"

from .taxonomy import NAMES as _NAMES

FIELDS = {
    "is_ad": ["yes", "no"],
    "presence_gender": ["female", "male", "mixed", "none", "unclear"],
    "apparent_ethnicity": ['east_asian', 'south_asian', 'southeast_asian', 'black', 'white', 'latino_hispanic', 'middle_eastern', 'mixed_group', 'unclear', 'not_applicable'],
    "role": ["decorative", "product_user", "professional", "domestic",
             "celebrity", "authority", "not_applicable"],
    "role_male": ["decorative", "product_user", "professional", "domestic",
                  "celebrity", "authority", "not_applicable"],
    "product_category": _NAMES,
}

STATE: dict = {"pack": None, "items": [], "labels": {}, "ads": {}}


def load_pack(pack: Path) -> None:
    STATE["pack"] = pack
    csv_path = pack / "labels_blind.csv"
    if not csv_path.exists():
        csv_path = pack / "labels.csv"
    items = []
    with csv_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            items.append({
                "id": row["id"], "crop": row["crop"], "page": row.get("page", ""),
                "title": row.get("title", ""),
            })
    STATE["items"] = items
    prog = pack / "labels_progress.jsonl"
    labels = {}
    if prog.exists():
        for line in prog.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                labels[r["id"]] = r
    STATE["labels"] = labels

    ads_path = WORK / "page_ads.jsonl"
    ads = {}
    if ads_path.exists():
        for line in ads_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                ads[r["id"]] = r
    STATE["ads"] = ads


PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>Ad labelling</title>
<style>
:root{--ink:#17161a;--paper:#f6f1e8;--clay:#b4462a;--grey:#6b6359;}
*{box-sizing:border-box}
body{margin:0;font:15px/1.45 -apple-system,Segoe UI,Arial,sans-serif;background:var(--paper);color:var(--ink)}
header{display:flex;gap:16px;align-items:center;padding:10px 16px;background:var(--ink);color:#fff;position:sticky;top:0;z-index:5}
header b{color:#c8a24a}
#bar{flex:1;height:8px;background:#3a3733;border-radius:4px;overflow:hidden}
#bar i{display:block;height:100%;width:0;background:#c8a24a;transition:width .2s}
main{display:grid;grid-template-columns:1fr 380px;gap:16px;padding:16px;max-width:1500px;margin:auto}
#stage{background:#fff;border:1px solid #e3dcd0;border-radius:6px;padding:10px;text-align:center;min-height:60vh}
#stage img#pic{max-width:100%;max-height:52vh;object-fit:contain}
#ctxwrap{margin-top:10px;border-top:1px solid #e3dcd0;padding-top:8px}
#ctxlbl{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--clay);margin-bottom:4px}
#ctx{max-width:100%;max-height:26vh;object-fit:contain;border:1px solid #e3dcd0}
#meta{font-size:12.5px;color:var(--grey);margin-bottom:6px}
.f{margin-bottom:9px}
.f h3{margin:0 0 4px;font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--clay)}
.f h3.miss{color:#b4462a}
.f h3.miss:after{content:' — not set';font-weight:400;letter-spacing:0;text-transform:none}
#panel{max-height:calc(100vh - 90px);overflow-y:auto;padding-right:4px}
#warn{background:#f6dcd4;border:1px solid #d9a08e;color:#6d2a15;padding:6px 8px;border-radius:5px;font-size:12.5px;margin-bottom:8px}
.opts{display:flex;flex-wrap:wrap;gap:4px}
button{padding:5px 8px;font-size:13.5px}
button{font:inherit;padding:7px 11px;border:1px solid #cfc7b8;background:#fff;border-radius:5px;cursor:pointer}
button:hover{border-color:var(--ink)}
button.on{background:var(--ink);color:#fff;border-color:var(--ink)}
button.sugg{border-style:dashed;border-color:var(--clay);background:#fbf6ec}
button.on.sugg{background:var(--ink);border-style:solid}
select{font:inherit;padding:7px 9px;border:1px solid #cfc7b8;border-radius:5px;background:#fff;width:100%}
button.hdr{margin-left:auto;background:#3a3733;color:#fff;border-color:#5a544c;padding:5px 10px;font-size:12px}
#conf{font-size:12px;color:var(--clay);margin-left:8px}
button.on .k{color:#c8a24a}
.k{font-size:10.5px;color:var(--grey);margin-left:5px}
nav{display:flex;gap:8px;margin-top:10px}
nav button{flex:1}
#hint{font-size:12px;color:var(--grey);margin-top:8px}
details{margin-top:10px;background:#fff;border:1px solid #e3dcd0;border-radius:6px;padding:8px 10px;font-size:12.5px}
summary{cursor:pointer;font-weight:600;color:var(--clay)}
details ol{margin:6px 0 6px 18px;padding:0}
details li{margin:2px 0}
details .ex{color:var(--grey);font-size:12px;margin-top:6px}
</style></head><body>
<header><b>AD LABELLING</b> <span id="net" style="font-weight:normal;font-size:12px"></span><span id="pos">–</span><div id="bar"><i></i></div>
<span id="cnt"></span><button id="hintbtn" class="hdr" onclick="toggleHints()">AI hints: ON</button></header>
<main>
  <section id="stage"><div id="meta"></div><img id="pic" alt="">
    <div id="ctxwrap"><div id="ctxlbl">page context &middot; ad outlined in red</div>
      <img id="ctx" alt=""></div>
  </section>
  <aside id="panel"></aside>
</main>
<script>
const FIELDS = __FIELDS__;
const KEYS = {is_ad:['y','n'], presence_gender:['f','m','x','0','i'],
              apparent_ethnicity:['e','s','t','b','w','l','r','g','c','p'],
              role:['1','2','3','4','5','6','7'], role_male:[], product_category:[]};
let items = [], labels = {}, sugg = {}, i = 0, hints = false;
const NAMES = {role:'role — FEMALE figure', role_male:'role — MALE figure (optional)',
               presence_gender:'primary gender', apparent_ethnicity:'apparent ethnicity',
               is_ad:'is it an ad?', product_category:'product category'};
const FIELDS_ORDER = Object.keys(FIELDS).filter(k => k !== 'role_male');
const EMBEDDED = __ITEMS__;

async function boot(){
  let d = hints ? null : EMBEDDED;
  if (!d) {
    try {
      const r = await fetch('/api/items' + (hints ? '?assist=1' : ''));
      if (!r.ok) throw new Error('HTTP ' + r.status);
      d = await r.json();
    } catch (e) {
      document.getElementById('stage').innerHTML =
        '<div style="padding:26px;font:14px/1.6 monospace;color:#b4462a">' +
        '<b>Could not load the pack.</b><br>' + e +
        '<br><br>Reload the page; if it persists the /api/items request is being blocked.' +
        '</div>';
      return;
    }
  }
  items = d.items || []; labels = d.labels || {}; sugg = d.suggestions || {};
  i = Math.max(0, items.findIndex(x => !labels[x.id]));
  if (i < 0) i = 0;
  render();
  ping();
}
async function ping(){
  const el = document.getElementById('net'); if (!el) return;
  try {
    const r = await fetch('/api/ping', {cache:'no-store'});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const d = await r.json();
    el.textContent = '· connected, ' + d.items + ' items';
    el.style.color = '#4a7c59';
  } catch (e) {
    el.textContent = '· OFFLINE — labels will NOT save (' + e.message + ')';
    el.style.color = '#b4462a';
  }
}
function cur(){ return items[i]; }
function toggleHints(){
  hints = !hints;
  document.getElementById('hintbtn').textContent = 'AI hints: ' + (hints ? 'ON' : 'OFF');
  boot();
}
function render(){
  if(!items.length){ document.getElementById('stage').textContent='No items in pack'; return; }
  const it = cur();
  const adv = (sugg[it.id] && sugg[it.id].advertiser) || (labels[it.id] || {}).advertiser || '';
  document.getElementById('meta').innerHTML = it.title + ' · page ' + it.page + ' · ' + it.id
      + (adv ? ' &nbsp;·&nbsp; <b>advertiser: ' + adv + '</b>' : '');
  const picEl = document.getElementById('pic');
  picEl.onerror = () => {
    picEl.alt = '';
    document.getElementById('stage').insertAdjacentHTML('beforeend',
      '<div style="padding:20px;font:13px monospace;color:#b4462a">' +
      'image failed to load: /crop/' + it.id + '</div>');
  };
  picEl.src = '/crop/' + encodeURIComponent(it.id);
  document.getElementById('ctx').src = '/page/' + encodeURIComponent(it.id);
  document.getElementById('pos').textContent = '#' + (i+1);
  const done = Object.keys(labels).length;
  document.getElementById('cnt').textContent = done + '/' + items.length + ' labelled';
  document.querySelector('#bar i').style.width = (done/items.length*100) + '%';
  const lab = labels[it.id] || {};
  const missing = FIELDS_ORDER.filter(k => !lab[k]);
  let html = '';
  if (missing.length) {
    html += '<div id="warn">' + missing.map(k => NAMES[k] || k).join(' · ') +
            ' still empty &nbsp;·&nbsp; <b>j</b> jumps to the next unfinished ad</div>';
  }
  for (const f of Object.keys(FIELDS)){
    html += '<div class="f"><h3 class="' + (lab[f] ? '' : (FIELDS_ORDER.includes(f) ? 'miss' : '')) + '">' + (NAMES[f] || f.replace(/_/g,' ')) + '</h3>';
    if (f === 'product_category') {
      const cur = lab[f] || '';
      const sgv = (sugg[it.id] && sugg[it.id][f]) || '';
      html += '<select id="catsel"><option value="">— pick —</option>';
      FIELDS[f].forEach(v => {
        const mark = (sgv === v ? ' ← AI' : '');
        html += '<option value="' + v + '"' + (cur === v ? ' selected' : '') + '>' + v + mark + '</option>';
      });
      html += '</select>';
      html += '</div>';
      continue;
    }
    html += '<div class="opts">';
    FIELDS[f].forEach((v,n) => {
      const on = lab[f] === v ? ' on' : '';
      const sg = (sugg[it.id] && sugg[it.id][f] === v) ? ' sugg' : '';
      const k = KEYS[f][n] ? '<span class="k">' + KEYS[f][n] + '</span>' : '';
      html += '<button data-f="' + f + '" data-v="' + v + '" class="' + on + sg + '">' + v + k + '</button>';
    });
    html += '</div></div>';
  }
  const cf = sugg[it.id] && sugg[it.id].confidence;
  html += '<div id="conf">' + (cf ? ('AI confidence: ' + cf + ' &nbsp;·&nbsp; press <b>a</b> to accept all suggestions') : 'no suggestion for this item') + '</div>';
  html += '<nav><button onclick="acceptAll()">accept all (a)</button></nav>';
  html += '<details><summary>role: which rule applies?</summary>' +
    '<ol>' +
    '<li>no person → <b>not_applicable</b></li>' +
    '<li>named / famous → <b>celebrity</b></li>' +
    '<li>doing a job (uniform, workstation, tools) → <b>professional</b></li>' +
    '<li>housework, cooking, cleaning, childcare → <b>domestic</b></li>' +
    '<li>physically using it — hands on product, applying, drinking, ' +
      'operating, or wearing the advertised garment as the subject → <b>product_user</b></li>' +
    '<li>speaking about it without using it (testimonial, verdict) → <b>authority</b></li>' +
    '<li>anything else → <b>decorative</b></li>' +
    '</ol>' +
    '<div class="ex"><b>Decorative markers:</b> gazes at you, posed, no task, cropped to ' +
    'body, never touches the product, could be swapped for anyone else.<br>' +
    '<b>Hard cases:</b> standing still beside a car in clothes → decorative; posing so the ' +
    'garment&rsquo;s fit or movement shows → product_user. Holding a bottle but not drinking → ' +
    'product_user only if framed as the moment of use. Swatch on skin → product_user. ' +
    'Party scene, product untouched → decorative. Before/after → product_user.</div>' +
    '</details>';
  html += '<nav><button onclick="go(-1)">← prev (k)</button><button onclick="go(1)">next → (space)</button>' +
          '<button onclick="nextIncomplete()">unfinished (j)</button></nav>';
  html += '<div id="hint"><a id="fullpg" target="_blank" href="#">open full page</a> &nbsp;·&nbsp; Keys: y/n · f/m/x/0/i · e s t b w l r g c p · 1–7 · a=accept AI · j=next unfinished · space=next · k=back · u undo</div>';
  document.getElementById('panel').innerHTML = html;
  document.getElementById('fullpg').href = '/page/' + encodeURIComponent(it.id);
  document.querySelectorAll('#panel button[data-f]').forEach(b =>
    b.onclick = () => setField(b.dataset.f, b.dataset.v));
  const sel = document.getElementById('catsel');
  if (sel) sel.onchange = () => { if (sel.value) setField('product_category', sel.value); };
}
function setField(f, v){
  const it = cur();
  const lab = labels[it.id] || {id: it.id};
  lab[f] = v; lab.updated = new Date().toISOString();
  if (hints && sugg[it.id] && sugg[it.id][f] === v) lab.assisted = true;
  labels[it.id] = lab;
  save(lab); render();
  if (FIELDS.is_ad && f === 'is_ad' && v === 'no') { /* still ask the rest */ }
  const done = FIELDS_ORDER.every(k => lab && lab[k]);
  if (done) setTimeout(() => go(1), 220);
}
let t = null;
function save(lab){
  clearTimeout(t);
  t = setTimeout(async () => {
    await fetch('/api/label', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(lab)});
  }, 120);
}
function acceptAll(){
  const it = cur(); const sg = sugg[it.id];
  if (!sg) { go(1); return; }
  const lab = labels[it.id] || {id: it.id};
  for (const f of Object.keys(FIELDS)) { if (sg[f]) lab[f] = sg[f]; }
  lab.assisted = true; lab.updated = new Date().toISOString();
  labels[it.id] = lab; save(lab); go(1);
}
function nextIncomplete(){
  const n = items.length;
  for (let step = 1; step <= n; step++) {
    const idx = (i + step) % n;
    const l = labels[items[idx].id] || {};
    if (FIELDS_ORDER.some(k => !l[k])) { i = idx; render(); return; }
  }
  alert('all items complete');
}
function go(d){ i = Math.min(items.length-1, Math.max(0, i+d)); render(); }
function undo(){
  const it = cur(); delete labels[it.id];
  fetch('/api/unlabel', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({id: it.id})}).then(render);
}
document.addEventListener('keydown', e => {
  if (e.metaKey || e.ctrlKey) return;
  const k = e.key.toLowerCase();
  if (k === ' ') { e.preventDefault(); go(1); return; }
  if (k === 'k') { go(-1); return; }
  if (k === 'u') { undo(); return; }
  if (k === 'a') { acceptAll(); return; }
  if (k === 'j') { nextIncomplete(); return; }
  for (const f of Object.keys(KEYS)){
    const n = KEYS[f].indexOf(k);
    if (n >= 0 && FIELDS[f][n]) { setField(f, FIELDS[f][n]); return; }
  }
});
boot();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body: bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode())

    def _items_payload(self, assist: bool) -> dict:
        sugg = {}
        if assist:
            for it in STATE["items"]:
                ad = STATE["ads"].get(it["id"])
                if not ad:
                    continue
                sugg[it["id"]] = {
                    "is_ad": "yes" if ad.get("page_type") in ("ad_page", "mixed") else "no",
                    "presence_gender": ad.get("presence_gender"),
                    "apparent_ethnicity": ad.get("apparent_ethnicity"),
                    "advertiser": ad.get("advertiser"),
                    "role": ad.get("role"),
                    "role_male": ad.get("role_male"),
                    "product_category": ad.get("product_category"),
                    "confidence": ad.get("confidence"),
                }
        return {"items": STATE["items"], "labels": STATE["labels"],
                "suggestions": sugg}

    def do_GET(self):
        p = urlparse(self.path).path
        if p in ("/", "/index.html"):
            payload = self._items_payload(False)
            html = (PAGE.replace("__FIELDS__", json.dumps(FIELDS))
                        .replace("__ITEMS__", json.dumps(payload).replace("</", "<\\/")))
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if p == "/api/ping":
            return self._json({"ok": True, "items": len(STATE["items"]),
                               "pack": str(STATE["pack"])})
        if p == "/api/items":
            q = parse_qs(urlparse(self.path).query)
            assist = q.get("assist", ["0"])[0] == "1"
            return self._json(self._items_payload(assist))
        if False:
            assist = False
            sugg = {}
            if assist:
                for it in STATE["items"]:
                    ad = STATE["ads"].get(it["id"])
                    if not ad:
                        continue
                    sugg[it["id"]] = {
                        "is_ad": "yes" if ad.get("page_type") in ("ad_page", "mixed") else "no",
                        "presence_gender": ad.get("presence_gender"),
                        "apparent_ethnicity": ad.get("apparent_ethnicity"),
                        "advertiser": ad.get("advertiser"),
                        "role": ad.get("role"),
                        "role_male": ad.get("role_male"),
                        "product_category": ad.get("product_category"),
                        "confidence": ad.get("confidence"),
                    }
            return self._json({"items": STATE["items"], "labels": STATE["labels"],
                               "suggestions": sugg})
        if p.startswith("/crop/"):
            iid = unquote(p[len("/crop/"):])
            item = next((x for x in STATE["items"] if x["id"] == iid), None)
            if not item:
                return self._json({"error": "no such item"}, 404)
            f = WORK / item["crop"]
            if not f.exists():
                return self._json({"error": "crop missing"}, 404)
            ctype = mimetypes.guess_type(f.name)[0] or "image/jpeg"
            return self._send(200, f.read_bytes(), ctype)
        if p.startswith("/page/"):
            iid = unquote(p[len("/page/"):])
            try:
                data = self._page_context(iid)
            except Exception as e:
                return self._json({"error": str(e)}, 404)
            return self._send(200, data, "image/jpeg")

        if p == "/api/export.csv":
            rows = list(STATE["labels"].values())
            header = ["id", *FIELDS.keys(), "updated"]
            out = ",".join(header) + "\n"
            for r in rows:
                out += ",".join([r.get("id", "")] + [r.get(k, "") for k in FIELDS]
                                + [r.get("updated", "")]) + "\n"
            return self._send(200, out.encode(), "text/csv; charset=utf-8")
        return self._json({"error": "not found"}, 404)

    def _page_context(self, iid: str) -> bytes:
        """Full page with the ad outlined, cached on disk."""
        cache = STATE["pack"] / "pages" / f"{iid}.jpg"
        if cache.exists():
            return cache.read_bytes()
        ad = STATE["ads"].get(iid)
        if not ad:
            raise RuntimeError("no ad record for " + iid)
        from PIL import Image, ImageDraw
        from .pagecode import render_page
        pdf = ROOT / "corpus" / "raw" / ad["file"]
        jpg = render_page(pdf, ad["page"], dpi=100)
        img = Image.open(jpg).convert("RGB")
        W, H = img.size
        b = ad.get("bbox") or [0, 0, 1000, 1000]
        box = [int(b[0] / 1000 * W), int(b[1] / 1000 * H),
               int(b[2] / 1000 * W), int(b[3] / 1000 * H)]
        d = ImageDraw.Draw(img)
        d.rectangle(box, outline=(180, 60, 42), width=max(3, W // 200))
        cache.parent.mkdir(parents=True, exist_ok=True)
        img.save(cache, "JPEG", quality=82, optimize=True)
        return cache.read_bytes()

    def do_POST(self):
        p = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)

        if p == "/api/label":
            iid = body.get("id")
            if not iid:
                return self._json({"error": "id required"}, 400)
            body["updated"] = datetime.now(timezone.utc).isoformat()
            STATE["labels"][iid] = body
            prog = STATE["pack"] / "labels_progress.jsonl"
            with prog.open("a", encoding="utf-8") as f:
                f.write(json.dumps(body, ensure_ascii=False) + "\n")
            return self._json({"ok": True, "labelled": len(STATE["labels"])})

        if p == "/api/unlabel":
            iid = body.get("id")
            STATE["labels"].pop(iid, None)
            prog = STATE["pack"] / "labels_progress.jsonl"
            if prog.exists():
                keep = [l for l in prog.read_text(encoding="utf-8").splitlines()
                        if l.strip() and json.loads(l).get("id") != iid]
                prog.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--pack", default=str(WORK / "labels"))
    a = ap.parse_args()
    load_pack(Path(a.pack))
    print(f"items: {len(STATE['items'])}  already labelled: {len(STATE['labels'])}")
    print(f"serving on http://{a.host}:{a.port}/  (port-forward this)")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
