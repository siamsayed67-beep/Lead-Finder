"""Find leads on X: people tweeting your keywords, deduped, exported to CSV.

Usage:
  python x_leads.py "looking for an agency" "need a video editor" --limit 200 --min-followers 100
Needs at least one X account first: run `twscrape add_cookie <name>` in this folder
and paste "auth_token=...; ct0=..." from a spare X account's browser cookies.
"""
import argparse, asyncio, csv, datetime, json, os, random, re, time
from twscrape import API

# shortcut: location is free text people type; blank or joke locations get dropped
UK_RE = r"\b(uk|u\.k\.|united kingdom|england|scotland|wales|britain|london|manchester|birmingham|leeds|bristol|liverpool|glasgow|edinburgh|cardiff|brighton|newcastle|sheffield|nottingham)\b|🇬🇧"
STATES = "alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming"
CITIES = "nyc|los angeles|san francisco|bay area|silicon valley|chicago|houston|dallas|austin|miami|seattle|boston|atlanta|denver|phoenix|san diego|las vegas|nashville|portland|philadelphia|detroit|orlando|tampa|toronto|vancouver|montreal|calgary|ottawa|ontario|quebec|british columbia|alberta"
NA_RE = rf"\b(usa|u\.s\.a?\.?|united states|america|canada|{STATES}|{CITIES})\b|🇺🇸|🇨🇦"
# state codes only as ", TX" in capitals, so "Berlin, DE" style clashes stay rare
NA_CODES = r",\s*(AL|AK|AZ|AR|CA|CO|CT|FL|GA|HI|ID|IL|IA|KS|KY|LA|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|ON|BC|AB|QC)\b"
EU_RE = r"\b(europe|eu|germany|deutschland|france|spain|españa|italy|italia|netherlands|holland|belgium|switzerland|austria|ireland|portugal|sweden|norway|denmark|finland|poland|czech|greece|berlin|munich|hamburg|frankfurt|paris|lyon|madrid|barcelona|milan|rome|amsterdam|rotterdam|brussels|zurich|geneva|vienna|dublin|lisbon|stockholm|oslo|copenhagen|helsinki|warsaw|prague|athens)\b|🇪🇺|🇩🇪|🇫🇷|🇪🇸|🇮🇹|🇳🇱|🇧🇪|🇨🇭|🇦🇹|🇮🇪|🇵🇹|🇸🇪|🇳🇴|🇩🇰|🇫🇮|🇵🇱"
PRESETS = {"UK": [re.compile(UK_RE, re.I)], "NA": [re.compile(NA_RE, re.I), re.compile(NA_CODES)]}
PRESETS["EU"] = [re.compile(EU_RE, re.I)] + PRESETS["UK"]  # Europe includes the UK


def location_matcher(spec):
    """spec: preset names and/or a regex, comma separated, e.g. "NA" or "NA,EU"."""
    pats = []
    for part in spec.split(","):
        pats += PRESETS.get(part.strip().upper(), [re.compile(part.strip(), re.I)])
    return lambda text: any(p.search(text or "") for p in pats)


EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


BUDGET_FILE = "x_budget.json"


def budget_used(add=0):
    today = str(datetime.date.today())
    d = json.load(open(BUDGET_FILE)) if os.path.exists(BUDGET_FILE) else {}
    d = {today: d.get(today, 0) + add}
    json.dump(d, open(BUDGET_FILE, "w"))
    return d[today]


ACCOUNT_FILE = "x_account.json"
# (min age in days, X requests per day, max tweets per query). One request returns ~20 tweets.
# Rule of thumb, X publishes no real limits; a new account must stay tiny.
TIERS = [(1095, 500, 400), (365, 300, 300), (90, 150, 200), (30, 80, 100), (7, 40, 60), (3, 15, 40), (0, 5, 20)]
PER_REQUEST = 20


def tier(days):
    return next(t for t in TIERS if days >= t[0])


def budget_for_age(days):
    return tier(days)[1]


