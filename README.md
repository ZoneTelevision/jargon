# Jargon

A Connecticut headline page that rebuilds itself about every 20 minutes, and checks for breaking national news every 5 (`breaking.py`).

It gathers headlines from public feeds and links to the publishers. GitHub Actions runs `build.py` and publishes the `public` folder.

## Run it
- `justin.json`: the Just in list under the logo. New stories go on top and push older ones down the page. Pin a story there with the time you added it. Set `promote` to true on a pin to move it down into the main headline.
- `lead.json`: the big headline. Change it by hand, or clear `headline` and the newest center story leads. `second` holds the two big headlines below it; empty the list and the two newest center stories fill in.
- `greeting.json`: a holiday band with its own start and end times, and a link to the launch announcement.
- `national.json`: the band right under the logo. Set a headline by hand with `on` and `until`, with as many links per side as you like, or leave `on` false and let `auto` fill it from two free sources: National Weather Service alerts for Connecticut, and GDELT, which tracks what the big outlets are running. Auto needs the same crisis story from right, center and left outlets, five outlets in all.
- `highlights.json`: which stories show in red, and small photos for stories in the columns.
- `sources.json`: add a news feed or Substack (`https://NAME.substack.com/feed`), choose its column, set `on`.
- Photos: run `python3 photos.py "Havana classic car"`, open `photos-found.html`, and copy the File: name you like into `commons` under `image` in `national.json` or `lead.json`. The build downloads it and writes the credit. It only accepts public domain, CC0 and CC BY photos. For your own photo, put it in `static` and fill in `file`, `alt` and `credit`.
- Talk shows and podcasts go in the On the air section: use column `air-right`, `air-center` or `air-left` in `sources.json`.
- `ads.json`: paste ad code into a slot.

- `posts.xml` on the site is the feed for posting to X and Facebook. `social.py` sets the pace and the hours.

## Keep in mind
- `python3 build.py --check` shows which feeds answer.
- Credit GDELT. The page already does.
- Before adding an ad network, name it on the privacy page.
- Do not add a timed page reload. AdSense does not allow it.
- The typewriter font is Courier Prime, under the SIL Open Font License in `static`.

- `topics.json`: subjects to keep in front (Soros, AI and tech giants, campus, trafficking, voting and fraud, First and Second Amendment, communism). Add or remove words there.
- `health.py`: the site checks itself on every update and writes the result to jargon.news/status.json.
- `rotate.py` also orders each column: every story is scored on every update (`rank`), new ones come in high, and a story that has led its column for a while steps down.
- `telegram.py`: posts new Just in headlines to a Telegram channel. Off until the secrets TELEGRAM_TOKEN and TELEGRAM_CHAT are set.
- Substack refuses GitHub's computers (403), so Substack feeds do not load here.
- `watch.py`: restarts the updates if they stop or hang, and opens a GitHub issue if a restart does not help. Runs on GitHub, with no approvals.

## Contributing editors
`contributors.py` posts articles that people listed in `contributors.json` email to the Jargon Gmail with a subject starting `Article:`. It needs the repository secret `MAIL_PASSWORD` (a Google app password for `contact_email` in `site.json`).
