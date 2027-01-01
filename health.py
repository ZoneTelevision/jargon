"""The site's own check-up, done on every update. It looks over the finished page and the feeds and writes public/status.json,
which a person or a scheduled check can read at jargon.news/status.json. "problems" is empty when all is well."""
import json, re, time, urllib.error, urllib.request
import build, rotate

def reach(url):
    """Does the link open? 401, 403 and 429 usually mean the outlet blocks robots, not that the page is gone."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "JargonNewsBot/1.0"}), timeout=12) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except Exception: return 0

def check(out, items, failed, now, reach=reach):
    page = (out / "index.html").read_text("utf-8"); bad = []; hrs = lambda s: round((now - build.when(s)).total_seconds() / 3600, 1)
    part = lambda a, b: (re.search(re.escape(a) + r"(.*?)" + re.escape(b), page, re.S) or ["", ""])[1]
    just = re.findall(r'<a [^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', part("Just in</h2>", "</section>"))
    nat, lead = part('class="nats"', "</h2>"), part('class="lead"', "</h1>")
    if len(just) < 6: bad.append(f"Just in has only {len(just)} stories")
    if "<h2><a" not in nat: bad.append("No national headline")
    if "<a" not in lead: bad.append("No state headline")
    if nat and "<img" not in nat: bad.append("The national headline has no picture")
    if "{{" in page or "<!--pager-->" in page: bad.append("An unfinished placeholder is showing on the page")
    for img in set(re.findall(r'src="(static/[^"]+)"', page)):
        if not (build.ROOT / img).is_file(): bad.append("Missing picture: " + img)
    titles = [t for _, t in just]
    for k, t in enumerate(titles):
        if any(rotate.same(t, u) for u in titles[:k]): bad.append("Just in may show one story twice: " + t)
    feeds = {}
    for s in build.load("sources.json")["sources"]:
        if not s["on"]: continue
        mine = [i["date"] for i in items if i["source"] == s["name"]]; feeds[s["name"]] = dict(stories=len(mine), newest_hours=hrs(max(mine, key=build.when)) if mine else None, error=failed.get(s["name"]))
        if mine and feeds[s["name"]]["newest_hours"] < -0.5: bad.append(f"{s['name']}: its newest story is dated in the future, so its times may be misread")
    down = [k for k, f in feeds.items() if f["error"]]
    if len(down) > len(feeds) / 4: bad.append(f"{len(down)} of {len(feeds)} feeds failed this time")
    for side in ("right", "center", "left"):
        if not any(i["column"] == "nat-" + side and hrs(i["date"]) < 24 for i in items): bad.append(f"No national news from the {side} in the last day")
    links = {}
    for u, t in just[:10] + re.findall(r'<a [^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', nat + lead)[-4:]:
        u = build.html.unescape(u)
        if u not in links: links[u] = reach(u)
        if links[u] in (404, 410, 500, 0): bad.append(f"Link may be dead ({links[u] or 'no answer'}): {t}")
    log = [dict(kind=r["kind"], title=r["title"], hours_up=hrs(r["first"])) for r in (json.loads(rotate.FILE.read_text("utf-8")) if rotate.FILE.exists() else []) if r.get("last") == now.isoformat() and r["kind"] in ("national", "state")]
    return dict(checked=now.isoformat(), problems=list(dict.fromkeys(bad)), big_headlines=log, blocked_to_robots=[u for u, c in links.items() if c in (401, 403, 429)], feeds=feeds)
