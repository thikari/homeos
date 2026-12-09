#!/usr/bin/env python3
"""Minimaler Webserver für die Energie-Tafel.
Liefert www/ nur unter dem geheimen Pfad /<TAFEL_TOKEN>/ aus, alles andere 404. Keine Caches, damit data.json immer frisch ist."""
import os, sys, re, http.server, posixpath, json, urllib.parse, importlib.util, threading, hmac, hashlib, time

TOKEN = os.environ.get("TAFEL_TOKEN", "").strip("/")
PORT = int(os.environ.get("TAFEL_PORT", "8787"))
ROOT = os.path.abspath(os.environ.get("TAFEL_ROOT", "."))
if not TOKEN:
    sys.exit("TAFEL_TOKEN fehlt")
PIN = os.environ.get("TAFEL_PIN", "").strip()                 # Passwort für die Anmeldeseite; leer = nur der geheime Pfad
COOKIE_SECRET = hashlib.sha256((TOKEN + "|" + PIN).encode()).hexdigest()   # Cookie-Wert; ändert sich mit PIN oder Token
COOKIE_AGE = 365 * 24 * 3600
HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("einkauf", os.path.join(HERE, "einkauf.py")); EINKAUF = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(EINKAUF)
_ll = importlib.util.spec_from_file_location("llm", os.path.join(HERE, "llm.py")); LLM = importlib.util.module_from_spec(_ll); _ll.loader.exec_module(LLM)
_hh = importlib.util.spec_from_file_location("haushalt", os.path.join(HERE, "haushalt.py")); HAUSHALT = importlib.util.module_from_spec(_hh); _hh.loader.exec_module(HAUSHALT)
_es = importlib.util.spec_from_file_location("essen", os.path.join(HERE, "essen.py")); ESSEN = importlib.util.module_from_spec(_es); _es.loader.exec_module(ESSEN)
_fa = importlib.util.spec_from_file_location("familie", os.path.join(HERE, "familie.py")); FAMILIE = importlib.util.module_from_spec(_fa); _fa.loader.exec_module(FAMILIE)
_dk = importlib.util.spec_from_file_location("dokumente", os.path.join(HERE, "dokumente.py")); DOK = importlib.util.module_from_spec(_dk); _dk.loader.exec_module(DOK)
_ls = importlib.util.spec_from_file_location("listen", os.path.join(HERE, "listen.py")); LISTEN = importlib.util.module_from_spec(_ls); _ls.loader.exec_module(LISTEN)
_wp = importlib.util.spec_from_file_location("webpush", os.path.join(HERE, "webpush.py")); WEBPUSH = importlib.util.module_from_spec(_wp); _wp.loader.exec_module(WEBPUSH)
LOCK = threading.Lock()

