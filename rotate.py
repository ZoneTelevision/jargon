"""Keeps the big headlines moving. No headline leads the page for more than HOURS. After that the next biggest story takes over,
and the old one can only come back as a newer headline. Also picks the state headlines from the Connecticut feeds."""
import datetime as dt, json, pathlib, re
import national

FILE = pathlib.Path(__file__).parent / "data/rotation.json"
HOURS = 2
at = dt.datetime.fromisoformat

def rested(kind, now, by_hand=(), file=FILE):
    """Headlines of this kind that have had their turn."""
    log = json.loads(file.read_text("utf-8")) if file.exists() else []
    return [r for r in log if r["kind"] == kind and (now - at(r["first"])).total_seconds() >= HOURS * 3600] + list(by_hand)

def record(kind, titles, now, file=FILE):
    log = json.loads(file.read_text("utf-8")) if file.exists() else []
    for t in titles:
        if not any(r["kind"] == kind and r["title"] == t for r in log): log.append(dict(kind=kind, title=t, first=now.isoformat()))
    file.write_text(json.dumps([r for r in log if (now - at(r["first"])).total_seconds() < 3 * 86400], ensure_ascii=False), "utf-8")

PLACE = set("connecticut hartford haven state town city local resident county department official plan nearly million announce announced".split())
def same(a, b):
    """Two headlines on one story: two telling words in common, or one that is a name plus any other word."""
    both = national.keys(a) & national.keys(b); telling = both - national.GENERIC - PLACE
    return len(telling) >= 2 or (len(both) >= 2 and bool(telling & national.names(b)))

def blocked(title, date, done):
    return any(r["title"] == title or (same(title, r["title"]) and at(date) <= at(r["first"])) for r in done)

# What makes a Connecticut story front-page news, and what does not belong in a headline that size.
BIG = re.compile(r"\b(governor|lamont|lawmakers?|legislat\w+|general assembly|budget|tax(es)?|eversource|electric|rates?|unemploy\w+|cyberattack|lawsuit|sues?|court|judge|ruling|attorney general|tong|blumenthal|murphy|police|arrest\w*|charged|sentenced|shooting|fire|crash|explosion|evacuat\w+|emergency|outage|storm|hospital|schools?|layoffs?|closing|strike|protest\w*|rall(y|ies)|investigat\w+|audit|fraud|break-ins?|election|mayor|minimum wage|housing|electric boat|sikorsky|pratt)\b", re.I)
# Statewide news outranks one town's police blotter.
WIDE = re.compile(r"\b(connecticut|ct|state|statewide|governor|lamont|lawmakers?|legislat\w+|general assembly|budget|eversource|unemploy\w+|minimum wage|attorney general|tong|electric boat|sikorsky|pratt)\b", re.I)
# Private deaths are never the big headline.
SOFT = re.compile(r"\b(investigating (a |the )?death|untimely|sudden death|found dead|body found|suicide|overdose|obituary|how to|where to|what to know|things to|uconn (men|women)|basketball|football|hockey|weather|temperatures?|flurries|recipe|first night|new year'?s|new year\u2019s|holiday|dog|cat|gift|maternity|ribbon|anniversary)\b", re.I)

def state(items, now, done):
    """The main state headline and two under it. More outlets and more sides count most, then hard news, then how new it is."""
    side = {"right": "right", "left": "left"}
    pool = [dict(i, side=side.get(i["column"], "center")) for i in items if i["column"] in ("right", "left", "center", "local", "tech") and 0 <= (now - at(i["date"])).total_seconds() < 86400
        and not any(rx.search(i["title"]) for rx in (national.SPORTS, national.ROUNDUP, SOFT))]
    ranked = []
    for seed in (i for i in pool if i["side"] == "center" and not blocked(i["title"], i["date"], done)):
        group = [i for i in pool if i is seed or same(i["title"], seed["title"])]
        outlets, sides = {i["source"] for i in group}, {i["side"] for i in group}
        score = 3 * (len(outlets) - 1) + len(sides) + 3 * bool(BIG.search(seed["title"])) + 3 * bool(WIDE.search(seed["title"])) - (now - at(seed["date"])).total_seconds() / 3600 / 2
        ranked.append((score, seed["date"], seed, group))
    ranked.sort(key=lambda r: r[:2], reverse=True)
    picks = []
    for _, _, seed, group in ranked:
        if len(picks) < 3 and not any(same(seed["title"], p["title"]) or p["source"] == seed["source"] and len(picks) == 2 for p, _ in picks): picks.append((seed, group))
    if not picks: return None
    top, group = picks[0]; angles = []
    for c in ("right", "center", "left"):
        a = next((i for i in sorted(group, key=lambda i: i["date"], reverse=True) if i["side"] == c and i["source"] != top["source"]), None)
        if a: angles.append(dict(column=c, title=a["title"], source=a["source"], url=a["url"]))
    print(f"ok        state headline: {top['title']} ({len({i['source'] for i in group})} outlets)")
    return dict(headline=top["title"], url=top["url"], source=top["source"], angles=angles, second=[dict(title=s["title"], url=s["url"], source=s["source"]) for s, _ in picks[1:]])
