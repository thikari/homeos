#!/usr/bin/env python3
"""Familie für homeOS: Wer holt welches Kind wann ab, Termine mit Zuständigkeit, Schließtage, Mitnehmen-Liste, Erinnerungen.

Daten
- Konfiguration (Mongo `config/familie` oder Datei): kinder[{name, einrichtung, plan{Mo..Fr: {bis, wer}}}], personen, kuerzel {T: Tobi, J: Julia},
  stundenplan {Person: {Mo..So: "von–bis"}}, mitnehmen {Mo..So: ["Noam: Sportbeutel"]}, schliesstage [{von, bis, kind|"", text}], betreuung [{name, tel}]
- Ausnahmen (Mongo `familie_ausnahmen` / Datei): {datum, kind, wer ("Tobi"/"Julia"/"zuhause"/"andere"), bis, text, von, at}
- Terminzuständigkeit (Mongo `familie_termine` / Datei): key "YYYY-MM-DD|Titel" → {wer: "T"|"J"|"TJ"|"offen", betreuung: bool, notiz}
Termine kommen aus dem Familienkalender (ICS_URL, wie die Tafel) – ein Präfix "T:", "J:" oder "TJ:" im Titel setzt die Zuständigkeit automatisch.

Export familie.json: tage (14 Tage aufgelöst: Abholen je Kind), termine (21 Tage mit Zuständigkeit), offen (Hinweise), mitnehmen (morgen), erinnerungen (nächste 24 h).
"""
import os, sys, json, re, datetime as dt, importlib.util, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
def _mod(name):
    sp = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
SPEICHER = _mod("speicher")
STATE = os.environ.get("FAMILIE_STATE", os.path.join(os.path.dirname(os.environ.get("EINKAUF_STATE", HERE + "/x")), "familie_state.json"))
ICS_CACHE = os.path.join(os.path.dirname(STATE) or ".", "familie_ics.json")
MONGO = bool(os.environ.get("MONGODB_URI", "").strip())
WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

STANDARD = {
    "personen": ["Tobi", "Julia"],
    "kuerzel": {"T": "Tobi", "J": "Julia"},
    "kinder": [
        # Platzhalter, passend zum Stundenplan (Tobi frei: Di ab 10:50, Do ab 12:40, Fr ganz) – auf der Handy-Seite anpassen
        {"name": "Noam", "einrichtung": "Schule/Hort", "plan": {"Mo": {"bis": "16:00", "wer": "Julia"}, "Di": {"bis": "16:00", "wer": "Tobi"}, "Mi": {"bis": "16:00", "wer": "Julia"}, "Do": {"bis": "16:00", "wer": "Tobi"}, "Fr": {"bis": "16:00", "wer": "Tobi"}}},
        {"name": "Ella", "einrichtung": "Kita", "plan": {"Mo": {"bis": "16:30", "wer": "Julia"}, "Di": {"bis": "16:30", "wer": "Tobi"}, "Mi": {"bis": "16:30", "wer": "Julia"}, "Do": {"bis": "16:30", "wer": "Tobi"}, "Fr": {"bis": "16:30", "wer": "Julia"}}},
    ],
    "stundenplan": {"Tobi": {"Mo": "7:30–9:00 Sp 08g; 11:05–12:40 Sp 10b; 13:30–15:00 Spa 11",
                             "Di": "7:30–9:00 Spa 12; 9:15–10:50 Sp 09f",
                             "Mi": "10:05–10:50 Sp 06c; 11:05–12:40 Sp 07g; 14:15–15:45 Spa 12",
                             "Do": "9:15–10:50 Spa 11; 11:05–12:40 Sp 06c"}, "Julia": {}},
    "mitnehmen": {"Mo": [], "Di": ["Noam: Sportbeutel"], "Mi": [], "Do": ["Ella: Turnbeutel"], "Fr": [], "Sa": [], "So": []},
    "schliesstage": [],
    "betreuung": [],
    # Sparpläne der Kinder (ETF-Sparplan, 100 €/Monat je Kind); Stand monatlich pflegen, Geburtsdatum für die Rechnung bis 18
    "sparplan": {"rendite_pct": 5.0, "kinder": {
        "Noam": {"geburt": "2019-06-01", "stand": 1572, "stand_datum": "2026-11-29", "rate": 100, "etfs": "FTSE All-World 50 · MSCI World Small Cap 20 · MSCI EM 30"},
        "Ella": {"geburt": "2021-06-01", "stand": 1556, "stand_datum": "2026-11-29", "rate": 100, "etfs": "Core MSCI World 50 · MSCI World Small Cap 20 · MSCI EM 30"}}},
    "hinweis": "Standardwerte – bitte auf der Handy-Seite unter Einstellungen anpassen.",
}

