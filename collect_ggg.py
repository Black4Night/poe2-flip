"""Hourly currency-exchange collector (official GGG public API, PoE2)."""
import json, os, re, time, glob, base64, urllib.request, urllib.error
API = "https://web.poecdn.com/api/currency-exchange/poe2/"
UA = "OAuth poe2-flip-collector/0.2 (contact: https://github.com/Black4Night/poe2-flip)"
D, KEEP_H, MAX_REQ, DELAY = "data", 48, 60, 2.0
BASES = ["Metadata/Items/Currency/CurrencyModValues",    # Divine
         "Metadata/Items/Currency/CurrencyRerollRare",   # Chaos
         "Metadata/Items/Currency/CurrencyAddModToRare"] # Exalted
BASE_NAMES = dict(zip(BASES, ["Divine Orb", "Chaos Orb", "Exalted Orb"]))

def bad_league(l):
    w = re.split(r"[\s_-]+", l.lower())
    return any(x in w for x in ("hc", "ssf")) or any(k in l.lower() for k in ("hardcore", "ruthless"))

def slug(l): return re.sub(r"[^a-z0-9]+", "-", l.lower()).strip("-")

def get(ts):
    for attempt in (1, 2):
        req = urllib.request.Request(API + str(ts), headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r), 200
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 1:
                time.sleep(min(int(e.headers.get("Retry-After", "30") or 30), 120)); continue
            return None, e.code
        except Exception as e:
            print("net error:", e); return None, 0
    return None, 429

def fv(d, k):
    try: return float((d or {}).get(k))
    except (TypeError, ValueError): return None

def orient(a, b):
    ia, ib = a in BASES, b in BASES
    if ia and ib: return (b, a) if BASES.index(a) < BASES.index(b) else (a, b)  # (item, base)
    if ib: return a, b
    if ia: return b, a
    return None

def row(m, item, base):
    pr = []
    for k in ("lowest_ratio", "highest_ratio"):
        x, y = fv(m.get(k), item), fv(m.get(k), base)
        if x and y: pr.append(y / x)          # price of 1 item in base currency
    if not pr: return None
    vi, vb = fv(m.get("volume_traded"), item) or 0, fv(m.get("volume_traded"), base) or 0
    si = fv(m.get("highest_stock"), item) or 0
    return [round(min(pr), 6), round(max(pr), 6), vi, vb, si]

def load(p, default):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return default

def save(p, o):
    with open(p, "w", encoding="utf-8") as f: json.dump(o, f, separators=(",", ":"), ensure_ascii=False)

def norm(x): return re.sub(r"[^a-z0-9]", "", (x or "").lower())

def pretty(n, tail):
    """Readable name; ninja sometimes gives a code like 'vaal-siphoner' instead of a name."""
    if n and " " not in n and re.search(r"[-_]|^[a-z]", n):
        return " ".join(w.capitalize() for w in re.split(r"[-_]+", n) if w)
    return n or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tail)

def img_names():
    """poe.ninja items -> (by image tail: list of (name,img), by normalised name: (name,img))."""
    by_img, by_name = {}, {}
    for fn in glob.glob(os.path.join(D, "h-*.json")):
        for v in (load(fn, {}).get("items") or {}).values():
            i, n = v.get("i") or "", v.get("n")
            m = re.search(r"/gen/image/([^/]+)/", i)
            if not m or not n: continue
            try:
                s = m.group(1).replace("-", "+").replace("_", "/"); s += "=" * (-len(s) % 4)
                f = re.search(r'"f"\s*:\s*"([^"]+)"', base64.b64decode(s).decode("utf-8", "ignore"))
            except Exception: continue
            if not f: continue
            n = pretty(n, "")
            lst = by_img.setdefault(f.group(1).split("/")[-1], [])
            if all(x[0] != n for x in lst): lst.append((n, i))
            by_name.setdefault(norm(n), (n, i))
    return by_img, by_name

