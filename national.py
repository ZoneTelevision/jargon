"""Finds the national story for the band under the logo, from free sources.
1. National Weather Service: an extreme alert for Connecticut goes up by itself.
2. GDELT (free for commercial use, credit required): a crisis story that right,
   center and left national outlets are all covering at once.
A headline set by hand in national.json always wins over both."""
import datetime as dt, json, math, re
from urllib.parse import quote, urlsplit

STOP = set("a an and are as at be been but by for from had has have he her his how in into is it its more new not of on or over says say said she that the their they this to trump trumps president biden was were what when who why will with after amid before about us u.s video live updates news here than out up his could would year years day days people man woman first".split())

def words(title):
    title = re.sub(r"\banti-(?=\w)", "", title, flags=re.I)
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


# ---- The big national headline, chosen fresh on every build from the national feeds ----
GENERIC = set("house white senate democrat republican gop court judge federal government congress america american united state national news report official leader former woman men law bill vote party deal plan fight country governor senator lawmaker administration supreme black right left 2026 2027 2025 best worst review looking back happy top big story making make take show see strike release call hit launch activist arrest arrested detain detained demand near warn warning set again back death dead kill killed killing hunger protest rally million billion company star family home city police officer face claim reveal slam blast react respond open close end start move push win loss lose lost high low rise fall cut use long last next time week month".split())
SAME = {w: "strike" for w in "strike bombing bomb bombed attack airstrike war invasion military".split()}
GENERIC |= {w[:-1] for w in GENERIC if len(w) > 4 and w.endswith("s")}   # words() trims a final s
SAME.update(unemployed="unemployment", jobless="unemployment", reemployct="unemployment", cuban="cuba", chinese="china", iranian="iran", russian="russia", ukrainian="ukraine", israeli="israel", canadian="canada", mexican="mexico", venezuelan="venezuela", communism="communist")
SPORTS = re.compile(r"\b(nfl|nba|mlb|nhl|ncaa|quarterback|touchdown|playoffs?|falcons|super bowl|teammate|coach|bowl game|heisman)\b", re.I)
ROUNDUP = re.compile(r"\b(new year['\u2019]?s (eve|day|bash|resolutions?)|ring in|best of|year in review|looking back|photos|watch|podcast|newsletter|crossword|quiz|horoscope|read:|live updates)\b", re.I)
TOPICS = [(re.compile(rf"\b({p})", re.I), name, alt) for p, name, alt in (
    ("cuba|havana|castro", "cuba", ""),
    ("supreme court|justices|scotus", "court", "Illustration of the Supreme Court building"),
    ("hurricane|tornado|blizzard|snow|storm|flood|avalanche|earthquake|wildfire|heat wave", "weather", "Illustration of a storm seen from above"),
    ("immigra|migrant|border|deport|ice\\b|asylum|visa", "immigration", "Illustration of a passport"),
    ("election|ballot|voters?\\b|midterm|primary|polls?\\b|redistrict", "election", "Illustration of a ballot box"),
    ("airstrike|strikes? on|missile|troops|pentagon|navy|air force|military|war\\b|bomb", "military", "Illustration of a fighter jet"),
    ("fed\\b|federal reserve|inflation|tariff|jobs report|unemployment|econom|stocks?\\b|wall street|recession|interest rates?|tax", "economy", "Illustration of a market chart"),
    ("medicaid|medicare|health|vaccin|hospital|measles|drug prices|abortion|cdc\\b", "health", "Illustration of a medical cross"),
    ("artificial intelligence|ai\\b|ai's|cyber|hack|data cent|tech\\b|chip", "tech", "Illustration of a computer chip"),
    ("oil\\b|gas prices?|energy|climate|drilling|power grid", "energy", "Illustration of a gas pump"),
    ("sue[sd]?\\b|suing|indict|arrest|charged|trial|lawsuit|judge|convict|sentenc|fbi\\b|justice department|doj\\b|police|shooting|murder|prosecut", "justice", "Illustration of the scales of justice"),
    ("congress|senate|senator|house (democrat|republican|gop|speaker)|speaker|impeach|veto|shutdown|lawmaker|capitol|legislation|bill\\b", "congress", "Illustration of the U.S. Capitol"),
    ("israel|gaza|iran|ukraine|russia|china|nato|putin|zelensky|europe|united nations|un\\b|ambassador|palestin|korea|venezuela|kashmir|syria", "world", "Illustration of a globe"),
    ("trump|white house|president|vance|cabinet", "white-house", "Illustration of the White House"))]

