#!/usr/bin/env python3
"""Dokumente für homeOS: wichtige Unterlagen (Schule, Steuer, Versicherung, WEG, Verträge …) hochladen, per KI lesen, sortieren, Fristen im Blick.

Ablage: MongoDB – Metadaten in `dokumente`, Dateien in GridFS (`dokumente_dateien`); ohne Mongo Datei-Ablage unter DOKUMENTE_DIR.
Lesen: PDF-Text per pypdf; Scans/Fotos und Text-arme PDFs per Mistral OCR (/v1/ocr); dann KI-Zusammenfassung (llm.py) als JSON:
  titel, kategorie, absender, datum, frist, betrag, kind, zusammenfassung, aufgaben[], tags[]
Export dokumente.json: Übersicht (je Kategorie), offene Fristen/Aufgaben, letzte Dokumente, Erinnerungen (3 Tage und 1 Tag vor Frist).
"""
import os, sys, io, json, re, base64, datetime as dt, importlib.util, urllib.request, urllib.error, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
def _mod(name):
    sp = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
SPEICHER = _mod("speicher"); LLM = _mod("llm")
MONGO = bool(os.environ.get("MONGODB_URI", "").strip())
DIR = os.environ.get("DOKUMENTE_DIR", os.path.join(os.path.dirname(os.environ.get("EINKAUF_STATE", HERE + "/x")), "dokumente"))
MAX_BYTES = int(os.environ.get("DOKUMENTE_MAX_MB", "15")) * 1024 * 1024

KATEGORIEN = ["Schule & Kita", "Steuer", "Versicherung", "Wohnung & WEG", "Verträge & Abos", "Auto & Mobilität", "Finanzen & Bank", "Behörden", "Kinder", "Sonstiges"]
KAT_WOERTER = {
    "Schule & Kita": ["schule", "gymnasium", "kita", "kindergarten", "hort", "elternabend", "klassenfahrt", "zeugnis", "schulamt", "förderverein"],
    "Steuer": ["finanzamt", "steuer", "einkommensteuer", "bescheid", "elster", "lohnsteuer", "werbungskosten"],
    "Versicherung": ["versicherung", "police", "debeka", "axa", "beihilfe", "haftpflicht", "hausrat", "kfz-versicherung", "krankenversicherung"],
    "Wohnung & WEG": ["hausverwaltung", "gehann", "weg", "eigentümer", "hausgeld", "abrechnung", "enocoo", "wirtschaftsplan", "grundsteuer", "erbbau"],
    "Verträge & Abos": ["vertrag", "kündigung", "abo", "tarif", "telekom", "vodafone", "mitgliedschaft", "laufzeit"],
    "Auto & Mobilität": ["kfz", "fahrzeug", "tüv", "hauptuntersuchung", "zulassung", "skoda", "werkstatt", "bußgeld", "carsharing", "franklin mobil"],
    "Finanzen & Bank": ["sparkasse", "kfw", "darlehen", "kredit", "depot", "trade republic", "kontoauszug", "zinsen", "tilgung"],
    "Behörden": ["stadt mannheim", "bürgeramt", "amt", "behörde", "regierungspräsidium", "kultusministerium", "jugendamt", "elterngeld", "kindergeld"],
    "Kinder": ["u-untersuchung", "kinderarzt", "impf", "geburtsurkunde", "kinderausweis"],
}

# ---------------- Ablage ----------------
def _db(): return SPEICHER.db() if MONGO else None
def _gridfs():
    import gridfs
    return gridfs.GridFS(_db(), collection="dokumente_dateien")

def _file_index():
    try: return json.load(open(os.path.join(DIR, "index.json"), encoding="utf-8"))
    except Exception: return []
def _file_index_save(lst):
    os.makedirs(DIR, exist_ok=True); tmp = os.path.join(DIR, "index.json.tmp")
    json.dump(lst, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, os.path.join(DIR, "index.json"))

