"""Posts new Just in headlines to the Jargon Telegram channel, one message per update, 7 a.m. to 10 p.m. Eastern.
Off until two secrets are set in GitHub: TELEGRAM_TOKEN (from @BotFather) and TELEGRAM_CHAT (the channel, such as @jargonnews)."""
import html, json, pathlib, urllib.request

FILE = pathlib.Path(__file__).parent / "data/telegram.json"
START, END, MOST, KEEP = 7, 22, 5, 400

def _send(token, chat, text):
    body = json.dumps(dict(chat_id=chat, text=text, parse_mode="HTML", link_preview_options=dict(is_disabled=True), disable_notification=True)).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r: return json.load(r)["ok"]

def update(stories, hour, token, chat, same, base, send=_send, file=FILE):
    """stories is the Just in list, newest first. Returns the headlines posted."""
    if not (token and chat and START <= hour < END): return []
    old = json.loads(file.read_text("utf-8")) if file.exists() else []; new = []
    for s in stories:
        if len(new) < MOST and not any(s["url"] == o["url"] or same(s["title"], o["title"]) for o in old + new): new.append(dict(url=s["url"], title=s["title"], source=s["source"]))
    if not new: return []
    e = lambda t: html.escape(t, quote=True)
    text = "\n\n".join(f'<a href="{e(s["url"])}">{e(s["title"])}</a>\n{e(s["source"])}' for s in new) + f'\n\nMore at <a href="{e(base)}">jargon.news</a>'
    try: send(token, chat, text)
    except Exception as x: print("FAIL      Telegram:", type(x).__name__, getattr(x, "code", "")); return []   # never print the address: it holds the key
    file.write_text(json.dumps((old + new)[-KEEP:], ensure_ascii=False), "utf-8"); print("ok        Telegram:", len(new), "headlines")
    return new
