# lead-finder

Finds ecom/DTC brands and agencies hiring video editors, creative strategists or UGC creators (Meta ads), on X and LinkedIn. Runs as a Claude Code agent that paces itself by the age of YOUR spare X account.

## Setup (each person does this with their OWN accounts)
1. `pip install -r requirements.txt` then `playwright install chromium`
2. Copy `agent/lead-finder.md` to `~/.claude/agents/` (makes the agent global).
3. X: use a spare account, never your main one. Run `twscrape add_cookie <name>` and paste that account's cookies (hidden input). Then run `python x_leads.py --handle <spare_handle> --limit 1 "test"` once to record its age; limits are set automatically from it.
4. LinkedIn (optional): `python linkedin_own.py login` and sign in yourself in the browser, or use an Apify connector.
5. In Claude Code: "use the lead-finder agent to find leads". Open `leads.xlsx` (green = posted in the last 2 hours).

## Credentials
No account data is in this repo and none should be. `accounts.db` (X cookies) and `linkedin_session.json` are in `.gitignore`. Sharing them would hand strangers your logged-in accounts and get them banned. Each user brings their own.

Scraping can break X and LinkedIn terms. Use spare accounts at your own risk.