def datei_speichern(daten, name, typ):
    """Rohdatei ablegen → Datei-ID."""
    if len(daten) > MAX_BYTES: raise ValueError(f"Datei zu groß (max. {MAX_BYTES // 1024 // 1024} MB)")
    if MONGO:
        return str(_gridfs().put(daten, filename=name, contentType=typ, uploadDate=dt.datetime.now()))
    os.makedirs(DIR, exist_ok=True); fid = hashlib.sha1(daten).hexdigest()[:16] + "_" + re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:60]
    open(os.path.join(DIR, fid), "wb").write(daten); return fid

def datei_lesen(fid):
    """→ (bytes, name, typ) oder None."""
    if MONGO:
        try:
            from bson import ObjectId
            f = _gridfs().get(ObjectId(fid)); return f.read(), f.filename, f.content_type
        except Exception as e: print("datei lesen:", e, file=sys.stderr); return None
    p = os.path.join(DIR, os.path.basename(fid))
    if not os.path.exists(p): return None
    name = fid.split("_", 1)[-1]; typ = "application/pdf" if name.lower().endswith(".pdf") else "image/jpeg"
    return open(p, "rb").read(), name, typ

def datei_loeschen(fid):
    if MONGO:
        try:
            from bson import ObjectId; _gridfs().delete(ObjectId(fid))
        except Exception as e: print("datei löschen:", e, file=sys.stderr)
    else:
        try: os.remove(os.path.join(DIR, os.path.basename(fid)))
        except Exception: pass

def alle():
    if MONGO:
        try: return [{**d, "id": str(d.pop("_id"))} for d in _db()["dokumente"].find().sort("at", -1)]
        except Exception as e: print("dokumente:", e, file=sys.stderr); return []
    return sorted(_file_index(), key=lambda d: d.get("at", ""), reverse=True)

def holen(did):
    return next((d for d in alle() if d["id"] == did), None)

def speichern(doc):
    doc = dict(doc)
    if MONGO:
        from bson import ObjectId
        did = doc.pop("id", None)
        if did: _db()["dokumente"].replace_one({"_id": ObjectId(did)}, doc, upsert=True); return did
        return str(_db()["dokumente"].insert_one(doc).inserted_id)
    lst = _file_index(); did = doc.get("id") or hashlib.sha1(json.dumps(doc, sort_keys=True, default=str).encode()).hexdigest()[:12]
    doc["id"] = did; lst = [x for x in lst if x["id"] != did] + [doc]; _file_index_save(lst); return did

def loeschen(did):
    d = holen(did)
    if not d: return False
    for f in d.get("dateien", []): datei_loeschen(f["id"])
    if MONGO:
        from bson import ObjectId; _db()["dokumente"].delete_one({"_id": ObjectId(did)})
    else: _file_index_save([x for x in _file_index() if x["id"] != did])
    return True

# ---------------- Lesen ----------------
def pdf_text(daten):
    try:
        import pypdf
        r = pypdf.PdfReader(io.BytesIO(daten)); return "\n".join((p.extract_text() or "") for p in r.pages[:30]), len(r.pages)
    except Exception as e:
        print("pdf text:", e, file=sys.stderr); return "", 0

