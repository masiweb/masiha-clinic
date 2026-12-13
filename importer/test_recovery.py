"""Synthetic verification of the importer cursor, retries and media routing."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import call, patch

import worker
from parser import record_from_dom, row_identity


def cells(number, national):
    return [str(number), "Synthetic Patient", "", national, "", ""]


class RecoveryTest(unittest.TestCase):
    def test_mobile_profile_checks_normalized_phone_and_optional_national_id(self):
        row = ["1", "Synthetic Patient", "", "", "۰۹۱۲-۳۴۵ ۶۷۸۹"]
        profile = worker._mobile_profile("اطلاعات شخصی\nموبایل: +98 (912) 345-6789", row)
        self.assertEqual(profile, {"name": "Synthetic Patient", "mobile": "09123456789", "national": ""})
        self.assertIsNone(worker._mobile_profile("موبایل: 09123456789\nنام بیمار: Different Name", row))
        self.assertEqual(worker._mobile_profile("موبایل: 09123456789\nموبایل: 09123456789", row), profile)
        self.assertIsNone(worker._mobile_profile("موبایل: 09123456789\nموبایل: 09123456788", row))
        self.assertIsNone(worker._mobile_profile("موبایل: 09123456789", [*row[:4], "invalid"]))

    def test_source_key_matches_archive_and_survives_renumbering(self):
        row = cells(21, "۰۰۰۰۰۰۰۰۰۱")
        record = record_from_dom(
            row, "اطلاعات شخصی", "Synthetic history", [], 3, 0,
            "https://app.boghrat.com/",
        )
        self.assertEqual(row_identity(cells(19, "0000000001"))[0], record["source_key"])

    def test_retry_reserves_quota_and_returns_to_only_the_target_page(self):
        first = cells(11, "0000000001")
        key = row_identity(first)[0]
        page = SimpleNamespace(url="https://app.boghrat.com/")
        config = {}
        snapshot = (tuple(first[1:5]),)
        with (
            patch.dict(sys.modules, {"playwright.sync_api": SimpleNamespace(TimeoutError=TimeoutError)}),
            patch.object(worker, "bridge", return_value={"ok": True}) as bridge,
            patch.object(worker, "visible_block"),
            patch.object(worker, "page_number", return_value=2),
            patch.object(worker, "_row_cells", return_value=first),
            patch.object(worker, "_page_snapshot", return_value=snapshot),
            patch.object(worker, "_open_reception", return_value=True),
            patch.object(worker, "turn_page") as turn,
            patch.object(worker, "verify_previous") as verify,
            patch.object(worker, "require_running"),
            patch.object(worker, "wait_to_retry"),
            patch.object(worker, "patient_states", return_value={key: {"linked": True}}),
            patch.object(worker, "import_record", side_effect=[worker.Stop("timeline_download_unconfirmed"), "media_incomplete"]) as read,
            patch.object(worker, "checkpoint") as finish,
        ):
            worker.run_record(page, config, None, 2, 0, key, previous="prior", expected_page=snapshot)
        self.assertEqual(read.call_args_list, [call(page, config, None, 2, 0, first, False)] * 2)
        self.assertEqual(verify.call_args_list, [call(page, 2, 0, "prior")] * 2)
        self.assertEqual(turn.call_args_list, [call(page, 2), call(page, 2)])
        self.assertEqual(bridge.call_count, 2)
        self.assertEqual(finish.call_args_list, [
            call("checkpoint_begin", key, 2, 0, False, repair=False),
            call("checkpoint_finish", key, 2, 0, False, "media_incomplete"),
        ])

    def test_retry_stops_if_the_target_page_changes(self):
        row = cells(1, "0000000001")
        key = row_identity(row)[0]
        page = SimpleNamespace(url="https://app.boghrat.com/")
        snapshot = (tuple(row[1:5]),)
        with (
            patch.dict(sys.modules, {"playwright.sync_api": SimpleNamespace(TimeoutError=TimeoutError)}),
            patch.object(worker, "bridge", return_value={"ok": True}),
            patch.object(worker, "visible_block"),
            patch.object(worker, "page_number", return_value=1),
            patch.object(worker, "_row_cells", return_value=row),
            patch.object(worker, "_page_snapshot", side_effect=[snapshot, ()]),
            patch.object(worker, "_open_reception", return_value=True),
            patch.object(worker, "turn_page"),
            patch.object(worker, "require_running"),
            patch.object(worker, "wait_to_retry"),
            patch.object(worker, "import_record", side_effect=worker.Stop("timeline_download_unconfirmed")) as read,
            patch.object(worker, "checkpoint") as finish,
            self.assertRaisesRegex(worker.Stop, "list_changed_resume_review"),
        ):
            worker.run_record(page, {}, None, 1, 0, key, expected_page=snapshot)
        read.assert_called_once()
        finish.assert_called_once_with("checkpoint_begin", key, 1, 0, False, repair=False)

    def test_disappearing_retry_page_is_not_successful_completion(self):
        with patch.object(worker, "turn_page", side_effect=worker.Stop("end_of_list", "complete")):
            with self.assertRaises(worker.Stop) as caught:
                worker.return_to_page(None, 2)
        self.assertEqual((caught.exception.code, caught.exception.status),
                         ("list_changed_resume_review", "error"))