def resolve(tail, by_img, by_name):
    """-> (name or None, image or None). Tiers: ...2 = Greater, ...3 = Perfect (share one icon)."""
    d = re.search(r"\d+$", tail); d = d.group(0) if d else ""
    base = tail[:len(tail) - len(d)]
    if tail in by_name or norm(tail) in by_name: return by_name.get(norm(tail), (None, None))
    c = by_img.get(base if d in ("2", "3") else tail) or by_img.get(base) or []
    if not c: return None, None
    pre = {"2": "Greater ", "3": "Perfect "}.get(d)
    if pre:
        hit = [x for x in c if x[0].startswith(pre)]
        return hit[0] if hit else (None, c[0][1])
    plain = [x for x in c if not x[0].startswith(("Greater ", "Perfect "))]
    return plain[0] if len(plain) == 1 else (None, (plain or c)[0][1])

def main():
    os.makedirs(D, exist_ok=True)
    st = load(os.path.join(D, "ggg-state.json"), {})
    now = int(time.time()); limit = now - 7200            # only closed hours with margin
    ts = st.get("next") or (now // 3600 * 3600 - 24 * 3600)
    if ts < now - KEEP_H * 3600: ts = now // 3600 * 3600 - 24 * 3600
    files, errs, n, ids = {}, 0, 0, set()
    while ts <= limit and n < MAX_REQ and errs < 3:
        data, code = get(ts); n += 1
        if code == 404: break
        if not data or "markets" not in data:
            errs += 1; time.sleep(DELAY); continue
        sp = os.path.join(D, "ggg-sample.json")
        if not os.path.exists(sp): save(sp, data["markets"][:3])
        for m in data["markets"]:
            lg = m.get("league") or ""
            pair = m.get("market_pair") or []
            if not lg or bad_league(lg) or len(pair) != 2: continue
            o = orient(*pair)
            r = o and row(m, *o)
            if not r: continue
            f = files.setdefault(lg, load(os.path.join(D, f"ggg-{slug(lg)}.json"), {"league": lg, "hours": {}}))
            f["hours"].setdefault(str(ts), {})[o[0] + "|" + o[1]] = r
            ids.update(o)
        nxt = data.get("next_change_id")
        if not nxt or nxt <= ts: break
        ts = nxt; st["next"] = ts; time.sleep(DELAY)
    save(os.path.join(D, "ggg-state.json"), st)
    for lg, f in files.items():
        top = max(map(int, f["hours"])); f["hours"] = {k: v for k, v in f["hours"].items() if int(k) > top - KEEP_H * 3600}
        save(os.path.join(D, f"ggg-{slug(lg)}.json"), f)
    lst = []
    for fn in glob.glob(os.path.join(D, "ggg-*.json")):
        f = load(fn, {})
        if isinstance(f, dict) and f.get("league") and f.get("hours"):
            lst.append({"league": f["league"], "slug": slug(f["league"]), "ts": max(map(int, f["hours"]))})
            for h in f["hours"].values():
                for k in h: ids.update(k.split("|"))
    lst.sort(key=lambda x: (x["league"] == "Standard", -x["ts"]))
    save(os.path.join(D, "ggg-leagues.json"), lst)
    (by_img, by_name), names, missing = img_names(), {}, []
    over = load(os.path.join(D, "names-override.json"), {})
    for i in ids:
        tail = i.split("/")[-1]
        nm, im = resolve(tail, by_img, by_name)
        if not nm and not BASE_NAMES.get(i): missing.append(i)
        names[i] = {"n": BASE_NAMES.get(i) or pretty(nm, tail)}
        if im: names[i]["i"] = im
        if isinstance(over.get(i), dict): names[i].update(over[i])
    save(os.path.join(D, "names.json"), names)
    save(os.path.join(D, "names-missing.json"), sorted(missing))
    print(f"names missing={len(missing)} ok requests={n} errors={errs} leagues={len(lst)} next={st.get('next')}")

if __name__ == "__main__": main()
