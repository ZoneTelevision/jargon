"""The feed a posting service reads to share stories on X and Facebook.
One new story at a time, about one an hour, 7 a.m. to 10 p.m. Eastern, never the same story twice.
Right, center and left take turns, and every fifth post may be national. Links go to jargon.news, which shows that story at the top."""
import datetime as dt, hashlib, html, json, pathlib
from email.utils import format_datetime

FILE = pathlib.Path(__file__).parent / "data/social.json"
GAP_MINUTES, START, END, KEEP, MAX_AGE_HOURS = 55, 7, 22, 120, 14

def choose(items, sent, now, when, skip):
    """The next story to share, or None."""
    done, titles = {s["url"] for s in sent}, {s["title"].lower() for s in sent}
    fresh = [i for i in items if not i["column"].startswith("air-") and i["url"] not in done and i["title"].lower() not in titles
        and not skip(i["title"]) and 0 <= (now - when(i["date"])).total_seconds() <= MAX_AGE_HOURS * 3600]
    nation = lambda i: i["column"].startswith("nat-")
    national_turn = len(sent) >= 4 and not any(nation(s) for s in sent[-4:])
    pool = [i for i in fresh if nation(i) == national_turn] or [i for i in fresh if not nation(i)]
    last_sides, last_sources = [s["column"] for s in sent[-2:]], [s["source"] for s in sent[-3:]]
    return max(pool, key=lambda i: (i["source"] not in last_sources, i["column"] not in last_sides, when(i["date"])), default=None)

def update(items, now, local, when, skip, file=FILE):
    sent = json.loads(file.read_text("utf-8")) if file.exists() else []
    rested = not sent or (now - when(sent[-1]["posted"])).total_seconds() >= GAP_MINUTES * 60
    if rested and START <= local.hour < END:
        i = choose(items, sent, now, when, skip)
        if i:
            sent.append(dict(id=hashlib.sha1(i["url"].encode()).hexdigest()[:10], title=i["title"], url=i["url"], source=i["source"], column=i["column"], posted=now.isoformat()))
            print("ok        shared:", i["title"], "-", i["source"])
    sent = sent[-KEEP:]; file.write_text(json.dumps(sent, ensure_ascii=False), "utf-8")
    return sent

def pages(sent, index, base, art):
    """One address per shared story: the front page with that story on top, and its own headline and picture on the share card."""
    import re
    e = lambda s: html.escape(str(s), quote=True); out = {}
    for s in sent:
        card = {"og:title": s["title"], "og:description": f'From {s["source"]}. Connecticut news from the right, the center and the left, on Jargon.', "og:url": f'{base}s/{s["id"]}.html', "og:image": base + "static/" + art(s), "og:image:alt": s["title"]}
        page = index.replace("<head>", '<head><base href="/">', 1)
        for k, v in card.items():
            page, n = re.subn(rf'<meta property="{k}" content="[^"]*">', lambda m: f'<meta property="{k}" content="{e(v)}">', page); assert n == 1, k
        out[s["id"] + ".html"] = page
    return out

def feed(sent, base, when):
    e = lambda s: html.escape(str(s), quote=True)
    rows = "".join(f'<item><title>{e(s["title"])} ({e(s["source"])})</title><link>{e(base)}s/{s["id"]}.html</link><guid isPermaLink="false">{s["id"]}</guid><pubDate>{format_datetime(when(s["posted"]))}</pubDate><source url="{e(s["url"])}">{e(s["source"])}</source></item>' for s in reversed(sent))
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>Jargon</title><link>{e(base)}</link><description>Connecticut news. Right, center and left.</description><language>en-us</language>{rows}</channel></rss>\n'
