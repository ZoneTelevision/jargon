"""Watches the national feeds between regular updates. Looks every 5 minutes and stops early when a new big story appears,
so the page rebuilds right away. Otherwise it stops after 20 minutes for the regular update.
TOP holds the national headlines now on the page, as JSON."""
import datetime as dt, json, os, time
import build, contributors, national, rotate

def feeds():
    out = []
    for s in build.load("sources.json")["sources"]:
        if s["on"] and s["column"].startswith("nat-"):
            try: out += [dict(i, column=s["column"][4:]) for i in build.parse(build.get(s["url"]), s)]
            except Exception as e: print("FAIL     ", s["name"], e)
    return out

def news(top, now, items, alert=None, log=(), trends=()):
    """The headline worth rebuilding for, or None."""
    if alert: return None if alert["headline"] in top else alert["headline"]
    day = [i for i in items if 0 <= (now - build.when(i["date"])).total_seconds() < 86400]
    s = next(iter(national.top_stories(day, now, log, trends)), None)
    return s["headline"] if s and s["outlets"] >= national.BREAKING and s["headline"] not in top else None

def look(top, log=(), x=()):
    nat, now = build.load("national.json"), dt.datetime.now(dt.timezone.utc)
    try: alert = national.weather(build.get, nat["auto"], now)
    except Exception as e: alert = None; print("FAIL      weather", e)
    if nat["on"] and not alert: return None   # a headline set by hand stays put
    return news(top, now, feeds(), alert, log, rotate.trending(build.get, x))

if __name__ == "__main__":
    top, log, x = (json.loads(os.environ.get(k) or "[]") for k in ("TOP", "DONE", "X"))
    for n in range(4):
        time.sleep(300)
        if n == 3: break
        try:
            if contributors.waiting(json.loads(os.environ.get("MAIL") or "[]")): print("ARTICLE"); break
        except Exception as e: print("FAIL      article mailbox", type(e).__name__)
        try: found = look(top, log, x)
        except Exception as e: found = None; print("FAIL     ", e)
        if found: print("BREAKING ", found); break
