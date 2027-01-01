import build, re, xml.etree.ElementTree as ET
for h in "drmichaelgoldstein4ct ctcommonsense capitoldispatch impactct tdcowgill theconnecticutnative billlalor ctblue4u jcherry152 elmcityobserver ctcommunitynews ctshovel ctexplored threadcitycti thedailyelm donpesci https://dailyructions.com/feed/".split():
    u = h if h.startswith("http") else f"https://{h}.substack.com/feed"
    try:
        ok = build.allowed(u); raw = build.get(u); t = build.parse(raw, dict(name=h, column="right"))
        d = re.search(rb"<description>(.*?)</description>", raw, re.S)
        print("##", h, "robots", ok, len(t), "| title:", re.search(rb"<title>(.*?)</title>", raw, re.S)[1][:80].decode("utf-8","replace"), "|", d and d[1][:220].decode("utf-8","replace"))
        for i in t[:7]: print("    ", i["date"][:10], i["title"][:110])
    except Exception as e: print("##", h, "FAIL", e)
