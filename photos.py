#!/usr/bin/env python3
"""Free-to-reuse photos from Wikimedia Commons, for a site with ads.
  python3 photos.py "Havana classic car"   writes photos-found.html to choose from
Then put the photo's File: name in `commons` under `image` in national.json or lead.json.
The next build downloads it and writes the credit. Only public domain, CC0 and CC BY pass."""
import html, json, pathlib, re, sys, urllib.request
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
        yield dict(name=p["title"], license=lic, license_url=m.get("LicenseUrl", ""), who=text(m.get("Artist", "")) or "Unknown",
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

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    e = html.escape
    rows = "".join(f'<p><img src="{e(f["thumb"])}" width="480"><br><b>{e(f["name"])}</b><br>{e(f["who"])}, {e(f["license"])}</p>' for f in search(" ".join(sys.argv[1:])))
    (ROOT / "photos-found.html").write_text('<!DOCTYPE html><meta charset="utf-8"><title>Photos found</title>' + (rows or "Nothing usable found."), "utf-8")
    print("open photos-found.html")
