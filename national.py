"""Finds the national story for the band under the logo, from free sources.
1. National Weather Service: an extreme alert for Connecticut goes up by itself.
2. GDELT (free for commercial use, credit required): a crisis story that right,
   center and left national outlets are all covering at once.
A headline set by hand in national.json always wins over both."""
import datetime as dt, json, re
from urllib.parse import quote, urlsplit

STOP = set("a an and are as at be been but by for from had has have he her his how in into is it its more new not of on or over says say said she that the their they this to trump trumps president biden was were what when who why will with after amid before about us u.s video live updates news here than out up his could would year years day days people man woman first".split())

def words(title):
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z0-9']+", title.lower().replace("u.s.", "")) if w not in STOP and len(w) > 2}

def clean(t):
    t = re.sub(r"\s+([,.:;!?%’'])", r"\1", re.sub(r"\s+", " ", t)).strip()
    return re.sub(r"\s+[|–—-]\s+[^|–—-]{2,30}$", "", t)

def weather(get, cfg, now):
    data = json.loads(get("https://api.weather.gov/alerts/active?area=" + cfg["state"]))
    for f in data.get("features", []):
        p = f["properties"]
        ends = p.get("ends") or p.get("expires")
        if p.get("status") == "Actual" and p.get("messageType") != "Cancel" and p.get("severity") == "Extreme" and ends and dt.datetime.fromisoformat(ends) > now:
            return dict(label="Emergency alert", headline=f'{p["event"]} in Connecticut', url="https://www.weather.gov/alerts", angles=[
                dict(column="center", title=p["areaDesc"], source="National Weather Service", url="https://www.weather.gov/alerts")])

def articles(get, cfg):
    out = []
    for side, domains in cfg["outlets"].items():
        q = "(" + " OR ".join("domainis:" + d for d in domains) + ")"
        raw = get("https://api.gdeltproject.org/api/v2/doc/doc?query=" + quote(q) + f"&mode=artlist&format=json&maxrecords=250&sort=datedesc&timespan={cfg['hours']}h")
        for a in json.loads(raw).get("articles", []):
            if urlsplit(a["url"]).scheme in ("http", "https"):
                out.append(dict(column=side, title=clean(a["title"]), url=a["url"], source=a["domain"].removeprefix("www."), seen=a.get("seendate", "")))
        yield from out; out = []

def biggest(items, cfg):
    crisis = {next(iter(words(w)), w) for w in cfg["crisis_words"]}
    for i in items: i["w"] = words(i["title"])
    best = None
    for seed in items:
        if seed["column"] != "center" or not (cfg.get("any_topic") or seed["w"] & crisis): continue
        group = [i for i in items if len(i["w"] & seed["w"]) >= 2 and (cfg.get("any_topic") or i["w"] & seed["w"] & crisis)]
        outlets = {i["source"] for i in group}
        if {i["column"] for i in group} == {"right", "center", "left"} and len(outlets) >= cfg["min_outlets"] and (best is None or len(outlets) > best[0]):
            best = (len(outlets), seed, group)
    if not best: return None
    _, seed, group = best
    angle = {}
    for i in sorted(group, key=lambda i: len(i["w"] & seed["w"]), reverse=True):
        if i is not seed: L = angle.setdefault(i["column"], []); len(L) < 2 and i["source"] not in {x["source"] for x in L} and L.append(i)
    return dict(label="National", headline=seed["title"], url=seed["url"], credit=True,
        angles=[{k: i[k] for k in ("column", "title", "source", "url")} for c in ("right", "center", "left") for i in angle.get(c, [])])

def find(get, cfg, now):
    for name, step in (("weather alerts", lambda: weather(get, cfg, now)), ("GDELT", lambda: biggest(list(articles(get, cfg)), cfg))):
        try:
            got = step(); print(f"ok        {name}: {got['headline'] if got else 'nothing for the top band'}")
            if got: return got
        except Exception as e: print(f"FAIL      {name}: {e}")