# ---------------- Speicher ----------------
def _db(): return SPEICHER.db() if MONGO else None
def _file():
    try: return json.load(open(STATE, encoding="utf-8"))
    except Exception: return {}
def _file_save(d):
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True); tmp = STATE + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, STATE)

def config():
    c = None
    if MONGO:
        try:
            doc = _db()["config"].find_one({"_id": "familie"}); c = (doc or {}).get("wert")
        except Exception as e: print("familie config:", e, file=sys.stderr)
    if c is None: c = _file().get("config")
    if not c: return json.loads(json.dumps(STANDARD))
    out = json.loads(json.dumps(STANDARD)); out.update(c); out.pop("hinweis", None) if c.get("kinder") else None
    # alter Platzhalter-Stundenplan ("7:30–13:10") → echten Plan aus STANDARD nehmen
    alt = {"Noam": {"15:00", "13:00"}, "Ella": {"14:30"}}
    for k in out.get("kinder", []):
        if k.get("name") in alt and all((v or {}).get("bis") in alt[k["name"]] for v in (k.get("plan") or {}).values()):
            std = next((x for x in STANDARD["kinder"] if x["name"] == k["name"]), None)
            if std:
                for w, v in (k.get("plan") or {}).items(): v["bis"] = std["plan"].get(w, {}).get("bis", v.get("bis"))
    sp = (out.get("stundenplan") or {}).get("Tobi") or {}
    if not sp or all(v.strip() == "7:30–13:10" for v in sp.values()):
        out.setdefault("stundenplan", {})["Tobi"] = STANDARD["stundenplan"]["Tobi"]
    return out

def sparplan_verlauf(c):
    """Jeden neuen Stand (Kind, Datum, Betrag) merken – Mongo `familie_sparplan`, sonst Datei."""
    try:
        for name, k in ((c.get("sparplan") or {}).get("kinder") or {}).items():
            if not k.get("stand_datum") or k.get("stand") in (None, ""): continue
            doc = {"kind": name, "datum": k["stand_datum"], "stand": float(k["stand"]), "rate": float(k.get("rate") or 0)}
            if MONGO: _db()["familie_sparplan"].replace_one({"kind": name, "datum": k["stand_datum"]}, doc, upsert=True)
            else:
                d = _file(); lst = [x for x in d.get("sparplan_verlauf", []) if not (x["kind"] == name and x["datum"] == k["stand_datum"])]; lst.append(doc); d["sparplan_verlauf"] = lst; _file_save(d)
    except Exception as e: print("sparplan verlauf:", e, file=sys.stderr)

def config_speichern(c):
    c = {k: v for k, v in c.items() if k != "hinweis"}
    sparplan_verlauf(c)
    if MONGO:
        try: _db()["config"].replace_one({"_id": "familie"}, {"_id": "familie", "wert": c}, upsert=True); return
        except Exception as e: print("familie config speichern:", e, file=sys.stderr)
    d = _file(); d["config"] = c; _file_save(d)

def ausnahmen():
    if MONGO:
        try: return [{k: v for k, v in a.items() if k != "_id"} for a in _db()["familie_ausnahmen"].find()]
        except Exception as e: print("ausnahmen:", e, file=sys.stderr)
    return _file().get("ausnahmen", [])