PHONE_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default"><meta name="apple-mobile-web-app-title" content="Einkauf"><title>homeOS · Einkauf</title>
<link rel="icon" type="image/svg+xml" href="../icon.svg"><link rel="apple-touch-icon" href="../icon-180.png"><link rel="manifest" href="../manifest.webmanifest">
<style>
:root{--fg:#0f2a4a;--muted:#5f7691;--line:#d9e3ee;--soft:#edf3f9;--good:#16a35a;--bad:#2a6fdb}
body{margin:0;font-family:-apple-system,"Manrope",system-ui,sans-serif;color:var(--fg);background:#fff;padding:env(safe-area-inset-top) 16px 24px}
h1{font-size:1.1rem;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:1.2rem 0 .8rem}
form{display:flex;gap:.5rem;margin-bottom:1rem}
input{flex:1;font:inherit;font-size:1.1rem;padding:.75rem .9rem;border:1.5px solid var(--line);border-radius:12px;min-width:0}
ul{list-style:none;margin:0;padding:0}
li{position:relative;overflow:hidden;padding:0;border-bottom:1px solid var(--line);font-size:1.15rem;font-weight:600}
li .row2{display:flex;align-items:center;gap:.8rem;padding:.8rem 0;background:#fff;position:relative}
li .sw{position:absolute;inset:0;display:flex;justify-content:space-between;align-items:center;font-size:.8rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#fff;padding:0 .9rem}
li .sw .sl{background:var(--muted)} li .sw .sr{background:var(--good)} li .sw span{padding:.4rem .7rem;border-radius:999px;opacity:0;transition:opacity .15s}
li.swl .sl, li.swr .sr{opacity:1}
li .kauft{font-size:.72rem;font-weight:700;letter-spacing:.04em;padding:.2rem .55rem;border-radius:999px;background:var(--good);color:#fff;margin-left:auto}
li .kauft + .von{margin-left:.4rem}
li.mine:not(.me) .row2{opacity:.55}
.filter{display:flex;gap:.4rem;margin:0 0 .4rem}.filter button{font:inherit;font-weight:700;font-size:.85rem;padding:.4rem .9rem;border-radius:999px;border:1.5px solid var(--line);background:#fff;color:var(--muted)}.filter button.on{background:var(--fg);border-color:var(--fg);color:#fff}
li i{width:1.3rem;height:1.3rem;border:2px solid var(--line);border-radius:6px;flex:none;position:relative}
li i::after{content:"";position:absolute;inset:-.6rem}
li small{display:block;font-size:.8rem;font-weight:500;color:var(--muted)}
li small b{color:var(--good)}
li.done .row2{opacity:.35;text-decoration:line-through}
li.kat{display:flex;align-items:center;font-size:.72rem;letter-spacing:.12em;text-transform:uppercase;color:var(--bad);font-weight:700;border:0;padding:1.1rem 0 .2rem;justify-content:space-between;overflow:visible}
li.kat .claim{font:inherit;font-size:.7rem;letter-spacing:.06em;padding:.3rem .7rem;border-radius:999px;border:1.5px solid var(--line);background:#fff;color:var(--muted)}
li.kat .claim.on{background:var(--good);border-color:var(--good);color:#fff}
li .von{margin-left:auto;font-size:.75rem;width:1.5rem;height:1.5rem;border-radius:50%;background:var(--soft);color:var(--muted);display:grid;place-items:center;flex:none}
.leer{color:var(--muted);font-weight:500}
.hint{color:var(--muted);font-size:.85rem;margin-top:1.2rem;line-height:1.5}
.row{display:flex;justify-content:space-between;align-items:center}
.row a{color:var(--bad);font-size:.9rem;text-decoration:none}
</style></head><body>
<div class="row"><h1>Einkaufsliste</h1><a href="#" id="clear">leeren</a></div>
<div id="ek"></div>
<div id="filter" class="filter" hidden><button data-f="alle" class="on">Alle</button><button data-f="meine">Meine</button></div>
<ul id="l"><li class="leer">Lade …</li></ul>
<p class="hint">Nach rechts wischen = ich kaufe das · nach links oder Kästchen = erledigt. Tippen · Sprechen · Foto · Barcode – alles landet auf der Liste, die auch auf der Tafel steht.</p>
<script src="../einkauf.js"></script>
<script>
const base = location.pathname.replace(/\/einkauf\/?$/, "");
async function load(){ const r = await fetch(base + "/einkauf.json", {cache:"no-store"}); const j = await r.json(); render(j); }
const KAT = [["vorrat","Vorrat · Discounter"],["frisch","Frisch · Markt / Supermarkt"],["drogerie","Drogerie & Haushalt"]];
let FILTER = "alle";
function render(j){ LAST = j; if (j.personen) window.EINKAUF_PERSONEN = j.personen; if (window.einkaufClaimState) einkaufClaimState(j); if (window.einkaufVorschlaege) einkaufVorschlaege(j); const ul = document.getElementById("l"); ul.innerHTML = "";
  const me = wer(); const f = document.getElementById("filter"); f.hidden = !me; f.querySelectorAll("button").forEach(b => b.classList.toggle("on", b.dataset.f === FILTER)); f.querySelector('[data-f="meine"]').textContent = (me||"Meine") + " (" + j.items.filter(i => i.wer_kauft === me).length + ")";
  const items = FILTER === "meine" && me ? j.items.filter(i => i.wer_kauft === me) : j.items;
  if(!items.length){ ul.innerHTML = '<li class="leer">' + (FILTER === "meine" ? "Nichts übernommen – nach rechts wischen, um Artikel zu nehmen." : "Noch nichts auf der Liste") + '</li>'; return; }
  for(const [k,label] of KAT){ const its = items.filter(it => (it.kat||"vorrat") === k); if(!its.length) continue;
    const ue = (j.uebernahme||{})[k]; const h = document.createElement("li"); h.className = "kat"; h.innerHTML = `<span>${label}</span><button class="claim ${ue?"on":""}">${ue ? ue.wer + " kauft" : "alle nehmen"}</button>`; h.querySelector("button").onclick = (e) => { e.stopPropagation(); claim(k); }; ul.appendChild(h);
    for(const it of its){ const best = (it.offers||[]).filter(o=>!o.soon)[0]; const li = document.createElement("li"); li.className = it.wer_kauft ? "mine" + (it.wer_kauft === me ? " me" : "") : "";
      li.innerHTML = `<div class="sw"><span class="sl">✓ erledigt</span><span class="sr">${me ? me + " kauft" : "nehmen"}</span></div><div class="row2"><i></i><span>${it.name}${it.q?` <small style="display:inline;opacity:.7">${it.q}</small>`:""}${best?`<small><b>${best.store}</b> ${best.price.toLocaleString("de-DE",{minimumFractionDigits:2})} €</small>`:""}</span>${it.wer_kauft ? `<b class="kauft">${it.wer_kauft}</b>` : ""}${it.by && it.by !== "Handy" && it.by !== "Tafel" ? `<b class="von">${it.by[0]}</b>` : ""}</div>`;
      li.querySelector("i").onclick = async () => { li.classList.add("done"); await send("x " + it.name); };
      swipe(li, async () => { li.classList.add("done"); await send("x " + it.name); }, async () => { if(!me){ alert("Erst oben auf deinen Namen tippen."); return; } await nehmen(it.name); });
      ul.appendChild(li); } } }
function swipe(li, left, right){ let x0=null, dx=0; const row = li.querySelector(".row2");
  li.addEventListener("touchstart", e => { x0 = e.touches[0].clientX; dx = 0; row.style.transition = "none"; }, {passive:true});
  li.addEventListener("touchmove", e => { if(x0===null) return; dx = e.touches[0].clientX - x0; if (Math.abs(dx) > 8) row.style.transform = `translateX(${Math.max(-110, Math.min(110, dx))}px)`; li.classList.toggle("swl", dx < -30); li.classList.toggle("swr", dx > 30); }, {passive:true});
  li.addEventListener("touchend", () => { row.style.transition = "transform .18s"; row.style.transform = ""; const d = dx; x0 = null; li.classList.remove("swl","swr"); if (d < -70) left(); else if (d > 70) right(); });
}
async function nehmen(name){ const r = await fetch(base + "/einkauf/nehmen", {method:"POST", headers:{"Content-Type":"application/x-www-form-urlencoded"}, body:"name="+encodeURIComponent(name)+"&wer="+encodeURIComponent(wer())}); if(r.ok) render(await r.json()); }
function wer(){ try { return localStorage.getItem("ek-wer") || ""; } catch(e){ return ""; } }
async function send(text){ const r = await fetch(base + "/einkauf/add", {method:"POST", headers:{"Content-Type":"application/x-www-form-urlencoded"}, body:"text="+encodeURIComponent(text)+"&wer="+encodeURIComponent(wer())}); if(r.ok) render(await r.json()); }
async function claim(kat){ const r = await fetch(base + "/einkauf/claim", {method:"POST", headers:{"Content-Type":"application/x-www-form-urlencoded"}, body:"kat="+encodeURIComponent(kat)+"&wer="+encodeURIComponent(wer()||"Handy")}); if(r.ok) render(await r.json()); }
let LAST=null; initEinkauf({ mount: document.getElementById("ek"), base, onUpdate: render, getData: () => LAST });
document.getElementById("clear").onclick = async e => { e.preventDefault(); if(document.getElementById("clear").dataset.ok){ await send("leer"); delete document.getElementById("clear").dataset.ok; document.getElementById("clear").textContent="leeren"; } else { document.getElementById("clear").dataset.ok="1"; document.getElementById("clear").textContent="wirklich leeren?"; setTimeout(()=>{delete document.getElementById("clear").dataset.ok; document.getElementById("clear").textContent="leeren";},3000);} };
document.querySelectorAll("#filter button").forEach(b => b.onclick = () => { FILTER = b.dataset.f; if (LAST) render(LAST); });
load(); setInterval(load, 30000);
</script></body></html>"""

def ean_lookup(code):
    """Barcode → Produktname über Open Food Facts (Lebensmittel) und Open Beauty/Products Facts (Drogerie)."""
    code = "".join(ch for ch in code if ch.isdigit())[:14]
    if not code:
        return {"name": None}
    import urllib.request
    for host in ("world.openfoodfacts.org", "world.openbeautyfacts.org", "world.openproductsfacts.org"):
        try:
            req = urllib.request.Request(f"https://{host}/api/v2/product/{code}.json?fields=product_name,product_name_de,brands,quantity", headers={"User-Agent": "FranklinTafel/1.0 (einkaufsliste)"})
            with urllib.request.urlopen(req, timeout=8) as r:
                j = json.load(r)
        except Exception:
            continue
        p = j.get("product") or {}
        name = (p.get("product_name_de") or p.get("product_name") or "").strip()
        if not name:
            continue
        brand = (p.get("brands") or "").split(",")[0].strip()
        qty = (p.get("quantity") or "").strip()
        full = " ".join(x for x in (brand if brand and brand.lower() not in name.lower() else "", name, qty if qty and qty.lower() not in name.lower() else "") if x)
        return {"name": full, "ean": code}
    return {"name": None, "ean": code}

def photo_items(b64):
    """Foto → Liste von Produktnamen (Mistral oder Claude)."""
    if not LLM.anbieter():
        return {"error": "Foto-Erkennung ist nicht eingerichtet – " + LLM.fehlt()}
    if not b64:
        return {"error": "Kein Bild erhalten."}
    prompt = ("Das ist ein Foto aus einem Haushalt in Deutschland: ein Produkt, eine Verpackung, ein Kühlschrank- oder Vorratsregal oder ein handgeschriebener Zettel. "
              "Nenne die Lebensmittel bzw. Haushaltsartikel, die man auf eine Einkaufsliste setzen würde – bei einer Verpackung das Produkt (kurz, z. B. 'Haltbare Milch 1,5 %'), "
              "bei einem Zettel die aufgeschriebenen Artikel, bei einem Regal die erkennbaren Produkte. Antworte NUR mit JSON: {\"items\": [\"…\", …]} auf Deutsch, maximal 12 Einträge.")
    text = LLM.frage(prompt, image_b64=b64, max_tokens=300)
    d = LLM.json_aus(text) or {}
    items = d.get("items") if isinstance(d, dict) else (d if isinstance(d, list) else [])
    return {"items": [str(x).strip() for x in (items or []) if str(x).strip()][:12]}

def gesprochen_zerlegen(text):
    """Diktierter Satz → kommagetrennte Artikel. Mit KI-Schlüssel über das Modell, sonst Wortlisten-Heuristik."""
    t = re.sub(r"\s+", " ", text or "").strip().rstrip(".!?")
    if not t:
        return ""
    if LLM.anbieter():
        try:
            prompt = ("Das ist ein diktierter Satz für eine Einkaufsliste (Deutsch oder Englisch, evtl. mit Erkennungsfehlern): \"" + t + "\"\n"
                      "Zerlege ihn in einzelne Artikel, so wie man sie auf eine Liste schreibt (Mengen behalten, z. B. '2 Liter Milch'; Füllwörter wie 'bitte', 'noch', 'wir brauchen' weglassen; "
                      "sagt jemand 'Milch ist erledigt/streichen/haben wir', dann 'x Milch'). Antworte NUR mit JSON: {\"items\": [\"…\"]}.")
            d = LLM.json_aus(LLM.frage(prompt, max_tokens=200)) or {}
            items = [str(x).strip() for x in (d.get("items") or []) if str(x).strip()]
            if items:
                return "\n".join(items)
        except Exception as e:
            print("sprache/ki:", e, flush=True)
    return EINKAUF.zerlege_gesprochen(t)

LOGIN_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>homeOS</title>
<link rel="icon" href="icon.svg"><link rel="apple-touch-icon" href="icon-180.png">
<style>:root{--fg:#0f2a4a;--muted:#5f7691;--line:#d9e3ee;--bad:#2a6fdb}body{margin:0;min-height:100vh;display:grid;place-items:center;font-family:-apple-system,"Manrope",system-ui,sans-serif;color:var(--fg);background:#fff}
form{width:min(22em,90vw);display:grid;gap:.8em}h1{margin:0 0 .2em;font-size:1.1rem;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
input{font:inherit;font-size:1.6rem;letter-spacing:.3em;text-align:center;padding:.6em;border:1.5px solid var(--line);border-radius:14px}button{font:inherit;font-weight:700;font-size:1.05rem;padding:.8em;border:0;border-radius:14px;background:var(--fg);color:#fff}
p{color:var(--bad);font-size:.9rem;min-height:1.2em;margin:0}</style></head><body>
<form method="post" action="/login"><h1>homeOS</h1><input name="pin" type="password" inputmode="numeric" autocomplete="current-password" placeholder="PIN" autofocus required><button>Öffnen</button><p>__MSG__</p></form>
</body></html>"""

# ---------------- Push-Benachrichtigungen (Web Push) ----------------
PUSH_FILE = os.path.join(os.path.dirname(os.environ.get("EINKAUF_STATE", os.path.join(HERE, "x"))), "push.json")

def _push_store_load():
    if EINKAUF.SPEICHER.aktiv():
        try:
            d = EINKAUF.SPEICHER.db()
            cfg = d["config"].find_one({"_id": "push"}) or {}
            abos = list(d["push_abos"].find({}, {"_id": 0}))
            return {"keys": cfg.get("keys"), "abos": abos}
        except Exception as e:
            print("push load:", e, flush=True)
    try:
        return json.load(open(PUSH_FILE, encoding="utf-8"))
    except Exception:
        return {"keys": None, "abos": []}

def _push_keys():
    st = _push_store_load()
    if st.get("keys"):
        return st["keys"]
    keys = WEBPUSH.vapid_keys()
    if EINKAUF.SPEICHER.aktiv():
        try:
            EINKAUF.SPEICHER.db()["config"].update_one({"_id": "push"}, {"$set": {"keys": keys}}, upsert=True); return keys
        except Exception as e:
            print("push keys:", e, flush=True)
    st["keys"] = keys; json.dump(st, open(PUSH_FILE, "w"))
    return keys

def _push_abo_set(sub, wer, geraet):
    doc = {"endpoint": sub["endpoint"], "sub": sub, "wer": wer, "geraet": geraet, "at": time.strftime("%Y-%m-%dT%H:%M")}
    if EINKAUF.SPEICHER.aktiv():
        try:
            EINKAUF.SPEICHER.db()["push_abos"].update_one({"endpoint": sub["endpoint"]}, {"$set": doc}, upsert=True); return
        except Exception as e:
            print("push abo:", e, flush=True)
    st = _push_store_load(); st["abos"] = [a for a in st["abos"] if a["endpoint"] != sub["endpoint"]] + [doc]; json.dump(st, open(PUSH_FILE, "w"))

def _push_abo_del(endpoint):
    if EINKAUF.SPEICHER.aktiv():
        try:
            EINKAUF.SPEICHER.db()["push_abos"].delete_one({"endpoint": endpoint}); return
        except Exception as e:
            print("push del:", e, flush=True)
    st = _push_store_load(); st["abos"] = [a for a in st["abos"] if a["endpoint"] != endpoint]; json.dump(st, open(PUSH_FILE, "w"))

PUSH_QUEUE = []           # (wer, aktion, text)
PUSH_TIMER = None
def push_event(wer, aktion, text):
    """Ereignis sammeln; nach 20 s eine gebündelte Nachricht an alle anderen Geräte."""
    global PUSH_TIMER
    PUSH_QUEUE.append((wer, aktion, text))
    if PUSH_TIMER is None:
        PUSH_TIMER = threading.Timer(20, _push_flush); PUSH_TIMER.daemon = True; PUSH_TIMER.start()

def _dt_de(iso):
    try: d = iso.split("-"); return f"{int(d[2])}.{int(d[1])}."
    except Exception: return iso or ""

def push_an(personen, titel, text, url="familie/"):
    """Sofort an die Geräte bestimmter Personen (z. B. Erinnerung an die, die abholt)."""
    def run():
        try:
            st = _push_store_load(); keys = _push_keys()
            for a in st.get("abos", []):
                if a.get("wer") not in personen:
                    continue
                code, txt = WEBPUSH.send(a["sub"], {"title": titel, "body": text, "url": url}, keys, sub=os.environ.get("VAPID_SUBJECT", "mailto:homeos@example.org"), urgency="high")
                if code in (404, 410):
                    _push_abo_del(a["endpoint"])
                elif code >= 300:
                    print("push", code, txt, flush=True)
        except Exception as e:
            print("push an:", e, flush=True)
    threading.Thread(target=run, daemon=True).start()

GESENDET_FILE = os.path.join(os.path.dirname(os.environ.get("EINKAUF_STATE", os.path.join(HERE, "x"))), "familie_gesendet.json")
def familie_erinnerungen():
    """Jede Minute: fällige Erinnerungen aus familie.json (07:00-Übersicht, 30 min vor dem Abholen) an die zuständige Person schicken."""
    import datetime as _dt
    while True:
        try:
            try: gesendet = set(json.load(open(GESENDET_FILE)))
            except Exception: gesendet = set()
            erinn = []
            for fn, url in (("familie.json", "familie/"), ("dokumente.json", "dokumente/")):
                try: erinn += [{**e, "url": url} for e in json.load(open(os.path.join(ROOT, fn), encoding="utf-8")).get("erinnerungen", [])]
                except Exception: pass
            if erinn:
                now = _dt.datetime.now(); heute = now.date().isoformat(); neu = False
                for er in erinn:
                    at = _dt.datetime.fromisoformat(er["at"])
                    if er["key"] in gesendet or at > now or (now - at).total_seconds() > 3600:
                        continue
                    if er.get("an"): push_an([er["an"]], er["titel"], er["text"], url=er["url"])
                    else: push_sofort(None, er["titel"], er["text"], url=er["url"])
                    gesendet.add(er["key"]); neu = True
                if neu or len(gesendet) > 400:
                    gesendet = {k for k in gesendet if k.split("|")[1] >= heute}
                    json.dump(sorted(gesendet), open(GESENDET_FILE, "w"))
        except Exception as e:
            print("familie erinnerungen:", e, flush=True)
        time.sleep(60)
threading.Thread(target=familie_erinnerungen, daemon=True).start()

def essen_autoplan():
    """Sonntags (ESSEN_AUTOPLAN_UHR, Standard 17:00): nächste Woche automatisch planen, Zutaten melden – ESSEN_AUTOPLAN=0 schaltet ab."""
    import datetime as _dt
    while True:
        try:
            if os.environ.get("ESSEN_AUTOPLAN", "1") != "0":
                now = _dt.datetime.now(); uhr = os.environ.get("ESSEN_AUTOPLAN_UHR", "17:00")
                if now.weekday() == int(os.environ.get("ESSEN_AUTOPLAN_TAG", "6")) and now.strftime("%H:%M") >= uhr:
                    key = "essen|" + now.date().isoformat()
                    try: gesendet = set(json.load(open(GESENDET_FILE)))
                    except Exception: gesendet = set()
                    if key not in gesendet:
                        with LOCK:
                            naechste = now.date() + _dt.timedelta(days=7)
                            neu = ESSEN.autoplan(naechste)
                            p = ESSEN.plan(naechste); zut = ESSEN.zutaten(woche=naechste.isoformat(), ab_heute=False)
                            try: ESSEN.export(os.path.join(ROOT, "essen.json"))
                            except Exception as e: print("essen export:", e, flush=True)
                        txt = "Nächste Woche: " + " · ".join(f"{t['wt']} {t['gericht']}" for t in p["tage"] if t["gericht"]) + (f" – {len(zut)} Zutaten, 🛒 auf die Liste?" if zut else "")
                        if neu: push_sofort(None, "Essensplan steht ✨", txt[:400], url="essen/")
                        gesendet.add(key); json.dump(sorted(gesendet), open(GESENDET_FILE, "w"))
        except Exception as e:
            print("essen autoplan:", e, flush=True)
        time.sleep(300)
threading.Thread(target=essen_autoplan, daemon=True).start()

def push_sofort(wer, titel, text, url=None):
    """Sofort (ohne Bündelung) an alle anderen Geräte – z. B. wenn jemand den Einkauf übernimmt."""
    def run():
        try:
            st = _push_store_load(); keys = _push_keys()
            for a in st.get("abos", []):
                if wer and a.get("wer") and a["wer"] == wer:
                    continue
                code, txt = WEBPUSH.send(a["sub"], {"title": titel, "body": text, "url": url or ("haushalt/" if "udget" in titel else "einkauf/")}, keys, sub=os.environ.get("VAPID_SUBJECT", "mailto:homeos@example.org"), urgency="high")
                if code in (404, 410):
                    _push_abo_del(a["endpoint"])
                elif code >= 300:
                    print("push", code, txt, flush=True)
        except Exception as e:
            print("push sofort:", e, flush=True)
    threading.Thread(target=run, daemon=True).start()

MELD_FILE = os.path.join(os.path.dirname(os.environ.get("EINKAUF_STATE", os.path.join(HERE, "x"))), "haushalt_meldungen.json")
def budget_meldungen(out):
    """Push an alle, wenn eine Kategorie 80 % bzw. 100 % ihres Monatsbudgets überschreitet (je Monat und Stufe nur einmal)."""
    ym = out["monat"]["ym"]
    db = EINKAUF.SPEICHER.db() if EINKAUF.SPEICHER.aktiv() else None
    if db is not None:
        st = (db["config"].find_one({"_id": "haushalt_meldungen"}) or {}).get("stufen", {})
    else:
        try:
            st = json.load(open(MELD_FILE))
        except Exception:
            st = {}
    monat = st.setdefault(ym, {})
    geaendert = False
    for b in out["monat"].get("budgets") or []:
        if not b.get("budget"):
            continue
        stufe = 100 if b["eur"] >= b["budget"] else (80 if b["eur"] >= b["budget"] * 0.8 else 0)
        if stufe > monat.get(b["name"], 0):
            monat[b["name"]] = stufe; geaendert = True
            eur = lambda v: f"{v:.2f}".replace(".", ",") + " €"
            txt = f"{b['name']}: {eur(b['eur'])} von {eur(b['budget'])}" + (" – Budget aufgebraucht" if stufe == 100 else f" ({b['pct']} %)")
            push_sofort(None, "Haushaltsbudget" if stufe == 80 else "Budget überschritten", txt)
    if geaendert:
        if db is not None:
            db["config"].update_one({"_id": "haushalt_meldungen"}, {"$set": {"stufen": {ym: monat}}}, upsert=True)
        else:
            json.dump(st, open(MELD_FILE, "w"))

def _push_flush():
    global PUSH_TIMER
    PUSH_TIMER = None
    ev, PUSH_QUEUE[:] = list(PUSH_QUEUE), []
    if not ev:
        return
    try:
        st = _push_store_load(); keys = _push_keys()
        by = {}
        for wer, aktion, text in ev:
            by.setdefault(wer or "Jemand", {}).setdefault(aktion, []).append(text)
        lines = []
        for wer, akt in by.items():
            parts = []
            if akt.get("dazu"): parts.append("+ " + ", ".join(akt["dazu"]))
            if akt.get("abgehakt"): parts.append("✓ " + ", ".join(akt["abgehakt"]))
            if akt.get("nimmt"): parts.append("kauft " + ", ".join(akt["nimmt"]))
            if akt.get("geleert"): parts.append("Liste geleert")
            lines.append(f"{wer}: " + " · ".join(parts))
        body = "\n".join(lines)[:300]
        akteure = {wer for wer, _, _ in ev if wer}
        for a in st.get("abos", []):
            if a.get("wer") and a["wer"] in akteure and akteure == {a["wer"]}:
                continue                                     # eigene Änderungen nicht melden
            code, txt = WEBPUSH.send(a["sub"], {"title": "Einkaufsliste", "body": body, "url": "einkauf/"}, keys, sub=os.environ.get("VAPID_SUBJECT", "mailto:homeos@example.org"))
            if code in (404, 410):
                _push_abo_del(a["endpoint"])
            elif code >= 300:
                print("push", code, txt, flush=True)
    except Exception as e:
        print("push flush:", e, flush=True)

HAUSHALT_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default"><meta name="apple-mobile-web-app-title" content="Haushalt"><title>homeOS · Haushalt</title>
<link rel="icon" type="image/svg+xml" href="../icon.svg"><link rel="apple-touch-icon" href="../icon-180.png"><link rel="manifest" href="../manifest.webmanifest">
<style>
:root{--fg:#0f2a4a;--muted:#5f7691;--line:#d9e3ee;--soft:#edf3f9;--good:#16a35a;--warn:#e3b000;--bad:#2a6fdb;--mono:ui-monospace,Menlo,monospace}
body{margin:0;font-family:-apple-system,"Manrope",system-ui,sans-serif;color:var(--fg);background:#fff;padding:env(safe-area-inset-top) 16px 40px}
h1{font-size:1.1rem;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:1.2rem 0 .8rem}
h2{font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:var(--bad);margin:1.4rem 0 .5rem}
.row{display:flex;justify-content:space-between;align-items:center;gap:.6rem}
.big{font-size:2rem;font-weight:800;letter-spacing:-.02em;line-height:1}.big small{font-size:.5em;font-weight:500;color:var(--muted)}
.bar{height:.6rem;background:var(--soft);border-radius:999px;overflow:hidden;position:relative;margin:.5rem 0 .3rem}.bar i{display:block;height:100%;background:var(--good);border-radius:999px}.bar i[data-s=ok]{background:var(--warn)}.bar i[data-s=bad]{background:var(--bad)}
.bar::after{content:"";position:absolute;top:-2px;bottom:-2px;left:var(--soll,100%);border-left:1.5px dashed var(--fg);opacity:.6}
.hint{color:var(--muted);font-size:.85rem;line-height:1.5}
.btns{display:flex;gap:.5rem;margin:.8rem 0}.btns button{flex:1;font:inherit;font-weight:700;font-size:1rem;padding:.9rem;border:1.5px solid var(--line);border-radius:14px;background:#fff;color:var(--fg)}.btns button.p{background:var(--fg);color:#fff;border-color:var(--fg)}
form{display:grid;gap:.5rem;margin:.6rem 0 1rem;padding:1rem;border:1.5px solid var(--line);border-radius:16px;background:var(--soft)}form[hidden]{display:none}
input,select{font:inherit;font-size:1.05rem;padding:.65rem .8rem;border:1.5px solid var(--line);border-radius:12px;background:#fff;min-width:0}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:.5rem}
.ok{font:inherit;font-weight:700;padding:.8rem;border:0;border-radius:12px;background:var(--good);color:#fff}.x{font:inherit;padding:.6rem;border:1.5px solid var(--line);border-radius:12px;background:#fff;color:var(--muted)}
.posten{font-size:.85rem;color:var(--muted);max-height:9rem;overflow:auto;background:#fff;border-radius:10px;padding:.5rem .7rem}.posten div{display:flex;justify-content:space-between}
ul{list-style:none;margin:0;padding:0}li{display:grid;grid-template-columns:auto 1fr auto;gap:.8rem;align-items:center;padding:.6rem 0;border-bottom:1px solid var(--line)}
li .d{font-family:var(--mono);font-size:.8rem;color:var(--muted);white-space:nowrap}li .l{font-weight:600}li .l small{display:block;font-weight:500;color:var(--muted);font-size:.8rem}li .e{font-family:var(--mono);font-weight:700;white-space:nowrap}
li .e button{margin-left:.5rem;border:0;background:none;color:var(--muted);font-size:1rem}
.kat{display:grid;gap:.3rem}.kat div{display:grid;grid-template-columns:7rem 1fr 4.5rem;gap:.5rem;align-items:center;font-size:.9rem}.kat i{display:block;height:.5rem;background:var(--bad);border-radius:999px}.kat b{font-family:var(--mono);text-align:right}.kb div{grid-template-columns:6.5rem 1fr 6rem}.kb b small{font-weight:500;color:var(--muted)}.kat .bar i{background:var(--good)}
.st{color:var(--muted);font-size:.9rem;min-height:1.2rem}
.wk{display:grid;grid-template-columns:repeat(8,1fr);gap:4px;align-items:end;height:48px}.wk i{display:block;background:var(--bad);border-radius:3px 3px 0 0;height:var(--h)}.wk i.now{background:var(--good)}
</style></head><body>
<div class="row"><h1>Haushaltsbuch</h1><a href="../einkauf/" style="color:var(--bad);font-size:.9rem;text-decoration:none">Einkaufsliste →</a></div>
<div class="big" id="m-eur">– €<small> im Monat</small></div><div class="bar" id="m-bar"><i style="width:0"></i></div><div class="hint" id="m-hint"></div>
<div class="btns"><button class="p" id="b-scan">📷 Kassenzettel scannen</button><button id="b-hand">Von Hand</button></div>
<input type="file" accept="image/*" capture="environment" id="file" hidden>
<div class="st" id="st"></div>
<form id="f" hidden>
  <div class="g2"><input name="laden" placeholder="Laden (Lidl, dm …)" required><input name="summe" type="number" step="0.01" inputmode="decimal" placeholder="Betrag €" required></div>
  <div class="g2"><input name="datum" type="date"><select name="kategorie"></select></div>
  <div class="g2"><select name="wer"><option value="">Wer?</option></select><input name="notiz" placeholder="Notiz (optional)"></div>
  <div class="posten" id="posten" hidden></div>
  <div class="g2"><button type="button" class="x" id="abbr">Abbrechen</button><button class="ok">Speichern</button></div>
</form>
<h2>Budget nach Kategorie</h2><div class="kat kb" id="kat"></div>
<h2>Nach Produktart</h2><div class="kat" id="prod"></div>
<h2>Preise</h2><ul id="preise"><li class="hint">Noch zu wenig Belege mit Posten.</li></ul>
<h2>Letzte 8 Wochen</h2><div class="wk" id="wk"></div>
<h2>Letzte Belege</h2><ul id="l"><li class="hint">Lade …</li></ul>
<script>
const base = location.pathname.replace(/\/haushalt\/?$/, "");
let D = null, POSTEN = [];
const eur = v => (v==null?"–":v.toLocaleString("de-DE",{minimumFractionDigits:2,maximumFractionDigits:2})+" €");
function wer(){ try { return localStorage.getItem("ek-wer") || ""; } catch(e){ return ""; } }
async function load(){ const r = await fetch(base + "/haushalt.json", {cache:"no-store"}); if(r.ok){ D = await r.json(); render(); } }
function render(){ const m = D.monat; document.getElementById("m-eur").innerHTML = eur(m.eur) + `<small> von ${eur(D.budget)} · ${m.belege} Belege</small>`;
  const pct = Math.min(100, m.eur / D.budget * 100), soll = m.soll_bis_heute, s = m.eur <= soll ? "good" : m.eur <= D.budget ? "ok" : "bad";
  document.getElementById("m-bar").innerHTML = `<i data-s="${s}" style="width:${pct}%"></i>`; document.getElementById("m-bar").style.setProperty("--soll", (m.tag/m.tage*100)+"%");
  document.getElementById("m-hint").textContent = (m.eur <= soll ? `${eur(soll - m.eur)} unter Plan` : `${eur(m.eur - soll)} über Plan`) + ` · Soll bis heute ${eur(soll)}` + (m.prognose ? ` · Prognose ${eur(m.prognose)}` : "") + ` · Vormonat ${eur(D.vormonat.eur)}`;
  const k = document.getElementById("kat"); const bud = (m.budgets||[]).filter(b=>b.budget||b.eur);
  k.innerHTML = bud.map(b=>{ const pct = b.budget ? Math.min(100, b.eur/b.budget*100) : 0; const st = !b.budget ? "" : b.eur > b.budget ? "bad" : b.eur > b.soll ? "ok" : "good"; return `<div><span>${b.name}</span><span class="bar" style="--soll:${b.budget?Math.min(100,b.soll/b.budget*100):100}%;margin:0;height:.5rem"><i data-s="${st}" style="width:${pct}%"></i></span><b>${eur(b.eur)}<small> /${Math.round(b.budget)}</small></b></div>`; }).join("");
  const pd = document.getElementById("prod"); const pm = Math.max(1, ...(m.produkte||[]).map(x=>Math.abs(x.eur))); pd.innerHTML = (m.produkte||[]).slice(0,8).map(x=>`<div><span>${x.name}</span><i style="width:${Math.abs(x.eur)/pm*100}%"></i><b>${eur(x.eur)}</b></div>`).join("") || '<div class="hint">Noch keine Posten erfasst – Kassenzettel scannen.</div>';
  const pl = document.getElementById("preise"); const pr = (D.preise||[]).filter(p=>p.spanne>0).slice(0,6); if(pr.length) pl.innerHTML = pr.map(p=>`<li><span class="d"></span><span class="l">${p.name}<small>${p.n}× · ${p.min_laden} ${eur(p.min)} … ${p.max_laden} ${eur(p.max)}</small></span><span class="e">${eur(p.letzter)}</span></li>`).join("");
  const w = document.getElementById("wk"); const wm = Math.max(1, ...D.wochen.map(x=>x.eur)); w.innerHTML = D.wochen.map((x,i)=>`<i class="${i===D.wochen.length-1?"now":""}" style="--h:${Math.max(4,x.eur/wm*100)}%" title="${x.von}: ${eur(x.eur)}"></i>`).join("");
  const sel = document.querySelector('select[name=kategorie]'); if(!sel.options.length) sel.innerHTML = D.kategorien.map(x=>`<option>${x}</option>`).join("");
  const ws = document.querySelector('select[name=wer]'); if(ws.options.length<=1 && D.personen) ws.innerHTML = '<option value="">Wer?</option>' + D.personen.map(x=>`<option ${x===wer()?"selected":""}>${x}</option>`).join("");
  const ul = document.getElementById("l"); ul.innerHTML = D.letzte.length ? "" : '<li class="hint">Noch keine Belege.</li>';
  for(const r of D.letzte){ const li = document.createElement("li"); const d = new Date(r.datum+"T00:00"); li.innerHTML = `<span class="d">${d.toLocaleDateString("de-DE",{day:"2-digit",month:"2-digit"})}</span><span class="l">${r.laden}<small>${r.kategorie}${r.wer?" · "+r.wer:""}${r.posten&&r.posten.length?" · "+r.posten.length+" Posten":""}${r.quelle==="scan"?" · 📷":""}</small></span><span class="e">${eur(r.summe)}<button title="löschen" data-id="${r.id}">✕</button></span>`;
    li.querySelector("button").onclick = async (e) => { if(!confirm(`${r.laden} ${eur(r.summe)} löschen?`)) return; await fetch(base+"/haushalt/del",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:r.id})}); load(); }; ul.appendChild(li); } }
const f = document.getElementById("f"), st = document.getElementById("st");
function openForm(v){ f.hidden = false; f.laden.value = v.laden||""; f.summe.value = v.summe!=null?v.summe:""; f.datum.value = v.datum||new Date().toISOString().slice(0,10); if(v.kategorie) f.kategorie.value = v.kategorie; POSTEN = v.posten||[]; const p = document.getElementById("posten"); p.hidden = !POSTEN.length; p.innerHTML = POSTEN.map(x=>`<div><span>${x.menge?x.menge+" ":""}${x.name}</span><span>${eur(x.preis)}</span></div>`).join(""); f.dataset.quelle = v.quelle||"manuell"; f.scrollIntoView({behavior:"smooth"}); }
document.getElementById("b-hand").onclick = () => openForm({});
document.getElementById("abbr").onclick = () => { f.hidden = true; st.textContent = ""; };
document.getElementById("b-scan").onclick = () => document.getElementById("file").click();
document.getElementById("file").onchange = async () => { const file = document.getElementById("file").files[0]; if(!file) return; st.textContent = "Kassenzettel wird gelesen …";
  const b64 = await new Promise(res => { const img = new Image(); img.onload = () => { const c = document.createElement("canvas"); const s = Math.min(1, 1600/Math.max(img.width,img.height)); c.width = img.width*s; c.height = img.height*s; c.getContext("2d").drawImage(img,0,0,c.width,c.height); res(c.toDataURL("image/jpeg",.85).split(",")[1]); }; img.src = URL.createObjectURL(file); });
  try { const r = await fetch(base+"/haushalt/scan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({image:b64})}); const j = await r.json(); if(j.error){ st.textContent = j.error; return; } st.textContent = `Gelesen: ${j.laden||"?"} · ${eur(j.summe)} · ${(j.posten||[]).length} Posten – bitte prüfen und speichern.`; openForm(j); } catch(e){ st.textContent = "Fehler: " + e.message; } document.getElementById("file").value = ""; };
f.onsubmit = async (e) => { e.preventDefault(); const fd = new FormData(f); const body = Object.fromEntries(fd.entries()); body.summe = parseFloat(String(body.summe).replace(",", ".")); body.posten = POSTEN; body.quelle = f.dataset.quelle; if(!body.wer) body.wer = wer();
  const r = await fetch(base+"/haushalt/add",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}); const j = await r.json(); st.textContent = j.reply || "Gespeichert."; f.hidden = true; load(); };
load(); setInterval(load, 60000);
</script></body></html>"""
ESSEN_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default"><meta name="apple-mobile-web-app-title" content="Essen"><title>homeOS · Essen</title>
<link rel="icon" type="image/svg+xml" href="../icon.svg"><link rel="apple-touch-icon" href="../icon-180.png"><link rel="manifest" href="../manifest.webmanifest">
<style>
:root{--fg:#0f2a4a;--muted:#5f7691;--line:#d9e3ee;--soft:#edf3f9;--good:#16a35a;--warn:#e3b000;--bad:#2a6fdb;--mono:ui-monospace,Menlo,monospace}
body{margin:0;font-family:-apple-system,"Manrope",system-ui,sans-serif;color:var(--fg);background:#fff;padding:env(safe-area-inset-top) 16px 40px}
h1{font-size:1.1rem;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:1.2rem 0 .4rem;display:flex;justify-content:space-between;align-items:center}
h1 span{font-family:var(--mono);font-size:.8rem;letter-spacing:0;text-transform:none}
h2{font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:var(--bad);margin:1.6rem 0 .5rem}
.nav{display:flex;gap:.5rem;align-items:center;margin:.4rem 0 .8rem}.nav button{font:inherit;font-weight:700;padding:.5rem .9rem;border:1.5px solid var(--line);border-radius:999px;background:#fff;color:var(--fg)}.nav b{flex:1;text-align:center;font-size:.95rem}
.tag{display:grid;grid-template-columns:3.2rem 1fr auto;gap:.6rem;align-items:center;padding:.55rem 0;border-bottom:1px solid var(--line)}
.tag.heute .wt{color:var(--bad)}.tag.vorbei{opacity:.5}
.wt{font-weight:800;line-height:1.05}.wt small{display:block;font-weight:500;color:var(--muted);font-family:var(--mono);font-size:.75rem}
.tag input{font:inherit;font-size:1rem;padding:.6rem .7rem;border:1.5px solid var(--line);border-radius:12px;background:#fff;min-width:0;width:100%;box-sizing:border-box}
.tag input:focus{outline:2px solid var(--bad);border-color:transparent}
.tag .z{grid-column:2/4;font-size:.78rem;color:var(--muted);margin-top:-.2rem;line-height:1.4}
.tag button{font:inherit;font-size:1.2rem;width:2.8rem;height:2.8rem;border:1.5px solid var(--line);border-radius:12px;background:#fff}
.tag button:disabled{opacity:.3}
.btns{display:flex;gap:.5rem;margin:1rem 0}.btns button{flex:1;font:inherit;font-weight:700;font-size:.95rem;padding:.85rem .5rem;border:1.5px solid var(--line);border-radius:14px;background:#fff;color:var(--fg)}.btns button.p{background:var(--fg);color:#fff;border-color:var(--fg)}
.st{color:var(--muted);font-size:.9rem;min-height:1.2rem;margin:.3rem 0}
form{display:grid;gap:.5rem;margin:.6rem 0 1rem;padding:1rem;border:1.5px solid var(--line);border-radius:16px;background:var(--soft)}form[hidden]{display:none}
form input,form textarea{font:inherit;font-size:1rem;padding:.65rem .8rem;border:1.5px solid var(--line);border-radius:12px;background:#fff}
.ok{font:inherit;font-weight:700;padding:.8rem;border:0;border-radius:12px;background:var(--good);color:#fff}
ul{list-style:none;margin:0;padding:0}li{display:flex;justify-content:space-between;gap:.8rem;align-items:center;padding:.55rem 0;border-bottom:1px solid var(--line)}
li .n{font-weight:600}li .n small{display:block;font-weight:500;color:var(--muted);font-size:.78rem;line-height:1.4}li button{border:0;background:none;color:var(--muted);font-size:1.1rem;padding:.3rem .5rem}
.hint{color:var(--muted);font-size:.85rem;line-height:1.5}
</style></head><body>
<h1>Essensplan <span id="ich"></span></h1>
<div class="nav"><button id="prev">‹</button><b id="woche">–</b><button id="next">›</button></div>
<div id="tage"></div>
<div class="st" id="st"></div>
<div class="btns"><button class="p" id="alle">🛒 Zutaten der Woche auf die Liste</button><button id="vorschlag">✨ Vorschlag für freie Tage</button></div>
<p class="hint">Gericht eintippen – passt der Name zu einem Rezept, hängt die Zutatenliste dran. 🛒 beim Tag legt die Zutaten dieses Gerichts auf die Einkaufsliste (nur was noch fehlt).</p>
<h2>Rückblick</h2>
<div id="rb" class="hint">–</div>
<h2>Rezepte</h2>
<div class="btns"><button id="neu">＋ Rezept anlegen</button></div>
<form id="rf" hidden><input id="rn" placeholder="Name, z. B. Omas Eintopf"><textarea id="rz" rows="3" placeholder="Zutaten, mit Komma getrennt"></textarea><button class="ok" type="submit">Speichern</button></form>
<ul id="rezepte"></ul>
<datalist id="dl"></datalist>
<script>
const base = location.pathname.replace(/\/essen\/?$/, "");
let D = null, OFF = new Date().getDay() === 0 || new Date().getDay() === 6 ? 1 : 0;   // am Wochenende gleich die nächste Woche planen
const wer = () => { try { return localStorage.getItem("ek-wer") || "Handy"; } catch(e) { return "Handy"; } };
document.getElementById("ich").textContent = wer();
const fmt = (iso) => { const d = new Date(iso); return d.getDate() + "." + (d.getMonth()+1) + "."; };
async function post(path, body) {
  try { const r = await fetch(base + "/essen/" + path, {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(body)}); if (!r.ok) throw new Error("Server antwortet mit " + r.status); const j = await r.json(); if (j.error) st("Fehler: " + j.error); return j; }
  catch (e) { st("Nicht gespeichert – " + e.message + ". Bitte Seite neu laden."); return D; }
}
async function load() { try { const r = await fetch(base + "/essen/plan?off=" + OFF, {cache:"no-store"}); if (!r.ok) throw new Error("Server antwortet mit " + r.status); D = await r.json(); render(); } catch (e) { st("Plan nicht geladen – " + e.message); } }
function render() {
  const p = D.plan;
  document.getElementById("woche").textContent = (OFF === 0 ? "Diese Woche" : OFF === 1 ? "Nächste Woche" : "KW " + p.woche.slice(-2)) + " · " + fmt(p.von) + "–" + fmt(p.bis);
  document.getElementById("tage").innerHTML = p.tage.map(t => `<div class="tag ${t.heute ? "heute" : ""} ${t.vorbei ? "vorbei" : ""}" data-d="${t.datum}">
    <div class="wt">${t.wt}<small>${fmt(t.datum)}</small></div>
    <input list="dl" value="${(t.gericht || "").replace(/"/g, "&quot;")}" placeholder="–" data-d="${t.datum}" enterkeyhint="done">
    <button title="Zutaten auf die Liste" data-l="${t.datum}" ${t.zutaten.length ? "" : "disabled"}>🛒</button>
    ${t.zutaten.length ? `<div class="z">${t.zutaten.join(" · ")}</div>` : ""}</div>`).join("");
  document.getElementById("dl").innerHTML = D.rezepte.map(r => `<option value="${r.name.replace(/"/g, "&quot;")}">`).join("");
  const RB = D.rueckblick; document.getElementById("rb").innerHTML = RB && RB.tage >= 5 ? `${RB.tage} Abendessen in ${RB.wochen} Wochen – Fleisch ${RB.kategorien.fleisch || 0}, Fisch ${RB.kategorien.fisch || 0}, vegetarisch ${RB.kategorien.vegetarisch || 0}, Hülsenfrüchte ${RB.kategorien.huelsenfruechte || 0}.<br>${RB.einschaetzung ? RB.einschaetzung.text : ""}${RB.luecken.length ? "<br><b>Fehlt:</b> " + RB.luecken.join("; ") : ""}${RB.einschaetzung && RB.einschaetzung.vorschlaege && RB.einschaetzung.vorschlaege.length ? "<br><b>Ideen:</b> " + RB.einschaetzung.vorschlaege.join(" · ") : ""}` : "Nach etwa einer Woche Eintragen erscheint hier die Auswertung (Fleisch/Fisch/vegetarisch, Gemüse, Hülsenfrüchte, was fehlt).";
  document.getElementById("rezepte").innerHTML = D.rezepte.map(r => `<li><div class="n">${r.name}<small>${r.zutaten.join(", ") || "ohne Zutaten"}${r.zuletzt ? " · zuletzt " + fmt(r.zuletzt) : ""}</small></div><button data-del="${r.id}" title="Entfernen">✕</button></li>`).join("");
  document.querySelectorAll("#tage input").forEach(i => { i.onchange = async () => { const j = await post("set", {datum: i.dataset.d, gericht: i.value, wer: wer()}); D = j; render(); }; i.onkeydown = (e) => { if (e.key === "Enter") i.blur(); }; });
  document.querySelectorAll("#tage button[data-l]").forEach(b => b.onclick = async () => { b.disabled = true; const j = await post("liste", {datum: b.dataset.l, wer: wer()}); st(j.reply); b.disabled = false; });
  document.querySelectorAll("#rezepte button[data-del]").forEach(b => b.onclick = async () => { if (!confirm("Rezept entfernen?")) return; D = await post("rezept/del", {id: b.dataset.del}); render(); });
}
const st = (t) => document.getElementById("st").textContent = t || "";
document.getElementById("prev").onclick = () => { OFF--; load(); }; document.getElementById("next").onclick = () => { OFF++; load(); };
document.getElementById("alle").onclick = async (e) => { e.target.disabled = true; st("…"); const j = await post("liste", {woche: D.plan.von, wer: wer()}); st(j.reply); e.target.disabled = false; };
document.getElementById("vorschlag").onclick = async (e) => { e.target.disabled = true; st(D.ki ? "KI überlegt …" : "…"); const j = await post("vorschlag", {woche: D.plan.von}); D = j; render(); st(j.reply); e.target.disabled = false; };
document.getElementById("neu").onclick = () => { const f = document.getElementById("rf"); f.hidden = !f.hidden; if (!f.hidden) document.getElementById("rn").focus(); };
document.getElementById("rf").onsubmit = async (e) => { e.preventDefault(); const n = document.getElementById("rn").value.trim(); if (!n) return; D = await post("rezept", {name: n, zutaten: document.getElementById("rz").value}); document.getElementById("rn").value = ""; document.getElementById("rz").value = ""; document.getElementById("rf").hidden = true; render(); st("Rezept gespeichert."); };
load();
</script></body></html>"""
FAMILIE_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default"><meta name="apple-mobile-web-app-title" content="Familie"><title>homeOS · Familie</title>
<link rel="icon" type="image/svg+xml" href="../icon.svg"><link rel="apple-touch-icon" href="../icon-180.png"><link rel="manifest" href="../manifest.webmanifest">
<style>
:root{--fg:#0f2a4a;--muted:#5f7691;--line:#d9e3ee;--soft:#edf3f9;--good:#16a35a;--warn:#e3b000;--bad:#2a6fdb;--rot:#d64545;--mono:ui-monospace,Menlo,monospace}
body{margin:0;font-family:-apple-system,"Manrope",system-ui,sans-serif;color:var(--fg);background:#fff;padding:env(safe-area-inset-top) 16px 40px}
h1{font-size:1.1rem;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:1.2rem 0 .4rem;display:flex;justify-content:space-between;align-items:center}h1 span{font-family:var(--mono);font-size:.8rem;letter-spacing:0;text-transform:none}
h2{font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:var(--bad);margin:1.6rem 0 .5rem}
.nav{display:flex;gap:.4rem;margin:.4rem 0 1rem}.nav button{flex:1;font:inherit;font-weight:700;font-size:.85rem;padding:.6rem .3rem;border:1.5px solid var(--line);border-radius:999px;background:#fff;color:var(--muted)}.nav button.on{background:var(--fg);color:#fff;border-color:var(--fg)}
.seite{display:none}.seite.on{display:block}
.tag{padding:.6rem 0;border-bottom:1px solid var(--line)}.tag.heute .d{color:var(--good)}.d{font-weight:800;display:flex;justify-content:space-between}.d small{font-weight:500;color:var(--muted);font-family:var(--mono)}
.kind{display:grid;grid-template-columns:4.2rem 1fr auto;gap:.5rem;align-items:center;padding:.3rem 0}.kind b{font-weight:700}.kind .s{color:var(--muted);font-size:.9rem}.kind .s em{font-style:normal;color:var(--rot);font-weight:600}
.kind .zeit{font:inherit;font-weight:700;font-size:.9rem;padding:.15rem .5rem;border:1.5px solid var(--line);border-radius:8px;background:#fff;color:var(--fg)}.kind .zeit.ge{border-color:var(--warn);background:#fff8dc}
.kind .w{display:flex;gap:.25rem}.kind .w button{font:inherit;font-size:.78rem;font-weight:700;padding:.4rem .55rem;border:1.5px solid var(--line);border-radius:999px;background:#fff;color:var(--muted)}.kind .w button.on{background:var(--fg);color:#fff;border-color:var(--fg)}.kind .w button.zu.on{background:var(--rot);border-color:var(--rot)}
.mit{font-size:.85rem;color:var(--muted);padding:.2rem 0 0}
.termin{display:grid;grid-template-columns:3.6rem 1fr;gap:.5rem;padding:.55rem 0;border-bottom:1px solid var(--line)}.termin .z{font-family:var(--mono);font-size:.8rem;color:var(--muted);line-height:1.4}.termin .t{font-weight:700}.termin .w{display:flex;gap:.25rem;margin-top:.35rem;flex-wrap:wrap}.termin .w button{font:inherit;font-size:.78rem;font-weight:700;padding:.35rem .6rem;border:1.5px solid var(--line);border-radius:999px;background:#fff;color:var(--muted)}.termin .w button.on{background:var(--fg);color:#fff;border-color:var(--fg)}.termin .w button.b.on{background:var(--warn);border-color:var(--warn)}
.termin.offen .t::after{content:" · offen";color:var(--rot);font-weight:600;font-size:.85em}
.offen li{color:var(--rot);font-size:.9rem;padding:.3rem 0}
ul{list-style:none;margin:0;padding:0}
form{display:grid;gap:.5rem;margin:.6rem 0 1rem;padding:1rem;border:1.5px solid var(--line);border-radius:16px;background:var(--soft)}
input,select,textarea{font:inherit;font-size:1rem;padding:.65rem .8rem;border:1.5px solid var(--line);border-radius:12px;background:#fff;min-width:0}
.row{display:grid;grid-template-columns:1fr 1fr;gap:.5rem}
.ok{font:inherit;font-weight:700;padding:.8rem;border:0;border-radius:12px;background:var(--good);color:#fff}
.st{color:var(--muted);font-size:.9rem;min-height:1.2rem;margin:.3rem 0}
.plan{display:grid;grid-template-columns:2.4rem 1fr 1fr;gap:.4rem;align-items:center;padding:.25rem 0}.plan b{font-family:var(--mono);font-weight:600;color:var(--muted)}
.hint{color:var(--muted);font-size:.85rem;line-height:1.5}
.btns{display:flex;gap:.5rem;margin:.8rem 0}.btns button{flex:1;font:inherit;font-weight:700;font-size:.9rem;padding:.75rem .5rem;border:1.5px solid var(--line);border-radius:14px;background:#fff;color:var(--fg)}
textarea{width:100%;box-sizing:border-box}
</style></head><body>
<h1>Familie <span id="ich"></span></h1>
<div class="nav"><button data-s="tage" class="on">Abholen</button><button data-s="termine">Termine</button><button data-s="einst">Einstellungen</button></div>
<div class="seite on" id="s-tage">
  <div class="st" id="hinweis"></div>
  <ul class="offen" id="offen"></ul>
  <div id="tage"></div>
  <p class="hint">Uhrzeit antippen = Abholzeit nur für diesen Tag ändern · T/J = wer abholt · 🏠 = krank/frei. Jede Änderung geht als Push an die andere Person. Die regulären Zeiten stehen unter Einstellungen (Änderungen dort werden ebenfalls gemeldet).</p>
</div>
<div class="seite" id="s-termine">
  <div id="termine"></div>
  <p class="hint">Termine kommen aus dem Familienkalender. Beginnt der Titel mit „T:", „J:" oder „TJ:", ist die Zuständigkeit automatisch gesetzt. 👶 = Kinder brauchen Betreuung.</p>
</div>
<div class="seite" id="s-einst">
  <h2>Wochenplan</h2><div id="plan"></div>
  <h2>Stundenplan (Blöcke mit „;" trennen, z. B. 7:30–9:00 Sp 08g; 11:05–12:40 Sp 10b)</h2><div id="sp"></div>
  <h2>Mitnehmen (je Wochentag, Komma-getrennt)</h2><div id="mit"></div>
  <h2>Schließtage / Ferien</h2><div id="schliess"></div>
  <form id="sf"><div class="row"><input type="date" id="s-von" required><input type="date" id="s-bis"></div><div class="row"><select id="s-kind"><option value="">alle Kinder</option></select><input id="s-text" placeholder="z. B. Kita Schließtag"></div><button class="ok">Schließtag speichern</button></form>
  <h2>Betreuung (Name, Telefon)</h2><textarea id="betr" rows="3" placeholder="Oma Monika 0171…&#10;Familie Müller 0160…"></textarea>
  <h2>Sparplan Kinder</h2>
  <div class="plan"><b>p.a.</b><input type="number" step="0.5" id="sp-rendite" placeholder="Rendite %" style="grid-column:2/4"></div>
  <div id="spar"></div>
  <ul id="spar-prog" class="hint"></ul>
  <div class="btns"><button class="ok" id="save">Einstellungen speichern</button></div>
  <div class="st" id="st2"></div>
</div>
<div class="st" id="st"></div>
<script>
const base = location.pathname.replace(/\/familie\/?$/, "");
let D = null;
const wer = () => { try { return localStorage.getItem("ek-wer") || "Handy"; } catch(e) { return "Handy"; } };
document.getElementById("ich").textContent = wer();
const st = (t, id) => document.getElementById(id || "st").textContent = t || "";
const esc = (t) => String(t || "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (iso) => { const d = new Date(iso); return d.getDate() + "." + (d.getMonth() + 1) + "."; };
async function post(path, body) { try { const r = await fetch(base + "/familie/" + path, {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(body)}); if (!r.ok) throw new Error("Server antwortet mit " + r.status); const j = await r.json(); if (j.error) st("Fehler: " + j.error); return j; } catch (e) { st("Nicht gespeichert – " + e.message); return null; } }
async function load() { try { const r = await fetch(base + "/familie/daten", {cache:"no-store"}); D = await r.json(); render(); } catch (e) { st("Daten nicht geladen – " + e.message); } }
document.querySelectorAll(".nav button").forEach(b => b.onclick = () => { document.querySelectorAll(".nav button").forEach(x => x.classList.toggle("on", x === b)); document.querySelectorAll(".seite").forEach(s => s.classList.toggle("on", s.id === "s-" + b.dataset.s)); });
function render() {
  const E = D.export, C = D.config, P = C.personen;
  document.getElementById("hinweis").textContent = E.hinweis || "";
  document.getElementById("offen").innerHTML = E.offen.slice(0, 6).map(o => `<li>${fmt(o.datum)} ${esc(o.text)}</li>`).join("");
  document.getElementById("tage").innerHTML = E.tage.slice(0, 10).map(t => `<div class="tag ${t.heute ? "heute" : ""}"><div class="d">${t.wt} <small>${fmt(t.datum)}</small></div>
    ${t.kinder.map(k => `<div class="kind"><b>${esc(k.kind)}</b><div class="s">${k.status === "zuhause" ? "<em>zu Hause" + (k.text ? " – " + esc(k.text) : "") + "</em>" : k.status === "zu" ? "<em>" + esc(k.text) + "</em>" : k.status === "frei" ? `<button class="zeit" data-d="${t.datum}" data-k="${esc(k.kind)}" data-bis="">+ Abholen</button>` : `<button class="zeit ${k.zeit_geaendert ? "ge" : ""}" data-d="${t.datum}" data-k="${esc(k.kind)}" data-bis="${k.bis || ""}">${k.bis || "Zeit?"}</button> ` + esc(k.einrichtung || "") + (k.konflikt ? " <em>⚠ " + esc(k.konflikt) + "</em>" : "") + (k.ausnahme && k.text ? " · " + esc(k.text) : "")}</div>
      <div class="w">${P.map(p => `<button data-d="${t.datum}" data-k="${esc(k.kind)}" data-w="${esc(p)}" class="${k.status === "abholen" && k.wer === p ? "on" : ""}">${esc(p[0])}</button>`).join("")}<button class="zu ${k.status === "zuhause" ? "on" : ""}" data-d="${t.datum}" data-k="${esc(k.kind)}" data-w="zuhause">🏠</button></div></div>`).join("")}
    ${Object.entries(t.schule || {}).map(([p, s]) => `<div class="mit">🏫 ${esc(p)}: ${s.bloecke.map(b => b.von + "–" + b.bis + " " + esc(b.text)).join(" · ")} → Schluss ${s.bis}</div>`).join("")}
    ${t.mitnehmen.length ? `<div class="mit">🎒 ${esc(t.mitnehmen.join(" · "))}</div>` : ""}</div>`).join("");
  document.querySelectorAll("#tage .w button").forEach(b => b.onclick = async () => {
    const t = E.tage.find(x => x.datum === b.dataset.d); const k = t.kinder.find(x => x.kind === b.dataset.k);
    const schonSo = (b.dataset.w === "zuhause" && k.status === "zuhause") || (k.status === "abholen" && k.wer === b.dataset.w && k.ausnahme);
    const istPlan = k.status === "abholen" && k.wer === b.dataset.w && !k.ausnahme;
    if (istPlan) { st(b.dataset.w + " holt " + k.kind + " am " + t.wt + " laut Wochenplan – nichts zu ändern."); return; }
    let text = null, j;
    if (schonSo) { if (!confirm("Ausnahme für " + k.kind + " am " + t.wt + " entfernen – wieder Wochenplan?")) return; j = await post("ausnahme", {datum: b.dataset.d, kind: b.dataset.k, loeschen: true, von: wer()}); }
    else { text = prompt((b.dataset.w === "zuhause" ? k.kind + " bleibt zu Hause – Grund?" : b.dataset.w + " holt " + k.kind + " am " + t.wt + " ab – Grund (optional)?"), ""); if (text === null) return;
      j = await post("ausnahme", {datum: b.dataset.d, kind: b.dataset.k, wer: b.dataset.w, bis: k.ausnahme && k.zeit_geaendert ? k.bis : null, text, von: wer()}); }
    if (j) { D = j; render(); }
  });
  document.querySelectorAll("#tage button.zeit").forEach(b => b.onclick = async () => {
    const t = E.tage.find(x => x.datum === b.dataset.d); const k = t.kinder.find(x => x.kind === b.dataset.k);
    const neu = prompt("Abholzeit für " + k.kind + " am " + t.wt + " " + fmt(t.datum) + " (HH:MM)" + (k.status === "frei" ? " – wer abholt, danach antippen" : ""), b.dataset.bis || "16:00"); if (neu === null) return;
    if (!/^\d{1,2}:\d{2}$/.test(neu.trim())) { st("Bitte Uhrzeit als HH:MM."); return; }
    const j = await post("ausnahme", {datum: b.dataset.d, kind: b.dataset.k, wer: k.ausnahme && k.wer && k.status === "abholen" ? k.wer : "", bis: neu.trim(), text: k.ausnahme ? k.text : null, von: wer()});
    if (j) { D = j; render(); }
  });
  document.getElementById("termine").innerHTML = E.termine.length ? E.termine.map(t => `<div class="termin ${t.wer === "offen" && t.relevant ? "offen" : ""}"><div class="z">${t.wt}<br>${fmt(t.datum)}<br>${t.zeit || ""}</div><div><div class="t">${esc(t.titel)}</div>
    <div class="w">${["T", "J", "TJ"].map(w => `<button data-key="${esc(t.key)}" data-w="${w}" class="${t.wer === w ? "on" : ""}">${w === "TJ" ? "beide" : esc(C.kuerzel[w] || w)}</button>`).join("")}<button data-key="${esc(t.key)}" data-w="offen" class="${t.wer === "offen" ? "on" : ""}">offen</button><button class="b ${t.betreuung ? "on" : ""}" data-key="${esc(t.key)}" data-b="1" title="Betreuung nötig">👶</button></div></div></div>`).join("") : "<p class='hint'>Keine Termine in den nächsten drei Wochen" + (D.ics ? "" : " – ICS_URL ist nicht gesetzt") + ".</p>";
  document.querySelectorAll("#termine .w button").forEach(b => b.onclick = async () => { const t = E.termine.find(x => x.key === b.dataset.key); const j = await post("termin", b.dataset.b ? {key: b.dataset.key, betreuung: !t.betreuung, von: wer()} : {key: b.dataset.key, wer: b.dataset.w, von: wer()}); if (j) { D = j; render(); } });
  // Einstellungen
  const WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
  document.getElementById("plan").innerHTML = C.kinder.map((k, i) => `<div class="row" style="margin:.6rem 0 .2rem"><input value="${esc(k.name)}" data-kn="${i}" placeholder="Name"><input value="${esc(k.einrichtung || "")}" data-ke="${i}" placeholder="Einrichtung"></div>` + WT.slice(0, 5).map(w => { const p = (k.plan || {})[w] || {}; return `<div class="plan"><b>${w}</b><input type="time" value="${esc(p.bis || "")}" data-kb="${i}|${w}"><select data-kw="${i}|${w}"><option value="">– niemand –</option>${P.map(x => `<option ${p.wer === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></div>`; }).join("")).join("") + `<div class="btns"><button id="kindneu">＋ Kind</button></div>`;
  document.getElementById("kindneu").onclick = () => { C.kinder.push({name: "", einrichtung: "", plan: {}}); render(); };
  document.getElementById("sp").innerHTML = P.map(p => `<div style="margin:.4rem 0"><b>${esc(p)}</b>` + WT.map(w => `<div class="plan"><b>${w}</b><input value="${esc(((C.stundenplan || {})[p] || {})[w] || "")}" data-sp="${esc(p)}|${w}" placeholder="z. B. 7:30–9:00 Sp 08g; 13:30–15:00 Spa 11" style="grid-column:2/4"></div>`).join("") + `</div>`).join("");
  document.getElementById("mit").innerHTML = WT.map(w => `<div class="plan"><b>${w}</b><input value="${esc(((C.mitnehmen || {})[w] || []).join(", "))}" data-mit="${w}" placeholder="z. B. Noam: Sportbeutel" style="grid-column:2/4"></div>`).join("");
  document.getElementById("schliess").innerHTML = "<ul>" + (C.schliesstage || []).map((s, i) => `<li class="kind"><b>${fmt(s.von)}${s.bis && s.bis !== s.von ? "–" + fmt(s.bis) : ""}</b><span class="s">${esc(s.kind || "alle")} · ${esc(s.text || "")}</span><button data-sdel="${i}">✕</button></li>`).join("") + "</ul>";
  document.querySelectorAll("[data-sdel]").forEach(b => b.onclick = () => { C.schliesstage.splice(+b.dataset.sdel, 1); render(); });
  document.getElementById("s-kind").innerHTML = `<option value="">alle Kinder</option>` + C.kinder.map(k => `<option>${esc(k.name)}</option>`).join("");
  document.getElementById("betr").value = (C.betreuung || []).map(b => [b.name, b.tel].filter(Boolean).join(" ")).join("\n");
  const SP = C.sparplan || {rendite_pct: 5, kinder: {}}; document.getElementById("sp-rendite").value = SP.rendite_pct || 5;
  document.getElementById("spar").innerHTML = C.kinder.map(k => { const x = (SP.kinder || {})[k.name] || {}; return `<div style="margin:.6rem 0 .2rem"><b>${esc(k.name)}</b></div>
    <div class="plan"><b>geb.</b><input type="date" value="${esc(x.geburt || "")}" data-spg="${esc(k.name)}" style="grid-column:2/4"></div>
    <div class="plan"><b>Stand</b><input type="number" step="0.01" inputmode="decimal" value="${x.stand ?? ""}" data-sps="${esc(k.name)}" placeholder="€ heute"><input type="date" value="${esc(x.stand_datum || "")}" data-spd="${esc(k.name)}"></div>
    <div class="plan"><b>Rate</b><input type="number" step="1" inputmode="numeric" value="${x.rate ?? 100}" data-spr="${esc(k.name)}" placeholder="€/Monat"><input value="${esc(x.etfs || "")}" data-spe="${esc(k.name)}" placeholder="ETFs (Notiz)"></div>`; }).join("");
  document.getElementById("spar-prog").innerHTML = (E.sparplan || []).map(k => `<li>${esc(k.kind)}: ${Math.round(k.stand).toLocaleString("de-DE")} € heute → mit 18 ca. ${Math.round(k.prognose["5"]).toLocaleString("de-DE")} € (5 %), eingezahlt ${Math.round(k.eingezahlt).toLocaleString("de-DE")} €${k.achtzehn ? "" : " – Geburtsdatum fehlt"}</li>`).join("");
}
document.getElementById("sf").onsubmit = (e) => { e.preventDefault(); const C = D.config; const von = document.getElementById("s-von").value; if (!von) return; (C.schliesstage = C.schliesstage || []).push({von, bis: document.getElementById("s-bis").value || von, kind: document.getElementById("s-kind").value, text: document.getElementById("s-text").value}); document.getElementById("s-von").value = document.getElementById("s-bis").value = document.getElementById("s-text").value = ""; render(); st("Noch nicht gespeichert – unten auf ‚Einstellungen speichern' tippen.", "st2"); };
document.getElementById("save").onclick = async () => {
  const C = D.config; const WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
  document.querySelectorAll("[data-kn]").forEach(i => C.kinder[+i.dataset.kn].name = i.value.trim());
  document.querySelectorAll("[data-ke]").forEach(i => C.kinder[+i.dataset.ke].einrichtung = i.value.trim());
  C.kinder.forEach(k => k.plan = k.plan || {});
  document.querySelectorAll("[data-kb]").forEach(i => { const [n, w] = i.dataset.kb.split("|"); (C.kinder[+n].plan[w] = C.kinder[+n].plan[w] || {}).bis = i.value; });
  document.querySelectorAll("[data-kw]").forEach(i => { const [n, w] = i.dataset.kw.split("|"); (C.kinder[+n].plan[w] = C.kinder[+n].plan[w] || {}).wer = i.value; });
  C.kinder.forEach(k => { for (const w of WT) if (k.plan[w] && !k.plan[w].bis && !k.plan[w].wer) delete k.plan[w]; });
  C.kinder = C.kinder.filter(k => k.name);
  C.stundenplan = {}; document.querySelectorAll("[data-sp]").forEach(i => { const [p, w] = i.dataset.sp.split("|"); if (i.value.trim()) (C.stundenplan[p] = C.stundenplan[p] || {})[w] = i.value.trim(); });
  C.mitnehmen = {}; document.querySelectorAll("[data-mit]").forEach(i => C.mitnehmen[i.dataset.mit] = i.value.split(",").map(x => x.trim()).filter(Boolean));
  C.sparplan = {rendite_pct: parseFloat(document.getElementById("sp-rendite").value) || 5, kinder: {}};
  document.querySelectorAll("[data-spg]").forEach(i => { const n = i.dataset.spg; C.sparplan.kinder[n] = {geburt: i.value, stand: parseFloat(document.querySelector(`[data-sps="${n}"]`).value) || 0, stand_datum: document.querySelector(`[data-spd="${n}"]`).value || new Date().toISOString().slice(0, 10), rate: parseFloat(document.querySelector(`[data-spr="${n}"]`).value) || 0, etfs: document.querySelector(`[data-spe="${n}"]`).value.trim()}; });
  C.betreuung = document.getElementById("betr").value.split("\n").map(l => l.trim()).filter(Boolean).map(l => { const m = l.match(/^(.*?)\s*(\+?[\d\s\/-]{6,})?$/); return {name: (m && m[1] || l).trim(), tel: (m && m[2] || "").trim()}; });
  const j = await post("config", {config: C, von: wer()}); if (j) { D = j; render(); st("Gespeichert.", "st2"); }
};
load();
</script></body></html>"""
DOKUMENTE_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default"><meta name="apple-mobile-web-app-title" content="Dokumente"><title>homeOS · Dokumente</title>
<link rel="icon" type="image/svg+xml" href="../icon.svg"><link rel="apple-touch-icon" href="../icon-180.png"><link rel="manifest" href="../manifest.webmanifest">
<style>
:root{--fg:#0f2a4a;--muted:#5f7691;--line:#d9e3ee;--soft:#edf3f9;--good:#16a35a;--warn:#e3b000;--bad:#2a6fdb;--rot:#d64545;--mono:ui-monospace,Menlo,monospace}
body{margin:0;font-family:-apple-system,"Manrope",system-ui,sans-serif;color:var(--fg);background:#fff;padding:env(safe-area-inset-top) 16px 40px}
h1{font-size:1.1rem;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:1.2rem 0 .4rem;display:flex;justify-content:space-between;align-items:center}h1 span{font-family:var(--mono);font-size:.8rem;letter-spacing:0;text-transform:none}
h2{font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:var(--bad);margin:1.4rem 0 .5rem}
.up{display:grid;grid-template-columns:1fr 1fr;gap:.5rem;margin:.6rem 0}.up label{display:flex;flex-direction:column;align-items:center;gap:.2rem;padding:.9rem .5rem;border:1.5px dashed var(--line);border-radius:16px;font-weight:700;font-size:.9rem;background:var(--soft);cursor:pointer}.up label small{font-weight:500;color:var(--muted)}.up input{display:none}
.st{color:var(--muted);font-size:.9rem;min-height:1.2rem;margin:.3rem 0}.st.err{color:var(--rot)}
.such{display:flex;gap:.4rem;margin:.6rem 0}.such input{flex:1;font:inherit;font-size:1rem;padding:.65rem .8rem;border:1.5px solid var(--line);border-radius:12px}
.kats{display:flex;gap:.3rem;flex-wrap:wrap;margin:.4rem 0 .8rem}.kats button{font:inherit;font-size:.78rem;font-weight:700;padding:.35rem .6rem;border:1.5px solid var(--line);border-radius:999px;background:#fff;color:var(--muted)}.kats button.on{background:var(--fg);color:#fff;border-color:var(--fg)}
.frist{padding:.5rem .8rem;border-radius:12px;background:#fff5f5;border:1.5px solid #f3c9c9;font-size:.9rem;margin:.3rem 0}.frist b{color:var(--rot)}
ul{list-style:none;margin:0;padding:0}.dok{display:grid;grid-template-columns:2.6rem 1fr auto;gap:.6rem;align-items:center;padding:.6rem 0;border-bottom:1px solid var(--line);cursor:pointer}
.dok .ic{width:2.6rem;height:2.6rem;border-radius:10px;background:var(--soft);display:grid;place-items:center;font-size:1.2rem}.dok .t{font-weight:700}.dok .t small{display:block;font-weight:500;color:var(--muted);font-size:.8rem;line-height:1.4}.dok .r{font-family:var(--mono);font-size:.78rem;color:var(--muted);text-align:right;white-space:nowrap}.dok .r b{color:var(--rot)}
.detail{position:fixed;inset:0;background:#fff;overflow:auto;padding:env(safe-area-inset-top) 16px 40px;z-index:5}.detail[hidden]{display:none}
.detail .top{display:flex;justify-content:space-between;align-items:center;margin:1rem 0}.detail .top button{font:inherit;font-weight:700;padding:.5rem .9rem;border:1.5px solid var(--line);border-radius:999px;background:#fff}
.detail h3{margin:.4rem 0;font-size:1.3rem}.meta{display:grid;grid-template-columns:7rem 1fr;gap:.35rem .6rem;font-size:.95rem;margin:.8rem 0}.meta span{color:var(--muted)}
.meta input,.meta select,.meta textarea{font:inherit;font-size:.95rem;padding:.45rem .6rem;border:1.5px solid var(--line);border-radius:10px;width:100%;box-sizing:border-box;background:#fff}
.zus{padding:.8rem 1rem;border-radius:14px;background:var(--soft);line-height:1.5;font-size:.95rem}.aufg li{padding:.3rem 0;border-bottom:1px solid var(--line)}
.btns{display:flex;gap:.5rem;margin:1rem 0;flex-wrap:wrap}.btns button,.btns a{flex:1;text-align:center;font:inherit;font-weight:700;font-size:.9rem;padding:.75rem .5rem;border:1.5px solid var(--line);border-radius:14px;background:#fff;color:var(--fg);text-decoration:none}.btns .p{background:var(--fg);color:#fff;border-color:var(--fg)}.btns .del{color:var(--rot)}
details{margin:1rem 0}details pre{white-space:pre-wrap;font-size:.8rem;color:var(--muted);line-height:1.45;max-height:60vh;overflow:auto}
.hint{color:var(--muted);font-size:.85rem;line-height:1.5}
</style></head><body>
<h1>Dokumente <span id="ich"></span></h1>
<div class="up">
  <label>📷 Fotografieren<small>Brief, Zettel, Bescheid</small><input type="file" accept="image/*" capture="environment" id="f-cam" multiple></label>
  <label>📎 Datei wählen<small>PDF oder Foto</small><input type="file" accept="application/pdf,image/*" id="f-file" multiple></label>
</div>
<div class="st" id="st"></div>
<div id="fristen"></div>
<div class="such"><input id="q" placeholder="Suchen … (Titel, Absender, Inhalt)" enterkeyhint="search"></div>
<div class="kats" id="kats"></div>
<ul id="liste"></ul>
<p class="hint">Jedes Dokument wird gelesen (PDF-Text oder OCR), per KI zusammengefasst, einer Kategorie zugeordnet und auf Fristen/Aufgaben geprüft. Fristen erinnern beide Handys 3 Tage vorher, am Vortag und am Tag selbst. Originaldateien bleiben gespeichert.</p>
<div class="detail" id="detail" hidden></div>
<script>
const base = location.pathname.replace(/\/dokumente\/?$/, "");
let D = null, KAT = "", Q = "";
const wer = () => { try { return localStorage.getItem("ek-wer") || "Handy"; } catch(e) { return "Handy"; } };
document.getElementById("ich").textContent = wer();
const st = (t, err) => { const e = document.getElementById("st"); e.textContent = t || ""; e.className = "st" + (err ? " err" : ""); };
const esc = (t) => String(t || "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (iso) => iso ? iso.slice(8, 10) + "." + iso.slice(5, 7) + "." + iso.slice(0, 4) : "";
const eur = (v) => v == null ? "" : Number(v).toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
const ICON = { "Schule & Kita": "🏫", "Steuer": "🧾", "Versicherung": "🛡️", "Wohnung & WEG": "🏠", "Verträge & Abos": "📝", "Auto & Mobilität": "🚗", "Finanzen & Bank": "🏦", "Behörden": "🏛️", "Kinder": "🧒", "Sonstiges": "📄" };
async function api(path, body, method) { const r = await fetch(base + "/dokumente/" + path, body ? { method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }); if (!r.ok) throw new Error("Server antwortet mit " + r.status); return r.json(); }
async function load() { try { D = await api("liste?q=" + encodeURIComponent(Q) + "&kat=" + encodeURIComponent(KAT)); render(); } catch (e) { st("Nicht geladen – " + e.message, true); } }
function render() {
  const E = D.export || {};
  document.getElementById("fristen").innerHTML = (E.fristen || []).slice(0, 4).map(f => `<div class="frist" data-id="${f.id}"><b>${f.ueberfaellig ? "überfällig" : fmt(f.frist)}</b> · ${esc(f.titel)}${f.betrag ? " · " + eur(f.betrag) : ""}</div>`).join("");
  document.getElementById("kats").innerHTML = [`<button class="${KAT ? "" : "on"}" data-k="">Alle (${E.anzahl || 0})</button>`].concat((E.kategorien || []).map(k => `<button class="${KAT === k.name ? "on" : ""}" data-k="${esc(k.name)}">${ICON[k.name] || "📄"} ${esc(k.name)} ${k.anzahl}</button>`)).join("");
  document.querySelectorAll("#kats button").forEach(b => b.onclick = () => { KAT = b.dataset.k; load(); });
  document.getElementById("liste").innerHTML = (D.dokumente || []).map(d => `<li class="dok" data-id="${d.id}"><div class="ic">${ICON[d.kategorie] || "📄"}</div><div class="t">${esc(d.titel)}<small>${esc(d.absender || d.kategorie || "")}${d.kind ? " · " + esc(d.kind) : ""}${d.zusammenfassung ? "<br>" + esc(d.zusammenfassung).slice(0, 110) + (d.zusammenfassung.length > 110 ? "…" : "") : ""}</small></div><div class="r">${fmt(d.datum || d.at)}${d.frist && d.status === "offen" ? "<br><b>bis " + fmt(d.frist) + "</b>" : ""}${d.betrag ? "<br>" + eur(d.betrag) : ""}</div></li>`).join("") || `<li class="hint">Noch keine Dokumente${Q || KAT ? " für diese Suche" : " – oben fotografieren oder Datei wählen"}.</li>`;
  document.querySelectorAll(".dok, .frist").forEach(el => el.onclick = () => oeffnen(el.dataset.id));
}
async function oeffnen(id) {
  const d = await api("eins?id=" + id); const el = document.getElementById("detail"); el.hidden = false; window.scrollTo(0, 0);
  const opt = (v) => ["Schule & Kita", "Steuer", "Versicherung", "Wohnung & WEG", "Verträge & Abos", "Auto & Mobilität", "Finanzen & Bank", "Behörden", "Kinder", "Sonstiges"].map(k => `<option ${k === v ? "selected" : ""}>${k}</option>`).join("");
  el.innerHTML = `<div class="top"><button id="zurueck">‹ Zurück</button><span class="hint">${esc(d.von || "")} · ${fmt(d.at)}</span></div>
    <h3>${esc(d.titel)}</h3>
    <div class="zus">${esc(d.zusammenfassung || "Keine Zusammenfassung – KI nicht eingerichtet oder Text nicht lesbar.")}</div>
    ${(d.aufgaben || []).length ? `<h2>Aufgaben</h2><ul class="aufg">${d.aufgaben.map(a => `<li>☐ ${esc(a)}</li>`).join("")}</ul>` : ""}
    <h2>Angaben</h2>
    <div class="meta"><span>Titel</span><input id="e-titel" value="${esc(d.titel)}"><span>Kategorie</span><select id="e-kat">${opt(d.kategorie)}</select><span>Absender</span><input id="e-abs" value="${esc(d.absender || "")}">
      <span>Datum</span><input type="date" id="e-datum" value="${d.datum || ""}"><span>Frist</span><input type="date" id="e-frist" value="${d.frist || ""}"><span>Betrag €</span><input type="number" step="0.01" inputmode="decimal" id="e-betrag" value="${d.betrag ?? ""}">
      <span>Kind</span><input id="e-kind" value="${esc(d.kind || "")}" list="kinder"><datalist id="kinder"><option>Noam</option><option>Ella</option></datalist><span>Status</span><select id="e-status"><option value="offen" ${d.status === "offen" ? "selected" : ""}>offen (Frist/Aufgabe)</option><option value="erledigt" ${d.status === "erledigt" ? "selected" : ""}>erledigt</option><option value="abgelegt" ${d.status === "abgelegt" ? "selected" : ""}>nur abgelegt</option></select>
      <span>Notiz</span><textarea id="e-notiz" rows="2">${esc(d.notiz || "")}</textarea></div>
    <div class="btns"><button class="p" id="speichern">Speichern</button>${d.status === "offen" ? `<button id="erledigt">✓ Erledigt</button>` : ""}</div>
    <div class="btns">${(d.dateien || []).map(f => `<a href="${base}/dokumente/datei/${f.id}" target="_blank">📎 ${esc(f.name)} (${Math.round(f.groesse / 1024)} KB)</a>`).join("")}</div>
    <details><summary class="hint">Gelesener Text (${d.seiten || 1} Seite${d.seiten > 1 ? "n" : ""})</summary><pre>${esc(d.text || "–")}</pre></details>
    <div class="btns"><button class="del" id="loeschen">Dokument löschen</button></div>`;
  document.getElementById("zurueck").onclick = () => { el.hidden = true; load(); };
  document.getElementById("speichern").onclick = async () => { await api("edit", { id, titel: v("e-titel"), kategorie: v("e-kat"), absender: v("e-abs"), datum: v("e-datum") || null, frist: v("e-frist") || null, betrag: v("e-betrag") ? parseFloat(v("e-betrag")) : null, kind: v("e-kind") || null, status: v("e-status"), notiz: v("e-notiz"), von: wer() }); el.hidden = true; st("Gespeichert."); load(); };
  const er = document.getElementById("erledigt"); if (er) er.onclick = async () => { await api("edit", { id, status: "erledigt", von: wer() }); el.hidden = true; st("Als erledigt markiert."); load(); };
  document.getElementById("loeschen").onclick = async () => { if (!confirm("Dokument und Datei endgültig löschen?")) return; await api("del", { id, von: wer() }); el.hidden = true; st("Gelöscht."); load(); };
}
const v = (id) => document.getElementById(id).value.trim();
async function hochladen(files) {
  for (const f of files) {
    st(`Lese „${f.name}" …`);
    try {
      let b64, typ = f.type || "application/octet-stream", name = f.name;
      if (typ.startsWith("image/")) { b64 = await new Promise((res) => { const img = new Image(); img.onload = () => { const c = document.createElement("canvas"); const s = Math.min(1, 2000 / Math.max(img.width, img.height)); c.width = img.width * s; c.height = img.height * s; c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); res(c.toDataURL("image/jpeg", 0.85).split(",")[1]); }; img.src = URL.createObjectURL(f); }); typ = "image/jpeg"; name = name.replace(/\.(heic|png|webp)$/i, ".jpg"); }
      else { b64 = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result.split(",")[1]); r.onerror = rej; r.readAsDataURL(f); }); }
      const j = await api("upload", { name, typ, daten: b64, von: wer() });
      if (j.error) throw new Error(j.error);
      st(`„${j.dokument.titel}" → ${j.dokument.kategorie}${j.dokument.frist ? " · Frist " + fmt(j.dokument.frist) : ""}`);
    } catch (e) { st("Fehler bei " + f.name + ": " + e.message, true); }
  }
  load();
}
document.getElementById("f-cam").onchange = (e) => hochladen([...e.target.files]); document.getElementById("f-file").onchange = (e) => hochladen([...e.target.files]);
document.getElementById("q").oninput = (e) => { Q = e.target.value; clearTimeout(window._qt); window._qt = setTimeout(load, 300); };
load();
</script></body></html>"""
LISTEN_CSS = r"""
:root{--fg:#0f2a4a;--muted:#5f7691;--line:#d9e3ee;--soft:#edf3f9;--good:#16a35a;--bad:#2a6fdb;--rot:#d64545;--mono:ui-monospace,Menlo,monospace}
body{margin:0;font-family:-apple-system,"Manrope",system-ui,sans-serif;color:var(--fg);background:#fff;padding:env(safe-area-inset-top) 16px 48px}
h1{font-size:1.1rem;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:1.2rem 0 .6rem;display:flex;justify-content:space-between;align-items:center}h1 span{font-family:var(--mono);font-size:.8rem;letter-spacing:0;text-transform:none}
.add{display:flex;gap:.4rem;margin:.6rem 0 1rem}.add input{flex:1;font:inherit;font-size:1.05rem;padding:.75rem .9rem;border:1.5px solid var(--line);border-radius:14px;min-width:0}.add button{font:inherit;font-weight:700;font-size:1.3rem;width:3.2rem;border:0;border-radius:14px;background:var(--fg);color:#fff}
ul{list-style:none;margin:0;padding:0}li{display:grid;grid-template-columns:2rem 1fr auto;gap:.6rem;align-items:center;padding:.55rem 0;border-bottom:1px solid var(--line);font-size:1.1rem}
li i{width:1.5rem;height:1.5rem;border:2px solid var(--line);border-radius:7px;display:block;cursor:pointer}li.done i{background:var(--good);border-color:var(--good);position:relative}li.done i::after{content:"";position:absolute;left:.42rem;top:.12rem;width:.35rem;height:.75rem;border:solid #fff;border-width:0 3px 3px 0;transform:rotate(45deg)}
li.done .t{color:var(--muted);text-decoration:line-through}li .t small{display:block;font-size:.72rem;color:var(--muted);text-decoration:none}li button{border:0;background:none;color:var(--muted);font-size:1.1rem;padding:.2rem .4rem}
h2{font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:var(--bad);margin:1.4rem 0 .5rem;display:flex;justify-content:space-between}h2 button{font:inherit;font-size:.75rem;letter-spacing:0;text-transform:none;border:0;background:none;color:var(--muted)}
.st{color:var(--muted);font-size:.9rem;min-height:1.2rem;margin:.3rem 0}.hint{color:var(--muted);font-size:.85rem;line-height:1.5}
.listen li{grid-template-columns:2.2rem 1fr auto;cursor:pointer}.listen .ic{font-size:1.3rem;text-align:center}.listen .n{font-weight:700}.listen .n small{font-weight:500}.listen .z{font-family:var(--mono);color:var(--muted);font-size:.85rem}
.btns{display:flex;gap:.5rem;margin:.8rem 0;flex-wrap:wrap}.btns button,.btns a{flex:1;text-align:center;font:inherit;font-weight:700;font-size:.9rem;padding:.7rem .5rem;border:1.5px solid var(--line);border-radius:14px;background:#fff;color:var(--fg);text-decoration:none}.btns .p{background:var(--fg);color:#fff;border-color:var(--fg)}.btns .del{color:var(--rot)}
.top{display:flex;align-items:center;gap:.6rem;margin:1rem 0 .4rem}.top button{font:inherit;font-weight:700;padding:.45rem .8rem;border:1.5px solid var(--line);border-radius:999px;background:#fff}.top h1{margin:0;flex:1}
form.neu{display:grid;grid-template-columns:1fr auto auto;gap:.4rem;margin:.6rem 0 1rem}form.neu input,form.neu select{font:inherit;font-size:1rem;padding:.65rem .8rem;border:1.5px solid var(--line);border-radius:12px;min-width:0}form.neu button{font:inherit;font-weight:700;padding:.65rem .9rem;border:0;border-radius:12px;background:var(--good);color:#fff}
"""

LISTEN_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Listen"><title>homeOS · Listen</title>
<link rel="icon" type="image/svg+xml" href="../icon.svg"><link rel="apple-touch-icon" href="../icon-180.png"><link rel="manifest" href="../manifest.webmanifest">
<style>__CSS__</style></head><body>
<div id="uebersicht">
<h1>Listen <span id="ich"></span></h1>
<form class="neu" id="neu"><input id="n-name" placeholder="Neue Liste, z. B. Einkauf für Mama" required><select id="n-typ"><option value="einkauf">🛒 Einkauf</option><option value="todo">☑️ To-do</option><option value="pack">🧳 Packen</option><option value="sonst">📋 Sonstiges</option></select><button>＋</button></form>
<ul class="listen" id="listen"></ul>
<p class="hint">Jede Liste hat einen Teilen-Link: wer ihn hat, kann die Liste ohne Anmeldung öffnen, Punkte ergänzen und abhaken – z. B. Oma per WhatsApp schicken. Änderungen von außen kommen als Push.</p>
</div>
<div id="detail" hidden></div>
<div class="st" id="st"></div>
<script>
const base = location.pathname.replace(/\/listen\/?$/, "");
let D = null, L = null;
const wer = () => { try { return localStorage.getItem("ek-wer") || "Handy"; } catch(e) { return "Handy"; } };
document.getElementById("ich").textContent = wer();
const st = (t) => document.getElementById("st").textContent = t || "";
const esc = (t) => String(t || "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
async function api(path, body) { try { const r = await fetch(base + "/listen/" + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...body, von: wer() }) } : { cache: "no-store" }); if (!r.ok) throw new Error("Server antwortet mit " + r.status); const j = await r.json(); if (j.error) st("Fehler: " + j.error); return j; } catch (e) { st("Nicht gespeichert – " + e.message); return null; } }
async function load() { const j = await api("daten"); if (!j) return; D = j; if (L) { L = (D.listen || []).find(x => x.id === L.id) || null; } L ? renderDetail() : renderListen(); }
function renderListen() {
  document.getElementById("uebersicht").hidden = false; document.getElementById("detail").hidden = true;
  document.getElementById("listen").innerHTML = (D.listen || []).map(l => { const offen = l.items.filter(i => !i.done).length; return `<li data-id="${l.id}"><span class="ic">${l.icon}</span><div class="n">${esc(l.name)}<small>${offen ? offen + " offen" : "alles erledigt"}${l.geaendert ? " · " + l.geaendert.slice(8, 10) + "." + l.geaendert.slice(5, 7) + ". " + l.geaendert.slice(11, 16) : ""}</small></div><span class="z">${offen}</span></li>`; }).join("") || `<li class="hint">Noch keine Liste – oben anlegen.</li>`;
  document.querySelectorAll("#listen li[data-id]").forEach(li => li.onclick = () => { L = D.listen.find(x => x.id === li.dataset.id); renderDetail(); });
}
function renderDetail() {
  document.getElementById("uebersicht").hidden = true; const el = document.getElementById("detail"); el.hidden = false;
  const link = location.origin + "/l/" + L.token; const offen = L.items.filter(i => !i.done), done = L.items.filter(i => i.done);
  const row = (i) => `<li class="${i.done ? "done" : ""}" data-i="${i.id}"><i></i><div class="t">${esc(i.text)}<small>${esc(i.von || "")}${i.done && i.done_von ? " · ✓ " + esc(i.done_von) : ""}</small></div><button data-del="${i.id}">✕</button></li>`;
  el.innerHTML = `<div class="top"><button id="zurueck">‹</button><h1>${L.icon} ${esc(L.name)} <span>${offen.length} offen</span></h1></div>
    <div class="add"><input id="add" placeholder="Hinzufügen … (mehrere mit Komma)" enterkeyhint="done" autocomplete="off"><button id="addb">＋</button></div>
    <ul id="items">${offen.map(row).join("")}</ul>
    ${done.length ? `<h2>Erledigt <button id="clear">entfernen</button></h2><ul id="done">${done.map(row).join("")}</ul>` : ""}
    <div class="btns"><button class="p" id="teilen">🔗 Link teilen</button><a href="https://wa.me/?text=${encodeURIComponent(L.name + ": " + link)}" target="_blank">WhatsApp</a></div>
    <p class="hint">Teilen-Link: <span style="font-family:var(--mono);word-break:break-all">${link}</span></p>
    <div class="btns"><button id="umbenennen">Umbenennen</button><button class="del" id="loeschen">Liste löschen</button></div>`;
  document.getElementById("zurueck").onclick = () => { L = null; renderListen(); };
  const add = async () => { const t = document.getElementById("add").value.trim(); if (!t) return; document.getElementById("add").value = ""; const j = await api("add", { id: L.id, text: t }); if (j) { D = j; L = D.listen.find(x => x.id === L.id); renderDetail(); document.getElementById("add").focus(); } };
  document.getElementById("addb").onclick = add; document.getElementById("add").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } };
  el.querySelectorAll("li i").forEach(i => i.onclick = async () => { const li = i.closest("li"); const it = L.items.find(x => x.id === li.dataset.i); const j = await api("toggle", { id: L.id, item: it.id, done: !it.done }); if (j) { D = j; L = D.listen.find(x => x.id === L.id); renderDetail(); } });
  el.querySelectorAll("button[data-del]").forEach(b => b.onclick = async () => { const j = await api("item/del", { id: L.id, item: b.dataset.del }); if (j) { D = j; L = D.listen.find(x => x.id === L.id); renderDetail(); } });
  const cl = document.getElementById("clear"); if (cl) cl.onclick = async () => { const j = await api("clear", { id: L.id }); if (j) { D = j; L = D.listen.find(x => x.id === L.id); renderDetail(); } };
  document.getElementById("teilen").onclick = async () => { try { if (navigator.share) await navigator.share({ title: L.name, text: "Unsere Liste „" + L.name + "“", url: link }); else { await navigator.clipboard.writeText(link); st("Link kopiert."); } } catch (e) {} };
  document.getElementById("umbenennen").onclick = async () => { const n = prompt("Neuer Name", L.name); if (!n) return; const j = await api("edit", { id: L.id, name: n }); if (j) { D = j; L = D.listen.find(x => x.id === L.id); renderDetail(); } };
  document.getElementById("loeschen").onclick = async () => { if (!confirm("Liste „" + L.name + "“ löschen?")) return; const j = await api("del", { id: L.id }); if (j) { D = j; L = null; renderListen(); } };
}
document.getElementById("neu").onsubmit = async (e) => { e.preventDefault(); const j = await api("neu", { name: document.getElementById("n-name").value, typ: document.getElementById("n-typ").value }); if (j) { D = j; document.getElementById("n-name").value = ""; L = D.listen.find(x => x.id === j.neu_id) || null; L ? renderDetail() : renderListen(); } };
load(); setInterval(load, 20000);
</script></body></html>""".replace("__CSS__", LISTEN_CSS)

LISTE_OEFFENTLICH_PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Liste</title>
<meta name="robots" content="noindex"><link rel="icon" type="image/svg+xml" href="/icon.svg">
<style>__CSS__ body{padding-top:.5rem}.name{margin:.8rem 0 .2rem;font-size:.95rem;color:var(--muted)}.name input{font:inherit;font-size:1rem;padding:.5rem .7rem;border:1.5px solid var(--line);border-radius:10px;width:10rem}</style></head><body>
<h1 id="titel">Liste</h1>
<div class="name">Ich bin: <input id="name" placeholder="Name"></div>
<div class="add"><input id="add" placeholder="Hinzufügen …" enterkeyhint="done" autocomplete="off"><button id="addb">＋</button></div>
<ul id="items"></ul>
<div id="donewrap"></div>
<div class="st" id="st"></div>
<p class="hint">Gemeinsame Liste aus homeOS. Abhaken oder hinzufügen – die Familie sieht es sofort.</p>
<script>
const token = location.pathname.split("/l/")[1].split("/")[0]; let L = null;
const esc = (t) => String(t || "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const st = (t) => document.getElementById("st").textContent = t || "";
const nameEl = document.getElementById("name"); try { nameEl.value = localStorage.getItem("liste_name") || ""; } catch (e) {} nameEl.onchange = () => { try { localStorage.setItem("liste_name", nameEl.value.trim()); } catch (e) {} };
const wer = () => nameEl.value.trim() || "Gast";
async function api(path, body) { try { const r = await fetch("/l/" + token + "/" + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...body, von: wer() }) } : { cache: "no-store" }); if (!r.ok) throw new Error(r.status === 404 ? "Liste nicht gefunden" : "Server antwortet mit " + r.status); return r.json(); } catch (e) { st(e.message); return null; } }
function render() {
  document.getElementById("titel").innerHTML = `${L.icon} ${esc(L.name)} <span>${L.items.filter(i => !i.done).length} offen</span>`; document.title = L.name;
  const row = (i) => `<li class="${i.done ? "done" : ""}" data-i="${i.id}"><i></i><div class="t">${esc(i.text)}<small>${esc(i.von || "")}${i.done && i.done_von ? " · ✓ " + esc(i.done_von) : ""}</small></div><span></span></li>`;
  document.getElementById("items").innerHTML = L.items.filter(i => !i.done).map(row).join("") || `<li class="hint">Nichts offen.</li>`;
  const d = L.items.filter(i => i.done); document.getElementById("donewrap").innerHTML = d.length ? `<h2>Erledigt</h2><ul>${d.map(row).join("")}</ul>` : "";
  document.querySelectorAll("li i").forEach(i => i.onclick = async () => { const it = L.items.find(x => x.id === i.closest("li").dataset.i); const j = await api("toggle", { item: it.id, done: !it.done }); if (j) { L = j; render(); } });
}
async function load() { const j = await api("daten"); if (j) { L = j; render(); } }
const add = async () => { const t = document.getElementById("add").value.trim(); if (!t) return; document.getElementById("add").value = ""; const j = await api("add", { text: t }); if (j) { L = j; render(); } };
document.getElementById("addb").onclick = add; document.getElementById("add").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } };
load(); setInterval(load, 15000);
</script></body></html>""".replace("__CSS__", LISTEN_CSS)

class H(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png"}
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)
    # --- Zugang: geheimer Pfad /<TOKEN>/... ODER Cookie nach PIN-Eingabe auf der Startseite ---
    def _cookie_ok(self):
        c = self.headers.get("Cookie", "")
        m = re.search(r"(?:^|;\s*)tafel=([0-9a-f]+)", c)
        return bool(m) and hmac.compare_digest(m[1], COOKIE_SECRET)
    def _rel(self):
        """Pfad ohne Token-Präfix, oder None wenn kein Zugang."""
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        prefix = "/" + TOKEN
        if path == prefix or path.startswith(prefix + "/"):
            return path[len(prefix):] or "/"
        if self._cookie_ok():
            return path
        return None
    def translate_path(self, path):
        rel = self._rel()
        if rel is None:
            return os.path.join(ROOT, "__forbidden__")
        if rel == "/":
            rel = "/index.html"
        rel = posixpath.normpath(rel)
        full = os.path.join(ROOT, rel.lstrip("/"))
        return full if full.startswith(ROOT) else os.path.join(ROOT, "__forbidden__")
    def _einkauf_path(self):
        rel = self._rel()
        return rel[len("/einkauf"):] if rel and rel.startswith("/einkauf") else None
    def _html(self, body, code=200, extra=()):
        b = body.encode("utf-8")
        self.send_response(code)
        for k, v in extra:
            self.send_header(k, v)
        self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        path0 = self.path.split("?", 1)[0]
        if path0.startswith("/l/"):
            return self._liste_oeffentlich(path0)
        if path0 in ("/icon.svg", "/icon-180.png", "/icon-192.png", "/icon-512.png"):
            self.path = "/" + TOKEN + path0
        rel = self._rel()
        if rel is None:
            path = self.path.split("?", 1)[0]
            if PIN and path in ("/", "/index.html", "/einkauf", "/einkauf/", "/haushalt", "/haushalt/", "/essen", "/essen/", "/familie", "/familie/", "/dokumente", "/dokumente/", "/listen", "/listen/", "/login"):
                return self._html(LOGIN_PAGE.replace("__MSG__", ""))
            self.send_response(404); self.end_headers(); return
        if rel == "/status":
            st = {"speicher": "datei", "pfad": os.environ.get("EINKAUF_STATE"), "mongodb_uri_gesetzt": bool(os.environ.get("MONGODB_URI")), "mongodb": None,
                  "pin": bool(PIN), "franklin_login": bool(os.environ.get("FRANKLIN_LOGIN")), "ki": LLM.anbieter()}
            if os.environ.get("MONGODB_URI"):
                try:
                    d = EINKAUF.SPEICHER.db(); d.command("ping")
                    st["speicher"] = "mongodb"; st["mongodb"] = {"db": d.name, "collections": {c: d[c].estimated_document_count() for c in sorted(d.list_collection_names())}}
                except Exception as e:
                    st["mongodb"] = f"FEHLER: {type(e).__name__}: {str(e)[:200]}"
            return self._json(st)
        if rel.startswith("/enocoo/erkunden"):
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
            try:
                import enocoo_fetch as EF
                return self._json(EF.erkunden(pfad=(q.get("pfad") or [None])[0], roh=bool(q.get("roh")), vorher=(q.get("vorher") or [None])[0], ajax=bool(q.get("ajax"))))
            except Exception as e:
                return self._json({"fehler": f"{type(e).__name__}: {str(e)[:300]}"})
        if rel == "/logout":
            return self._html("<meta http-equiv=refresh content='0;url=/'>Abgemeldet.", extra=[("Set-Cookie", "tafel=; Max-Age=0; Path=/")])
        if rel in ("/haushalt", "/haushalt/"):
            return self._html(HAUSHALT_PAGE)
        if rel in ("/essen", "/essen/"):
            return self._html(ESSEN_PAGE)
        if rel in ("/familie", "/familie/"):
            return self._html(FAMILIE_PAGE)
        if rel in ("/dokumente", "/dokumente/"):
            return self._html(DOKUMENTE_PAGE)
        if rel in ("/listen", "/listen/"):
            return self._html(LISTEN_PAGE)
        if rel == "/listen/daten":
            with LOCK:
                return self._json(self._listen_out())
        if rel.startswith("/dokumente/"):
            return self._dokumente_get(rel)
        if rel == "/familie/daten":
            with LOCK:
                return self._json(self._familie_out())
        if rel == "/essen/plan":
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
            try: off = int((q.get("off") or ["0"])[0])
            except ValueError: off = 0
            return self._json(self._essen_out(off))
        sub = self._einkauf_path()
        if sub in ("", "/"):
            body = PHONE_PAGE.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        if sub == "/add" and "text=" in (self.path.split("?", 1) + [""])[1]:
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1])
            return self._apply(q.get("text", [""])[0], who=(q.get("wer", [""])[0].strip()[:20] or "Handy"))
        if sub and sub.startswith("/ean/"):
            return self._json(ean_lookup(sub[5:]))
        if sub == "/push/key":
            return self._json({"key": _push_keys()["public"]})
        super().do_GET()
    def _essen_out(self, off=0, reply=None):
        import datetime as _dt
        d = _dt.date.today() + _dt.timedelta(days=7 * off)
        out = {"plan": ESSEN.plan(d), "rezepte": [{"id": r["id"], "name": r["name"], "zutaten": r["zutaten"], "zuletzt": r.get("zuletzt")} for r in ESSEN.rezepte()], "ki": bool(LLM.anbieter()), "off": off}
        try:
            E = json.load(open(os.path.join(ROOT, "essen.json"), encoding="utf-8")); out["rueckblick"] = E.get("rueckblick")
        except Exception: pass
        if reply is not None: out["reply"] = reply
        return out
    def _essen(self, rel):
        import datetime as _dt
        n = int(self.headers.get("Content-Length") or 0)
        if n > 200_000:
            self.send_response(413); self.end_headers(); return
        try: form = json.loads(self.rfile.read(n).decode("utf-8", "ignore") or "{}")
        except Exception: form = {}
        wer = (form.get("wer") or "Handy").strip()[:20]
        def off_von(datum):
            try:
                d = _dt.date.fromisoformat(datum); heute = _dt.date.today()
                return ((d - _dt.timedelta(days=d.weekday())) - (heute - _dt.timedelta(days=heute.weekday()))).days // 7
            except Exception: return 0
        with LOCK:
            try:
                if rel == "/essen/set":
                    ESSEN.setze(form.get("datum"), form.get("gericht", ""), wer)
                    out = self._essen_out(off_von(form.get("datum")))
                elif rel == "/essen/rezept":
                    ESSEN.rezept_speichern(form.get("name", ""), form.get("zutaten", ""))
                    out = self._essen_out(0)
                elif rel == "/essen/rezept/del":
                    ESSEN.rezept_entfernen(form.get("id", ""))
                    out = self._essen_out(0)
                elif rel == "/essen/vorschlag":
                    d = _dt.date.fromisoformat(form.get("woche")) if form.get("woche") else _dt.date.today()
                    neu = ESSEN.vorschlag(d)
                    out = self._essen_out(off_von(d.isoformat()), reply=(f"{len(neu)} Tage gefüllt: " + ", ".join(x["gericht"] for x in neu)) if neu else "Keine freien Tage.")
                elif rel == "/essen/liste":
                    zut = ESSEN.zutaten(datum=form.get("datum"), woche=form.get("woche"))
                    st = EINKAUF.load(); vorhanden = {i["name"].lower() for i in st["items"]}
                    neu = [z for z in zut if z.lower() not in vorhanden]
                    if neu:
                        EINKAUF.apply_message(st, ", ".join(neu), wer); EINKAUF.save(st); EINKAUF.export(st, os.path.join(ROOT, "einkauf.json"))
                        try: push_event(wer, "dazu", ", ".join(neu))
                        except Exception as e: print("push essen:", e, flush=True)
                    out = self._essen_out(0, reply=(f"{len(neu)} Zutaten auf die Liste: " + ", ".join(neu)) if neu else ("Alles schon auf der Liste." if zut else "Keine Zutaten hinterlegt."))
                else:
                    self.send_response(404); self.end_headers(); return
                try: ESSEN.export(os.path.join(ROOT, "essen.json"))
                except Exception as e: print("essen export:", e, flush=True)
            except Exception as e:
                return self._json({"error": f"{type(e).__name__}: {str(e)[:200]}", **self._essen_out(0)})
        return self._json(out)
    def _familie_out(self, reply=None):
        out = {"export": FAMILIE.export(os.path.join(ROOT, "familie.json")), "config": FAMILIE.config(), "ics": bool(os.environ.get("ICS_URL"))}
        if reply is not None: out["reply"] = reply
        return out
    def _familie(self, rel):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 200_000:
            self.send_response(413); self.end_headers(); return
        try: form = json.loads(self.rfile.read(n).decode("utf-8", "ignore") or "{}")
        except Exception: form = {}
        von = (form.get("von") or "Handy").strip()[:20]
        with LOCK:
            try:
                if rel == "/familie/ausnahme":
                    kind, datum = form.get("kind"), form.get("datum")
                    a = FAMILIE.ausnahme_setzen(datum, kind, form.get("wer", ""), form.get("bis"), form.get("text"), von, loeschen=bool(form.get("loeschen")))
                    d = _dt_de(datum); grund = f" ({form.get('text')})" if form.get("text") else ""
                    if form.get("loeschen"): txt = f"Ausnahme für {kind} am {d} entfernt – es gilt wieder der Wochenplan"
                    elif form.get("wer") == "zuhause": txt = f"{kind} bleibt am {d} zu Hause{grund}"
                    elif form.get("wer"): txt = f"{form.get('wer')} holt {kind} am {d}" + (f" um {form.get('bis')}" if form.get("bis") else "") + f" ab{grund}"
                    else: txt = f"{kind} am {d}: Abholzeit {form.get('bis')}{grund}" if form.get("bis") else f"{kind} am {d}: {form.get('text')}"
                    push_sofort(von, f"{von}: Abholen", txt, url="familie/")
                    out = self._familie_out()
                elif rel == "/familie/termin":
                    z = FAMILIE.zuordnung_setzen(form.get("key", ""), form.get("wer"), form.get("betreuung"), form.get("notiz"), von)
                    titel = (form.get("key") or "").split("|", 1)[-1]
                    kz = FAMILIE.config().get("kuerzel", {})
                    if form.get("wer"):
                        w = form["wer"]; name = "offen" if w == "offen" else " + ".join(kz.get(c, c) for c in w)
                        push_sofort(von, f"{von}: Termin", f"{titel}: {name}", url="familie/")
                    elif form.get("betreuung") is not None:
                        push_sofort(von, f"{von}: Termin", f"{titel}: Betreuung {'nötig' if form.get('betreuung') else 'geklärt'}", url="familie/")
                    out = self._familie_out()
                elif rel == "/familie/config":
                    c = form.get("config") or {}
                    if not isinstance(c, dict) or not c.get("kinder"): raise ValueError("Konfiguration unvollständig")
                    alt = FAMILIE.config(); aend = []
                    altk = {k["name"]: k for k in alt.get("kinder", [])}
                    for k in c["kinder"]:
                        ak = altk.get(k["name"], {}); 
                        for w in ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"):
                            n, o = (k.get("plan") or {}).get(w) or {}, (ak.get("plan") or {}).get(w) or {}
                            if (n.get("bis"), n.get("wer")) != (o.get("bis"), o.get("wer")) and (n or o):
                                aend.append(f"{k['name']} {w} " + (f"{n.get('bis') or '–'} {n.get('wer') or 'niemand'}" if n else "kein Abholen"))
                    if (c.get("stundenplan") or {}) != (alt.get("stundenplan") or {}): aend.append("Stundenplan")
                    if (c.get("schliesstage") or []) != (alt.get("schliesstage") or []): aend.append("Schließtage")
                    for n, k in ((c.get("sparplan") or {}).get("kinder") or {}).items():
                        a = ((alt.get("sparplan") or {}).get("kinder") or {}).get(n) or {}
                        if (k.get("stand"), k.get("rate")) != (a.get("stand"), a.get("rate")): aend.append(f"Sparplan {n}: {k.get('stand')} € · {k.get('rate')} €/Monat")
                    FAMILIE.config_speichern(c)
                    if aend: push_sofort(von, f"{von}: Wochenplan geändert", "; ".join(aend)[:300], url="familie/")
                    out = self._familie_out(reply="gespeichert" + (f" – {len(aend)} Änderung(en) gemeldet" if aend else ""))
                else:
                    self.send_response(404); self.end_headers(); return
            except Exception as e:
                return self._json({"error": f"{type(e).__name__}: {str(e)[:200]}", **self._familie_out()})
        return self._json(out)
    def _dokumente_out(self):
        return DOK.export(os.path.join(ROOT, "dokumente.json"))
    def _dokumente_get(self, rel):
        q = urllib.parse.parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
        g = lambda k: (q.get(k) or [""])[0]
        if rel == "/dokumente/liste":
            with LOCK:
                return self._json({"export": self._dokumente_out(), "dokumente": DOK.suchen(g("q") or None, g("kat") or None, g("kind") or None)})
        if rel == "/dokumente/eins":
            d = DOK.holen(g("id"))
            if not d: self.send_response(404); self.end_headers(); return
            return self._json(d)
        if rel.startswith("/dokumente/datei/"):
            r = DOK.datei_lesen(rel.rsplit("/", 1)[-1])
            if not r: self.send_response(404); self.end_headers(); return
            daten, name, typ = r
            self.send_response(200); self.send_header("Content-Type", typ or "application/octet-stream"); self.send_header("Content-Length", str(len(daten)))
            self.send_header("Content-Disposition", "inline; filename*=UTF-8''" + urllib.parse.quote(name or "dokument")); self.send_header("Cache-Control", "private, max-age=3600"); self.end_headers()
            self.wfile.write(daten); return
        self.send_response(404); self.end_headers()
    def _dokumente(self, rel):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 30_000_000:
            self.send_response(413); self.end_headers(); return
        try: form = json.loads(self.rfile.read(n).decode("utf-8", "ignore") or "{}")
        except Exception: form = {}
        von = (form.get("von") or "Handy").strip()[:20]
        try:
            if rel == "/dokumente/upload":
                import base64 as _b64
                daten = _b64.b64decode(form.get("daten") or "")
                if not daten: raise ValueError("Keine Datei")
                typ = form.get("typ") or "application/octet-stream"
                if typ not in ("application/pdf", "image/jpeg", "image/png"): raise ValueError("Nur PDF oder Foto (JPEG/PNG)")
                kinder = tuple(k["name"] for k in FAMILIE.config().get("kinder", [])) or ("Noam", "Ella")
                d = DOK.hinzufuegen(daten, (form.get("name") or "dokument")[:120], typ, von, kinder)
                with LOCK: self._dokumente_out()
                txt = f"{d['titel']} → {d['kategorie']}" + (f" · Frist {_dt_de(d['frist'])}" if d.get("frist") else "") + (f" · {d['betrag']:.2f} €" if d.get("betrag") else "")
                push_sofort(von, f"{von}: Dokument abgelegt", txt, url="dokumente/")
                return self._json({"dokument": {k: v for k, v in d.items() if k != "text"}})
            if rel == "/dokumente/edit":
                with LOCK:
                    d = DOK.aktualisieren(form.get("id", ""), form); self._dokumente_out()
                if not d: raise ValueError("Dokument nicht gefunden")
                if form.get("status") == "erledigt": push_sofort(von, f"{von}: erledigt", d["titel"], url="dokumente/")
                return self._json({"dokument": {k: v for k, v in d.items() if k != "text"}})
            if rel == "/dokumente/del":
                with LOCK:
                    ok = DOK.loeschen(form.get("id", "")); self._dokumente_out()
                return self._json({"ok": ok})
            self.send_response(404); self.end_headers()
        except Exception as e:
            return self._json({"error": f"{type(e).__name__}: {str(e)[:200]}"})
    def _listen_out(self, neu_id=None):
        out = {"listen": [{**l, "icon": LISTEN.TYPEN.get(l["typ"], "📋")} for l in LISTEN.alle()]}
        if neu_id: out["neu_id"] = neu_id
        try: LISTEN.export(os.path.join(ROOT, "listen.json"))
        except Exception as e: print("listen export:", e, flush=True)
        return out
    def _listen(self, rel):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 200_000:
            self.send_response(413); self.end_headers(); return
        try: form = json.loads(self.rfile.read(n).decode("utf-8", "ignore") or "{}")
        except Exception: form = {}
        von = (form.get("von") or "Handy").strip()[:20]
        with LOCK:
            try:
                if rel == "/listen/neu":
                    l = LISTEN.neu(form.get("name"), form.get("typ"), von); return self._json(self._listen_out(l["id"]))
                l = LISTEN.holen(form.get("id"))
                if not l: raise ValueError("Liste nicht gefunden")
                if rel == "/listen/add":
                    neu = LISTEN.hinzufuegen(l, form.get("text", ""), von)
                    if neu: push_sofort(von, f"{von}: {l['name']}", "dazu: " + ", ".join(i["text"] for i in neu), url="listen/")
                elif rel == "/listen/toggle": LISTEN.abhaken(l, form.get("item"), form.get("done", True), von)
                elif rel == "/listen/item/del": LISTEN.punkt_loeschen(l, form.get("item"))
                elif rel == "/listen/clear": LISTEN.erledigte_entfernen(l)
                elif rel == "/listen/edit": LISTEN.umbenennen(l["id"], form.get("name"), form.get("typ"), form.get("archiviert"))
                elif rel == "/listen/del": LISTEN.loeschen(l["id"])
                else:
                    self.send_response(404); self.end_headers(); return
                return self._json(self._listen_out())
            except Exception as e:
                return self._json({"error": f"{type(e).__name__}: {str(e)[:200]}", **self._listen_out()})
    def _liste_oeffentlich(self, path, post=False):
        """Teilen-Link /l/<token>[/daten|/add|/toggle] – ohne Login, nur mit dem geheimen Listen-Token."""
        teile = path.split("/"); token = teile[2] if len(teile) > 2 else ""; aktion = teile[3] if len(teile) > 3 else ""
        if not re.match(r"^[A-Za-z0-9_-]{16,40}$", token):
            self.send_response(404); self.end_headers(); return
        l = LISTEN.holen(token=token)
        if not l or l.get("archiviert"):
            if not aktion and not post: return self._html("<!doctype html><meta charset=utf-8><title>Liste</title><p style='font-family:system-ui;padding:2em'>Diese Liste gibt es nicht (mehr).</p>")
            self.send_response(404); self.end_headers(); return
        if not post:
            if aktion == "daten": return self._json(LISTEN.oeffentlich(l))
            if aktion == "": return self._html(LISTE_OEFFENTLICH_PAGE)
            self.send_response(404); self.end_headers(); return
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20_000:
            self.send_response(413); self.end_headers(); return
        try: form = json.loads(self.rfile.read(n).decode("utf-8", "ignore") or "{}")
        except Exception: form = {}
        von = re.sub(r"[<>]", "", (form.get("von") or "Gast").strip())[:20] or "Gast"
        with LOCK:
            if aktion == "add":
                neu = LISTEN.hinzufuegen(l, form.get("text", ""), von)
                if neu: push_sofort(None, f"{von}: {l['name']}", "dazu: " + ", ".join(i["text"] for i in neu), url="listen/")
            elif aktion == "toggle":
                i = LISTEN.abhaken(l, form.get("item"), form.get("done", True), von)
                if i and i["done"]: push_sofort(None, f"{von}: {l['name']}", "✓ " + i["text"], url="listen/")
            else:
                self.send_response(404); self.end_headers(); return
            try: LISTEN.export(os.path.join(ROOT, "listen.json"))
            except Exception: pass
        return self._json(LISTEN.oeffentlich(l))
    def _haushalt(self, rel):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 8_000_000:
            self.send_response(413); self.end_headers(); return
        try:
            form = json.loads(self.rfile.read(n).decode("utf-8", "ignore") or "{}")
        except Exception:
            form = {}
        if rel == "/haushalt/scan":
            try:
                return self._json(HAUSHALT.scan(form.get("image", "")))
            except Exception as e:
                return self._json({"error": f"Scan fehlgeschlagen: {e}"})
        with LOCK:
            if rel == "/haushalt/add":
                e = HAUSHALT.add(form)
                # Posten vom Beleg mit der Einkaufsliste abgleichen und abhaken
                abgehakt = []
                try:
                    st = EINKAUF.load(); namen = {i["name"].lower(): i["name"] for i in st["items"]}
                    for p in e.get("posten") or []:
                        pn = p["name"].lower()
                        for low, name in list(namen.items()):
                            if low in pn or (len(low) > 3 and pn.startswith(low[:4])):
                                EINKAUF.apply_message(st, "x " + name, e.get("wer") or "Beleg"); abgehakt.append(name); namen.pop(low, None)
                    if abgehakt:
                        EINKAUF.save(st); EINKAUF.export(st, os.path.join(ROOT, "einkauf.json"))
                except Exception as ex:
                    print("beleg→liste:", ex, flush=True)
                out = HAUSHALT.export(os.path.join(ROOT, "haushalt.json"))
                try:
                    budget_meldungen(out)
                except Exception as ex:
                    print("budget push:", ex, flush=True)
                return self._json({"ok": True, "eintrag": e, "reply": f"Gespeichert: {e['laden']} {e['summe']:.2f} €".replace(".", ",") + (f" · abgehakt: {', '.join(abgehakt)}" if abgehakt else "")})
            if rel == "/haushalt/del":
                n = HAUSHALT.delete(form.get("id", "")); HAUSHALT.export(os.path.join(ROOT, "haushalt.json"))
                return self._json({"ok": bool(n)})
        self.send_response(404); self.end_headers()
    def do_POST(self):
        path0 = self.path.split("?", 1)[0]
        if path0.startswith("/l/"):
            return self._liste_oeffentlich(path0, post=True)
        rel0 = self._rel()
        if rel0 and rel0.startswith("/haushalt/"):
            return self._haushalt(rel0)
        if rel0 and rel0.startswith("/essen/"):
            return self._essen(rel0)
        if rel0 and rel0.startswith("/familie/"):
            return self._familie(rel0)
        if rel0 and rel0.startswith("/dokumente/"):
            return self._dokumente(rel0)
        if rel0 and rel0.startswith("/listen/"):
            return self._listen(rel0)
        if self.path.split("?", 1)[0] == "/login":
            n = int(self.headers.get("Content-Length") or 0)
            pin = urllib.parse.parse_qs(self.rfile.read(min(n, 4096)).decode("utf-8", "ignore")).get("pin", [""])[0]
            if PIN and hmac.compare_digest(pin.encode(), PIN.encode()):
                secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "https") == "https" else ""
                return self._html("<meta http-equiv=refresh content='0;url=/'>Willkommen.", extra=[("Set-Cookie", f"tafel={COOKIE_SECRET}; Max-Age={COOKIE_AGE}; Path=/; HttpOnly; SameSite=Lax{secure}")])
            time.sleep(1.5)                               # bremst Durchprobieren
            return self._html(LOGIN_PAGE.replace("__MSG__", "Falsche PIN."), code=401)
        sub = self._einkauf_path()
        if sub not in ("/add", "/photo", "/claim", "/nehmen", "/push/subscribe", "/push/unsubscribe"):
            self.send_response(404); self.end_headers(); return
        n = int(self.headers.get("Content-Length") or 0)
        if n > 6_000_000:
            self.send_response(413); self.end_headers(); return
        raw = self.rfile.read(n).decode("utf-8", "ignore")
        ctype = self.headers.get("Content-Type", "")
        if sub == "/photo":
            try:
                return self._json(photo_items(json.loads(raw).get("image", "")))
            except Exception as e:
                return self._json({"error": f"Foto-Erkennung fehlgeschlagen: {e}"})
        form = json.loads(raw) if "json" in ctype else {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
        who = (form.get("wer") or "").strip()[:20] or "Tafel"
        if sub == "/push/subscribe":
            if not (isinstance(form.get("subscription"), dict) and form["subscription"].get("endpoint")):
                return self._json({"error": "subscription fehlt"}, 400)
            _push_abo_set(form["subscription"], who if who != "Tafel" else "", (form.get("geraet") or "")[:60]); return self._json({"ok": True})
        if sub == "/push/unsubscribe":
            _push_abo_del((form.get("endpoint") or "")); return self._json({"ok": True})
        if sub == "/claim":
            return self._apply(None, who=who, claim=(form.get("kat") or "alle"))
        if sub == "/nehmen":
            return self._apply(None, who=who, nehmen=(form.get("name") or ""))
        text = form.get("text", "")
        if form.get("sprache"):
            text = gesprochen_zerlegen(text)
        self._apply(text, who=who)
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def _apply(self, text, who="Handy", claim=None, nehmen=None):
        with LOCK:
            state = EINKAUF.load()
            reply = EINKAUF.claim(state, claim, who) if claim else (EINKAUF.nehmen(state, nehmen, who) if nehmen else EINKAUF.apply_message(state, text or "", who))
            EINKAUF.save(state)
            try:
                if reply.startswith("Dazu: "): push_event(who, "dazu", reply[6:])
                elif reply.startswith("Abgehakt: "): push_event(who, "abgehakt", reply[10:])
                elif reply.startswith("Liste geleert"): push_event(who, "geleert", "")
                elif " kauft " in reply and nehmen: push_event(who, "nimmt", reply.split(" kauft ", 1)[1].rstrip("."))
                elif " übernimmt " in reply:
                    n_items = len([i for i in state["items"] if i.get("wer_kauft") == who])
                    was = {"alle": "den ganzen Einkauf", "vorrat": "Vorrat / Discounter", "frisch": "Frisch / Markt", "drogerie": "Drogerie & Haushalt"}.get(claim, claim)
                    push_sofort(who, "Einkauf übernommen", f"{who} übernimmt {was} – {n_items} Artikel")
                elif reply.startswith("Freigegeben") and claim == "alle": push_sofort(who, "Einkauf freigegeben", f"{who} gibt den Einkauf wieder frei")
            except Exception as e:
                print("push event:", e, flush=True)
            EINKAUF.export(state, os.path.join(ROOT, "einkauf.json"))
            out = json.load(open(os.path.join(ROOT, "einkauf.json"), encoding="utf-8")); out["reply"] = reply
        body = json.dumps(out, ensure_ascii=False).encode("utf-8")
        self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex")
        super().end_headers()
    def log_message(self, fmt, *args):
        if "404" in str(args) or "data.json" in str(args) or "einkauf.json" in str(args):
            return
        super().log_message(fmt, *args)

http.server.ThreadingHTTPServer.allow_reuse_address = True
with http.server.ThreadingHTTPServer(("0.0.0.0", PORT), H) as s:
    print(f"Tafel auf Port {PORT}, Pfad /{TOKEN}/", flush=True)
    s.serve_forever()
