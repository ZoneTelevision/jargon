"""Scores how hot each story is, so the big headlines stay up while they are hot and step down when they go stale.
Heat goes up with: how many outlets have the story, how recently each one posted about it, whether right, center and left all have it,
whether people are searching for it on Google right now, and whether it is one of the subjects in topics.json. It cools as the articles age and the longer the headline has been up.
Everything is scored again on every update. Also picks the state headlines from the Connecticut feeds."""
import datetime as dt, html, json, math, pathlib, re
import xml.etree.ElementTree as ET
import national

FILE = pathlib.Path(__file__).parent / "data/rotation.json"
COOL = 2       # hours on the page for a headline to lose half its heat
LEAD = 1.2     # a challenger has to be this much hotter than the headline now up, so they don't flicker
at = dt.datetime.fromisoformat
hours = lambda now, then: max(0, (now - at(then)).total_seconds() / 3600)

def history(kind, by_hand=(), file=FILE):
    """Headlines of this kind already used, and when they went up. by_hand ones are finished."""
    log = json.loads(file.read_text("utf-8")) if file.exists() else []
    log = [r for r in log if r["kind"] == kind]; latest = max((r.get("last", r["first"]) for r in log), default="")
    return [dict(title=r["title"], first=r["first"], up=r.get("last", r["first"]) == latest) for r in log] + [dict(r, over=True) for r in by_hand]

def record(kind, titles, now, file=FILE):
    log = json.loads(file.read_text("utf-8")) if file.exists() else []
    for t in titles:
        r = next((r for r in log if r["kind"] == kind and r["title"] == t), None)
        if not r: r = dict(kind=kind, title=t, first=now.isoformat()); log.append(r)
        r["last"] = now.isoformat()
    file.write_text(json.dumps([r for r in log if hours(now, r["first"]) < 72], ensure_ascii=False), "utf-8")

def trending(get):
    """What people are searching on Google now, in Connecticut and nationally. Only used for scoring, never shown."""
    out = []
    for place in ("US-CT", "US"):
        try:
            raw = get("https://trends.google.com/trending/rss?geo=" + place)
            if b"<!ENTITY" in raw: raise ValueError("feed declares entities, refused")
            for e in ET.fromstring(raw).iter("item"):
                f = [(c.tag.split("}")[-1], html.unescape(c.text or "")) for c in e.iter()]
                name = next(v for k, v in f if k == "title"); n = int(re.sub(r"\D", "", next((v for k, v in f if k == "approx_traffic"), "")) or 100)
                if not re.search(r"\bvs?\b", name) and not national.SPORTS.search(name): out.append(dict(name=name, heat=max(0, math.log10(n) - 1), titles=[v for k, v in f if k == "news_item_title"]))
        except Exception as x: print(f"FAIL      Google trends {place}: {x}")
    return out

def _topics():
    t = json.loads((pathlib.Path(__file__).parent / "topics.json").read_text("utf-8"))
    word = lambda w: re.escape(w).replace(r"\*", r"\w*")
    return t["boost"], {k: re.compile(r"(?<!\w)(" + "|".join(map(word, v)) + r")(?!\w)", re.I) for k, v in t["topics"].items()}
BOOST, TOPICS = _topics()

def topic(title):
    """The priority subject this headline is about, if any."""
    return next((k for k, rx in TOPICS.items() if rx.search(title)), None)

def searched(title, trends):
    w = national.keys(title)
    return max((t["heat"] for t in trends if (national.keys(t["name"]) and national.keys(t["name"]) <= w) or any(same(title, x) for x in t["titles"])), default=0)

def heat(title, date, group, now, trends=(), log=(), life=4):
    """group is every article on the story. life is the hours for an article to lose half its pull."""
    newest = {}
    for i in group: newest[i["source"]] = min(newest.get(i["source"], 99), hours(now, i["date"]))
    sides = len({i.get("side", i["column"]) for i in group})
    h = 2 * sum(0.5 ** (a / life) for a in newest.values()) + (sides - 1) + 0.5 * (len(newest) - 1) + 1.5 * searched(title, trends) + BOOST * bool(topic(title) and not national.SPORTS.search(title))
    return h, h and tired(title, date, now, log)