def ausnahme_setzen(datum, kind, wer, bis=None, text=None, von=None, loeschen=False):
    """wer: Personenname, "zuhause" (krank/frei) oder "" (= wer laut Wochenplan, nur Zeit/Notiz geändert). loeschen=True entfernt die Ausnahme."""
    dt.date.fromisoformat(datum)
    if bis is not None and bis != "" and not re.match(r"^\d{1,2}:\d{2}$", str(bis)): raise ValueError("Uhrzeit bitte als HH:MM")
    a = {"datum": datum, "kind": kind, "wer": wer or "", "bis": bis or None, "text": (text or "")[:80], "von": von, "at": dt.datetime.now().isoformat(timespec="minutes")}
    behalten = not loeschen and (wer or bis or text)
    if MONGO:
        try:
            if behalten: _db()["familie_ausnahmen"].replace_one({"datum": datum, "kind": kind}, a, upsert=True)
            else: _db()["familie_ausnahmen"].delete_one({"datum": datum, "kind": kind})
            return a
        except Exception as e: print("ausnahme speichern:", e, file=sys.stderr)
    d = _file(); lst = [x for x in d.get("ausnahmen", []) if not (x["datum"] == datum and x["kind"] == kind)]
    if behalten: lst.append(a)
    d["ausnahmen"] = lst; _file_save(d); return a

def zuordnungen():
    if MONGO:
        try: return {z["_id"]: {k: v for k, v in z.items() if k != "_id"} for z in _db()["familie_termine"].find()}
        except Exception as e: print("zuordnungen:", e, file=sys.stderr)
    return _file().get("termine", {})

def zuordnung_setzen(key, wer=None, betreuung=None, notiz=None, von=None):
    z = zuordnungen().get(key, {})
    if wer is not None: z["wer"] = wer
    if betreuung is not None: z["betreuung"] = bool(betreuung)
    if notiz is not None: z["notiz"] = notiz[:120]
    z["von"] = von; z["at"] = dt.datetime.now().isoformat(timespec="minutes")
    if MONGO:
        try: _db()["familie_termine"].replace_one({"_id": key}, {"_id": key, **z}, upsert=True); return z
        except Exception as e: print("zuordnung speichern:", e, file=sys.stderr)
    d = _file(); d.setdefault("termine", {})[key] = z; _file_save(d); return z

