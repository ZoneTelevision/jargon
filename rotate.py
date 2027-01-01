"""Scores how hot each story is, so the big headlines stay up while they are hot and step down when they go stale.
Heat goes up with: how many outlets have the story, how recently each one posted about it, whether right, center and left all have it,
whether people are searching for it on Google right now, and whether it is one of the subjects in topics.json. It cools as the articles age and the longer the headline has been up.
Everything is scored again on every update. Also picks the state headlines from the Connecticut feeds."""
import datetime as dt, html, json, math, pathlib, re, urllib.request
import xml.etree.ElementTree as ET
import national

FILE = pathlib.Path(__file__).parent / "data/rotation.json"
COOL = 1.25       # hours on the page for a headline to lose half its heat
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

X_EVERY = 1    # hours between paid looks at X, about $7 a month

def _x(key):
    req = urllib.request.Request("https://api.x.com/2/trends/by/woeid/23424977?max_trends=50&trend.fields=trend_name,tweet_count", headers={"Authorization": "Bearer " + key, "User-Agent": "JargonNewsBot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r: return json.loads(r.read(500_000))

def x_trends(now, key, ask=_x, file=FILE):
    """U.S. trends from X's own paid service. Off until the X_BEARER secret is set. Looks once an hour and remembers the answer in between."""
    if not key: return []
    log = json.loads(file.read_text("utf-8")) if file.exists() else []
    old = next((r for r in log if r["kind"] == "_x"), None)
    if old and hours(now, old["first"]) < X_EVERY - 0.1: return old["data"]
    try:
        out = []
        for t in ask(key).get("data", []):
            name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t["trend_name"].lstrip("#"))
            if not re.search(r"\bvs?\b", name) and not national.SPORTS.search(name): out.append(dict(name=name, heat=min(3, max(0.5, math.log10(t.get("tweet_count") or 1) - 2.5)), titles=[]))
        print(f"ok        X trends: {len(out)}")
    except Exception as e: out = old["data"] if old else []; print("FAIL      X trends:", type(e).__name__, getattr(e, "code", ""))
    file.write_text(json.dumps([r for r in log if r["kind"] != "_x"] + [dict(kind="_x", title="", first=now.isoformat(), data=out)], ensure_ascii=False), "utf-8")
    return out

def bluesky(get):
    out = []
    for t in json.loads(get("https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=20")).get("trends", []):
        if t.get("category") not in ("sports", "culture"): out.append(dict(name=t["displayName"], heat=min(3, max(0.5, math.log10(t.get("postCount") or 1) - 2)), titles=[t["displayName"]]))
    return out

def trending(get, x=()):
    """What people are searching on Google and talking about on X and Bluesky. Only used for scoring, never shown.
    Bluesky leans left and X leans right, so Bluesky counts only while X does too."""
    out = []
    for place in ("US-CT", "US"):
        try:
            raw = get("https://trends.google.com/trending/rss?geo=" + place)
            if b"<!ENTITY" in raw: raise ValueError("feed declares entities, refused")
            for item in ET.fromstring(raw).iter("item"):
                f = [(c.tag.split("}")[-1], html.unescape(c.text or "")) for c in item.iter()]
                name = next(v for k, v in f if k == "title"); n = int(re.sub(r"\D", "", next((v for k, v in f if k == "approx_traffic"), "")) or 100)
                if not re.search(r"\bvs?\b", name) and not national.SPORTS.search(name): out.append(dict(name=name, heat=max(0, math.log10(n) - 1), titles=[v for k, v in f if k == "news_item_title"]))
        except Exception as e: print(f"FAIL      Google trends {place}: {e}")
    if x:
        out += x
        try: out += bluesky(get)
        except Exception as e: print("FAIL      Bluesky trends:", e)
    return out

def _topics():
    t = json.loads((pathlib.Path(__file__).parent / "topics.json").read_text("utf-8"))
    word = lambda w: re.escape(w).replace(r"\*", r"\w*")
    make = lambda d: {k: re.compile(r"(?<!\w)(" + "|".join(map(word, v)) + r")(?!\w)", re.I) for k, v in d.items()}
    return t["boost"], make(t["topics"]), make(t["local"])
BOOST, TOPICS, LOCAL = _topics()
CT = re.compile(r"\b(connecticut|conn\.|ct|greenwich|westport|darien|new canaan|fairfield|ridgefield|weston|wilton|stamford|norwalk|litchfield|washington depot|kent, conn|roxbury|old lyme|essex|new haven|hartford|mystic)\b", re.I)

def topic(title, local=False):
    """The priority subject this headline is about, if any. local is for stories from Connecticut outlets."""
    return next((k for k, rx in TOPICS.items() if rx.search(title)), None) or next((k for k, rx in LOCAL.items() if rx.search(title) and (local or CT.search(title))), None)

def searched(title, trends):
    w = national.keys(title)
    sure = lambda t: 1 if len(national.keys(t["name"])) > 1 else 0.5   # a one-word search is a weaker match
    return max((t["heat"] * sure(t) for t in trends if (national.keys(t["name"]) - national.GENERIC and national.keys(t["name"]) <= w) or any(same(title, x) for x in t["titles"])), default=0)

def heat(title, date, group, now, trends=(), log=(), life=4, local=False):
    """group is every article on the story. life is the hours for an article to lose half its pull."""
    newest = {}
    for i in group: newest[i["source"]] = min(newest.get(i["source"], 99), hours(now, i["date"]))
    sides = len({i.get("side", i["column"]) for i in group})
    # Each side is capped at its two freshest outlets, so no one side can push a story up alone. Every extra side adds a lot.
    by_side = {}
    for i in group: by_side.setdefault(i.get("side", i["column"]), {})[i["source"]] = newest[i["source"]]
    h = 2 * sum(0.5 ** (a / life) for s in by_side.values() for a in sorted(s.values())[:2]) + 2.5 * (sides - 1) + 0.3 * (len(newest) - 1) + 1.5 * searched(title, trends) + BOOST * bool(topic(title, local) and not national.SPORTS.search(title))
    return h, h and tired(title, date, now, log)

def tired(title, date, now, log):
    """1 for a new headline, falling by half every COOL hours it has been up. Older articles on the same story share the fatigue."""
    f = 1
    for r in log:
        if r["title"] == title or (same(title, r["title"]) and at(date) <= at(r["first"])):
            f = min(f, 0 if r.get("over") else 0.5 ** (hours(now, r["first"]) / COOL) * (LEAD if r.get("up") and r["title"] == title else 1))
        elif same(title, r["title"]) and hours(now, r["first"]) < 8 and not r.get("up"): f = min(f, 0.7)   # a new turn in a story that already led today
    return f

TURN, FLOOR = 2, 0.3   # hours for a story that has been first in its column to lose half its score, and the least it can fall to

def rank(stories, items, now, trends=(), log=()):
    """Puts a column in order by score, worked out again on every update. New stories come in high and push the rest down.
    A priority subject, big news, more outlets on the story or a lot of searches raise the score. Age lowers it, and so does time already spent at the top."""
    def score(i):
        outlets = {x["source"] for x in items if hours(now, x["date"]) < 72 and same(x["title"], i["title"])} | {i["source"]}
        s = 1 + bool(topic(i["title"], True)) + 0.5 * bool(BIG.search(i["title"])) + 0.5 * min(3, len(outlets) - 1) + 0.75 * min(2, searched(i["title"], trends))
        led = max([hours(now, r["first"]) for r in log if r["title"] == i["title"]], default=0)
        return s * 0.5 ** (hours(now, i["date"]) / 12) * max(FLOOR, 0.5 ** (led / TURN))
    return sorted(stories, key=score, reverse=True)

PLACE = set("connecticut hartford haven state town city local resident county department official plan nearly million announce announced".split())
def same(a, b):
    """Two headlines on one story: two telling words in common, or one that is a name plus any other word."""
    both = national.keys(a) & national.keys(b); telling = both - national.GENERIC - PLACE
    return len(telling) >= 2 or (len(both) >= 2 and bool(telling & national.names(b)))

# What makes a Connecticut story front-page news, and what does not belong in a headline that size.
BIG = re.compile(r"\b(senate (run|race|campaign|bid)|campaign|candidate|running for|showdown|resigns?|governor|lamont|lawmakers?|legislat\w+|general assembly|budget|tax(es)?|eversource|electric|rates?|unemploy\w+|cyberattack|lawsuit|sues?|court|judge|ruling|attorney general|tong|blumenthal|murphy|police|arrest\w*|charged|sentenced|shooting|fire|crash|explosion|evacuat\w+|emergency|outage|storm|hospital|schools?|layoffs?|closing|strike|protest\w*|rall(y|ies)|investigat\w+|audit|fraud|break-ins?|election|mayor|minimum wage|housing|electric boat|sikorsky|pratt)\b", re.I)
# Statewide news outranks one town's police blotter.
WIDE = re.compile(r"\b(senate (run|race|campaign|bid)|blumenthal|murphy|connecticut|ct|state|statewide|governor|lamont|lawmakers?|legislat\w+|general assembly|budget|eversource|unemploy\w+|minimum wage|attorney general|tong|electric boat|sikorsky|pratt)\b", re.I)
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
        h, fresh = heat(seed["title"], seed["date"], group, now, trends, log, life=6, local=True)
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
    print(f"          why: searched {searched(top['title'], trends):.1f}, subject {topic(top['title'], True)}")
    print(f"ok        state headline: {top['title']} ({len({i['source'] for i in group})} outlets, heat {score:.1f}; next: " + "; ".join(f"{s['title'][:50]} {x:.1f}" for s, _, x in picks[1:]) + ")")
    return dict(headline=top["title"], url=top["url"], source=top["source"], angles=angles, second=[dict(title=s["title"], url=s["url"], source=s["source"]) for s, _, _ in picks[1:]])