def image(text):
    """Our own art by topic, used when photos.fresh finds no photo."""
    for rx, name, alt in TOPICS:
        if rx.search(text):
            if name == "cuba": return dict(file="cuba-flag.svg", alt="The flag of Cuba", credit="", credit_url="")
            return dict(file=f"art-{name}.svg", alt=alt, credit="Illustration: Jargon", credit_url="")
    return dict(file="art-nation.svg", alt="Illustration of the American flag", credit="Illustration: Jargon", credit_url="")

def keys(title): return {SAME.get(w, w) for w in words(title)}

def names(title):
    """The words that say what a story is about. In a sentence-style headline that means its proper names; otherwise any word that is not generic."""
    w = re.findall(r"[A-Za-z0-9']+", title.replace("U.S.", ""))
    big = [x for x in w[1:] if len(x) > 3]
    sentence = big and sum(x[0].islower() for x in big) > len(big) / 2
    pool = " ".join([w[0]] + [x for x in w[1:] if x[0].isupper()]) if sentence and w else title
    return keys(pool) - GENERIC

GIANT = 7      # a second national headline stacks under the first only when this many outlets have it, on all three sides
BREAKING = 4   # this many national outlets on the hottest story brings an early update

def top_stories(items, now=None, log=(), trends=()):
    """Up to two stories. One always shows. A second stacks under it only when it is just as widely covered: GIANT outlets or more, on all three sides."""
    pool = [dict(i, w=keys(i["title"]), n=names(i["title"])) for i in items if not SPORTS.search(i["title"]) and not ROUNDUP.search(i["title"])]
    pool.sort(key=lambda i: i["date"], reverse=True)
    groups = []
    for seed in (i for i in pool if i["column"] == "center"):
        same = [i for i in pool if i is seed or (len(i["w"] & seed["w"]) >= 2 and (i["w"] & seed["n"]) - GENERIC)]
        outlets, sides = {i["source"] for i in same}, {i["column"] for i in same}
        groups.append((len(sides) == 3, len(outlets), seed["date"], seed, same))
    if now:   # hottest first
        import rotate
        hot = {id(g): math.prod(rotate.heat(g[3]["title"], g[3]["date"], g[4], now, trends, log)) for g in groups}
        groups.sort(key=lambda g: (hot[id(g)], g[2]), reverse=True)
        for g in groups[:4]: print(f"          heat {hot[id(g)]:.1f}  {g[3]['title'][:80]}")
    else: groups.sort(key=lambda g: g[:3], reverse=True)
    out = []
    for all_sides, n, _, seed, same in groups:
        if out and not (all_sides and n >= GIANT): break
        if out and (len(seed["w"] & out[0]["w"]) >= 2 or {i["url"] for i in same} & out[0]["urls"]): continue
        angle = {}
        for i in sorted(same, key=lambda i: len(i["w"] & seed["w"]), reverse=True):
            L = angle.setdefault(i["column"], [])
            if i is not seed and len(L) < 2 and i["source"] not in {x["source"] for x in L}: L.append(i)
        angles = [{k: i[k] for k in ("column", "title", "source", "url")} for c in ("right", "center", "left") for i in angle.get(c, [])]
        out.append(dict(label="National", headline=seed["title"], url=seed["url"], source=seed["source"], angles=angles, image=image(seed["title"]), outlets=n, w=seed["w"], urls={i["url"] for i in same}))
        print(f"ok        national headline: {seed['title']} ({n} outlets, {'all sides' if all_sides else 'not all sides'})")
        if len(out) == 2: break
    return out
