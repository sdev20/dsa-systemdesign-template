"""One-time setup for the system design coach: three Notion databases plus the problem list.

Creates, under the same parent page as the DSA tracker:
  * "System Design Problems"  - one row per problem (data/sd_problems.csv)
  * "System Design Concepts"  - building blocks, linked to problems by the coach
  * "System Design Sessions"  - one row per practice session, written by the coach

Usage:
    export NOTION_TOKEN=secret_...
    export PARENT_PAGE_ID=<page id or url>
    python setup_notion_sd.py --dry-run
    python setup_notion_sd.py

Safe to re-run: ids are saved to .notion-sd-ids.json and existing problems are skipped.
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

from setup_notion import Notion, normalize_page_id

ROOT = Path(__file__).parent
IDS_FILE = ROOT / ".notion-sd-ids.json"
PROBLEMS_TITLE = "System Design Problems"
CONCEPTS_TITLE = "System Design Concepts"
SESSIONS_TITLE = "System Design Sessions"

CATEGORIES = [
    ("Foundations", "gray"), ("Infrastructure", "blue"), ("Storage", "brown"),
    ("Feeds & Social", "pink"), ("Real-time", "orange"), ("Geo & Location", "green"),
    ("Booking & Transactions", "red"), ("Search", "purple"),
    ("Data Processing", "yellow"), ("Media", "default"), ("Collaboration", "blue"),
]


def _select(*options):
    return {"select": {"options": [{"name": n, "color": c} for n, c in options]}}


def _num():
    return {"number": {"format": "number"}}


def problems_schema():
    return {
        "Problem": {"title": {}},
        "Order": _num(),
        "Category": _select(*CATEGORIES),
        "Link": {"url": {}},
        "Design Board": {"url": {}},
        "Status": _select(("New", "gray"), ("Solved", "green")),
        "Times Practiced": _num(),
        "Last Practiced": {"date": {}},
        "Confidence": _num(),
        "Open Gaps": {"rich_text": {}},
        "Today's Pick": {"checkbox": {}},
        "Pick Date": {"date": {}},
    }


def _relation(db_id):
    return {"relation": {"database_id": db_id, "type": "dual_property", "dual_property": {}}}


def concepts_schema(problems_db_id):
    return {
        "Concept": {"title": {}},
        "Problems": _relation(problems_db_id),
        "Confidence": _num(),
        "Last Asked": {"date": {}},
        "Notes": {"rich_text": {}},
    }


def sessions_schema(problems_db_id):
    scores = ["Requirements", "Estimation", "API & Data Model", "High-Level Design",
              "Deep Dives", "Trade-offs", "Overall"]
    return {
        "Session": {"title": {}},
        "Problem": _relation(problems_db_id),
        "Date": {"date": {}},
        "Mode": _select(("Fresh", "blue"), ("Revision", "green")),
        **{s: _num() for s in scores},
        "Gaps": {"rich_text": {}},
        "Concepts Asked": {"rich_text": {}},
    }


def load_problems(path=ROOT / "data" / "sd_problems.csv"):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def problem_properties(row):
    return {
        "Problem": {"title": [{"text": {"content": row["problem"]}}]},
        "Order": {"number": int(row["order"])},
        "Category": {"select": {"name": row["category"]}},
        "Status": {"select": {"name": "New"}},
        "Times Practiced": {"number": 0},
    }


def _rename_backlink(api, prob_id, other_id, name):
    props = api.call("GET", f"/databases/{prob_id}")["properties"]
    back = next((n for n, p in props.items() if p["type"] == "relation"
                 and p["relation"]["database_id"].replace("-", "") == other_id.replace("-", "")),
                None)
    if back and back != name:
        api.call("PATCH", f"/databases/{prob_id}", {"properties": {back: {"name": name}}})


def create_databases(api, parent_id):
    def make(title, schema):
        return api.call("POST", "/databases", {
            "parent": {"type": "page_id", "page_id": parent_id},
            "title": [{"text": {"content": title}}], "properties": schema})["id"]

    prob = make(PROBLEMS_TITLE, problems_schema())
    conc = make(CONCEPTS_TITLE, concepts_schema(prob))
    sess = make(SESSIONS_TITLE, sessions_schema(prob))
    _rename_backlink(api, prob, conc, "Concepts")
    _rename_backlink(api, prob, sess, "Sessions")
    return {"SD_PROBLEMS_DATABASE_ID": prob, "SD_CONCEPTS_DATABASE_ID": conc,
            "SD_SESSIONS_DATABASE_ID": sess}


def existing_titles(api, db_id):
    seen, cursor = set(), None
    while True:
        data = api.call("POST", f"/databases/{db_id}/query",
                        {"start_cursor": cursor} if cursor else {})
        for p in data["results"]:
            seen.add("".join(t["plain_text"] for t in p["properties"]["Problem"]["title"]))
        if not data.get("has_more"):
            return seen
        cursor = data["next_cursor"]


def load_rows(api, db_id, rows, pause=0.35):
    have = existing_titles(api, db_id)
    todo = [r for r in rows if r["problem"] not in have]
    for row in todo:
        api.call("POST", "/pages", {"parent": {"database_id": db_id},
                                    "properties": problem_properties(row)})
        api.sleep(pause)
    return len(todo), len(rows) - len(todo)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    rows = load_problems()

    if args.dry_run:
        print(f"Would create '{PROBLEMS_TITLE}', '{CONCEPTS_TITLE}' and '{SESSIONS_TITLE}', "
              f"then load {len(rows)} problems.")
        return 0

    token = os.environ.get("NOTION_TOKEN") or sys.exit("Set NOTION_TOKEN first.")
    api = Notion(token)
    if IDS_FILE.exists():
        ids = json.loads(IDS_FILE.read_text())
        print("Reusing databases from .notion-sd-ids.json")
    else:
        parent = normalize_page_id(os.environ.get("PARENT_PAGE_ID")
                                   or sys.exit("Set PARENT_PAGE_ID first."))
        ids = create_databases(api, parent)
        IDS_FILE.write_text(json.dumps(ids, indent=2))
        print("Created all three databases.")

    loaded, skipped = load_rows(api, ids["SD_PROBLEMS_DATABASE_ID"], rows)
    print(f"Loaded {loaded} problems ({skipped} already present).\n")
    print("Add this GitHub Actions secret to enable the daily pick (see README):")
    print(f"  SD_PROBLEMS_DATABASE_ID={ids['SD_PROBLEMS_DATABASE_ID']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