def tired(title, date, now, log):
    """1 for a new headline, falling by half every COOL hours it has been up. Older articles on the same story share the fatigue."""
    f = 1
    for r in log:
        if r["title"] == title or (same(title, r["title"]) and at(date) <= at(r["first"])):
            f = min(f, 0 if r.get("over") else 0.5 ** (hours(now, r["first"]) / COOL) * (LEAD if r.get("up") and r["title"] == title else 1))
    return f

PLACE = set("connecticut hartford haven state town city local resident county department official plan nearly million announce announced".split())
def same(a, b):
    """Two headlines on one story: two telling words in common, or one that is a name plus any other word."""
    both = national.keys(a) & national.keys(b); telling = both - national.GENERIC - PLACE
    return len(telling) >= 2 or (len(both) >= 2 and bool(telling & national.names(b)))

# What makes a Connecticut story front-page news, and what does not belong in a headline that size.
BIG = re.compile(r"\b(governor|lamont|lawmakers?|legislat\w+|general assembly|budget|tax(es)?|eversource|electric|rates?|unemploy\w+|cyberattack|lawsuit|sues?|court|judge|ruling|attorney general|tong|blumenthal|murphy|police|arrest\w*|charged|sentenced|shooting|fire|crash|explosion|evacuat\w+|emergency|outage|storm|hospital|schools?|layoffs?|closing|strike|protest\w*|rall(y|ies)|investigat\w+|audit|fraud|break-ins?|election|mayor|minimum wage|housing|electric boat|sikorsky|pratt)\b", re.I)
# Statewide news outranks one town's police blotter.
WIDE = re.compile(r"\b(connecticut|ct|state|statewide|governor|lamont|lawmakers?|legislat\w+|general assembly|budget|eversource|unemploy\w+|minimum wage|attorney general|tong|electric boat|sikorsky|pratt)\b", re.I)
# Private deaths are never the big headline.
SOFT = re.compile(r"\b(investigating (a |the )?death|untimely|sudden death|found dead|body found|suicide|overdose|obituary|how to|where to|what to know|things to|uconn (men|women)|basketball|football|hockey|weather|temperatures?|flurries|recipe|first night|new year'?s|new year\u2019s|holiday|dog|cat|gift|maternity|ribbon|anniversary)\b", re.I)

def state(items, now, log=(), trends=()):
    """The main state headline and two under it."""
    side = {"right": "right", "left": "left"}
    pool = [dict(i, side=side.get(i["column"], "center")) for i in items if i["column"] in ("right", "left", "center", "local", "tech") and 0 <= (now - at(i["date"])).total_seconds() < 86400
        and not any(rx.search(i["title"]) for rx in (national.SPORTS, national.ROUNDUP, SOFT))]
    ranked = []
    for seed in (i for i in pool if i["side"] == "center"):
        group = [i for i in pool if i is seed or same(i["title"], seed["title"])]
        h, fresh = heat(seed["title"], seed["date"], group, now, trends, log, life=6)
        h += 1.5 * bool(BIG.search(seed["title"])) + 1.5 * bool(WIDE.search(seed["title"]))
        ranked.append((h * fresh, seed["date"], seed, group, h))
    ranked.sort(key=lambda r: r[:2], reverse=True)
    picks = []
    for score, _, seed, group, _ in ranked:
        if len(picks) < 3 and not any(same(seed["title"], p["title"]) or p["source"] == seed["source"] and len(picks) == 2 for p, _, _ in picks): picks.append((seed, group, score))
    if not picks: return None
    top, group, score = picks[0]; angles = []
    for c in ("right", "center", "left"):
        a = next((i for i in sorted(group, key=lambda i: i["date"], reverse=True) if i["side"] == c and i["source"] != top["source"]), None)
        if a: angles.append(dict(column=c, title=a["title"], source=a["source"], url=a["url"]))
    print(f"ok        state headline: {top['title']} ({len({i['source'] for i in group})} outlets, heat {score:.1f}; next: " + "; ".join(f"{s['title'][:50]} {x:.1f}" for s, _, x in picks[1:]) + ")")
    return dict(headline=top["title"], url=top["url"], source=top["source"], angles=angles, second=[dict(title=s["title"], url=s["url"], source=s["source"]) for s, _, _ in picks[1:]])
