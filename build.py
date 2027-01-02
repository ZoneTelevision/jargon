#!/usr/bin/env python3
"""Builds public/index.html for Jargon. Standard library only.
  python3 build.py          fetch every feed and build
  python3 build.py --check  report which feeds work, build nothing
  python3 build.py --seed   build from data/seed.json without fetching"""
import datetime as dt, html, json, os, pathlib, re, shutil, sys, urllib.request, urllib.robotparser
import xml.etree.ElementTree as ET
import contributors, national, photos, rotate, search, social
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
try:
    from zoneinfo import ZoneInfo; TZ = ZoneInfo("America/New_York")
except Exception: TZ = dt.timezone.utc

ROOT = pathlib.Path(__file__).parent
AGENT = "JargonNewsBot/1.0"
PER_COLUMN, PER_SOURCE, MAX_AGE_DAYS = {"local": 12, "tech": 9, "nat-right": 5, "nat-center": 5, "nat-left": 5, "air-right": 5, "air-center": 5, "air-left": 5}, 4, 30
load = lambda p: json.loads((ROOT / p).read_text("utf-8"))
esc = lambda s: html.escape(str(s), quote=True)
web = lambda u: urlsplit(u).scheme in ("http", "https")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=20) as r: return r.read(5_000_000)

def allowed(url):
    p = urlsplit(url); rp = urllib.robotparser.RobotFileParser()
    try: rp.parse(get(f"{p.scheme}://{p.netloc}/robots.txt").decode("utf-8", "replace").splitlines())
    except Exception: return True
    return rp.can_fetch(AGENT, url)

def when(s):
    # NBC stations write "Wed, Dec 30 2026 09:49:19 PM" in local time. The standard parser drops the PM and the time zone.
    m = re.fullmatch(r"\s*(?:\w{3},?\s+)?(\w{3}) (\d{1,2}),? (\d{4}) (\d{1,2}:\d{2}:\d{2}) ([AP]M)\s*", s or "", re.I)
    if m: return dt.datetime.strptime(" ".join(m.groups()), "%b %d %Y %I:%M:%S %p").replace(tzinfo=TZ)
    try: d = parsedate_to_datetime(s)
    except Exception:
        try: d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)

TECH = re.compile(r"\b(AI|A\.I\.|artificial intelligence|cyber\w*|ransomware|hack(ed|ers?|ing)|data (cent(er|re)s?|breach\w*)|quantum|tech|technolog\w+|software|robot\w*|semiconductors?|broadband|chatbots?|startups?|drones?)\b", re.I)

OPINION = re.compile(r"\b(opinions?|op-?eds?|commentary|viewpoints?|editorials?|letters to the editor)\b", re.I)

def section(i):
    """Technology stories from newsrooms go in the tech section. Right and left stories stay in their columns."""
    c = i["column"]
    if c not in ("center", "local", "tech"): return c
    return "tech" if TECH.search(i["title"]) else None if c == "tech" else c

# Labels and daily forecasts that outlets put in their feeds. They are not news.
JUNK = re.compile(r"^(patch headlines|top stories|news briefs?|headlines|closings|live ?stream|watch live)\b|\b(mostly|partly) (clear|sunny|cloudy)\b|\b(low|mid|upper|high)[- ]?\d0s\b|\b(low|mid|upper|high)s? (\d0s)\b|\bsunny and\b|\bforecast:", re.I)

