#!/usr/bin/env python3
"""Hourly collector: poe.ninja PoE2 economy -> data/history.json (run by GitHub Actions)."""
import json, os, sys, time, urllib.parse, urllib.request
BASE = "https://poe.ninja/poe2/api/economy"
UA = "poe2-flip-collector/0.1 (https://github.com/Black4Night/poe2-flip)"
TYPES = ["Currency", "Fragments", "Essences", "Runes", "Ritual", "Abyss", "UncutGems",
         "SoulCores", "Expedition", "Delirium", "Breach", "Verisium", "LineageSupportGems", "Idols"]
OUT = "data/history.json"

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

def update(store, league, now, fetch):
    if store.get("league") != league: store = {"league": league, "items": {}}
    n = 0
    for t in TYPES:
        try: d = fetch(t)
        except Exception as e: print("skip", t, e); continue
        core = d.get("core", {}); p = core.get("primary")
        store["primary"] = (p.get("name") or p.get("id")) if isinstance(p, dict) else (p or store.get("primary", "?"))
        items = core.get("items", [])
        if isinstance(items, dict): items = [{"id": k, **(v if isinstance(v, dict) else {"name": str(v)})} for k, v in items.items()]
        names = {str(x.get("id")): x.get("name") for x in items}
        for l in d.get("lines", []):
            pv = num(l.get("primaryValue"))
            if pv is None: continue
            i = str(l["id"]); n += 1
            it = store["items"].setdefault(f"{t}|{i}", {"n": names.get(i) or i, "t": t, "h": [], "s": []})
            it["n"] = names.get(i) or it["n"]; it["s"] = [sig(x) for x in spark_list(l.get("sparkline"))]
            vol = round(num(l.get("volumePrimaryValue")) or 0, 2); h = it["h"]
            if not h or h[-1][1] != sig(pv) or h[-1][2] != vol: h.append([now, sig(pv), vol])
            it["h"] = prune(h, now)
    if n: store["updated"] = now
    return store, n

if __name__ == "__main__":
    now = int(time.time())
    league = get("/leagues")[0]["id"]
    store = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    if store.get("league") not in (None, league):  # new league: archive the old file
        os.replace(OUT, f"data/archive-{store['league']}.json".replace(" ", "_"))
    def fetch(t):
        time.sleep(1.5)
        return get(f"/exchange/current/overview?league={urllib.parse.quote(league)}&type={t}")
    store, n = update(store, league, now, fetch)
    if not n: sys.exit("no data fetched")
    os.makedirs("data", exist_ok=True)
    json.dump(store, open(OUT, "w", encoding="utf-8"), separators=(",", ":"))
    print("ok", league, n, "lines")
