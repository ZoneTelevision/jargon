#!/usr/bin/env python3
"""Free-to-reuse photos from Wikimedia Commons, for a site with ads.
Every new national headline gets its own photo by itself (see fresh). To choose one by hand:
  python3 photos.py "Havana classic car"   writes photos-found.html to choose from
Then put the photo's File: name in `commons` under `image` in national.json or lead.json.
The next build downloads it and writes the credit. Only public domain, CC0 and CC BY pass."""
import datetime as dt, html, json, pathlib, re, sys, urllib.request
from urllib.parse import urlencode

ROOT = pathlib.Path(__file__).parent
API = "https://commons.wikimedia.org/w/api.php?"
OK = re.compile(r"^(cc0|public domain|pd\b|cc by \d)", re.I)      # not NC, ND or SA
KIND = {"image/jpeg": ".jpg", "image/png": ".png"}
INFO = dict(action="query", format="json", prop="imageinfo", iiprop="url|mime|size|extmetadata", iiurlwidth=960)
text = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "JargonNewsBot/1.0 (Connecticut news site; photo credits)"})
    with urllib.request.urlopen(req, timeout=20) as r: return r.read(8_000_000)

def usable(pages):
    for p in sorted(pages, key=lambda p: p.get("index", 0)):
        i = (p.get("imageinfo") or [None])[0]
        if not i: continue
        m = {k: v.get("value", "") for k, v in i["extmetadata"].items()}
        lic = text(m.get("LicenseShortName", ""))
        if not OK.match(lic) or i["mime"] not in KIND or i["width"] < 900 or i["width"] < i["height"]: continue
        taken = re.search(r"\b(1[6-9]\d\d|20\d\d)\b", text(m.get("DateTimeOriginal", "")))
        yield dict(year=int(taken[1]) if taken else None, name=p["title"], license=lic, license_url=m.get("LicenseUrl", ""), who=text(m.get("Artist", "")) or "Unknown",
            page=i["descriptionurl"], thumb=i.get("thumburl") or i["url"], ext=KIND[i["mime"]])

def search(words, get=fetch):
    q = API + urlencode(dict(INFO, generator="search", gsrsearch=words + " filetype:bitmap", gsrnamespace=6, gsrlimit=50))
    return list(usable(json.loads(get(q)).get("query", {}).get("pages", {}).values()))

def attach(story, get=fetch):
    """Downloads the chosen photo into static and fills in its credit. On any failure the fallback file stays."""
    img = story.get("image") or {}
    if not img.get("commons"): return
    try:
        q = API + urlencode(dict(INFO, titles=img["commons"]))
        found = list(usable(json.loads(get(q))["query"]["pages"].values()))
        if not found: raise ValueError("missing, too small, or its license does not allow this use")
        f = found[0]; name = "photo-" + re.sub(r"[^a-z0-9]+", "-", f["name"][5:].rsplit(".", 1)[0].lower())[:60].strip("-") + f["ext"]
        path = ROOT / "static" / name
        if not path.exists(): path.write_bytes(get(f["thumb"]))
        img.update(file=name, credit=f'Photo: {f["who"]}, {f["license"]}, cropped', credit_url=f["page"])
        if img.get("commons_alt"): img["alt"] = img["commons_alt"]
        print("ok        photo:", img["credit"])
    except Exception as e: print("FAIL      photo, using the fallback:", e)