async def account_budget(api, handle):
    """Daily budget from the real X account age. shortcut: one account's age, not the sum of several."""
    info = json.load(open(ACCOUNT_FILE)) if os.path.exists(ACCOUNT_FILE) else {}
    if handle and info.get("handle") != handle:
        u = await api.user_by_login(handle)
        if u is None:
            raise SystemExit(f"Could not find X user @{handle}")
        info = {"handle": handle, "created": u.created.date().isoformat()}
        json.dump(info, open(ACCOUNT_FILE, "w"))
    if not info:
        print("Account age unknown, using the safest budget. Pass --handle <your spare X handle> once.")
        return budget_for_age(0), 0
    days = (datetime.date.today() - datetime.date.fromisoformat(info["created"])).days
    return budget_for_age(days), days


def load_csv(path):
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {r["username"]: r for r in csv.DictReader(f)}


def save_csv(path, leads):
    if not leads:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=next(iter(leads.values())).keys())
        w.writeheader()
        w.writerows(leads.values())


def lead_row(tweet, query):
    u = tweet.user
    links = " ".join(l.url for l in u.descriptionLinks)
    emails = sorted(set(EMAIL.findall(f"{u.rawDescription} {links}")))
    return {
        "username": u.username,
        "name": u.displayname,
        "profile": u.url,
        "bio": u.rawDescription.replace("\n", " "),
        "followers": u.followersCount,
        "location": u.location,
        "links": links,
        "emails": ";".join(emails),
        "matched_query": query,
        "tweet": tweet.rawContent.replace("\n", " "),
        "tweet_url": tweet.url,
        "tweet_date": tweet.date.isoformat(),
    }


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("queries", nargs="*", help="X search queries (X search operators work, e.g. lang:en -is:retweet)")
    p.add_argument("--limit", type=int, default=20, help="max tweets per query (also capped by account age)")
    p.add_argument("--min-followers", type=int, default=0)
    p.add_argument("--location", help="NA (US+Canada), EU (Europe incl. UK), UK, combos like NA,EU, or your own regex")
    p.add_argument("--queries-file", help="text file, one search per line")
    p.add_argument("--handle", help="the spare X account's @handle (once); budget then scales with its age")
    p.add_argument("--daily-budget", type=int, help="override the age-based X requests per day")
    p.add_argument("--delay", type=float, default=20, help="seconds to wait between searches (random 1x-2x)")
    p.add_argument("--within-hours", type=float, help="only tweets from the last N hours (saves requests; e.g. 2)")
    p.add_argument("--out", default="x_leads.csv")
    a = p.parse_args()
    if a.queries_file:
        a.queries += [l.strip() for l in open(a.queries_file, encoding="utf-8") if l.strip() and not l.startswith("#")]
    if not a.queries:
        p.error("give queries or --queries-file")
    loc = location_matcher(a.location) if a.location else None

    api = API()  # uses accounts.db in this folder
    leads = load_csv(a.out)  # keep earlier runs, dedupe across days
    budget, age = await account_budget(api, a.handle)
    if a.daily_budget:
        budget = a.daily_budget
    cap = min(a.limit, tier(age)[2])  # never ask for more tweets per query than this account's age allows
    print(f"Account age {age} days -> {budget} requests/day, max {cap} tweets/query (was asked for {a.limit})")
    used = budget_used()
    for n, q in enumerate(a.queries):
        if used >= budget:
            print(f"Daily budget of {budget} X requests used. Stopping; run again tomorrow.")
            break
        if n:
            await asyncio.sleep(random.uniform(a.delay, a.delay * 2))
        try:
            seen = 0
            async for t in api.search(f"{q} since_time:{int(time.time() - a.within_hours * 3600)}" if a.within_hours else q, limit=cap, kv={"product": "Latest"}):
                seen += 1
                if seen % PER_REQUEST == 1:  # a new page = a new X request
                    if used >= budget:
                        break
                    used = budget_used(add=1)
                if loc and not loc(t.user.location):
                    continue
                if t.user.followersCount >= a.min_followers and t.user.username not in leads:
                    leads[t.user.username] = lead_row(t, q)
        except Exception as e:  # rate limit or X error: save and stop, never hammer
            print(f"Stopped on error ({e}). Saving what we have.")
            break
        save_csv(a.out, leads)  # save after every query so a crash loses nothing
        print(f"{q!r}: {len(leads)} unique leads so far ({used}/{budget} X requests today)")

    if not leads:
        print("No leads found. Check accounts with: twscrape accounts")
        return
    save_csv(a.out, leads)
    print(f"Saved {len(leads)} leads to {a.out}")


if __name__ == "__main__":
    asyncio.run(main())
