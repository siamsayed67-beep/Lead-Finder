"""LinkedIn leads using YOUR OWN logged-in account (alternative to the Apify route).

Finds companies currently hiring for roles that mean they need ad creatives / editors.
  1) python linkedin_own.py login            (opens a browser, you log in yourself, session saved)
  2) python linkedin_own.py search "video editor" "creative strategist" --location "United States" --limit 15
Setup once: pip install linkedin-scraper ; playwright install chromium
Use a spare LinkedIn account: scraping breaks LinkedIn's terms and can get the account restricted.
"""
import argparse, asyncio, csv, datetime, json, os, random
from linkedin_scraper import BrowserManager, JobSearchScraper, JobScraper, wait_for_manual_login

SESSION = "linkedin_session.json"
BUDGET_FILE = "linkedin_budget.json"
OUT = "linkedin_own_leads.csv"
DAILY_PAGES = 40  # job pages opened per day; shortcut: fixed cap, raise only for an account that is years old


def used(add=0):
    today = str(datetime.date.today())
    d = json.load(open(BUDGET_FILE)) if os.path.exists(BUDGET_FILE) else {}
    d = {today: d.get(today, 0) + add}
    json.dump(d, open(BUDGET_FILE, "w"))
    return d[today]


async def login():
    async with BrowserManager(headless=False) as b:
        await b.page.goto("https://www.linkedin.com/login")
        print("Log in in the opened window (including any verification). Waiting up to 5 minutes...")
        await wait_for_manual_login(b.page, timeout=300000)
        await b.save_session(SESSION)
        print(f"Session saved to {SESSION}")


async def search(a):
    if not os.path.exists(SESSION):
        raise SystemExit("No session yet. Run: python linkedin_own.py login")
    rows = {}
    if os.path.exists(OUT):
        rows = {r["job_url"]: r for r in csv.DictReader(open(OUT, newline="", encoding="utf-8-sig"))}
    async with BrowserManager(headless=True) as b:
        await b.load_session(SESSION)
        for q in a.queries:
            if used() >= DAILY_PAGES:
                print("Daily page budget used. Run again tomorrow."); break
            try:
                urls = await JobSearchScraper(b.page).search(keywords=q, location=a.location, limit=a.limit)
                for u in urls:
                    if u in rows:
                        continue
                    if used() >= DAILY_PAGES:
                        break
                    await asyncio.sleep(random.uniform(a.delay, a.delay * 2))
                    j = await JobScraper(b.page).scrape(u)
                    used(add=1)
                    rows[u] = {"company": j.company, "company_url": j.company_linkedin_url, "job_title": j.job_title,
                               "location": j.location, "posted": j.posted_date, "job_url": u, "matched_query": q}
                    save(rows)
            except Exception as e:  # rate limit / checkpoint: save and stop, never hammer
                print(f"Stopped on error ({type(e).__name__}: {e}). Saved what we have."); break
            print(f"{q!r}: {len(rows)} jobs so far ({used()}/{DAILY_PAGES} pages today)")
    save(rows)
    print(f"Saved {len(rows)} rows to {OUT}")


def save(rows):
    if rows:
        with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=next(iter(rows.values())).keys()); w.writeheader(); w.writerows(rows.values())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login")
    s = sub.add_parser("search")
    s.add_argument("queries", nargs="+")
    s.add_argument("--location", default="United States")
    s.add_argument("--limit", type=int, default=15, help="jobs per query")
    s.add_argument("--delay", type=float, default=8, help="seconds between job pages (random 1x-2x)")
    a = p.parse_args()
    asyncio.run(login() if a.cmd == "login" else search(a))