# ---- A new photo for every new national headline ----
# What the headline is about -> searches, each with a word the photo's own name must contain. Places and buildings, not people.
SUBJECTS = [(re.compile(rf"\b({p})", re.I), [tuple(x.split("|")) if "|" in x else (x, x.split()[0]) for x in q.split("; ")]) for p, q in (
    ("cuba|havana|castro", "Havana street; Havana Capitolio; Havana Malecon; Havana skyline; Cienfuegos Cuba; Havana harbor; Trinidad Cuba street; Havana old town; Matanzas Cuba; Havana cathedral"),
    ("gaza|palestin", "Gaza city; Ramallah city; Bethlehem view"), ("israel|netanyahu", "Jerusalem skyline; Tel Aviv skyline|Aviv; Knesset building; Haifa view"),
    ("iran|tehran", "Tehran skyline; Azadi Tower Tehran; Tehran street; Isfahan square"), ("ukraine|kyiv|zelensky", "Kyiv skyline; Kyiv street; Lviv city; Odesa city; Kharkiv city"),
    ("russia|putin|kremlin|moscow", "Kremlin Moscow; Moscow skyline; Moscow city street; Saint Petersburg Russia view|Petersburg"), ("china|beijing|xi\\b", "Beijing skyline; Shanghai skyline; Tiananmen gate; Shenzhen skyline"),
    ("taiwan", "Taipei skyline; Taipei 101"), ("north korea|pyongyang", "Pyongyang city"), ("korea|seoul", "Seoul skyline; Seoul street"), ("venezuela|maduro|caracas", "Caracas skyline; Caracas city; Maracaibo bridge"),
    ("syria|damascus", "Damascus city; Aleppo citadel"), ("mexic", "Mexico City skyline; Mexico City Zocalo; Tijuana border"), ("canad|ottawa|carney", "Ottawa Parliament Hill; Toronto skyline; Ottawa skyline"),
    ("india|kashmir|modi\\b", "New Delhi India Gate|Delhi; Mumbai skyline"), ("britain|u\\.?k\\.?\\b|london|starmer", "London Westminster; London skyline"), ("france|paris|macron", "Paris skyline; Paris street"), ("germany|berlin", "Berlin Reichstag; Berlin skyline"),
    ("nato|european union|e\\.?u\\.?\\b|europe", "NATO headquarters Brussels; Berlaymont building; Brussels skyline"), ("united nations|u\\.?n\\.?\\b", "United Nations headquarters New York; United Nations building"),
    ("greenland|denmark", "Nuuk Greenland; Copenhagen skyline"), ("puerto rico", "San Juan Puerto Rico"), ("new york|mamdani", "New York City skyline|New York; Manhattan skyline; New York City Hall|City Hall"), ("california|los angeles", "Los Angeles skyline; Sacramento Capitol; San Francisco skyline"),
    ("texas", "Austin Texas Capitol; Houston skyline; Dallas skyline"), ("florida|miami", "Miami skyline; Tallahassee Capitol"), ("chicago|illinois", "Chicago skyline; Chicago river"), ("minnesota|minneapolis", "Minneapolis skyline; Minnesota State Capitol"), ("epstein|maxwell", "Department of Justice building Washington|Justice"),
    ("supreme court|justices|scotus", "Supreme Court building Washington; United States Supreme Court|Supreme Court"),
    ("airstrike|strikes? on|missile|pentagon|air force", "F-35 aircraft; Pentagon aerial; F-16 aircraft; B-2 bomber aircraft; F-18 aircraft"), ("navy|troops|military|war\\b", "US Navy destroyer|Navy; aircraft carrier sea|carrier; Pentagon aerial; Navy ship port"),
    ("hurricane|tornado|storm|thunder", "storm clouds; lightning storm; thunderstorm clouds"), ("blizzard|snow|winter", "snowstorm street; snow plow"), ("wildfire", "wildfire smoke; wildfire helicopter"), ("flood", "flooded river; flooded road"), ("earthquake", "seismograph"),
    ("immigra|migrant|border|deport|ice\\b|asylum|visa", "Mexico United States border fence|border; border wall; border crossing; passport"), ("election|ballot|voters?\\b|midterm|primary|polls?\\b|redistrict", "ballot box; polling place; voting booth; vote here sign|vote"),
    ("fed\\b|federal reserve|interest rates?|inflation", "Federal Reserve building; Federal Reserve Washington; US dollar bills|dollar"), ("stocks?\\b|wall street", "New York Stock Exchange|Stock Exchange; Wall Street"), ("tariff|trade\\b|import", "container ship; container port; container terminal; cargo ship; port cranes|port; shipping containers|container; freight train|train"), ("unemployment|jobs|econom|recession|tax", "Wall Street; US Treasury building|Treasury; US dollar bills|dollar; IRS building"),
    ("oil\\b|energy|drilling|gas prices?", "oil refinery; offshore oil platform|platform; gas station; oil tanker"), ("climate|solar|wind\\b", "wind turbines|wind; solar panels; coal power plant|power"), ("medicaid|medicare|health|hospital|abortion|cdc\\b|obamacare", "hospital building; stethoscope; ambulance"), ("vaccin|measles|drug prices|fda\\b", "vaccine vial; syringe; pharmacy shelves; FDA building"),
    ("artificial intelligence|ai\\b|ai's|cyber|hack|data cent|tech\\b|chip", "data center; server racks|server; circuit board; microchip"), ("sue[sd]?\\b|suing|indict|trial|lawsuit|judge|convict|sentenc|arrest|charged|court", "United States courthouse|courthouse; courtroom; gavel; federal courthouse|courthouse"), ("fbi\\b|justice department|doj\\b", "FBI building; Department of Justice building Washington|Justice"),
    ("police|shooting|murder", "police car; police lights|police"), ("trump|white house|president|vance|cabinet", "White House Washington; White House north; White House south lawn; White House fence; Washington Monument"), ("congress|senat|house\\b|speaker|impeach|shutdown|lawmaker|capitol|bill\\b|democrat|republican|gop\\b", "United States Capitol|Capitol; US Capitol dome|Capitol; US Capitol night|Capitol; Capitol building Washington; Capitol Hill Washington"))]
