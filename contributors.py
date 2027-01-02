"""Jargon originals: articles that contributing editors email in. Nothing waits for approval.
An email goes up when it is from an address in contributors.json, Gmail says the address is genuine (DMARC), and its subject starts with "Article:".
Deleting the email from Gmail takes the article down. Sending it again under the same headline replaces it.
The mailbox is contact_email in site.json. Off until the secret MAIL_PASSWORD (a Google app password for it) is set in GitHub.
The log and status.json are public, so nothing here prints an address or a message."""
import datetime as dt, email, email.policy, email.utils, hashlib, html, imaplib, io, json, os, pathlib, re, sys, zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).parent
FILE = ROOT / "data/articles.json"
MOST, MIN_WORDS, MAX_BYTES = 300, 30, 15_000_000
SUBJECT = re.compile(r"\s*article\s*(?:[:\-–—]+\s*(.*))?$", re.I | re.S)
SIGNOFF = re.compile(r"^(--|sent from (my|aol|the all new aol|yahoo|mail|outlook)\b.*|get outlook for .*)$", re.I)
esc = lambda s: html.escape(s, quote=True)
scramble = lambda a: hashlib.sha256(("jargon:" + a.strip().lower()).encode()).hexdigest()
squash = lambda s: re.sub(r"\s+", " ", s).strip()
plain = lambda p: squash(html.unescape(re.sub(r"<[^>]+>", "", p)))

def people():
    return {p["address"]: p["name"].strip() for p in json.loads((ROOT / "contributors.json").read_text("utf-8"))["people"] if p["name"].strip()}

def also(): return {p["name"].strip(): p.get("also", "") for p in json.loads((ROOT / "contributors.json").read_text("utf-8"))["people"]}

def genuine(msg, domain):
    """Gmail puts its own verdict first. Anything further down could have been written by the sender."""
    head = str(msg.get("Authentication-Results", ""))
    while (cut := re.sub(r'\([^()]*\)|"[^"]*"', " ", head)) != head: head = cut
    parts = [squash(p).lower() for p in head.split(";")]
    return parts[0] == "mx.google.com" and any(p.split(" ")[0] == "dmarc=pass" and f"header.from={domain}" in p.split(" ") for p in parts[1:])

def author(msg, known):
    """The byline, or None if this isn't really from a contributing editor."""
    got = msg.get_all("From", [])
    if len(got) != 1: return None
    who = email.utils.getaddresses([str(got[0])])
    if len(who) != 1 or "@" not in who[0][1]: return None
    a = who[0][1].lower()
    return known.get(scramble(a)) if genuine(msg, a.rsplit("@", 1)[1]) else None

class Reader(HTMLParser):
    """Keeps paragraphs and web links. Everything else in the email's formatting is dropped."""
    BLOCK, SKIP = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "blockquote", "ul", "ol"}, {"script", "style", "head", "title"}
    def __init__(self): super().__init__(convert_charrefs=True); self.out, self.now, self.skip, self.link = [], "", 0, False
    def end(self):
        if self.link: self.now += "</a>"; self.link = False
        if plain(self.now): self.out.append(squash(self.now))
        self.now = ""
    def handle_starttag(self, t, attrs):
        if t in self.SKIP: self.skip += 1
        elif t in self.BLOCK: self.end()
        elif t == "a" and not self.link and re.match(r"https?://[^\s]+$", u := dict(attrs).get("href") or ""): self.now += f'<a href="{esc(u)}">'; self.link = True
    def handle_endtag(self, t):
        if t in self.SKIP: self.skip = max(0, self.skip - 1)
        elif t in self.BLOCK: self.end()
        elif t == "a" and self.link: self.now += "</a>"; self.link = False
    def handle_data(self, d):
        if not self.skip: self.now += esc(d)

def linked(s): return re.sub(r"https?://[^\s<>\"]+[^\s<>\".,;:!?)]", lambda m: f'<a href="{esc(m[0])}">{esc(m[0])}</a>', s) if "http" in s else s

def word(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.getinfo("word/document.xml").file_size > MAX_BYTES: raise ValueError("too big")
        x = z.read("word/document.xml")
    if b"<!DOCTYPE" in x or b"<!ENTITY" in x: raise ValueError("refused")
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    L = (squash("".join(t.text or "" if t.tag == w + "t" else " " for t in p.iter() if t.tag in (w + "t", w + "tab", w + "br"))) for p in ET.fromstring(x).iter(w + "p"))
    return [linked(esc(p)) for p in L if p]

def body(msg):
    part = msg.get_body(("html", "plain"))
    if part is None: L = []
    elif part.get_content_subtype() == "html": r = Reader(); r.feed(part.get_content()); r.end(); L = r.out
    else: L = [linked(esc(squash(p))) for p in re.split(r"\n\s*\n|\n(?=-- ?\n|sent from )", part.get_content().replace("\r", ""), flags=re.I) if p.strip()]
    for k, p in enumerate(L):
        if SIGNOFF.match(plain(p)) or plain(p).startswith("-- "): L = L[:k]; break
    if words(L) < MIN_WORDS:   # the article may be an attached Word file
        for a in msg.iter_attachments():
            if (a.get_filename() or "").lower().endswith(".docx"): return word(a.get_content())
    return L

def words(L): return sum(len(plain(p).split()) for p in L)

def read(msg, name, now):
    L = body(msg); title = squash(SUBJECT.match(str(msg["Subject"]))[1] or "")
    if not title and L: title = plain(L.pop(0))
    if L and plain(L[0]).lower() == title.lower(): L.pop(0)
    if not 3 <= len(title) <= 200: raise ValueError("it has no headline")
    if words(L) < MIN_WORDS: raise ValueError(f"it has fewer than {MIN_WORDS} words")
    try: date = min(now, email.utils.parsedate_to_datetime(str(msg["Date"])).astimezone(dt.timezone.utc))
    except Exception: date = now
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:70].strip("-") or hashlib.sha1(title.encode()).hexdigest()[:10]
    return dict(title=title, author=name, date=date.isoformat(), page=f"story-{slug}.html", body=L)