# ---------------- Kalender ----------------
def kalender(days=28):
    """Termine aus ICS_URL (10 min Cache in familie_ics.json)."""
    try:
        c = json.load(open(ICS_CACHE, encoding="utf-8"))
        if dt.datetime.now().timestamp() - c.get("at", 0) < 600: return c["events"]
    except Exception: c = None
    url = os.environ.get("ICS_URL")
    ev = []
    if url:
        try:
            EF = _mod("enocoo_fetch"); ev = EF.read_ics(url, days_ahead=days)
        except Exception as e:
            print("familie ics:", e, file=sys.stderr)
            if c: return c["events"]
    try:
        tf = os.path.join(HERE, "termine.json")
        ev += [e for e in json.load(open(tf, encoding="utf-8")) if e.get("date")]
    except Exception: pass
    try:
        os.makedirs(os.path.dirname(ICS_CACHE) or ".", exist_ok=True); json.dump({"at": dt.datetime.now().timestamp(), "events": ev}, open(ICS_CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception: pass
    return ev

PRAEFIX = re.compile(r"^\s*(TJ|JT|T|J)\s*[:\-–]\s*", re.I)

def termine(cfg, days=21):
    heute = dt.date.today(); bis = heute + dt.timedelta(days=days); zu = zuordnungen(); out = []
    kurz = {k.upper(): v for k, v in cfg.get("kuerzel", {}).items()}
    for e in kalender():
        if not (heute.isoformat() <= e["date"] <= bis.isoformat()): continue
        titel = e.get("title") or ""; m = PRAEFIX.match(titel)
        key = f"{e['date']}|{titel.strip()}"
        z = zu.get(key, {})
        wer = z.get("wer")
        if not wer and m:
            p = m.group(1).upper(); wer = "TJ" if p in ("TJ", "JT") else p
        kind = next((k["name"] for k in cfg.get("kinder", []) if k["name"].lower() in titel.lower()), None)
        relevant = bool(m) or bool(kind) or any(w in titel.lower() for w in ("eltern", "kita", "schule", "hort", "arzt", "u-unter", "fest", "feier", "geburtstag", "schließ", "ferien"))
        out.append({"key": key, "datum": e["date"], "wt": WT[dt.date.fromisoformat(e["date"]).weekday()], "zeit": e.get("time"), "titel": PRAEFIX.sub("", titel).strip(),
                    "wer": wer or "offen", "wer_name": " + ".join(kurz.get(c, c) for c in (wer or "")) if wer and wer != "offen" else None,
                    "betreuung": bool(z.get("betreuung")), "notiz": z.get("notiz"), "kind": kind, "relevant": relevant, "auto": bool(m) and not z.get("wer")})
    out.sort(key=lambda t: (t["datum"], t["zeit"] or ""))
    return out

# ---------------- Auflösung ----------------
def _schliesst(cfg, datum, kind):
    for s in cfg.get("schliesstage", []):
        if s.get("von", "") <= datum <= (s.get("bis") or s.get("von", "")) and (not s.get("kind") or s["kind"] == kind):
            return s.get("text") or "geschlossen"
    return None

def tag(cfg, d, ausn):
    """Abholen je Kind an einem Tag: Plan + Ausnahme + Schließtag."""
    wt = WT[d.weekday()]; out = []
    for k in cfg.get("kinder", []):
        plan = (k.get("plan") or {}).get(wt)
        a = ausn.get((d.isoformat(), k["name"]))
        zu = _schliesst(cfg, d.isoformat(), k["name"])
        e = {"kind": k["name"], "einrichtung": k.get("einrichtung"), "plan_wer": plan.get("wer") if plan else None, "bis": (a or {}).get("bis") or (plan or {}).get("bis"),
             "wer": None, "status": "frei", "text": None, "ausnahme": bool(a)}
        if a:
            if a["wer"] == "zuhause": e.update(status="zuhause", text=a.get("text") or "zu Hause")
            else:
                w = a["wer"] or (plan or {}).get("wer")
                e.update(status="abholen" if w else "offen", wer=w, text=a.get("text") or None, zeit_geaendert=bool(a.get("bis")) and a.get("bis") != (plan or {}).get("bis"))
        elif zu:
            e.update(status="zu", text=zu)
        elif plan:
            e.update(status="abholen", wer=plan.get("wer") or None)
            if not e["wer"]: e["status"] = "offen"
        out.append(e)
    return out

def _hhmm(t):
    try: h, m = t.split(":"); return int(h) * 60 + int(m)
    except Exception: return None

BLOCK = re.compile(r"\s*(\d{1,2}:\d{2})\s*[–\-]\s*(\d{1,2}:\d{2})\s*(.*?)\s*$")

def bloecke(cfg, person, d):
    """Stundenplan-Blöcke einer Person an einem Tag: [{von, bis, text}] (aus "7:30–9:00 Sp 08g; 11:05–12:40 Sp 10b")."""
    sp = (cfg.get("stundenplan") or {}).get(person, {}).get(WT[d.weekday()]) or ""
    out = []
    for teil in re.split(r"[;\n]+", sp):
        m = BLOCK.match(teil)
        if m: out.append({"von": m.group(1), "bis": m.group(2), "text": m.group(3)})
    return out

def _konflikt(cfg, person, d, bis):
    """Person hat laut Stundenplan zu dieser Zeit (bis 30 min danach, Fahrt) Unterricht?"""
    t = _hhmm(bis)
    if t is None: return None
    for b in bloecke(cfg, person, d):
        von, bis2 = _hhmm(b["von"]), _hhmm(b["bis"])
        if von is not None and bis2 is not None and von <= t < bis2 + 30:
            return f"{person} hat {b['von']}–{b['bis']} {b['text']}".strip()
    return None

def sparplan(cfg):
    """Prognose je Kind bis zum 18. Geburtstag: Endwert bei 3/5/7 % p.a. (monatliche Verzinsung), eingezahlte Summe, Alter heute."""
    sp = cfg.get("sparplan") or {}; heute = dt.date.today(); out = []
    verlauf = {}
    try:
        rows = list(_db()["familie_sparplan"].find({}, {"_id": 0})) if MONGO else _file().get("sparplan_verlauf", [])
        for r in sorted(rows, key=lambda r: r["datum"]): verlauf.setdefault(r["kind"], []).append({"datum": r["datum"], "stand": r["stand"]})
    except Exception as e: print("sparplan verlauf lesen:", e, file=sys.stderr)
    for name, k in (sp.get("kinder") or {}).items():
        try: geb = dt.date.fromisoformat(k.get("geburt"))
        except Exception: geb = None
        stand, rate = float(k.get("stand") or 0), float(k.get("rate") or 0)
        if geb:
            achtzehn = geb.replace(year=geb.year + 18); n = max(0, (achtzehn.year - heute.year) * 12 + achtzehn.month - heute.month)
            alter = (heute - geb).days / 365.25
        else: achtzehn, n, alter = None, 0, None
        prog = {}
        def fv(pct, m):
            r = pct / 100 / 12
            return stand * (1 + r) ** m + (rate * (((1 + r) ** m - 1) / r) if r else rate * m)
        for pct in (3, 5, 7, float(sp.get("rendite_pct") or 5)):
            prog[str(pct).rstrip("0").rstrip(".")] = round(fv(pct, n))
        # Verlaufskurve (vierteljährlich) für die Grafik: eingezahlt, 3 %, Annahme, 7 %
        ann = float(sp.get("rendite_pct") or 5); kurve = []
        for m in range(0, n + 1, 3) if n else [0]:
            kurve.append({"m": m, "ein": round(stand + rate * m), "u": round(fv(3, m)), "w": round(fv(ann, m)), "o": round(fv(7, m))})
        if n and kurve[-1]["m"] != n: kurve.append({"m": n, "ein": round(stand + rate * n), "u": round(fv(3, n)), "w": round(fv(ann, n)), "o": round(fv(7, n))})
        out.append({"kind": name, "stand": stand, "stand_datum": k.get("stand_datum"), "rate": rate, "geburt": k.get("geburt"), "alter": round(alter, 1) if alter is not None else None,
                    "achtzehn": achtzehn.isoformat() if achtzehn else None, "monate": n, "jahre": round(n / 12, 1), "eingezahlt": round(stand + rate * n),
                    "prognose": prog, "rendite_pct": float(sp.get("rendite_pct") or 5), "etfs": k.get("etfs"), "kurve": kurve, "verlauf": verlauf.get(name, [])})
    return out

def export(outp=None, days=14):
    cfg = config(); heute = dt.date.today(); now = dt.datetime.now()
    ausn = {(a["datum"], a["kind"]): a for a in ausnahmen() if a.get("datum", "") >= (heute - dt.timedelta(days=1)).isoformat()}
    tage = []
    for i in range(days):
        d = heute + dt.timedelta(days=i); eintr = tag(cfg, d, ausn)
        for e in eintr:
            if e["status"] == "abholen" and e["wer"]:
                e["konflikt"] = _konflikt(cfg, e["wer"], d, e["bis"])
        schule = {p: bl for p in cfg.get("personen", []) if (bl := bloecke(cfg, p, d))}
        tage.append({"datum": d.isoformat(), "wt": WT[d.weekday()], "tag": d.day, "heute": i == 0, "kinder": eintr,
                     "mitnehmen": (cfg.get("mitnehmen") or {}).get(WT[d.weekday()], []),
                     "schule": {p: {"von": bl[0]["von"], "bis": bl[-1]["bis"], "bloecke": bl} for p, bl in schule.items()}})
    term = termine(cfg)
    offen = []
    for t in tage[:10]:
        for e in t["kinder"]:
            if e["status"] == "offen": offen.append({"datum": t["datum"], "text": f"{e['kind']}: niemand zum Abholen eingetragen", "art": "abholen"})
            if e["status"] == "zu": offen.append({"datum": t["datum"], "text": f"{e['kind']}: {e['text']} – wer hat {e['kind']}?", "art": "zu"})
            if e.get("konflikt"): offen.append({"datum": t["datum"], "text": f"{e['kind']} {e['bis']}: {e['konflikt']}", "art": "konflikt"})
    for t in term:
        if t["relevant"] and t["wer"] == "offen": offen.append({"datum": t["datum"], "text": f"{t['titel']}: Zuständigkeit offen", "art": "termin", "key": t["key"]})
        if t["betreuung"] and t["wer"] == "TJ": offen.append({"datum": t["datum"], "text": f"{t['titel']}: beide dabei – Betreuung fehlt", "art": "betreuung", "key": t["key"]})
    offen.sort(key=lambda o: o["datum"])
    # Erinnerungen der nächsten 24 h (werden vom Server verschickt): 07:00 Tagesübersicht je Person, 30 min vor Abholen
    erinn = []
    for t in tage[:2]:
        d = dt.date.fromisoformat(t["datum"])
        for p in cfg.get("personen", []):
            meine = [f"{e['kind']} {e['bis'] or ''} ({e['einrichtung']})" for e in t["kinder"] if e["status"] == "abholen" and e["wer"] == p]
            tt = [f"{x['zeit'] or ''} {x['titel']}".strip() for x in term if x["datum"] == t["datum"] and x["wer"] in ("TJ", {v: k for k, v in cfg.get('kuerzel', {}).items()}.get(p))]
            sch = t["schule"].get(p)
            if meine or tt:
                erinn.append({"key": f"tag|{t['datum']}|{p}", "at": f"{t['datum']}T07:00", "an": p, "titel": "Heute" if t["heute"] else "Morgen",
                              "text": " · ".join(([f"Schule {sch['von']}–{sch['bis']}"] if sch else []) + (["Abholen: " + ", ".join(meine)] if meine else []) + (["Termine: " + ", ".join(tt)] if tt else []))})
        for e in t["kinder"]:
            if e["status"] == "abholen" and e["wer"] and e["bis"]:
                hh = _hhmm(e["bis"])
                if hh is not None:
                    at = dt.datetime.combine(d, dt.time(0)) + dt.timedelta(minutes=hh - 30)
                    erinn.append({"key": f"abh|{t['datum']}|{e['kind']}", "at": at.isoformat(timespec="minutes"), "an": e["wer"], "titel": f"{e['kind']} abholen",
                                  "text": f"{e['bis']} {e['einrichtung']}" + (f" – {e['text']}" if e.get("text") else "")})
    out = {"updated": now.isoformat(timespec="minutes"), "kinder": [k["name"] for k in cfg.get("kinder", [])], "personen": cfg.get("personen", []), "kuerzel": cfg.get("kuerzel", {}), "sparplan": sparplan(cfg),
           "hinweis": cfg.get("hinweis"), "tage": tage, "termine": term, "offen": offen, "erinnerungen": erinn, "betreuung": cfg.get("betreuung", []),
           "schliesstage": [s for s in cfg.get("schliesstage", []) if (s.get("bis") or s.get("von", "")) >= heute.isoformat()]}
    if outp:
        tmp = outp + ".tmp"; json.dump(out, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, outp)
    return out

if __name__ == "__main__":
    export(sys.argv[1] if len(sys.argv) > 1 else "familie.json"); print("ok")