ANYTHING = [("American flag", "flag"), ("United States flag", "flag"), ("Washington Monument", "Washington"), ("Lincoln Memorial", "Lincoln"), ("National Mall Washington", "Mall")]
# Old pictures, artwork, maps and anything that could show a victim, a suspect or a private person.
NOT = re.compile(r"\b(1[6-9]\d\d|19\d0s|maps?|logo|diagram|chart|plan|seal|stamp|poster|postcard|painting|engraving|drawing|illustration|sketch|print|lithograph|model|toy|lego|screenshot|cover|banknote|coin|portrait|man|men|woman|women|girls?|boys?|child(ren)?|kids?|baby|people|crowd|family|wedding|soldiers?|prisoners?|suspect|mugshot|victims?|bod(y|ies)|dead|funeral|grave\w*|cemetery|corpse|blood|crash\w*|wreck\w*|protest\w*|riot\w*|rally|march|demonstration|nude|naked|bikini|executions?|president \w+|senator|secretary|general|minister|visits?|meets|speech|ceremony|historic(al)?|old photo|restaurant|hotel|cat|dog)\b", re.I)
SEEN = ROOT / "data/photos.json"

def good(f, must):
    name = f["name"][5:].rsplit(".", 1)[0].replace("_", " ")
    return must.lower() in name.lower() and not NOT.search(name) and len(f["who"]) <= 90 and (not f["year"] or f["year"] >= 2005)

def fresh(story, now, get=fetch):
    """Gives this headline a photo that has not been on the page before. The same headline keeps its photo. If nothing is found, our own illustration stays."""
    seen = json.loads(SEEN.read_text("utf-8")) if SEEN.exists() else []
    title = story["headline"]; mine = next((s for s in seen if s["title"] == title), None); img = story.setdefault("image", {})
    try:
        if not mine:
            hit = next(((k, q) for k, (rx, q) in enumerate(SUBJECTS) if rx.search(title)), (len(SUBJECTS), ANYTHING)); k, asks = hit
            used = {s["name"] for s in seen}; turn = sum(s["subject"] == k for s in seen); options = []
            for n in range(len(asks)):
                words, must = asks[(turn + n) % len(asks)]
                options = [f for f in search(words, get) if good(f, must) and f["name"] not in used]
                if options: break
            if not options:   # nothing left on the exact subject, so use a national scene
                for words, must in ANYTHING[turn % 5:] + ANYTHING[:turn % 5]:
                    options = [f for f in search(words, get) if good(f, must) and f["name"] not in used]
                    if options: break
            if not options: raise ValueError("no unused photo found for this subject")
            f = options[0]; mine = dict(title=title, subject=k, at=now.isoformat(), **{x: f[x] for x in ("name", "who", "license", "page", "thumb", "ext")})
            mine["file"] = "photo-" + re.sub(r"[^a-z0-9]+", "-", f["name"][5:].rsplit(".", 1)[0].lower())[:60].strip("-") + f["ext"]
        path = ROOT / "static" / mine["file"]
        if not path.exists(): path.write_bytes(get(mine["thumb"]))
        if mine not in seen: SEEN.write_text(json.dumps((seen + [mine])[-600:], ensure_ascii=False), "utf-8")
        img.update(file=mine["file"], alt="File photo: " + mine["name"][5:].rsplit(".", 1)[0].replace("_", " "), credit=f'File photo: {mine["who"]}, {mine["license"]}, cropped', credit_url=mine["page"])
        print(f'ok        photo for "{title}": {mine["name"]}, {mine["license"]}')
    except Exception as e: print(f'FAIL      photo for "{title}", using our illustration: {e}')

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    e = html.escape
    rows = "".join(f'<p><img src="{e(f["thumb"])}" width="480"><br><b>{e(f["name"])}</b><br>{e(f["who"])}, {e(f["license"])}</p>' for f in search(" ".join(sys.argv[1:])))
    (ROOT / "photos-found.html").write_text('<!DOCTYPE html><meta charset="utf-8"><title>Photos found</title>' + (rows or "Nothing usable found."), "utf-8")
    print("open photos-found.html")