class SignIn(Exception): pass

class Mailbox:
    def __init__(self, user, password):
        user, password = user.strip(), re.sub(r"\s+", "", password); self.m = imaplib.IMAP4_SSL("imap.gmail.com", timeout=30)
        try: self.m.login(user, password)
        except imaplib.IMAP4.error as e:   # say why, without showing either one
            code = (re.search(r"\[([A-Z]{3,30})\]", str(e)) or ["", "no code"])[1]
            hint = "contact_email is not a full Gmail address" if not re.fullmatch(r"[\w.]+@gmail\.com", user) else "MAIL_PASSWORD is not 16 letters" if not re.fullmatch(r"[a-zA-Z]{16}", password) else "both look the right shape"
            raise SignIn(f"Gmail refused the sign-in ({code}); {hint}") from None
        ok, _ = self.m.select('"[Gmail]/All Mail"', readonly=True)   # everything but Trash and Spam
        if ok != "OK": raise OSError("mailbox")
    def heads(self):
        ok, got = self.m.uid("SEARCH", "SUBJECT", '"article"')
        if ok != "OK": raise OSError("search")
        ids = got[0].split()[-MOST:]
        if not ids: return []
        ok, got = self.m.uid("FETCH", b",".join(ids), "(RFC822.SIZE BODY.PEEK[HEADER])")
        if ok != "OK": raise OSError("fetch")
        return [(re.search(rb"UID (\d+)", g[0])[1], int(re.search(rb"RFC822.SIZE (\d+)", g[0])[1]), g[1]) for g in got if isinstance(g, tuple)]
    def full(self, uid):
        ok, got = self.m.uid("FETCH", uid, "(BODY.PEEK[])")
        if ok != "OK": raise OSError("fetch")
        return next(g[1] for g in got if isinstance(g, tuple))
    def close(self):
        try: self.m.logout()
        except Exception: pass

def candidates(box, known):
    """Emails from contributing editors that ask to be posted, oldest first."""
    for uid, size, raw in box.heads():
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        try:
            if SUBJECT.match(str(msg.get("Subject", ""))) and (name := author(msg, known)): yield uid, size, hashlib.sha1(name.encode() + raw).hexdigest()[:12], name
        except Exception: continue

def open_box():
    user, password = json.loads((ROOT / "site.json").read_text("utf-8"))["contact_email"], os.environ.get("MAIL_PASSWORD", "")
    return Mailbox(user, password) if user and password and people() else None

def update(now, box=None, file=None):
    """The articles to show, newest first. If Gmail can't be reached, the ones already up stay up."""
    file = file or FILE; old = json.loads(file.read_text("utf-8")) if file.exists() else {}
    update.problems = []; update.keys = list(old)
    try:
        box = box or open_box()
        if not box: return []
        new = {}
        for uid, size, key, name in candidates(box, people()):
            if key in old: new[key] = old[key]; continue
            try:
                if size > MAX_BYTES: raise ValueError("it is too large")
                new[key] = read(email.message_from_bytes(box.full(uid), policy=email.policy.default), name, now)
                print("ok        article:", new[key]["title"])
            except OSError: raise
            except Exception as e: new[key] = dict(error=str(e) if type(e) is ValueError else "it could not be read")
        box.close()
        file.write_text(json.dumps(new, ensure_ascii=False), "utf-8")
    except Exception as e:
        new = old; update.problems.append("The article mailbox could not be read"); print("FAIL      article mailbox:", str(e) if type(e) is SignIn else type(e).__name__)
    update.keys = list(new); out = {}
    for a in new.values():
        if "error" in a: update.problems.append("An article email was not posted: " + a["error"]); continue
        first = out.get(a["page"]); out[a["page"]] = dict(a, date=first["date"]) if first else a   # a corrected copy keeps its first date
    return sorted(out.values(), key=lambda a: a["date"], reverse=True)

update.problems, update.keys = [], []

def waiting(keys, box=None):
    """Has a contributing editor sent something since the last build? Used between updates."""
    box = box or open_box()
    if not box: return False
    try: return {c[2] for c in candidates(box, people())} != set(keys)
    finally: box.close()

def pins(articles, base, now):
    """Just in entries: at the very top for the first hours, then down the list by age like any other story."""
    top = json.loads((ROOT / "contributors.json").read_text("utf-8"))["top_hours"]; age = lambda a: (now - dt.datetime.fromisoformat(a["date"])).total_seconds() / 3600
    return [dict(title=a["title"], url=base + a["page"], source=f'{a["author"]}, Jargon original', date=a["date"], added=a["date"], hold=age(a) < top) for a in articles if age(a) < 24 * 14]

def block(articles):
    """For the About page, once someone has an article up."""
    names = sorted({a["author"] for a in articles})
    return ("<h2>Contributing editors</h2>\n<p>" + esc(", ".join(names)) + ". Their articles are marked “Jargon original” and appear in full on Jargon. The views in them are the writer’s own.</p>") if names else ""

if __name__ == "__main__": print(scramble(sys.argv[1]))
