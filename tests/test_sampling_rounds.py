"""Acceptance tests for the two-cabinet sampling rounds (抽样开单).

Covers the scenario from the task:

* two cabinets (东柜/西柜) with 25 valid matching cotton-linen coat tickets
  each (50 total);
* 200 consecutive rounds of 25 tickets, every ticket selected 80..120 times
  (the deterministic balanced schedule lands on exactly 100);
* p95 order-opening time under 5 ms;
* concurrent submissions of the same round number produce one roster and
  retries never change ticket numbers;
* late void records keep the ticket on the original round marked 作废 with no
  replacement.
"""
import math
import threading
import time
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from runtime import dispatch, storage
from runtime.errors import BusinessError
from domain import checks, garments, index_marks, sampling, shelf_rules, stages, wardrobe_search

TERMS_QUERY = "棉麻 外套"
TERMS_CARD = "棉麻 外套 干式"
STAGE = "flybridge"
ON = "2026-12-10"
CABINETS = (("E", "东柜"), ("W", "西柜"))
TICKETS_PER_CABINET = 25
ROUND_SIZE = 25
ROUND_COUNT = 200
COUNT_LOWER = 80
COUNT_UPPER = 120


def build_scenario(path, *, publish=False):
    """Create the stage and 2 x 25 matching valid inspection tickets."""
    with storage.transaction(path) as conn:
        stages.apply(conn, {
            "ref": STAGE, "hall": "河岸黑匣", "rig_height": 8, "audience": True,
        }, "admin")
        for code, cabinet in CABINETS:
            for i in range(1, TICKETS_PER_CABINET + 1):
                number = f"{i:02d}"
                garment_ref = f"g-{code}-{number}"
                check_ref = f"proof-{code}-{number}"
                rule_ref = f"rule-{code}-{number}"
                garments.apply(conn, {
                    "ref": garment_ref,
                    "tag": f"COAT-{code}-{number}",
                    "weave": "棉麻",
                    "slot": ["左前", "左后", "右前", "右后", "吊杆"][i % 5],
                    "solvent_sensitive": i % 2 == 0,
                    "stages": STAGE,
                }, "operator")
                checks.apply(conn, {
                    "ref": check_ref,
                    "inspection": f"CM-{code}-{number}",
                    "terms": TERMS_CARD,
                    "issued_on": "2026-12-01",
                    "valid_until": "2027-01-31",
                    "pass_mark": True,
                    "garments": garment_ref,
                }, "operator")
                shelf_rules.apply(conn, {
                    "ref": rule_ref,
                    "classification": "front",
                    "storage_limit": 30,
                    "compartment": cabinet,
                    "checks": check_ref,
                    "stages": STAGE,
                }, "operator")
                if publish:
                    index_marks.apply(conn, {
                        "ref": f"mark-{code}-{number}",
                        "review_date": ON,
                        "marker": "二号装台席",
                        "approved": True,
                        "shelf_rules": rule_ref,
                    }, "admin")
        if publish:
            generation = 0
            for code, _cabinet in CABINETS:
                for i in range(1, TICKETS_PER_CABINET + 1):
                    number = f"{i:02d}"
                    generation += 1
                    wardrobe_search.publish(conn, {
                        "mark": f"mark-{code}-{number}",
                        "previous": generation - 1,
                    }, "admin")
    return Path(path)


class SamplingRoundTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="sampling-test-")
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "sampling.sqlite3"
        build_scenario(self.path)
        self.body = {"terms": TERMS_QUERY, "stage": STAGE, "on": ON}

    # -- distribution -----------------------------------------------------

    def test_200_rounds_keep_every_ticket_in_the_80_to_120_band(self):
        counts = Counter()
        rosters = set()
        with storage.transaction(self.path) as conn:
            for round_no in range(1, ROUND_COUNT + 1):
                view = sampling.open_round(conn, {**self.body, "round_no": round_no}, "operator")
                tickets = view["tickets"]
                self.assertEqual(len(tickets), ROUND_SIZE)
                refs = view["ticket_refs"]
                self.assertEqual(len(set(refs)), ROUND_SIZE, "round roster has duplicates")
                per_cabinet = Counter(ticket["cabinet"] for ticket in tickets)
                self.assertEqual(set(per_cabinet), {"东柜", "西柜"})
                # 25 slots split 12/13 between the two cabinets every round.
                self.assertGreaterEqual(per_cabinet["东柜"], 12)
                self.assertGreaterEqual(per_cabinet["西柜"], 12)
                counts.update(refs)
                rosters.add(tuple(refs))

        self.assertEqual(len(counts), 50)
        for ref, times in counts.items():
            self.assertGreaterEqual(times, COUNT_LOWER, f"{ref} only selected {times}")
            self.assertLessEqual(times, COUNT_UPPER, f"{ref} selected {times}")
        # The deterministic pair partition is exactly balanced for the
        # canonical 2 x 25 / 25-slot shape.
        self.assertEqual(min(counts.values()), 100)
        self.assertEqual(max(counts.values()), 100)
        # Rounds rotate through many different batches instead of one fixed 25.
        self.assertGreater(len(rosters), 50)

    def test_plan_is_a_pure_deterministic_function_of_round_number(self):
        with storage.transaction(self.path, write=False) as conn:
            spec = sampling.parse_spec({**self.body, "round_no": 1})
            candidates = sampling.find_candidates(conn, spec)
        self.assertEqual(len(candidates), 50)
        first, _ = sampling.plan_selection(candidates, 7, 25)
        second, _ = sampling.plan_selection(candidates, 7, 25)
        self.assertEqual([c["check_ref"] for c in first], [c["check_ref"] for c in second])
        other, _ = sampling.plan_selection(candidates, 8, 25)
        self.assertNotEqual(
            [c["check_ref"] for c in first], [c["check_ref"] for c in other]
        )

    # -- idempotency / retries / aliases ----------------------------------

    def test_retry_and_command_aliases_never_change_ticket_numbers(self):
        opened = dispatch.invoke(
            "open-sampling-round", {**self.body, "round_no": 5}, "operator", self.path)
        retried = dispatch.invoke(
            "sampling-round", {**self.body, "round_no": 5}, "operator", self.path)
        self.assertEqual(opened["ticket_refs"], retried["ticket_refs"])

        inspected = dispatch.invoke(
            "inspect-sampling-round", {"round_no": 5}, "operator", self.path)
        self.assertEqual(inspected["ticket_refs"], opened["ticket_refs"])

        keyed = dispatch.invoke(
            "open-sampling-round", {**self.body, "round_no": 6}, "operator",
            self.path, request_key="round-key-6")
        keyed_retry = dispatch.invoke(
            "draw-sampling-round", {**self.body, "round_no": 6}, "operator",
            self.path, request_key="round-key-6")
        self.assertEqual(keyed["ticket_refs"], keyed_retry["ticket_refs"])

        with self.assertRaises(BusinessError) as failure:
            dispatch.invoke(
                "open-sampling-round", {**self.body, "round_no": 6, "terms": "完全不同"},
                "operator", self.path, request_key="round-key-6")
        self.assertEqual(failure.exception.status, 409)

        with self.assertRaises(BusinessError) as missing_failure:
            dispatch.invoke("inspect-sampling-round", {"round_no": 999}, "operator", self.path)
        self.assertEqual(missing_failure.exception.code, "round_not_found")

        with self.assertRaises(BusinessError):
            dispatch.invoke("open-sampling-round", self.body, "operator", self.path)

    # -- concurrency ------------------------------------------------------

    def test_two_seats_submitting_same_round_get_one_list(self):
        seats = 8
        barrier = threading.Barrier(seats)
        rosters = []
        errors = []

        def submit(seat_index):
            barrier.wait()
            try:
                result = dispatch.invoke(
                    "open-sampling-round",
                    {**self.body, "round_no": 42, "seat": f"装台席-{seat_index + 1}"},
                    "operator", self.path,
                )
                rosters.append(result["ticket_refs"])
            except Exception as exc:  # pragma: no cover - reported below
                errors.append(exc)

        threads = [threading.Thread(target=submit, args=(i,)) for i in range(seats)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
            self.assertFalse(thread.is_alive(), "concurrent round submission hung")

        self.assertEqual(errors, [])
        self.assertEqual(len(rosters), seats)
        self.assertTrue(all(roster == rosters[0] for roster in rosters))
        self.assertEqual(len(rosters[0]), 25)

        with storage.transaction(self.path, write=False) as conn:
            round_rows = conn.execute(
                "SELECT count(*) AS n FROM sampling_rounds WHERE round_no=42").fetchone()["n"]
            ticket_rows = conn.execute(
                "SELECT count(*) AS n FROM sampling_round_tickets WHERE round_no=42"
            ).fetchone()["n"]
        self.assertEqual(round_rows, 1)
        self.assertEqual(ticket_rows, 25)

    # -- late void overlay ------------------------------------------------

    def test_late_void_keeps_ticket_marked_void_and_does_not_backfill(self):
        opened = dispatch.invoke(
            "open-sampling-round", {**self.body, "round_no": 3}, "operator", self.path)
        victim = opened["tickets"][0]["check"]
        self.assertEqual(victim, opened["ticket_refs"][0])

        with storage.transaction(self.path) as conn:
            checks.withdraw(conn, {
                "ref": victim,
                "expected_revision": 1,
                "reason": "晚到的作废记录",
            }, "admin")

        reread = dispatch.invoke(
            "inspect-sampling-round", {"round_no": 3}, "operator", self.path)
        self.assertEqual(len(reread["tickets"]), ROUND_SIZE)
        marked = next(ticket for ticket in reread["tickets"] if ticket["check"] == victim)
        self.assertEqual(marked["check"], victim)
        self.assertEqual(marked["inspection"], opened["tickets"][0]["inspection"])
        self.assertTrue(marked["withdrawn"])
        self.assertTrue(marked["voided"])
        self.assertEqual(marked["status"], "void")
        self.assertEqual(marked["void_reason"], "晚到的作废记录")
        self.assertEqual(marked["void_label"], "作废")
        self.assertEqual(reread["voided_count"], 1)
        self.assertEqual(reread["replacements"], 0)
        self.assertEqual(len(reread["ticket_refs"]), 25)

        # Re-opening the same round number replays the snapshot, not a new draw.
        reopened = dispatch.invoke(
            "open-sampling-round", {**self.body, "round_no": 3}, "operator", self.path)
        self.assertEqual(reopened["ticket_refs"], opened["ticket_refs"])
        self.assertEqual(len(reopened["tickets"]), 25)
        self.assertTrue(
            next(t for t in reopened["tickets"] if t["check"] == victim)["voided"])

        with storage.transaction(self.path, write=False) as conn:
            stored = conn.execute(
                "SELECT count(*) AS n FROM sampling_round_tickets WHERE round_no=3"
            ).fetchone()["n"]
        self.assertEqual(stored, 25)

    # -- performance ------------------------------------------------------

    def test_order_open_p95_is_at_most_5_milliseconds(self):
        with storage.transaction(self.path) as conn:
            sampling.open_round(conn, {**self.body, "round_no": 1}, "operator")  # warmup
            latencies_ms = []
            for round_no in range(2, ROUND_COUNT + 2):
                started = time.perf_counter()
                sampling.open_round(conn, {**self.body, "round_no": round_no}, "operator")
                latencies_ms.append((time.perf_counter() - started) * 1000)
        ordered = sorted(latencies_ms)
        p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
        self.assertLessEqual(
            p95, 5.0, f"order-open p95 was {p95:.3f} ms (mean {sum(latencies_ms)/len(latencies_ms):.3f})"
        )

    # -- listing / coverage ----------------------------------------------

    def test_list_and_coverage_read_models(self):
        for round_no in range(1, 11):
            dispatch.invoke(
                "open-sampling-round", {**self.body, "round_no": round_no}, "operator", self.path)
        page = dispatch.invoke(
            "list-sampling-round", {"limit": 5}, "operator", self.path)
        self.assertEqual(len(page["rounds"]), 5)
        self.assertEqual([row["round_no"] for row in page["rounds"]], [1, 2, 3, 4, 5])
        self.assertEqual(page["after"], 5)
        second_page = dispatch.invoke(
            "list-sampling-round", {"after": 5, "limit": 5}, "operator", self.path)
        self.assertEqual([row["round_no"] for row in second_page["rounds"]], [6, 7, 8, 9, 10])
        self.assertEqual(second_page["after"], 10)
        tail = dispatch.invoke(
            "list-sampling-round", {"after": 10, "limit": 5}, "operator", self.path)
        self.assertEqual(tail["rounds"], [])
        self.assertIsNone(tail["after"])

        coverage = dispatch.invoke("sampling-coverage", self.body, "viewer", self.path)
        self.assertEqual(coverage["round_count"], 10)
        self.assertEqual(len(coverage["counts"]), 50)
        # Ten rounds = five balanced pairs -> every ticket exactly five times.
        self.assertEqual(coverage["min_selections"], 5)
        self.assertEqual(coverage["max_selections"], 5)
        relaxed = dispatch.invoke(
            "round-coverage", {**self.body, "low": 1, "high": 10}, "viewer", self.path)
        self.assertTrue(relaxed["within_bounds"])

    # -- integration with the existing ticket search ----------------------

    def test_published_search_caps_one_cabinet_but_round_rosters_cover_both(self):
        published_dir = TemporaryDirectory(prefix="sampling-published-")
        self.addCleanup(published_dir.cleanup)
        published_path = Path(published_dir.name) / "published.sqlite3"
        build_scenario(published_path, publish=True)

        with storage.transaction(published_path) as conn:
            search = wardrobe_search.search(conn, {**self.body}, "viewer")
            self.assertEqual(search["status"], "matched")
            # The original defect: the interface truncates to 25 and the
            # deterministic ranking returns only the first cabinet's batch.
            self.assertEqual(len(search["proofs"]), 25)
            self.assertTrue(all(proof["check"].startswith("proof-E-")
                                for proof in search["proofs"]))

            spec = sampling.parse_spec({**self.body, "round_no": 1})
            candidates = sampling.find_candidates(conn, spec)
            self.assertEqual(len(candidates), 50)
            view = sampling.open_round(conn, {**self.body, "round_no": 1}, "operator")
            cabinets = {ticket["cabinet"] for ticket in view["tickets"]}
            self.assertEqual(cabinets, {"东柜", "西柜"})
            self.assertTrue(any(ticket["check"].startswith("proof-W-")
                                for ticket in view["tickets"]))

        commands = dispatch.list_for("operator")
        for name in ("open-sampling-round", "sampling-round", "draw-sampling-round",
                     "inspect-sampling-round", "list-sampling-round",
                     "open-sampling-series", "sampling-coverage"):
            self.assertIn(name, commands)


if __name__ == "__main__":
    unittest.main()
