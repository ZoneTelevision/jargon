"""The watchman. Runs on GitHub (.github/workflows/watch.yml), not in a chat, so it never waits for anyone's approval.
Restarts the updates if they stop or hang. If a restart does not bring the page back, it opens a GitHub issue, and closes it on recovery."""
import datetime as dt, json, os, subprocess, time, urllib.request

ALIVE = ("queued", "in_progress", "waiting", "pending", "requested")
HUNG, STALE, BURST = 50, 75, 5   # minutes a run may last; minutes the page may age; runs in 30 minutes before we stop restarting
TITLE = "Jargon has stopped updating"

def plan(runs, now):
    """What to do about the runs, newest first: (run ids to cancel, start a new one?)."""
    age = lambda r: (now - dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))).total_seconds() / 60
    live = [r for r in runs if r["status"] in ALIVE]
    hung = [r["id"] for r in live if age(r) > HUNG]
    if len(live) > len(hung): return hung, False   # an update is under way
    return hung, sum(age(r) < 30 for r in runs) < BURST

def page_age(now):
    """Minutes since the live page was built, or None if it does not open."""
    for n in range(3):
        try:
            u = f"https://jargon.news/status.json?t={int(time.time())}"
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "JargonNewsBot/1.0"}), timeout=20) as r:
                return (now - dt.datetime.fromisoformat(json.load(r)["checked"])).total_seconds() / 60
        except Exception as e: print("No answer:", e); time.sleep(10 if n < 2 else 0)

def gh(*a): return subprocess.run(["gh", *a], check=True, capture_output=True, text=True).stdout

def main():
    repo = os.environ["GITHUB_REPOSITORY"]; now = dt.datetime.now(dt.timezone.utc)
    runs = json.loads(gh("api", f"repos/{repo}/actions/workflows/build.yml/runs?per_page=30"))["workflow_runs"]
    hung, start = plan(runs, now)
    for i in hung:
        print("Cancelling a stuck update:", i)
        try: gh("api", "-X", "POST", f"repos/{repo}/actions/runs/{i}/force-cancel")
        except subprocess.CalledProcessError as e: print(e.stderr)
    if start: gh("workflow", "run", "build.yml", "--repo", repo, "--ref", "main"); print("Updates had stopped. Restarted.")
    age = page_age(now); print("Page age in minutes:", age)
    if start and (age is None or age > STALE):   # give the restart a chance before raising the alarm
        time.sleep(300); age = page_age(dt.datetime.now(dt.timezone.utc)); print("After the restart:", age)
    found = json.loads(gh("issue", "list", "--repo", repo, "--state", "open", "--search", f'"{TITLE}" in:title', "--json", "number,title"))
    mine = [i["number"] for i in found if i["title"] == TITLE]
    if age is None or age > STALE:
        what = "The page does not open." if age is None else f"The page was last updated {age:.0f} minutes ago."
        if not mine: gh("issue", "create", "--repo", repo, "--title", TITLE, "--assignee", repo.split("/")[0], "--body", what + " The automatic restart has not fixed it yet and will keep trying. This closes itself when the page is back.")
    else:
        for n in mine: gh("issue", "close", str(n), "--repo", repo, "--comment", "The page is updating again.")

if __name__ == "__main__": main()
