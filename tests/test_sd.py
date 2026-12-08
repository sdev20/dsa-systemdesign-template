import random
import unittest
from collections import Counter
from datetime import date, timedelta

import sd_scheduler as sd
import setup_notion_sd as sn

TODAY = date(2026, 12, 7)


def row(i, **kw):
    r = dict(id=f"s{i}", name=f"SD {i}", status="Solved", confidence=3,
             last_practiced=TODAY - timedelta(days=10), gaps="", pick=False, pick_date=None)
    r.update(kw)
    return r


class PickTests(unittest.TestCase):
    def test_nothing_solved(self):
        self.assertIsNone(sd.pick([row(1, status="New")], TODAY))

    def test_only_solved_are_picked(self):
        rows = [row(1), row(2, status="New")]
        for seed in range(30):
            self.assertEqual(sd.pick(rows, TODAY, random.Random(seed)), "s1")

    def test_same_day_rerun_keeps_pick(self):
        rows = [row(1), row(2, pick=True, pick_date=TODAY)]
        self.assertEqual(sd.pick(rows, TODAY, random.Random(0)), "s2")

    def test_yesterdays_pick_is_replaced_by_a_fresh_draw(self):
        rows = [row(1), row(2, pick=True, pick_date=TODAY - timedelta(days=1))]
        picks = {sd.pick(rows, TODAY, random.Random(s)) for s in range(50)}
        self.assertEqual(picks, {"s1", "s2"})

    def test_cooldown_skips_recent_unless_nothing_else(self):
        recent = row(1, last_practiced=TODAY - timedelta(days=1))
        for seed in range(30):
            self.assertEqual(sd.pick([recent, row(2)], TODAY, random.Random(seed)), "s2")
        self.assertEqual(sd.pick([recent], TODAY), "s1")

    def test_weak_stale_gappy_problems_come_up_more(self):
        strong = row(1, confidence=5, last_practiced=TODAY - timedelta(days=3))
        weak = row(2, confidence=1, last_practiced=TODAY - timedelta(days=20), gaps="sharding")
        rng = random.Random(7)
        c = Counter(sd.pick([strong, weak], TODAY, rng) for _ in range(500))
        self.assertGreater(c["s2"], c["s1"] * 10)

    def test_weight_defaults(self):
        never = row(1, confidence=None, last_practiced=None)
        self.assertEqual(sd.weight(never, TODAY), sd.NEVER_PRACTICED_DAYS * (6 - sd.DEFAULT_CONFIDENCE))


class ParseTests(unittest.TestCase):
    def test_parse(self):
        page = {"id": "x", "properties": {
            "Problem": {"title": [{"plain_text": "Rate Limiter"}]},
            "Status": {"select": {"name": "Solved"}},
            "Confidence": {"number": 2},
            "Last Practiced": {"date": {"start": "2026-12-01"}},
            "Open Gaps": {"rich_text": [{"plain_text": "token bucket refill"}]},
            "Today's Pick": {"checkbox": True},
            "Pick Date": {"date": {"start": "2026-12-07"}},
        }}
        r = sd.parse(page)
        self.assertEqual((r["name"], r["status"], r["confidence"], r["gaps"], r["pick_date"]),
                         ("Rate Limiter", "Solved", 2, "token bucket refill", TODAY))


class SetupTests(unittest.TestCase):
    def test_dataset(self):
        rows = sn.load_problems()
        self.assertEqual(len(rows), 30)
        cats = {c for c, _ in sn.CATEGORIES}
        self.assertTrue(all(r["category"] in cats for r in rows))
        self.assertEqual(sorted(int(r["order"]) for r in rows), list(range(1, 31)))
        self.assertEqual(len({r["problem"] for r in rows}), 30)

    def test_schemas_match_scheduler_fields(self):
        props = sn.problems_schema()
        for name in ["Problem", "Status", "Confidence", "Last Practiced", "Open Gaps",
                     "Today's Pick", "Pick Date"]:
            self.assertIn(name, props)
        self.assertIn("relation", sn.sessions_schema("db")["Problem"])
        self.assertIn("relation", sn.concepts_schema("db")["Problems"])

    def test_dry_run(self):
        self.assertEqual(sn.main(["--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
