"""Writes search.json, the list that the Search page looks through: every Jargon original, and headlines from the last 60 days.
The feeds only carry their newest stories, so data/archive.json remembers the ones that have dropped off."""
import datetime as dt, json, pathlib
import contributors

FILE = pathlib.Path(__file__).parent / "data/archive.json"
DAYS, MOST = 60, 8000

def update(items, articles, base, now, when, file=None):
    file = file or FILE; old = json.loads(file.read_text("utf-8")) if file.exists() else {}
    for i in items: old[i["url"]] = [i["title"], i["source"], i["date"]]
    keep = [(u, r) for u, r in old.items() if dt.timedelta(hours=-1) <= now - when(r[2]) <= dt.timedelta(days=DAYS)]
    keep = dict(sorted(keep, key=lambda p: when(p[1][2]), reverse=True)[:MOST]); file.write_text(json.dumps(keep, ensure_ascii=False), "utf-8")
    nick = contributors.also()
    own = [dict(t=a["title"], s="By " + a["author"], u=base + a["page"], d=a["date"], j=1, k=" ".join([nick.get(a["author"], "")] + [contributors.plain(p) for p in a["body"]])) for a in articles]
    seen, rest = set(), []
    for u, (t, s, d) in keep.items():
        if (t.lower(), s) not in seen: seen.add((t.lower(), s)); rest.append(dict(t=t, s=s, u=u, d=when(d).isoformat(timespec="minutes")))
    return json.dumps(own + rest, ensure_ascii=False, separators=(",", ":"))