def rescue(raw):
    """For feeds that are cut off or have broken markup: keep only the whole items, and only the fields we use."""
    t = raw.decode("utf-8", "replace"); out = []
    for item in re.findall(r"<item[ >].*?</item>", t, re.S):
        row = ""
        for k in ("title", "link", "pubDate", "category"):
            for x in re.findall(rf"<{k}(?: [^>]*)?>(.*?)</{k}>", item, re.S)[:None if k == "category" else 1]:
                x = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", x, flags=re.S) if "<![CDATA[" in x else html.unescape(x)
                row += f"<{k}>{html.escape(x.strip())}</{k}>"
        out.append(f"<item>{row}</item>")
    if not out: raise ValueError("no stories found; the site may be blocking automated readers")
    return ET.fromstring("<rss>" + re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", "".join(out)) + "</rss>")

def parse(raw, src):
    if b"<!ENTITY" in raw: raise ValueError("feed declares entities, refused")
    out = []
    try: tree = ET.fromstring(raw)
    except ET.ParseError: tree = rescue(raw)
    for e in tree.iter():
        if e.tag.split("}")[-1] not in ("item", "entry"): continue
        f = {}
        for c in e:
            k = c.tag.split("}")[-1]
            if k == "link" and c.get("href"):
                if c.get("rel", "alternate") == "alternate": f["link"] = c.get("href")
            else: f.setdefault(k, "".join(c.itertext()).strip())
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", f.get("title", "")))).strip()
        date = when(f.get("pubDate") or f.get("published") or f.get("updated") or f.get("date") or "")
        link = f.get("link", "")
        if not (title and date and web(link)) or JUNK.search(title): continue
        if src.get("match") and not any(m.lower() in (title + " ").lower() for m in src["match"]): continue
        if any(m.lower() in title.lower() for m in src.get("skip", [])): continue
        tags = " | ".join((c.get("term") or c.text or "") for c in e if c.tag.split("}")[-1] == "category")
        if src["column"] in ("center", "local", "tech", "nat-center") and OPINION.search(f"{tags} | {title} | {urlsplit(link).path}"): continue   # newsroom opinion is placed by hand, right or left
        out.append(dict(title=title, url=link, date=date.isoformat(), source=src["name"], column=src["column"]))
    return out

def collect(check=False):
    cache_file = ROOT / "data/cache.json"
    cache = json.loads(cache_file.read_text("utf-8")) if cache_file.exists() else {}
    seen = cache.get("_seen", {})   # the earliest time each story carried, so an outlet that restamps an old story can't push it back to the top
    items = []
    for s in load("sources.json")["sources"]:
        if not s["on"]: continue
        try:
            if not allowed(s["url"]): raise PermissionError("robots.txt says no")
            got = parse(get(s["url"]), s)
            for i in got: i["date"] = seen[i["url"]] = min(i["date"], seen.get(i["url"], i["date"]), key=when)
            cache[s["name"]] = got
            print(f"ok    {len(got):3} {s['name']}")
        except Exception as e:
            got = cache.get(s["name"], [])   # keep the last good headlines
            collect.failed[s["name"]] = str(e)[:120]
            print(f"FAIL  {len(got):3} cached  {s['name']}: {e}")
        items += [dict(i, column=s["column"]) for i in got]
    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=4); cache["_seen"] = {u: d for u, d in seen.items() if when(d) > old}
    if not check: cache_file.write_text(json.dumps(cache, ensure_ascii=False), "utf-8")
    return items

collect.failed = {}

def pick(items, now, skip=()):
    cols, seen, count = {c: [] for c in ("right", "center", "left", "local", "tech", "nat-right", "nat-center", "nat-left", "air-right", "air-center", "air-left")}, set(skip), {}
    for i in sorted(items, key=lambda i: when(i["date"]), reverse=True):
        key = re.sub(r"\W+", "", i["title"].lower())
        if i["url"] in seen or key in seen or not -1 <= (now - when(i["date"])).days <= MAX_AGE_DAYS: continue
        c = section(i)
        if not c: continue
        n = count.get((c, i["source"]), 0)
        if len(cols[c]) >= PER_COLUMN.get(c, 10) or n >= (2 if c[:4] in ("air-", "nat-") else PER_SOURCE): continue
        seen |= {i["url"], key}; count[c, i["source"]] = n + 1; cols[c].append(i)
    return cols

def promote(lead, just):
    """A promoted Just in story becomes the main headline; the old one steps down."""
    up = next((p for p in just["pins"] if p.get("promote")), None)
    if not up: return lead
    old = [dict(title=lead["headline"], url=lead["url"], source=lead.get("source", ""))] if lead["headline"] else []
    return dict(headline=up["title"], url=up["url"], source=up["source"], angles=[], second=old + lead.get("second", []))

def small_town(i):
    """A town story that isn't on a priority subject. It stays off Just in and the social pages."""
    return i["source"] in {s["name"] for s in load("sources.json")["sources"] if s.get("town")} and not rotate.topic(i["title"], True)

def column_only():
    """Sources that stay in their own column: never in Just in, never posted to X or Facebook."""
    return {s["name"] for s in load("sources.json")["sources"] if s.get("column_only")}

def newest(items, just, used, now):
    """Newest first. A new story goes on top and pushes the oldest off the end. "hold" keeps a pin at the top."""
    fresh = lambda s: 0 <= (now - when(s)).total_seconds() / 3600 <= just["fill_hours"]
    out = [p for p in just["pins"] if p["url"] not in used and (p.get("hold") or fresh(p["added"]))]
    seen = set(used) | {p["url"] for p in out}; count = {}; feed = []
    town = {s["name"] for s in load("sources.json")["sources"] if s.get("town")}
    # National stories on a priority subject count as four hours newer when choosing which ones get in.
    early = lambda i: when(i["date"]) + dt.timedelta(hours=4 * bool(i["column"].startswith("nat-") and rotate.topic(i["title"]) and not national.SPORTS.search(i["title"])))
    for i in sorted(items, key=early, reverse=True):
        if i["column"].startswith("nat-") and count.get("nation", 0) >= just["national"]: continue   # mostly Connecticut
        if i["source"] in town and not rotate.topic(i["title"], True): continue   # small-town items stay in Around the state unless they are on a priority subject
        if any(rotate.same(i["title"], o["title"]) for o in feed + out): continue   # one headline per story
        if i["url"] in seen or not fresh(i["date"]) or section(i) is None or count.get(i["source"], 0) >= 3: continue
        seen.add(i["url"]); count[i["source"]] = count.get(i["source"], 0) + 1; i["column"].startswith("nat-") and count.update(nation=count.get("nation", 0) + 1); feed.append(i)
    out += feed
    out.sort(key=lambda i: (bool(i.get("hold")), when(i.get("added") or i["date"])), reverse=True)
    out = out[:just["total"]]
    # A real mix: national stories sit second, fifth and eighth, so they never bunch up at the top.
    nation = [i for i in out if i.get("column", "").startswith("nat-")]; out = [i for i in out if i not in nation]
    # On a slow local night, a national story that is two hours newer goes first, so the top never sits still.
    age = lambda i: when(i.get("added") or i["date"])
    first = 0 if nation and out and not out[0].get("hold") and (age(nation[0]) - age(out[0])).total_seconds() > 7200 else 1
    for k, i in enumerate(nation): out.insert(first + 3 * k, i)
    return out

def picture(story):
    """A photo from the static folder. Missing files are skipped, never shown broken."""
    p = story.get("image") or {}
    name = pathlib.PurePath(p.get("file") or "").name
    if not name or not (ROOT / "static" / name).is_file(): return ""
    who = esc(p.get("credit", ""))
    if who and web(p.get("credit_url", "")): who = f'<a href="{esc(p["credit_url"])}">{who}</a>'
    return f'<figure><a href="{esc(story["url"])}"><img src="static/{esc(name)}" alt="{esc(p.get("alt", ""))}"></a>' + (f"<figcaption>{who}</figcaption>" if who else "") + "</figure>"

def small_photo(i, fill):
    img = load("highlights.json")["photos"].get(i["url"])
    if not img: return ""
    story = dict(i, image=dict(img))
    if fill: photos.attach(story)
    return picture(story)

# Up to three Just in stories turn red: the ones with urgent news in the headline.
HOT = re.compile(r"\b(breaking|cyberattack|missiles?|strikes? on|attack(s|ed)?|explosion|evacuat\w+|emergency|shooting|shot|killed|dead|deadly|murder|manhunt|carjacking|crash|fire|arrest(s|ed)?|indict\w*|sues|lawsuit|resigns?|ousted|veto(es|ed)?|outage|recall)\b", re.I)

def link(i, red=False):
    hot = red or i["url"] in load("highlights.json")["red"]
    return f'<a{" class=hot" if hot else ""} href="{esc(i["url"])}">{esc(i["title"])}</a>'
def day(i):
    d = when(i["date"]).astimezone(TZ); return f"{d:%b} {d.day}"

def greeting(now):
    """The page's own clock shows and hides this, so it changes on time even between builds."""
    g = load("greeting.json")
    if not g["on"] or now >= when(g["until"]): return ""
    L = "".join(f"<li>{link(x)}<small>{esc(x['source'])}</small></li>" for x in g["links"])
    art = f'<img src="static/{esc(g["art"])}" alt="{esc(g["art_alt"])}" width="1200" height="430">' if g.get("art") else ""
    first = f'<p class="launch"><a href="{esc(g["launch"]["url"])}">{esc(g["launch"]["title"])}</a></p>' if g.get("launch") else ""
    return f'<section class="hny" data-from="{esc(g["from"])}" data-until="{esc(g["until"])}"{"" if now >= when(g["from"]) else " hidden"}><div class="w">{art}<h2>{esc(g["headline"])}</h2>{first}<ul>{L}</ul></div></section>'

TITLE = "Jargon | Connecticut News, National News, Every Side"
DESC = "Connecticut news, national news, every side. Today’s headlines from the right, the center and the left on one page, plus local news, technology and talk radio."

def seo(path, title, desc, home=False):
    """What search engines and social sites read: the page's true address, its share card and who publishes it."""
    site = load("site.json"); base = site["url"].rstrip("/") + "/"; u = esc(base + path); pic = esc(base + "static/share.png")
    out = f'<link rel="canonical" href="{u}">\n<meta name="robots" content="index,follow,max-image-preview:large">\n<link rel="apple-touch-icon" href="static/icon-180.png">\n'
    for k, x in dict(site_name="Jargon", type="website", title=esc(title), description=esc(desc), url=u, image=pic, locale="en_US").items(): out += f'<meta property="og:{k}" content="{x}">\n'
    out += '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="Jargon: Connecticut news from the right, center and left">\n<meta name="twitter:card" content="summary_large_image">'
    if home:
        org = {"@type": "Organization", "@id": base + "#org", "name": "Jargon", "url": base, "logo": base + "static/icon-512.png", "areaServed": {"@type": "State", "name": "Connecticut"}}
        if site["publisher"].strip(): org["parentOrganization"] = {"@type": "Organization", "name": site["publisher"]}
        data = {"@context": "https://schema.org", "@graph": [{"@type": "WebSite", "@id": base + "#site", "name": "Jargon", "alternateName": ["Jargon News", "Jargon Connecticut", "jargon.news"], "url": base, "description": desc, "inLanguage": "en-US", "publisher": {"@id": base + "#org"}}, org]}
        out += '\n<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + "</script>"
    return out

def new_tabs(page):
    """Stories open in a new tab, so Jargon stays open behind them."""
    return re.sub(r'<a (?![^>]*target=)([^>]*href="https?://)', r'<a target="_blank" rel="noopener" \1', page)

def analytics():
    """Google Analytics, without ad tracking, and not at all for readers who send the Global Privacy Control signal."""
    k = load("site.json").get("analytics_id", "").strip()
    if not k: return ""
    if not re.fullmatch(r"G-[A-Z0-9]{4,20}", k): sys.exit("site.json: analytics_id should look like G-XXXXXXXXXX")
    return f"""<script>if(!navigator.globalPrivacyControl){{const s=document.createElement("script");s.async=true;s.src="https://www.googletagmanager.com/gtag/js?id={k}";document.head.append(s);window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}gtag("js",new Date());gtag("config","{k}",{{allow_google_signals:false,allow_ad_personalization_signals:false}})}}</script>"""

def search_files(out, now, articles=()):
    base = load("site.json")["url"].rstrip("/") + "/"
    rows = f"<url><loc>{esc(base)}</loc><lastmod>{now:%Y-%m-%dT%H:%M:%SZ}</lastmod></url>" + "".join(f"<url><loc>{esc(base + p.name)}</loc></url>" for p in sorted((ROOT / "pages").glob("*.html")) if p.stem != "search") + "".join(f"<url><loc>{esc(base + a['page'])}</loc></url>" for a in articles)
    (out / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>\n', "utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}sitemap.xml\n", "utf-8")

def story(i, fill=False): return f"<li>{small_photo(i, fill)}{link(i)}<small>{esc(i['source'])}, {day(i)}</small></li>"

def pager(n, total):
    """Page numbers, like 1 2 3 4 Next. Page 1 is the front page."""
    if total < 2: return ""
    to = lambda k: "./" if k == 1 else f"page-{k}.html"
    out = f'<a href="{to(n - 1)}" rel="prev">« Back</a>' if n > 1 else ""
    out += "".join(f'<b aria-current="page">{k}</b>' if k == n else f'<a href="{to(k)}" aria-label="Page {k}">{k}</a>' for k in range(1, total + 1))
    return f'<nav class="pager" aria-label="Older headlines">{out}' + (f'<a href="{to(n + 1)}" rel="next">Next »</a>' if n < total else "") + "</nav>"

OLD = ("right", "center", "left", "local", "tech")

def older(items, now, front):
    """Headlines that no longer fit on the front page, newest first, up to five more pages."""
    key = lambda i: re.sub(r"\W+", "", i["title"].lower())
    used = {html.unescape(u) for u in re.findall(r'href="(https?://[^"]+)"', front)}
    used |= {key(i) for i in items if i["url"] in used}; out = []
    while len(out) < 5:
        cols = pick([i for i in items if section(i) in OLD], now, used); cols = {c: cols[c] for c in OLD}
        if sum(map(len, cols.values())) < 10: break
        out.append(cols)
        for L in cols.values():
            for i in L: used |= {i["url"], key(i)}
    return out

def page_numbers(out, items, now):
    """Adds the page numbers to the front page and writes the pages behind it."""
    for p in out.glob("page-*.html"): p.unlink()
    front = (out / "index.html").read_text("utf-8"); pages = older(items, now, front); total = len(pages) + 1
    (out / "index.html").write_text(front.replace("<!--pager-->", pager(1, total)), "utf-8")
    cut = lambda t, start: re.sub(re.escape(start) + r".*?</section>\n", "", t, flags=re.S)
    for n, cols in enumerate(pages, 2):
        t = (ROOT / "template.html").read_text("utf-8")
        for start in ('<section class="lead">', '<section class="air nation">', '<section class="air">'): t = cut(t, start)
        if not cols["tech"]: t = cut(t, '<section class="local tech">')
        if not cols["local"]: t = cut(t, '<section class="local">')
        v = {c: "".join(map(story, L)) or "<li>No more headlines here.</li>" for c, L in cols.items()}
        v["SEO"] = seo(f"page-{n}.html", f"Older headlines, page {n} - Jargon", DESC).replace('content="index,follow', 'content="noindex,follow')
        v["SECOND"] = f'<h1 class="older">Older headlines, page {n}</h1>'; v["PAGER"] = pager(n, total)
        page = fill_in(t, dict(common(now), **v)).replace(f"<title>{TITLE}</title>", f"<title>Older headlines, page {n} - Jargon</title>")
        (out / f"page-{n}.html").write_text(finish(page), "utf-8")
    print(f"ok        {total} pages of headlines")

def sponsor(s, name, now):
    """A sold spot. It runs only between its dates, always says Advertisement, and a political ad never runs without its paid-for-by line."""
    if not (s.get("text", "").strip() and web(s.get("url", ""))): return ""
    if (s.get("from") and now < when(s["from"])) or (s.get("until") and now >= when(s["until"])): return ""
    paid = s.get("paid_for_by", "").strip()
    if s.get("political", True) and not paid:
        print(f"WARNING   the {name} sponsor was left off the page: it needs paid_for_by"); return ""
    pic = pathlib.PurePath(s.get("image") or "").name
    img = f'<img src="static/{esc(pic)}" alt="">' if pic and (ROOT / "static" / pic).is_file() else ""
    lines = "<br>".join(esc(x) for x in (f"Paid for by {paid}" if paid else "", s.get("more", "").strip()) if x)
    return f'<aside class="ad box sponsor"><small>Advertisement</small><a href="{esc(s["url"])}" rel="sponsored noopener" target="_blank">{img}{esc(s["text"])}</a>' + (f"<small>{lines}</small>" if lines else "") + "</aside>"

def common(now):
    """The parts every headline page shares: banner, update time, ads and the advertising contact."""
    v, et = {k: "" for k in ("JUSTIN", "GREETING", "NATIONAL", "SECOND")}, now.astimezone(TZ)
    v["LOGO"] = (ROOT / "static/wordmark.svg").read_text("utf-8").strip()
    v["UPDATED"] = f"{et:%A, %B} {et.day}, {et.year}. Updated {et.hour % 12 or 12}:{et:%M} {'a.m.' if et.hour < 12 else 'p.m.'}"
    for name, slot in load("ads.json")["slots"].items():
        size = "wide" if name in ("top", "banner", "bottom") else "box"
        v["AD_" + name] = sponsor(slot.get("sponsor") or {}, name, now) or (f'<aside class="ad {size}"><small>Advertisement</small>{slot["html"]}</aside>' if slot["html"].strip() else "")   # hidden until there is a real ad
    v["CONTACT"] = f'Ad space is available. Write to {esc(load("site.json")["contact_email"])}.' if load("site.json")["contact_email"] else "Ad space is available at the top, in each column and at the bottom of the page."
    return v

def fill_in(t, v): return re.sub(r"\{\{([\w-]+)\}\}", lambda m: v[m[1]], t)
def finish(page): return new_tabs(page).replace("</head>", analytics() + "</head>", 1)

def render(items, now, auto=None, fill=True, trends=(), articles=()):
    just = load("justin.json"); just["pins"] = contributors.pins(articles, load("site.json")["url"].rstrip("/") + "/", now) + just["pins"]; just["pins"] = [p for p in just["pins"] if not p.get("until") or now < when(p["until"])]; lead = load("lead.json")
    if fill and not (lead.get("until") and now < when(lead["until"])):   # no headline set by hand, so pick one
        lead = rotate.state(items, now, rotate.history("state"), trends) or lead
    lead = promote(lead, just)
    if fill: photos.attach(lead)
    has, lead_second = bool(lead["headline"]), lead.get("second", [])[:2]
    nat = load("national.json"); ends = when(nat["until"]) if nat["until"] else None
    by_hand = nat["headline"] and web(nat["url"]) and ((nat["on"] and ends and now < ends) or not fill)
    nats = [nat] if by_hand else [dict(auto, image=auto.get("image") or national.image(auto["headline"]))] if auto else []
    log = rotate.history("national", nat.get("retired", []))
    if not nats:
        day_old = [dict(i, column=i["column"][4:]) for i in items if i["column"].startswith("nat-") and 0 <= (now - when(i["date"])).total_seconds() < 86400]
        nats = national.top_stories(day_old, now, log, trends)
    if fill:
        for n in nats:
            photos.attach(n)
            if not by_hand: photos.fresh(n, now)
        for f in (ROOT / "static").glob("photo-*"):   # drop pictures no longer on the page
            if (now.timestamp() - f.stat().st_mtime) > 86400 and f.name not in {n["image"]["file"] for n in nats}: f.unlink()
    render.top, render.done = [n["headline"] for n in nats], log
    render.shown = dict(national=render.top, state=[lead["headline"]])
    nat_urls = [u for n in nats for u in [n["url"]] + [a["url"] for a in n["angles"]]]
    used = nat_urls + [a["url"] for a in lead["angles"]] + [lead["url"]] + [s["url"] for s in lead_second]
    top = newest([i for i in items if not i["column"].startswith("air-") and i["source"] not in column_only()] if fill else [], just, used, now)
    render.just = top
    items = items + [dict(p, column="local") for p in just["pins"] if p["url"] not in {i["url"] for i in items}]   # bumped pins move down the page
    cols = pick(items, now, [t["url"] for t in top] + nat_urls + ([a["url"] for a in lead["angles"]] + [lead["url"]] if has else []) + [s["url"] for s in lead.get("second", [])])
    if not has and cols["center"]:
        c = cols["center"].pop(0); lead = dict(headline=c["title"], url=c["url"], angles=[])
    second = lead_second + cols["center"][:max(0, 2 - len(lead_second))]
    cols["center"] = cols["center"][max(0, 2 - len(lead_second)):]
    if fill:
        for c in ("right", "center", "left", "local", "tech"):   # each story is scored again, and the score decides where it lands
            cols[c] = rotate.rank(cols[c], items, now, trends, rotate.history("top-" + c))
            if cols[c]: render.shown["top-" + c] = [cols[c][0]["title"]]
    v = {c: "".join(story(i, fill) for i in L) or "<li>No recent headlines.</li>" for c, L in cols.items()}
    v["GREETING"] = greeting(now)
    v["SEO"] = seo("", TITLE, DESC, True)
    reds = [t["url"] for t in top if HOT.search(t["title"])][:3]
    v["JUSTIN"] = '<section class="now w"><h2>Just in</h2><ul>' + "".join(f"<li>{link(t, t["url"] in reds)} <span>{esc(t['source'])}</span></li>" for t in top) + "</ul></section>" if top else ""
    v["LEAD"] = link(dict(url=lead["url"], title=lead["headline"])) if lead["headline"] else "Jargon"
    v["LEADPIC"] = picture(lead)
    cls = {"right": "r", "left": "l", "center": ""}
    v["ANGLES"] = '<div class="angles">' + "".join(f'<div class="{cls[a["column"]]}">{link(a)}<small>{esc(a["source"])}</small></div>' for a in lead["angles"]) + "</div>" if lead["angles"] else ""
    v["NATIONAL"] = '<div class="nats">' + "".join(f'<section class="nat"><div class="w">{"" if k else "<p>" + esc(nat["label"]) + "</p>"}{picture(nat)}<h2>{link(dict(title=nat["headline"], url=nat["url"]))}</h2>' + (f'<small>{esc(nat["source"])}</small>' if nat.get("source") else "") + "<ul>" + "".join(f'<li class="{cls[c]}">' + "".join(f'<div>{link(a)}<small>{esc(a["source"])}</small></div>' for a in L) + "</li>" for c in ("right", "center", "left") if (L := [a for a in nat["angles"] if a["column"] == c])) + "</ul>" + ('<small>Found with the <a href="https://www.gdeltproject.org/">GDELT Project</a></small>' if nat.get("credit") else "") + "</div></section>" for k, nat in enumerate(nats)) + "</div>"
    v["SECOND"] = '<section class="second">' + "".join(f"<h2>{link(s)}<small>{esc(s['source'])}</small></h2>" for s in second) + "</section>" if second else ""
    return finish(fill_in((ROOT / "template.html").read_text("utf-8"), dict(common(now), **v, PAGER="<!--pager-->")))

def extra_pages(out, articles=()):
    site = load("site.json"); mail = site["contact_email"].strip()
    svg = (ROOT / "static/logo.svg").read_text("utf-8").replace('fill="#111"', 'fill="currentColor"')
    for k in ("contact_email", "publisher"):
        if not site[k].strip(): print(f"WARNING   site.json: {k} is empty. Fill it in before launch.")
    v = dict(LOGO=svg, EDITORS=contributors.block(articles), DATE=esc(site["privacy_date"]), MAILTO=esc(mail),
        TIPNOTE="This opens your own email app with the tip filled in, so you can check it and press send." if mail else "Tips open at launch, when our address is up.",
        EMAIL=f'Write to us at <a href="mailto:{esc(mail)}">{esc(mail)}</a>.' if mail else "Our contact address will be posted here at launch.",
        COUNTING='<li><b>Visitor counts.</b> We use Google Analytics to see how many people visit, which pages and links they use, their general area and their type of device. It sets cookies. Its ad features are turned off, and it does not load if your browser sends the Global Privacy Control signal. You can also block it with <a href="https://tools.google.com/dlpage/gaoptout">Google’s opt-out tool</a>.</li>' if site.get("analytics_id", "").strip() else "",
        OWNER=esc(site["publisher"].strip() or "its owners"),
        PUBLISHER=f'Jargon is published by {esc(site["publisher"])}.' if site["publisher"].strip() else "Publisher details will be posted here at launch.")
    shell = (ROOT / "page.html").read_text("utf-8")
    fill = lambda s, d: re.sub(r"\{\{(\w+)\}\}", lambda m: d[m[1]], s)
    for p in sorted((ROOT / "pages").glob("*.html")):
        head, body = p.read_text("utf-8").split("-->", 1)
        title, desc = [x.strip() for x in head.replace("<!--", "").split("|", 1)]
        (out / p.name).write_text(new_tabs(fill(shell, dict(v, TITLE=esc(title), DESC=esc(desc), SEO=seo(p.name, title + " - Jargon", desc), BODY=fill(body.strip(), v)))).replace("</head>", ("" if p.stem == "search" else analytics()) + "</head>", 1).replace('content="index,follow', 'content="noindex,follow' if p.stem == "search" else 'content="index,follow'), "utf-8")   # what people search for is not sent to Google Analytics
    for p in out.glob("story-*.html"): p.unlink()
    for a in articles:   # the writer's words are already escaped, and are never treated as template text
        d = when(a["date"]).astimezone(TZ); desc = contributors.plain(a["body"][0])[:155]
        v["BODY"] = f'<p><b>By {esc(a["author"])}</b><br>Contributing editor. {d:%B} {d.day}, {d.year}</p>\n' + "\n".join(f"<p>{p}</p>" for p in a["body"])
        page = fill(shell, dict(v, TITLE=esc(a["title"]), DESC=esc(desc), SEO=seo(a["page"], a["title"], desc).replace('"og:type" content="website"', '"og:type" content="article"')))
        (out / a["page"]).write_text(finish(page), "utf-8")

if __name__ == "__main__":
    sys.modules["build"] = sys.modules["__main__"]   # so health.py sees this same module
    now = dt.datetime.now(dt.timezone.utc)
    cfg = load("national.json")["auto"]
    auto = national.find(get, cfg, now) if cfg["on"] and "--seed" not in sys.argv else None
    if "--check" in sys.argv: collect(True); sys.exit()
    items = load("data/seed.json") if "--seed" in sys.argv else collect()
    if not items: sys.exit("No headlines at all; the existing page was left alone.")
    out = ROOT / "public"; out.mkdir(exist_ok=True)
    x = rotate.x_trends(now, os.environ.get("X_BEARER", "")) if "--seed" not in sys.argv else []
    articles = contributors.update(now) if "--seed" not in sys.argv else []
    (out / "index.html").write_text(render(items, now, auto, "--seed" not in sys.argv, rotate.trending(get, x) if "--seed" not in sys.argv else (), articles), "utf-8")
    if "--seed" not in sys.argv:
        for kind, titles in render.shown.items(): rotate.record(kind, titles, now)
    page_numbers(out, items, now); extra_pages(out, articles); search_files(out, now, articles)
    try: (out / "search.json").write_text(search.update(items, articles, load("site.json")["url"].rstrip("/") + "/", now, when), "utf-8")
    except Exception as e: print("FAIL      search:", type(e).__name__)   # never stops the site from updating
    if os.environ.get("GITHUB_OUTPUT"): open(os.environ["GITHUB_OUTPUT"], "a").write("top=" + json.dumps(render.top) + "\ndone=" + json.dumps(render.done) + "\nx=" + json.dumps(x) + "\nmail=" + json.dumps(contributors.update.keys) + "\n")   # for breaking.py
    if "--seed" not in sys.argv:
        sent = social.update([dict(i, column=section(i)) for i in items if section(i) and i["source"] not in column_only() and not small_town(i)], now, now.astimezone(TZ), when, national.ROUNDUP.search)
        base = load("site.json")["url"].rstrip("/") + "/"
        import telegram
        telegram.update(render.just, now.astimezone(TZ).hour, os.environ.get("TELEGRAM_TOKEN", ""), os.environ.get("TELEGRAM_CHAT", ""), rotate.same, base)
        (out / "posts.xml").write_text(social.feed(sent, base, when), "utf-8")
        def art(s):
            name = pathlib.PurePath(national.image(s["title"])["file"]).stem
            return f"{name}.png" if name != "art-nation" and (ROOT / "static" / f"{name}.png").is_file() else "art-nation.png" if s["column"].startswith("nat-") else "share.png"
        (out / "s").mkdir(exist_ok=True)
        for name, page in social.pages(sent, (out / "index.html").read_text("utf-8"), base, art).items(): (out / "s" / name).write_text(page, "utf-8")
    shutil.copytree(ROOT / "static", out / "static", dirs_exist_ok=True)
    shutil.copy(ROOT / "static/favicon.ico", out / "favicon.ico")   # where browsers look by default
    if "--seed" not in sys.argv:
        try:
            import health
            report = health.check(out, items, collect.failed, now); report["problems"] += contributors.update.problems
            (out / "status.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), "utf-8")
            print("CHECK-UP ", "all clear" if not report["problems"] else "; ".join(report["problems"]))
        except Exception as e: print("FAIL      check-up:", e)   # never stops the site from updating
    print("built public/index.html")
