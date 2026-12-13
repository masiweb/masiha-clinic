"""Synthetic source-history regressions for verified finance."""
import unittest

from parser import extract_history_summary
from timeline_v2 import validate_history_finance


VISIT = """1405/09/04
ساعت 11:00
کد نوبت: 101
هزینه خدمات: 750000
"""


def history(details, *, paid="0", settled="750000", visit=VISIT):
    return extract_history_summary(
        f"{visit}مجموع پرداختی: {paid} تومان مجموع تسویه حساب: {settled} تومان\n{details}",
        verified_only=True,
    )


class HistoryFinanceTests(unittest.TestCase):
    def test_full_discount_formats_and_separators(self):
        for details in ("(750,000 تومان تخفیف)", "(۷۵۰٬۰۰۰ تومان تخفیف)",
                        "۷۵۰،۰۰۰ تومان تخفیف", "750,000\nتومان تخفیف)",
                        "(۷۵۰ ۰۰۰\nتومان تخفیف)"):
            with self.subTest(details=details):
                result = history(details, paid="۰", settled="۷۵۰٬۰۰۰")
                event, = result["events"]
                self.assertEqual((event["service_cost_toman"], event["discounts_toman"],
                                  event["payments_toman"], event["settled_toman"]),
                                 (750000, 750000, 0, 750000))
                self.assertEqual([(t["type"], t["amount_toman"], t["appointment_code"])
                                  for t in result["transactions"]],
                                 [("service_charge", 750000, "101"), ("discount", 750000, "101")])
                validate_history_finance(result)

    def test_partial_discount_and_payment(self):
        result = history("(۲۵۰٬۰۰۰ تومان تخفیف)\n500,000\nتومان کارتخوان", paid="500,000")
        validate_history_finance(result)
        self.assertEqual([(t["type"], t["amount_toman"]) for t in result["transactions"]],
                         [("service_charge", 750000), ("payment", 500000), ("discount", 250000)])

    def test_inconsistent_settlement(self):
        with self.assertRaisesRegex(ValueError, "financial_reconciliation_review"):
            validate_history_finance(history("(750,000 تومان تخفیف)", settled="800000"))

    def test_duplicate_rendering_and_coded_page_overlap(self):
        text = VISIT + "(750,000 تومان تخفیف)\n۷۵۰٬۰۰۰\nتومان تخفیف\n"
        result = extract_history_summary(text + "\n" + text, verified_only=True)
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual([t["amount_toman"] for t in result["transactions"] if t["type"] == "discount"],
                         [750000])

    def test_separate_card_requires_explicit_appointment(self):
        details = "(750,000 تومان تخفیف)"
        second_visit = VISIT.replace("101", "102")
        for code in ("", "کد نوبت: 101\n"):
            with self.subTest(code=code):
                result = history(second_visit + "1405/09/04\n" + code + details)
                discount, = [t for t in result["transactions"] if t["type"] == "discount"]
                self.assertEqual(discount["appointment_code"], "101" if code else "")
                self.assertEqual(len([e for e in result["events"] if e.get("appointment_code") == "101"]), 1)
                validate_history_finance(result)
                self.assertEqual(discount['date_jalali'],'1405/09/04')
