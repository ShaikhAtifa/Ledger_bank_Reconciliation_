"""Tests for tracker.py. They use a temporary data file and never touch your real data."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import tracker  # noqa: E402


class TrackerTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "applications.json"
        os.environ["JOB_TRACKER_FILE"] = str(self.path)
        self.data = tracker.load(self.path)

    def tearDown(self):
        os.environ.pop("JOB_TRACKER_FILE", None)
        self._tmp.cleanup()

    def add(self, **kwargs):
        kwargs.setdefault("company", "Acme")
        kwargs.setdefault("role", "Intern")
        kwargs.setdefault("applied_on", "2026-01-01")
        return tracker.add_application(self.data, **kwargs)


class AddTests(TrackerTestCase):
    def test_add_stores_application_and_first_history_row(self):
        app = self.add(company="  Acme  ", source="referral")
        self.assertEqual(app["company"], "Acme")
        self.assertEqual(app["status"], "applied")
        self.assertEqual(app["last_status_change"], "2026-01-01")
        self.assertEqual(
            app["history"],
            [{"from_status": None, "to_status": "applied", "changed_on": "2026-01-01"}],
        )

    def test_rejects_bad_input(self):
        with self.assertRaises(tracker.TrackerError):
            self.add(company="")
        with self.assertRaises(tracker.TrackerError):
            self.add(source="billboard")
        with self.assertRaises(tracker.TrackerError):
            self.add(applied_on="2026-02-30")
        self.assertEqual(self.data["applications"], [])

    def test_save_and_reload_round_trip(self):
        self.add()
        tracker.save(self.path, self.data)
        reloaded = tracker.load(self.path)
        self.assertEqual(len(reloaded["applications"]), 1)
        self.assertEqual(reloaded["next_id"], 2)

    def test_corrupt_file_is_reported_and_not_overwritten(self):
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(tracker.TrackerError):
            tracker.load(self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{not json")


class UpdateTests(TrackerTestCase):
    def test_status_change_writes_history_and_resets_idle_clock(self):
        app = self.add()
        tracker.update_application(self.data, app["id"], status="oa", changed_on="2026-01-05")
        self.assertEqual(app["status"], "oa")
        self.assertEqual(app["last_status_change"], "2026-01-05")
        self.assertEqual(app["history"][1]["from_status"], "applied")
        self.assertEqual(app["history"][1]["to_status"], "oa")

    def test_notes_change_does_not_reset_idle_clock(self):
        app = self.add()
        tracker.update_application(self.data, app["id"], notes="followed up by email")
        self.assertEqual(len(app["history"]), 1)
        self.assertEqual(app["last_status_change"], "2026-01-01")
        self.assertEqual(app["notes"], "followed up by email")

    def test_unknown_id_is_an_error(self):
        with self.assertRaises(tracker.TrackerError):
            tracker.update_application(self.data, 999, status="oa")


class ReminderTests(TrackerTestCase):
    def test_applied_threshold_is_more_than_seven_days(self):
        app = self.add()
        ids = lambda day: [r["id"] for r in tracker.reminders(self.data, day)]  # noqa: E731
        self.assertNotIn(app["id"], ids("2026-01-08"))
        self.assertIn(app["id"], ids("2026-01-09"))

    def test_interview_threshold_is_more_than_three_days(self):
        app = self.add()
        tracker.update_application(self.data, app["id"], status="interview", changed_on="2026-01-02")
        ids = lambda day: [r["id"] for r in tracker.reminders(self.data, day)]  # noqa: E731
        self.assertNotIn(app["id"], ids("2026-01-05"))
        self.assertIn(app["id"], ids("2026-01-06"))

    def test_offers_and_rejections_are_never_flagged_and_most_idle_comes_first(self):
        offer = self.add(company="Offer Co")
        tracker.update_application(self.data, offer["id"], status="offer", changed_on="2026-01-01")
        older = self.add(company="Old", applied_on="2025-12-01")
        newer = self.add(company="New", applied_on="2026-01-01")
        ids = [r["id"] for r in tracker.reminders(self.data, "2026-02-01")]
        self.assertNotIn(offer["id"], ids)
        self.assertEqual(ids, [older["id"], newer["id"]])


class InsightTests(TrackerTestCase):
    def test_response_rate_and_average_days(self):
        responded = self.add(source="portal")
        tracker.update_application(self.data, responded["id"], status="oa", changed_on="2026-01-05")
        self.add(company="B", source="portal")

        result = tracker.insights(self.data)
        portal = result["by_source"]["portal"]
        self.assertEqual(portal["total"], 2)
        self.assertEqual(portal["response_rate_pct"], 50.0)
        self.assertEqual(result["avg_days_to_first_response"], 4.0)
        self.assertEqual(result["counts_by_status"]["oa"], 1)

    def test_created_at_later_stage_is_not_counted_as_response(self):
        self.add(company="Direct", status="interview", source="referral")
        result = tracker.insights(self.data)
        self.assertEqual(result["by_source"]["referral"]["responded"], 0)
        self.assertIsNone(result["avg_days_to_first_response"])

    def test_no_responses_gives_null_average(self):
        self.add()
        self.assertIsNone(tracker.insights(self.data)["avg_days_to_first_response"])


class CliTests(TrackerTestCase):
    def test_add_list_update_and_reminders_via_cli(self):
        self.assertEqual(tracker.main(["add", "--company", "Acme", "--role", "Intern", "--applied-on", "2026-01-01"]), 0)
        self.assertEqual(tracker.main(["update", "1", "--status", "oa", "--changed-on", "2026-01-02"]), 0)
        self.assertEqual(tracker.main(["reminders", "--as-of", "2026-01-10", "--json"]), 0)
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(stored["applications"][0]["status"], "oa")

    def test_cli_errors_return_nonzero_and_leave_file_unchanged(self):
        tracker.main(["add", "--company", "Acme", "--role", "Intern", "--applied-on", "2026-01-01"])
        before = self.path.read_text(encoding="utf-8")
        self.assertEqual(tracker.main(["update", "42", "--status", "oa"]), 1)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)


class ExportTests(TrackerTestCase):
    def test_export_writes_one_row_per_application_without_history(self):
        import csv
        import io

        self.add(company="Acme, Inc.", notes='said "call back"')
        self.add(company="Beta", role="Analyst", source="campus")
        buf = io.StringIO()
        count = tracker.export_csv(self.data, buf)
        self.assertEqual(count, 2)

        rows = list(csv.DictReader(io.StringIO(buf.getvalue())))
        self.assertEqual(rows[0]["company"], "Acme, Inc.")
        self.assertEqual(rows[0]["notes"], 'said "call back"')
        self.assertEqual(rows[1]["source"], "campus")
        self.assertNotIn("history", rows[0])

    def test_export_command_writes_file(self):
        self.add()
        tracker.save(self.path, self.data)  # the CLI reads from disk, so save first
        out = Path(self._tmp.name) / "export.csv"
        self.assertEqual(tracker.main(["export", "--out", str(out)]), 0)
        text = out.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("id,company,role,source,status"))
        self.assertIn("Acme", text)


if __name__ == "__main__":
    unittest.main()
