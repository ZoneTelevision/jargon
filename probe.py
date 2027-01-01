import build
for u in "https://www.cthousegop.com/feed/ https://cthousegop.com/feed/ https://www.housedems.ct.gov/rss.xml https://www.cga.ct.gov/rss https://ctgop.org/feed/ https://www.ctdems.org/feed/ https://ctnewsjunkie.com/feed/ https://www.newhavenindependent.org/feed/ https://dankennedy.net/feed/ https://ctstatefinance.org/feed https://portal.ct.gov/governor/news/press-releases?format=rss https://libertyblock.com/feed/".split():
    try:
        ok = build.allowed(u); t = build.parse(build.get(u), dict(name=u, column="right")); print("##", u, ok, len(t))
        for i in t[:5]: print("    ", i["date"][:10], i["title"][:110])
    except Exception as e: print("##", u, "FAIL", str(e)[:80])
