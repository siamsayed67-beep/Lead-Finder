"""Merge every platform's CSV into one file: leads.csv, with a `platform` column.
Run after any scrape:  python merge_leads.py   (safe to re-run; leads already in leads.csv are kept, never duplicated)
"""
import csv, datetime, os, re
from x_leads import location_matcher

# Keep any hiring post (brand, agency or recruiter). Drop sellers (talent showing work or looking for clients) and chatter.
ROLE = r"(video editors?|editors?|creative strategists?|strategists?|ugc creators?|creators?|ad creatives?|creatives?|media buyers?|designers?|motion designers?)"
BUY = re.compile(
    rf"\b(hiring|looking to hire|looking for|seeking|searching for|we need|i need|need an?)\b.{{0,80}}\b{ROLE}\b"
    rf"|\b{ROLE}\b.{{0,40}}\b(wanted|needed)\b|hit (my )?dms with (your|ur)|send (us |me )?(your )?portfolio|\bapply (here|now)\b|join our team", re.I | re.S)
NOT_BUY = re.compile(r"need more creatives|more creatives\b", re.I)
SELLER_BIO = re.compile(r"hire me|open to work|available for|freelanc|ugc creator|\bi (edit|make|create|produce|help|design|build)\b|\bhelps? .{0,30}brands|dm me|my services", re.I)
SELLER_TXT = re.compile(r"hire me|i'?m ready|ready to get started|\bi create:|my portfolio|open to work|for hire|available for|i'?m an? (video )?editor|\bi edit\b|check (out )?my (work|portfolio)|dm me (if|for|to)", re.I)
HOT_HOURS = 2  # posted within this many hours = green in leads.xlsx
REGION = location_matcher("NA,EU")


def reject_reason(r):
    t, b = r.get("text", ""), r.get("headline", "")
    if r["platform"] == "LinkedIn (own account)":
        return None if REGION(r.get("location", "")) else "outside North America/Europe"
    if NOT_BUY.search(t) and not re.search(r"hiring|looking for|apply|portfolio", t, re.I):
        return "chatter, not a hiring post"
    if not BUY.search(t[:220]):  # real hiring posts lead with the ask; hype posts bury it
        return "no hiring/buying signal"
    if SELLER_BIO.search(b) or SELLER_TXT.search(t):
        return "seller or freelancer, not a buyer"
    return None


COLS = ["platform", "name", "company", "headline", "profile_url", "location", "email", "followers",
        "lead_url", "date", "age_hours", "priority", "text", "matched_query"]


def rd(path):
    return list(csv.DictReader(open(path, newline="", encoding="utf-8-sig"))) if os.path.exists(path) else []


def x(r):
    return dict(platform="X", name=r["name"], headline=r["bio"], profile_url=r["profile"], location=r["location"],
                email=r["emails"], followers=r["followers"], lead_url=r["tweet_url"], date=r["tweet_date"],
                text=r["tweet"], matched_query=r["matched_query"])


def li_apify(r):
    return dict(platform="LinkedIn (Apify)", name=r["name"], headline=r["headline"], profile_url=r["profile"],
                lead_url=r["post_url"], date=r["date"], text=r["snippet"])


def li_own(r):
    return dict(platform="LinkedIn (own account)", company=r["company"], profile_url=r["company_url"],
                location=r["location"], lead_url=r["job_url"], date=r["posted"], text=r["job_title"],
                matched_query=r["matched_query"])


if __name__ == "__main__":
    rows = [f(r) for path, f in [("x_leads.csv", x), ("linkedin_leads.csv", li_apify), ("linkedin_own_leads.csv", li_own)]
            for r in rd(path)] + rd("leads.csv")
    seen, out = set(), []
    for r in rows:  # same profile or link on the same platform only once
        k = (r["platform"], r.get("profile_url") or r.get("lead_url"), r.get("lead_url") if r["platform"] != "X" else "")
        if k not in seen:
            seen.add(k); out.append(r)
    keep, drop = [], []
    for r in out:
        why = reject_reason(r)
        (drop.append({**r, "reason": why}) if why else keep.append(r))
    out = keep
    now = datetime.datetime.now(datetime.timezone.utc)
    for r in out:  # freshness: only posts with a real timestamp get an age
        try:
            d = datetime.datetime.fromisoformat(r["date"])
            h = (now - d).total_seconds() / 3600 if d.tzinfo else None  # shortcut: date-only values have no hour, no age
        except ValueError:
            h = None
        r["age_hours"] = "" if h is None else round(max(h, 0), 1)
        r["priority"] = "" if h is None else "HOT" if h <= HOT_HOURS else "NEW" if h <= 24 else ""
    out.sort(key=lambda r: (r["priority"] != "HOT", r["priority"] != "NEW", -(datetime.datetime.fromisoformat(r["date"]).timestamp() if r["age_hours"] != "" else 0)))
    with open("leads_rejected.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLS + ["reason"], restval=""); w.writeheader(); w.writerows(drop)
    with open("leads.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLS, restval=""); w.writeheader(); w.writerows(out)
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill
    wb = Workbook(); ws = wb.active; ws.append(COLS)
    green, pale = PatternFill("solid", fgColor="92D050"), PatternFill("solid", fgColor="E2F0D9")
    for r in out:
        ws.append([r.get(c, "") for c in COLS])
        if r["priority"]:
            for c in ws[ws.max_row]:
                c.fill = green if r["priority"] == "HOT" else pale
    ws.freeze_panes = "A2"
    wb.save("leads.xlsx")
    counts = {}
    for r in out:
        counts[r["platform"]] = counts.get(r["platform"], 0) + 1
    print(f"leads.csv + leads.xlsx: {len(out)} rows, {sum(r['priority']=='HOT' for r in out)} HOT (green), {sum(r['priority']=='NEW' for r in out)} NEW", counts, f"| {len(drop)} rejected -> leads_rejected.csv")
