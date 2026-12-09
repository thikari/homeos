#!/usr/bin/env python3
"""Gemeinsame Listen für homeOS: beliebig viele Listen (Einkauf für Oma, Packliste, To-dos), jede mit eigenem Teilen-Link,
den auch Leute ohne homeOS-Login öffnen und bearbeiten können (z. B. die Mutter).

Speicher: Mongo `listen` {_id, name, typ, token, items[{id, text, done, von, at, done_von, done_at}], von, at, archiviert} – sonst listen_state.json.
Export listen.json: aktive Listen mit offenen/erledigten Zählern und den ersten offenen Punkten (für Tafel/Heute).
"""
import os, sys, json, re, secrets, datetime as dt, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
def _mod(name):
    sp = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
SPEICHER = _mod("speicher")
MONGO = bool(os.environ.get("MONGODB_URI", "").strip())
STATE = os.environ.get("LISTEN_STATE", os.path.join(os.path.dirname(os.environ.get("EINKAUF_STATE", HERE + "/x")), "listen_state.json"))
TYPEN = {"einkauf": "🛒", "todo": "☑️", "pack": "🧳", "sonst": "📋"}

def _db(): return SPEICHER.db() if MONGO else None
def _file():
    try: return json.load(open(STATE, encoding="utf-8"))
    except Exception: return []
def _file_save(lst):
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True); tmp = STATE + ".tmp"
    json.dump(lst, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, STATE)

def _now(): return dt.datetime.now().isoformat(timespec="minutes")

def alle(mit_archiv=False):
    if MONGO:
        try: rows = [{**d, "id": str(d.pop("_id"))} for d in _db()["listen"].find()]
        except Exception as e: print("listen:", e, file=sys.stderr); rows = []
    else: rows = _file()
    rows = [r for r in rows if mit_archiv or not r.get("archiviert")]
    return sorted(rows, key=lambda r: r.get("geaendert") or r.get("at") or "", reverse=True)

def holen(lid=None, token=None):
    for r in alle(mit_archiv=True):
        if (lid and r["id"] == lid) or (token and r.get("token") == token): return r
    return None

def speichern(l):
    l = dict(l); l["geaendert"] = _now()
    if MONGO:
        from bson import ObjectId
        lid = l.pop("id", None)
        if lid: _db()["listen"].replace_one({"_id": ObjectId(lid)}, l, upsert=True); return lid
        return str(_db()["listen"].insert_one(l).inserted_id)
    rows = _file(); lid = l.get("id") or secrets.token_hex(6); l["id"] = lid
    _file_save([x for x in rows if x["id"] != lid] + [l]); return lid

def neu(name, typ="einkauf", von=None):
    name = (name or "").strip()[:60]
    if not name: raise ValueError("Name fehlt")
    l = {"name": name, "typ": typ if typ in TYPEN else "sonst", "token": secrets.token_urlsafe(18), "items": [], "von": von, "at": _now(), "archiviert": False}
    l["id"] = speichern(l); return l

def umbenennen(lid, name=None, typ=None, archiviert=None):
    l = holen(lid)
    if not l: return None
    if name: l["name"] = name.strip()[:60]
    if typ in TYPEN: l["typ"] = typ
    if archiviert is not None: l["archiviert"] = bool(archiviert)
    speichern(l); return l

def loeschen(lid):
    if MONGO:
        from bson import ObjectId; _db()["listen"].delete_one({"_id": ObjectId(lid)}); return True
    _file_save([x for x in _file() if x["id"] != lid]); return True

def _zerlegen(text):
    teile = [t.strip() for t in re.split(r"[,\n;]+|\s+und\s+", text or "") if t.strip()]
    return [t[0].upper() + t[1:] for t in teile][:40]

def hinzufuegen(l, text, von=None):
    """Text (auch mehrere mit Komma) als Punkte anhängen; vorhandene offene Punkte nicht doppeln."""
    neu_ = []
    for t in _zerlegen(text):
        if any(i["text"].lower() == t.lower() and not i["done"] for i in l["items"]): continue
        i = {"id": secrets.token_hex(4), "text": t[:80], "done": False, "von": von, "at": _now()}
        l["items"].append(i); neu_.append(i)
    speichern(l); return neu_

def abhaken(l, iid, done=True, von=None):
    for i in l["items"]:
        if i["id"] == iid:
            i["done"] = bool(done); i["done_von"] = von if done else None; i["done_at"] = _now() if done else None
            speichern(l); return i
    return None

def punkt_loeschen(l, iid):
    l["items"] = [i for i in l["items"] if i["id"] != iid]; speichern(l)

def erledigte_entfernen(l):
    n = sum(1 for i in l["items"] if i["done"]); l["items"] = [i for i in l["items"] if not i["done"]]; speichern(l); return n

def oeffentlich(l):
    """Ansicht für den Teilen-Link (ohne interne Felder)."""
    return {"id": l["id"], "name": l["name"], "typ": l["typ"], "icon": TYPEN.get(l["typ"], "📋"), "items": l["items"], "geaendert": l.get("geaendert")}

def export(outp=None):
    out = {"updated": _now(), "listen": []}
    for l in alle():
        offen = [i for i in l["items"] if not i["done"]]
        out["listen"].append({"id": l["id"], "name": l["name"], "typ": l["typ"], "icon": TYPEN.get(l["typ"], "📋"), "offen": len(offen), "erledigt": len(l["items"]) - len(offen),
                              "punkte": [i["text"] for i in offen[:6]], "geaendert": l.get("geaendert"), "token": l.get("token")})
    if outp:
        tmp = outp + ".tmp"; json.dump(out, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, outp)
    return out

if __name__ == "__main__":
    export(sys.argv[1] if len(sys.argv) > 1 else "listen.json"); print("ok")
