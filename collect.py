#!/usr/bin/env python3
"""Hourly collector: poe.ninja PoE2 economy -> data/history.json (run by GitHub Actions)."""
import json, os, re, sys, time, urllib.parse, urllib.request
BASE = "https://poe.ninja/poe2/api/economy"
UA = "poe2-flip-collector/0.1 (https://github.com/Black4Night/poe2-flip)"
TYPES = ["Currency", "Fragments", "Essences", "Runes", "Ritual", "Abyss", "UncutGems",
         "SoulCores", "Expedition", "Delirium", "Breach", "Verisium", "LineageSupportGems", "Idols"]
MAX_LEAGUES = 2                      # regular leagues to track (current challenge league + Standard)
IDX = "data/leagues.json"
OLD = "data/history.json"            # file from the single-league version (migrated automatically)

def get(path):
    with urllib.request.urlopen(urllib.request.Request(BASE + path, headers={"User-Agent": UA}), timeout=30) as r:
        return json.load(r)

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

def sig(x): return float(f"{x:.5g}")

def spark_list(s):
    if isinstance(s, dict): s = s.get("data") or s.get("values") or []
    return [v for v in (num(x) for x in (s or [])) if v is not None]

def prune(h, now):  # full detail 7d, 6h buckets to 30d, daily after
    out, seen = [], set()
    for r in h:
        age = now - r[0]
        if age <= 7 * 86400: out.append(r); continue
        b = (r[0] // 21600, "6h") if age <= 30 * 86400 else (r[0] // 86400, "d")
        if b not in seen: seen.add(b); out.append(r)
    return out

def meta(d):  # id -> {"n": in-game name, "i": image path/url}; accepts core.items and top-level items
    out = {}
    for src in (d.get("core", {}).get("items"), d.get("items")):
        if isinstance(src, dict): src = [{"id": k, **(v if isinstance(v, dict) else {"name": str(v)})} for k, v in src.items()]
        for x in src or []:
            if isinstance(x, dict) and x.get("id") is not None:
                v = {"n": x.get("name") or x.get("text"), "i": x.get("image") or x.get("icon")}
                out.setdefault(str(x["id"]), {}).update({k: y for k, y in v.items() if y})
    return out

def regular(l):  # skip Hardcore / SSF / Ruthless variants
    return not re.search(r"hardcore|^hc|\bhc\b|ssf|ruthless", f"{l.get('id')} {l.get('name')}", re.I)

def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def update(store, league, now, fetch):
    if store.get("league") != league: store = {"league": league, "items": {}}
    n = 0
    for t in TYPES:
        try: d = fetch(t)
        except Exception as e: print("skip", t, e); continue
        core = d.get("core", {}); p = core.get("primary")
        store["primary"] = (p.get("name") or p.get("id")) if isinstance(p, dict) else (p or store.get("primary", "?"))
        mt = meta(d)
        for l in d.get("lines", []):
            pv = num(l.get("primaryValue"))
            if pv is None: continue
            i = str(l["id"]); n += 1
            m = mt.get(i, {})
            it = store["items"].setdefault(f"{t}|{i}", {"n": m.get("n") or i, "t": t, "i": m.get("i", ""), "h": [], "s": []})
            if m.get("n"): it["n"] = m["n"]
            if m.get("i"): it["i"] = m["i"]
            it["s"] = [sig(x) for x in spark_list(l.get("sparkline"))]
            sc = l["sparkline"].get("totalChange") if isinstance(l.get("sparkline"), dict) else None
            if num(sc) is not None: it["sc"] = num(sc)
            vol = round(num(l.get("volumePrimaryValue")) or 0, 2); h = it["h"]
            if not h or h[-1][1] != sig(pv) or h[-1][2] != vol: h.append([now, sig(pv), vol])
            it["h"] = prune(h, now)
    if n: store["updated"] = now
    return store, n

def main():
    now = int(time.time()); os.makedirs("data", exist_ok=True)
    cur = [l for l in get("/leagues") if regular(l)][:MAX_LEAGUES]
    idx = json.load(open(IDX, encoding="utf-8")) if os.path.exists(IDX) else {"leagues": []}
    known = {l["id"]: l for l in idx["leagues"]}
    for lid in [i for i, l in known.items() if not regular(l)]:   # drop hardcore leagues saved earlier
        pth = "data/" + known.pop(lid)["file"]
        if os.path.exists(pth): os.remove(pth)
    for l in known.values(): l["active"] = False      # old leagues stay as archive
    total = 0
    for lg in cur:
        lid = lg["id"]; path = f"data/h-{slug(lid)}.json"
        if not os.path.exists(path) and os.path.exists(OLD):
            if json.load(open(OLD, encoding="utf-8")).get("league") == lid: os.replace(OLD, path)
        store = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
        def fetch(t, lid=lid):
            time.sleep(1.5)
            return get(f"/exchange/current/overview?league={urllib.parse.quote(lid)}&type={t}")
        store, n = update(store, lid, now, fetch)
        if n:
            json.dump(store, open(path, "w", encoding="utf-8"), separators=(",", ":")); total += n
        known[lid] = {"id": lid, "name": lg.get("name") or lid, "file": f"h-{slug(lid)}.json", "active": True}
        print("league", lid, n, "lines")
    if not total: sys.exit("no data fetched")
    idx.update(leagues=list(known.values()), updated=now)
    json.dump(idx, open(IDX, "w", encoding="utf-8"), separators=(",", ":"))
    if os.path.exists(OLD): os.remove(OLD)

if __name__ == "__main__":
    main()
