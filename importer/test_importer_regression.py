"""Synthetic regressions for the verified importer path."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from parser import extract_history_summary, extract_profile, row_identity
from timeline_v2 import AppointmentReview, classify, merge_appointments
import worker

NAME = "بیمار آزمایشی‌الف"
ROW = ["1", "  بيمار   آزمايشي‌الف ", "", "", "۰۹۰۰۰۰۰۰۰۰۱"]
DATE = "1405/09/04"
OTHER_DATE = "1405/09/05"
ROOT = Path(__file__).resolve().parents[1]


def history(text):
    return extract_history_summary(text, verified_only=True)["events"]


def appointment(code="101", date=DATE, **fields):
    return dict(code=code, date=date, **fields)


def classify_attachment(codes=(), times=("9:00", "11:00"), general=False):
    return classify(dict(
        allSelected=True, expectedAppointments=2, unresolvedPagination=False,
        unclassifiedDownload=False, positiveMedia=True,
        cards=[dict(index=0, date=DATE, structureError=False, appointments=[
            dict(index=i, code=str(101 + i), codeCount=1, time=clock)
            for i, clock in enumerate(times)
        ], records=[dict(index=0, imageCount=0, attachments=[
            dict(index=0, explicitCodes=codes, general=general, sourceDates=[])
        ])])],
    ))


class ImporterRegressionTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(worker, "bridge", side_effect=AssertionError("Offline test called bridge")))

    def test_patient_name_preserves_content_and_normalizes_display_variants(self):
        self.assertEqual(row_identity(ROW)[1:], (NAME, "", "09000000001"))
        with self.assertRaisesRegex(ValueError, "^empty_patient_name$"):
            row_identity([ROW[0], "  ", *ROW[2:]])

    def test_multiline_profile_accepts_matching_name_and_mobile(self):
        self.assertEqual(worker._mobile_profile(
            "اطلاعات شخصی\\nنام بیمار: بیمار آزمایشی الف\\nموبایل:\\n+98 900 000 0001", ROW
        ), dict(name=NAME, mobile="09000000001", national=""))

    def test_multiline_profile_rejects_conflicting_mobile(self):
        with redirect_stdout(StringIO()) as log:
            self.assertIsNone(worker._mobile_profile("موبایل:\n۰۹۰۰۰۰۰۰۰۰۲", ROW))
        self.assertEqual(log.getvalue().strip(), "Source ID profile check: profile_mobile_conflict")

    def test_multiline_profile_rejects_conflicting_name(self):
        for separator in (" ", "\n"):
            with self.subTest(separator=repr(separator)), redirect_stdout(StringIO()):
                self.assertIsNone(worker._mobile_profile(f"نام بیمار:{separator}بیمار مصنوعی ب", ROW))

    def test_multiline_profile_name_accepts_match_and_respects_next_field(self):
        for personal in ("نام بیمار:\nبیمار آزمایشی الف موبایل: ۰۹۰۰۰۰۰۰۰۰۱",
                         "نام بیمار:\nتاریخ تولد: ۱۳۷۰/۱/۲"):
            with self.subTest(personal=personal):
                self.assertEqual(worker._mobile_profile(personal, ROW)["name"], NAME)

    def test_empty_profile_field_does_not_consume_following_label(self):
        result = extract_profile("اطلاعات شخصی\nنام پدر:\nتاریخ تولد: ۱۳۷۰/۱/۲")
        self.assertEqual((result["father_name"], result["birth_jalali"]), ("", "1370/1/2"))

    def test_appointment_merge_agrees_on_normalized_date_and_start(self):
        self.assertEqual(merge_appointments(
            [dict(appointment_code="101", date_jalali="۱۴۰۵/۹/۴", time="9:00")],
            [appointment(time="09:00")],
        ), [appointment(time="09:00")])

    def test_appointment_identity_conflicts_have_structured_details(self):
        cases = [
            ([appointment(), appointment()], [], "duplicate_code_same_date", "history", DATE, DATE),
            ([], [appointment(), appointment(date=OTHER_DATE)], "duplicate_code_different_date",
             "timeline", OTHER_DATE, DATE),
            ([appointment()], [appointment(date=OTHER_DATE)], "history_timeline_date_mismatch",
             "timeline", OTHER_DATE, DATE),
            ([], [appointment(date="")], "missing_appointment_date", "timeline", "", ""),
        ]
        for earlier, later, reason, section, date, previous in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(AppointmentReview, "^appointment_identity_conflict$") as caught:
                    merge_appointments(earlier, later)
                self.assertEqual(caught.exception.detail, dict(
                    reason=reason, section=section, date=date, previous_date=previous, appointment_code="101",
                ))

    def assert_clock_conflict(self, field):
        with self.assertRaisesRegex(AppointmentReview, "^appointment_evidence_conflict$") as caught:
            merge_appointments([appointment(**{field: "09:30"})], [appointment(**{field: "09:45"})])
        self.assertEqual(caught.exception.detail, dict(
            reason="appointment_field_mismatch", section="timeline", appointment_code="101",
            date=DATE, field=field,
        ))

    def test_start_time_conflict_has_structured_field(self):
        self.assert_clock_conflict("time")

    def test_conflicting_end_times_require_review(self):
        self.assert_clock_conflict("end")

    def test_equivalent_end_times_merge(self):
        self.assertEqual(merge_appointments([appointment(end="۹:۳۰")], [appointment(end="09:30")]),
                         [appointment(end="09:30")])

    def test_notes_with_date_do_not_start_history_event(self):
        note = f"یادداشت آزمایشی {OTHER_DATE}"
        events = history(f"{DATE}\nکد نوبت: 101\nتوضیحات: {note}")
        self.assertEqual([(e["date_jalali"], e.get("appointment_code"), e.get("notes")) for e in events],
                         [(DATE, "101", note)])

    def test_history_date_headers_start_events_and_registration_date_does_not(self):
        events = history(f"چهارشنبه - {DATE}\nکد نوبت: 101\nزمان ثبت نوبت: 1405/09/01 08:00\n"
                         f"پنجشنبه - {OTHER_DATE}\nکد نوبت: 102")
        self.assertEqual([(e["date_jalali"], e["appointment_code"]) for e in events],
                         [(DATE, "101"), (OTHER_DATE, "102")])
        self.assertEqual(events[0]["registered_at_jalali"], "1405/09/01 08:00")

    def test_same_day_history_keeps_service_items_with_each_code(self):
        events = history(f"{DATE}\nکد نوبت: 101\nخدمات ارائه شده: خدمت الف (۱,۲۰۰)، خدمت ب\n"
                         "کد نوبت: 102\nخدمات ارائه شده: خدمت ج (۵۰۰)")
        appointments = merge_appointments(events, [appointment(), appointment("102")])
        self.assertEqual([a["date"] for a in appointments], [DATE, DATE])
        self.assertEqual({a["code"]: a["service_items"] for a in appointments}, {
            "101": [dict(name="خدمت الف", amount_toman=1200), dict(name="خدمت ب", amount_toman=None)],
            "102": [dict(name="خدمت ج", amount_toman=500)],
        })

    def test_attachment_prefers_explicit_owner_over_same_day_policy(self):
        result = classify_attachment(("101",))
        self.assertTrue(result["ready"])
        self.assertEqual(result["items"][0]["appointment_code"], "101")
        self.assertEqual(result["items"][0]["assignment_basis"], "explicit")

    def test_attachment_conflicts_never_claim_explicit_ownership(self):
        for codes, general in [(("101", "102"), False), (("999",), False), (("101",), True)]:
            with self.subTest(codes=codes, general=general):
                result = classify_attachment(codes, general=general)
                self.assertFalse(result["ready"])
                self.assertEqual(result["items"], [])
                self.assertIn("timeline_attachment_ownership_unconfirmed", result["issues"])

    def test_attachment_policy_requires_unique_latest_time(self):
        self.assertEqual(classify_attachment()["items"][0]["appointment_code"], "102")
        for times in [("9:00", "09:00"), ("", "11:00")]:
            with self.subTest(times=times):
                item = classify_attachment(times=times)["items"][0]
                self.assertEqual((item["owner"], item["appointment_code"]), ("policy", ""))

    def test_finance_does_not_assign_uncoded_payment_to_same_day_appointments(self):
        from timeline_v2 import validate_history_finance
        source = {"events": [{"date_jalali": DATE, "payment_methods": [{"amount_toman": 50}]}]}
        appointments = [appointment("101"), appointment("102")]
        with self.assertRaisesRegex(ValueError, "financial_reconciliation_review"):
            validate_history_finance(source, appointments)
        self.assertNotIn("appointment_code", source["events"][0])

    def test_native_attachment_ownership_rejects_wrong_date_or_unknown_code(self):
        result = self.native("""
            $date = '1405/09/04';
            $sessions = ['101' => ['starts_at' => timelineDate($date).' 09:00:00', 'id' => 42]];
            $base = ['date' => $date, 'appointment_date' => $date, 'code' => '101'];
            $errors = [];
            foreach ([['code'=>'999'], ['appointment_date'=>'1405/09/05'],
                      ['assignment_basis'=>'latest_patient_appointment_policy']] as $override) {
                try { timelineDocumentAssociation(array_replace($base, $override), $sessions); }
                catch (TimelineReview $e) { $errors[] = $e->getMessage(); }
            }
            echo json_encode([timelineDocumentAssociation($base, $sessions)['session_id'], $errors]);
        """)
        self.assertEqual(result, [42, ["attachment_ownership_unconfirmed"] * 3])

    def test_native_end_uses_explicit_time_or_valid_duration(self):
        result = self.native("""
            $start = '2026-01-02 09:00:00';
            echo json_encode(array_map(fn($event) => timelineAppointmentEnd($event, $start), [
                ['end'=>'9:30'], ['duration'=>'45'], ['duration'=>481], ['end'=>'08:59'],
            ]));
        """)
        self.assertEqual(result, ["2026-01-02 09:30:00", "2026-01-02 09:45:00", None, None])

    def test_native_appointment_diagnostic_contains_destination_context(self):
        result = self.native("""
            try {
                timelineAppointmentRequire(false, 'appointment_field_mismatch',
                    ['code'=>'101', 'date'=>'1405/09/04'], ['field'=>'time'], 'appointment_evidence_conflict');
            } catch (TimelineReview $e) { echo json_encode([$e->getMessage(), $e->detail]); }
        """)
        self.assertEqual(result, ["appointment_evidence_conflict", dict(
            reason="appointment_field_mismatch", section="destination", appointment_code="101",
            date=DATE, field="time",
        )])

    def native(self, code):
        result = subprocess.run(
            ["php", "-r", 'require "app/Jalali.php"; require "importer/timeline_native.php";' + code],
            cwd=ROOT, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)
