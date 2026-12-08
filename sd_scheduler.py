"""Daily system design revision picker for Notion.

Marks exactly one solved problem as "Today's Pick". The sd-coach skill uses it
when you ask for a revision session; you never have to act on it. Every solved
problem stays in the pool forever, so it keeps coming back.

    weight = days_since_practiced x (6 - confidence) x (GAP_BOOST if open gaps)

Stale, weak problems with known gaps come up most. Problems practiced in the
last COOLDOWN_DAYS are skipped unless nothing else is left.
"""
import os
import random
from datetime import date, datetime
from zoneinfo import ZoneInfo

COOLDOWN_DAYS = 2
DEFAULT_CONFIDENCE = 3   # used before the coach has scored a problem
NEVER_PRACTICED_DAYS = 30
GAP_BOOST = 2


def weight(r, today):
    days = (today - r["last_practiced"]).days if r["last_practiced"] else NEVER_PRACTICED_DAYS
    conf = r["confidence"] if r["confidence"] is not None else DEFAULT_CONFIDENCE
    conf = min(5, max(1, conf))
    return max(1, days) * (6 - conf) * (GAP_BOOST if r["gaps"] else 1)


def pick(rows, today, rng=random):
    """Pure function. Returns the id of today's pick, or None if nothing is solved."""
    solved = [r for r in rows if r["status"] == "Solved"]
    if not solved:
        return None
    current = [r for r in solved if r["pick"]]
    if current and current[0]["pick_date"] == today:
        return current[0]["id"]  # same-day re-run keeps the pick
    fresh = [r for r in solved
             if not (r["last_practiced"] and (today - r["last_practiced"]).days < COOLDOWN_DAYS)]
    pool = fresh or solved
    weights = [weight(r, today) for r in pool]
    return rng.choices(pool, weights=weights, k=1)[0]["id"]


# ---------------------------------------------------------------- Notion I/O
def _d(prop):
    s = ((prop or {}).get("date") or {}).get("start")
    return date.fromisoformat(s[:10]) if s else None


def parse(page):
    p = page["properties"]
    return {
        "id": page["id"],
        "name": "".join(t["plain_text"] for t in p["Problem"]["title"]),
        "status": (p["Status"]["select"] or {}).get("name"),
        "confidence": p["Confidence"]["number"],
        "last_practiced": _d(p["Last Practiced"]),
        "gaps": "".join(t["plain_text"] for t in p["Open Gaps"]["rich_text"]).strip(),
        "pick": p["Today's Pick"]["checkbox"],
        "pick_date": _d(p["Pick Date"]),
    }


def main():
    import requests

    token = os.environ["NOTION_TOKEN"]
    db_id = os.environ["SD_PROBLEMS_DATABASE_ID"]
    tz = os.environ.get("TZ_NAME") or "America/Los_Angeles"
    api = "https://api.notion.com/v1"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
               "Notion-Version": "2022-06-28"}

    def call(method, path, body):
        resp = requests.request(method, f"{api}{path}", headers=headers, json=body, timeout=30)
        resp.raise_for_status()
        return resp.json()

    pages, cursor = [], None
    while True:
        data = call("POST", f"/databases/{db_id}/query",
                    {"start_cursor": cursor} if cursor else {})
        pages += data["results"]
        if not data.get("has_more"):
            break
        cursor = data["next_cursor"]

    rows = [parse(p) for p in pages]
    today = datetime.now(ZoneInfo(tz)).date()
    chosen = pick(rows, today)

    for r in rows:
        want = r["id"] == chosen
        if want and not (r["pick"] and r["pick_date"] == today):
            call("PATCH", f"/pages/{r['id']}", {"properties": {
                "Today's Pick": {"checkbox": True},
                "Pick Date": {"date": {"start": today.isoformat()}}}})
        elif not want and r["pick"]:
            call("PATCH", f"/pages/{r['id']}", {"properties": {
                "Today's Pick": {"checkbox": False}, "Pick Date": {"date": None}}})
    name = next((r["name"] for r in rows if r["id"] == chosen), None)
    print(f"{today}: system design pick = {name or 'none (nothing solved yet)'}")


if __name__ == "__main__":
    main()