def mistral_ocr(daten, typ):
    """Mistral OCR (/v1/ocr) für Scans und Fotos → Markdown-Text."""
    key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if not key: return ""
    b64 = base64.b64encode(daten).decode()
    doc = {"type": "document_url", "document_url": f"data:{typ};base64,{b64}"} if typ == "application/pdf" else {"type": "image_url", "image_url": f"data:{typ};base64,{b64}"}
    body = {"model": os.environ.get("MISTRAL_OCR_MODEL", "mistral-ocr-latest"), "document": doc, "include_image_base64": False}
    req = urllib.request.Request("https://api.mistral.ai/v1/ocr", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r: j = json.load(r)
        return "\n\n".join(p.get("markdown", "") for p in j.get("pages", [])[:30])
    except urllib.error.HTTPError as e:
        print("mistral ocr", e.code, e.read().decode("utf-8", "ignore")[:200], file=sys.stderr); return ""
    except Exception as e:
        print("mistral ocr:", e, file=sys.stderr); return ""

def text_aus(daten, typ):
    seiten = 1
    if typ == "application/pdf":
        txt, seiten = pdf_text(daten)
        if len(re.sub(r"\s+", "", txt)) < 200: txt = mistral_ocr(daten, typ) or txt
        return txt, seiten
    return mistral_ocr(daten, typ), 1

def kategorie_raten(text):
    t = (text or "").lower(); best, score = "Sonstiges", 0
    for k, w in KAT_WOERTER.items():
        s = sum(t.count(x) for x in w)
        if s > score: best, score = k, s
    return best

def analysieren(text, dateiname="", kinder=("Noam", "Ella")):
    """KI-Zusammenfassung als JSON; ohne KI eine Heuristik (Kategorie, Datum, Betrag)."""
    heute = dt.date.today().isoformat(); basis = {"titel": re.sub(r"\.(pdf|jpe?g|png)$", "", dateiname, flags=re.I)[:80] or "Dokument", "kategorie": kategorie_raten(text), "absender": None,
                                                   "datum": None, "frist": None, "betrag": None, "kind": None, "zusammenfassung": None, "aufgaben": [], "tags": []}
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b", text or "")
    if m: basis["datum"] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,3}(?:\.\d{3})*,\d{2})\s*(?:€|EUR)", text or "")
    if m: basis["betrag"] = float(m.group(1).replace(".", "").replace(",", "."))
    if not LLM.anbieter() or not (text or "").strip(): return basis
    try:
        prompt = ("Du ordnest ein Dokument für eine Familie (Eltern Tobi und Julia, Kinder " + ", ".join(kinder) + ") ein. Antworte nur als JSON mit genau diesen Feldern:\n"
                  "titel (kurz, max. 60 Zeichen, z. B. 'Elternbrief Klassenfahrt 5b'), kategorie (eine aus: " + "; ".join(KATEGORIEN) + "), absender (Organisation), "
                  "datum (Dokumentdatum YYYY-MM-DD oder null), frist (nächste Frist/Termin/Zahlungsziel YYYY-MM-DD oder null), betrag (zu zahlender Betrag in Euro als Zahl oder null), "
                  "kind (Name des betroffenen Kindes oder null), zusammenfassung (2–3 Sätze: worum geht es, was ist zu tun), aufgaben (Liste konkreter To-dos mit Frist, z. B. 'Rückmeldezettel bis 12.12. abgeben', max. 4), "
                  "tags (3–6 Stichwörter). Heute ist " + heute + ".\n\nDokument (" + dateiname + "):\n" + (text or "")[:12000])
        j = LLM.json_aus(LLM.frage(prompt, max_tokens=600))
        if isinstance(j, dict):
            for k in basis:
                if j.get(k) not in (None, "", []): basis[k] = j[k]
            if basis["kategorie"] not in KATEGORIEN: basis["kategorie"] = kategorie_raten(text)
            for f in ("datum", "frist"):
                if basis[f] and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(basis[f])): basis[f] = None
            try: basis["betrag"] = float(basis["betrag"]) if basis["betrag"] not in (None, "") else None
            except Exception: basis["betrag"] = None
            basis["aufgaben"] = [str(a)[:120] for a in (basis["aufgaben"] or [])][:4]; basis["tags"] = [str(t)[:30] for t in (basis["tags"] or [])][:6]
    except Exception as e:
        print("dokument KI:", e, file=sys.stderr)
    return basis

def hinzufuegen(daten, name, typ, wer=None, kinder=("Noam", "Ella")):
    """Datei ablegen, lesen, analysieren, Metadaten speichern → Dokument."""
    fid = datei_speichern(daten, name, typ)
    text, seiten = text_aus(daten, typ)
    meta = analysieren(text, name, kinder)
    doc = {**meta, "text": (text or "")[:60000], "seiten": seiten, "dateien": [{"id": fid, "name": name, "typ": typ, "groesse": len(daten)}],
           "status": "offen" if (meta.get("frist") or meta.get("aufgaben")) else "abgelegt", "von": wer, "at": dt.datetime.now().isoformat(timespec="minutes")}
    doc["id"] = speichern(doc); return doc

def aktualisieren(did, felder):
    d = holen(did)
    if not d: return None
    for k in ("titel", "kategorie", "absender", "datum", "frist", "betrag", "kind", "zusammenfassung", "status", "tags", "aufgaben", "notiz"):
        if k in felder: d[k] = felder[k]
    if d.get("kategorie") not in KATEGORIEN: d["kategorie"] = "Sonstiges"
    speichern(d); return d

def suchen(q=None, kategorie=None, kind=None, limit=200):
    out = []
    ql = (q or "").strip().lower()
    for d in alle():
        if kategorie and d.get("kategorie") != kategorie: continue
        if kind and d.get("kind") != kind: continue
        if ql and ql not in " ".join(str(d.get(k) or "") for k in ("titel", "absender", "zusammenfassung", "text", "tags", "kind")).lower(): continue
        out.append({k: v for k, v in d.items() if k != "text"})
        if len(out) >= limit: break
    return out

def export(outp=None):
    heute = dt.date.today(); docs = alle(); kurz = [{k: v for k, v in d.items() if k != "text"} for d in docs]
    kat = {}
    for d in kurz: kat[d.get("kategorie") or "Sonstiges"] = kat.get(d.get("kategorie") or "Sonstiges", 0) + 1
    fristen = sorted([{"id": d["id"], "titel": d["titel"], "frist": d["frist"], "kategorie": d.get("kategorie"), "kind": d.get("kind"), "betrag": d.get("betrag"), "ueberfaellig": d["frist"] < heute.isoformat()}
                      for d in kurz if d.get("frist") and d.get("status") == "offen"], key=lambda x: x["frist"])
    aufgaben = [{"id": d["id"], "titel": d["titel"], "aufgabe": a, "frist": d.get("frist")} for d in kurz if d.get("status") == "offen" for a in (d.get("aufgaben") or [])]
    erinn = []
    for f in fristen:
        fd = dt.date.fromisoformat(f["frist"])
        for tage_vorher, label in ((3, "in 3 Tagen"), (1, "morgen"), (0, "heute")):
            at = dt.datetime.combine(fd - dt.timedelta(days=tage_vorher), dt.time(8, 0))
            erinn.append({"key": f"dok|{f['frist']}|{f['id']}|{tage_vorher}", "at": at.isoformat(timespec="minutes"), "an": None, "titel": f"Frist {label}: {f['titel']}",
                          "text": (f"{f['betrag']:.2f} € · " if f.get("betrag") else "") + (f["kategorie"] or "") + (f" · {f['kind']}" if f.get("kind") else "")})
    out = {"updated": dt.datetime.now().isoformat(timespec="minutes"), "anzahl": len(kurz), "kategorien": [{"name": k, "anzahl": kat.get(k, 0)} for k in KATEGORIEN if kat.get(k)],
           "fristen": fristen[:12], "aufgaben": aufgaben[:12], "letzte": kurz[:10], "erinnerungen": erinn, "ki": bool(LLM.anbieter()), "ocr": bool(os.environ.get("MISTRAL_API_KEY"))}
    if outp:
        tmp = outp + ".tmp"; json.dump(out, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str); os.replace(tmp, outp)
    return out

if __name__ == "__main__":
    export(sys.argv[1] if len(sys.argv) > 1 else "dokumente.json"); print("ok")
