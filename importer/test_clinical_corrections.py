"""Synthetic appointment, practitioner and patient-account regression cases."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from parser import extract_history_summary
from timeline_v2 import AppointmentReview, merge_appointments, validate_history_finance
import test_timeline_v2_structure as structure
from test_timeline_v2_structure import card, timeline
import test_source_id_integration as source_fixture
import test_timeline_v2_integration as base
import worker

DATE = "1405/09/04"
LATER = "1405/09/07"


def history_card(kind, text):
    return f"[[masiha:{kind}]]\n{text}\n[[masiha:card_end]]\n"


def receipt(amount, method):
    return f"{amount}\nتومان {method}\n"


def visit(code, amount, date=DATE):
    return history_card("appointment", f"{date}\nکد نوبت: {code}\nساعت 09:00\nهزینه خدمات: {amount}\n")


class ClinicalHistory(unittest.TestCase):
    def test_explicit_types_transactions_and_cumulative_totals(self):
        text = (visit("۰۰۱", 70) + visit("٠٠٢", 30) +
                history_card("payment", LATER + "\nساعت 10:00\n" + receipt(80, "کارتخوان") +
                             receipt(30, "نقدی") + receipt(12, "انتقال به حساب") +
                             receipt(5, "بازگشت وجه") + receipt(3, "تخفیف")) +
                history_card("payment", LATER + "\nکد نوبت: ٠٠٢\n" + receipt(4, "نقدی")) +
                "پرداختی ها: 126\nپرداختی ها: 126\nبازگشت وجه: 5\nتخفیف ها: 3\n"
                "درآمد خدمات: 80\nدرآمد کالاها: 20\nمابه التفاوت: 24\n")
        parsed = extract_history_summary(text, verified_only=True)
        self.assertEqual([x["code"] for x in merge_appointments(parsed["events"], [])], ["001", "002"])
        validate_history_finance(parsed)
        self.assertEqual([(t["date_jalali"], t["appointment_code"], t["amount_toman"], t["method"])
                          for t in parsed["transactions"] if t["type"] == "payment"],
                         [(LATER, "", 80, "کارتخوان"), (LATER, "", 30, "نقدی"),
                          (LATER, "", 12, "انتقال به حساب"), (LATER, "002", 4, "نقدی")])
        self.assertEqual(parsed["financial_summary"]["credit_balance_toman"], 24)
        self.assertEqual(sum(t["amount_toman"] for t in parsed["transactions"] if t["type"] == "payment"), 126)
        disagreement = extract_history_summary(text + "\nپرداختی ها: 125\n", verified_only=True)
        with self.assertRaises(AppointmentReview) as error:
            validate_history_finance(disagreement)
        self.assertEqual(error.exception.detail["reason"], "cumulative_snapshot_mismatch")

    def test_combined_receipt_corroborates_visit_claims_without_allocating(self):
        text = (visit("101", 80).replace("[[masiha:card_end]]", "مجموع پرداختی: 80\n[[masiha:card_end]]") +
                visit("102", 20).replace("[[masiha:card_end]]", "مجموع پرداختی: 20\n[[masiha:card_end]]") +
                history_card("payment", LATER + "\n" + receipt(100, "نقدی")))
        source = extract_history_summary(text, verified_only=True)
        validate_history_finance(source)
        item, = [tx for tx in source["transactions"] if tx["type"] == "payment"]
        self.assertEqual((item["appointment_code"], item["date_jalali"], item["amount_toman"]), ("", LATER, 100))
        with self.assertRaises(AppointmentReview) as error:
            validate_history_finance(extract_history_summary(text.replace("100\nتومان", "99\nتومان"), verified_only=True))
        self.assertEqual(error.exception.detail["reason"], "financial_transaction_mismatch")

    def test_explicit_goods_and_services_total_without_snapshot_posting(self):
        text = history_card("appointment", f"{DATE}\nکد نوبت: 101\nهزینه خدمات: 80\nهزینه کالاها: 20")
        parsed = extract_history_summary(text + "درآمد خدمات: 80\nدرآمد کالاها: 20", verified_only=True)
        event, = merge_appointments(parsed["events"], [])
        self.assertEqual((event["verified_service_charge_toman"], event["verified_goods_charge_toman"]), (80, 20))
        tx, = parsed["transactions"]
        self.assertEqual((tx["type"], tx["amount_toman"]), ("service_charge", 100))

    def test_same_card_repeated_code_and_conflicting_codes(self):
        same = history_card("appointment", f"{DATE}\nکد نوبت: ۱۰۱\nساعت 09:00\nکد نوبت: ١٠١")
        events = extract_history_summary(same, verified_only=True)["events"]
        self.assertEqual(events[0]["code_representations"], 2)
        self.assertEqual(len(merge_appointments(events, [])), 1)
        for text, reason in [(same.replace("١٠١", "١٠٢"), "multiple_codes_in_block"),
                             (history_card("appointment", DATE + "\nساعت 09:00"), "missing_appointment_code"),
                             (history_card("payment", DATE + "\nوضعیت: ویزیت شده"), "payment_card_appointment_evidence")]:
            with self.subTest(reason=reason), self.assertRaises(AppointmentReview) as error:
                merge_appointments(extract_history_summary(text, verified_only=True)["events"], [])
            self.assertEqual(error.exception.detail["reason"], reason)
        with self.assertRaises(AppointmentReview) as error:
            merge_appointments(events, [{"code": "101", "date": LATER}])
        self.assertEqual(error.exception.detail["reason"], "history_timeline_date_mismatch")

    def test_practitioner_normalization_keeps_source_label_and_role(self):
        text = history_card("appointment", f"{DATE}\nکد نوبت: 101\nپزشک: دکتر كيانی\nخدمات ارائه شده: تمرین")
        events = extract_history_summary(text, verified_only=True)["events"]
        # The history parser retains the source label for audit and only folds
        # comparison variants when evaluating corroborating evidence.
        merged = merge_appointments(events, [dict(code="101", date=DATE,
                                                    practitioner=" خانم کیانی ", practitioner_role="doctor")])
        self.assertEqual((merged[0]["practitioner"], merged[0]["practitioner_role"]), ("دکتر كيانی", "doctor"))
        with self.assertRaises(AppointmentReview):
            merge_appointments(events, [dict(code="101", date=DATE, practitioner="فرد دیگر")])


class ClinicalBrowser(structure.TimelineStructureTests):
    def test_offscreen_delayed_representations_and_payment_card(self):
        repeated = """<div class="ehr-appointment-block"><div>کد نوبت: ۰۰۱</div>
            <div>پزشک: دکتر آزمایشی</div><div>خدمات: فیزیوتراپی</div><div>کد نوبت: ٠٠١</div></div>"""
        payment = '<div class="ehr-appointment-block ehr-payment-block">پرداخت مستقل</div>'
        html = timeline(card(content=repeated + payment), 1, pending=True)
        self.page.set_content('<div style="height:6000px"></div>' + html)
        self.page.evaluate("""() => setTimeout(() => {
            document.querySelector('md-progress-linear').style.display='none';
        }, 120)""")
        with patch.object(worker, "require_running"):
            result = worker._timeline_snapshot(self.root, [])
        self.assertEqual([(a["code"], a["practitioner"], a["practitioner_role"]) for a in result["appointments"]],
                         [("001", "دکتر آزمایشی", "doctor")])
        self.assertEqual({o["reason"] for o in result["observations"]},
                         {"duplicate_code_representation", "payment_card_marked_as_appointment"})

    def test_history_dom_keeps_same_date_payment_separate(self):
        self.page.set_content(f"""<div id="history">{DATE}
          <div class="ehr-appointment-block">کد نوبت: 010<br>درمانگر: آقای آزمایشی<br>هزینه خدمات: 50</div>
          <div class="ehr-payment-block">20<br>تومان نقدی</div>
          <div class="ehr-payment-block">20<br>تومان نقدی</div>
          <div>پرداختی ها: 40</div>
        </div>""")
        root = self.page.locator("#history")
        evidence = worker._typed_history_text(root, root.inner_text())
        parsed = extract_history_summary(evidence, verified_only=True)
        validate_history_finance(parsed)
        payments = [t for t in parsed["transactions"] if t["type"] == "payment"]
        self.assertEqual([(t["appointment_code"], t["date_jalali"], t["amount_toman"]) for t in payments],
                         [("", DATE, 20), ("", DATE, 20)])
        self.assertEqual(len(merge_appointments(parsed["events"], [])), 1)


class ClinicalDatabase(source_fixture.SourceIdIntegration):
    def write(self, run, account, ordinal, identifier, events, tx=(), snapshot=None, files=(), revisit=False):
        family = 1 if run == 208 else 2
        profile = dict(name=f"Synthetic Case {family} {ordinal}", mobile=f"091990{family}{ordinal:04}", national="")
        canonical = source_fixture.key(account, identifier)
        rowhash = hashlib.sha256(identifier.encode()).hexdigest()
        self.assertTrue(worker.bridge("source_id_observe", run_id=run, ordinal=ordinal,
                                      source_id=identifier, profile=profile, row_hash=rowhash)["ok"])
        worker.checkpoint("checkpoint_begin", canonical, 1, ordinal-1, revisit)
        identity = dict(source_key=canonical, name=profile["name"], mobile=profile["mobile"],
                        national_id="", page=1, row=ordinal-1, profile=dict(mobile=profile["mobile"], national_id=""))
        return worker.bridge("timeline_save", run_id=run, identity=identity, revisit=revisit,
                             appointments=events, transactions=list(tx), snapshot=snapshot or {}, forms=[], files=list(files),
                             source_id_proof=dict(source_id=identifier, row_hash=rowhash))

    def test_isolated_ownership_with_reused_codes_and_account_receipts(self):
        run = 207
        ids = ["clinical-alpha", "clinical-beta"]
        visit = dict(code="00101", date=DATE, status="ویزیت شده", time="09:00",
                     practitioner="  آقای Synthetic   Therapist ", practitioner_role="therapist")
        second = dict(visit, code="00102", time="10:00")
        tx = lambda kind, code, date, amount, method="": dict(type=kind, appointment_code=code,
                                                               date_jalali=date, amount_toman=amount, method=method)
        with patch.object(worker, "RUN", run):
            account = self.start_fixture(run, ids)
            tmp = self.storage / "importer/media/tmp"
            tmp.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=tmp) as path:
                def attachment(ordinal):
                    payload = base.PDF + str(ordinal).encode()
                    file = Path(path) / f"{ordinal}.pdf"
                    file.write_bytes(payload)
                    return dict(name="fixture.pdf", code="00101", date=DATE, appointment_date=DATE,
                                temp_path=str(file), sha256=hashlib.sha256(payload).hexdigest())
                alpha = [tx("service_charge", "00101", DATE, 100), tx("service_charge", "00102", DATE, 50),
                         tx("payment", "", LATER, 150, "کارتخوان"),
                         tx("payment", "", LATER, 11, "نقدی"), tx("payment", "", LATER, 11, "نقدی"),
                         tx("refund", "", LATER, 8, "بازگشت وجه"), tx("discount", "", LATER, 6, "تخفیف"),
                         dict(tx("debt_snapshot", "", DATE, 150), is_snapshot=True)]
                totals = dict(service_revenue_toman=120, goods_revenue_toman=30, payments_toman=172,
                              refunds_toman=8, discounts_toman=6, difference_toman=20)
                beta = [tx("service_charge", "00101", DATE, 100),
                        tx("payment", "00101", LATER, 20, "انتقال به حساب")]
                for ordinal, events, postings, snapshot in [(1, [visit, second], alpha, totals),
                                                            (2, [visit], beta, dict(difference_toman=-80))]:
                    result = self.write(run, account, ordinal, ids[ordinal-1], events, postings, snapshot, [attachment(ordinal)])
                    self.assertTrue(result["ok"] and not result.get("finance_pending"), result)
                next_run = 209
                self.sql(f"""INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by)
                  VALUES({next_run},'{account}','running',0,10,0,9);
                  INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES({next_run},1);""")
                self.addCleanup(self.sql, f"UPDATE import_runs SET status='paused' WHERE id={next_run}")
                with patch.object(worker, "RUN", next_run):
                    self.assertTrue(worker.bridge("source_id_snapshot", run_id=next_run, ids=ids[:1])["ok"])
                    result = self.write(next_run, account, 1, ids[0], [visit, second], alpha, totals, [attachment(1)])
                    self.assertTrue(result["ok"] and not result.get("finance_pending"), result)
            self.assertEqual(self.sql(f"SELECT COUNT(*),COUNT(DISTINCT pid),COUNT(DISTINCT session_id) FROM boghrat_appointment_identity WHERE account_key='{account}' AND appointment_code='00101'"), "2\t2\t2")
            self.assertEqual(self.sql(f"""SELECT COUNT(*) FROM boghrat_document_occurrences o
              JOIN physio_patient_documents d ON d.id=o.document_id
              JOIN boghrat_appointment_identity a ON a.session_id=o.session_id AND a.record_id=o.record_id
              WHERE a.account_key='{account}' AND a.pid=d.pid AND a.appointment_code='00101'"""), "2")
            for ordinal, digest in enumerate((hashlib.sha256(base.PDF+b"1").hexdigest(),
                                               hashlib.sha256(base.PDF+b"2").hexdigest()), 1):
                name = self.sql(f"""SELECT d.storage_name FROM physio_patient_documents d
                     JOIN boghrat_patient_source_ids m ON m.pid=d.pid
                     WHERE m.account_key='{account}' AND m.boghrat_patient_id='{ids[ordinal-1]}'""")
                self.assertEqual(hashlib.sha256((self.storage/"importer/media/attached"/name).read_bytes()).hexdigest(), digest)
            self.assertEqual(self.sql(f"""SELECT COUNT(*) FROM boghrat_native_payments n
              JOIN import_records r ON r.id=n.record_id JOIN physio_payments p ON p.id=n.payment_id
              JOIN physio_episodes e ON e.id=p.episode_id AND e.pid=r.pid
              WHERE r.account_key='{account}' AND DATE(CONVERT_TZ(p.created_at,@@session.time_zone,'+03:30'))='2026-11-28'"""), "5")
            self.assertEqual(self.sql(f"""SELECT COUNT(*) FROM boghrat_native_payments n
              JOIN import_records r ON r.id=n.record_id JOIN physio_payments p ON p.id=n.payment_id
              JOIN physio_sessions s ON s.episode_id=p.episode_id
              JOIN boghrat_appointment_identity a ON a.session_id=s.id AND a.record_id=r.id
              WHERE r.account_key='{account}' AND a.appointment_code='00101' AND p.amount_toman=20"""), "1")
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_checkpoints WHERE run_id={run} AND status='complete'"), "2")

    def test_unmapped_and_ambiguous_practitioners_require_review(self):
        run = 208
        ids = ["clinical-unmapped", "clinical-ambiguous", "clinical-mapped",
               "clinical-bootstrap-a", "clinical-bootstrap-b", "clinical-role-missing"]
        self.sql("""INSERT INTO staff(username,name,password_hash,role) VALUES
          ('fixture-prac-a','آقای کیانی','none','therapist'),('fixture-prac-b','خانم كيانی','none','therapist');
          INSERT INTO import_source_practitioners(source_name,normalized_key)
          VALUES('دکتر کیانی',SHA2('fixture-practitioner',256));""")
        with patch.object(worker, "RUN", run):
            account = self.start_fixture(run, ids)
            event = dict(code="101", date=DATE, time="09:00", status="ویزیت شده", practitioner_role="doctor")
            for i, name, reason in [(1, "دکتر نام تازه", "unmapped_practitioner"),
                                    (2, "دکتر کيانی", "ambiguous_practitioner_mapping")]:
                # Strict mode still rejects unknown labels. Bootstrap mode
                # must still reject an ambiguous normalized practitioner.
                with patch.dict("os.environ", {"MASIHA_BOOTSTRAP_SOURCE_CATALOG": "1" if i == 2 else "0"}):
                    result = self.write(run, account, i, ids[i-1], [dict(event, practitioner=name)])
                self.assertEqual(result["error"], "practitioner_mapping_review")
                self.assertEqual(result["detail"]["reason"], reason)
                self.assertEqual(result["detail"]["candidate_count"], i-1 if i == 1 else 2)
                self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_records WHERE account_key='{account}'"), "0")
            self.sql("""INSERT INTO import_source_practitioner_map(source_practitioner_id,staff_id,mapping_mode)
                         SELECT src.id,s.id,'manual' FROM import_source_practitioners src JOIN staff s
                         WHERE src.source_name='دکتر کیانی' AND s.username='fixture-prac-b'""")
            result = self.write(run, account, 3, ids[2], [dict(event, practitioner="دکتر  كيانی")])
            self.assertTrue(result["ok"], result)
            self.assertEqual(self.sql(f"""SELECT a.source_practitioner,a.source_practitioner_role,s.username
                  FROM boghrat_appointment_identity a JOIN physio_sessions v ON v.id=a.session_id
                  JOIN staff s ON s.id=v.therapist_id WHERE a.account_key='{account}'"""), "دکتر  كيانی\tdoctor\tfixture-prac-b")
            # Simulate the missing reference data of a truly fresh install.
            # The explicitly configured source clinic has no destination match.
            previous_clinic = self.sql("SELECT HEX(clinic_name) FROM import_connections WHERE id=1")
            try:
                self.sql("UPDATE import_connections SET clinic_name='Synthetic Imported Clinic' WHERE id=1")
                with patch.dict("os.environ", {"MASIHA_BOOTSTRAP_SOURCE_CATALOG": "1"}):
                    for ordinal, name in [(4, "دکتر درمانگر آزمایشی"), (5, "خانم درمانگر آزمایشی")]:
                        result = self.write(run, account, ordinal, ids[ordinal-1], [dict(event, practitioner=name)])
                        self.assertTrue(result["ok"], result)
                    result = self.write(run, account, 6, ids[5], [dict(event, practitioner="فرد آزمایشی دیگر", practitioner_role="")])
                    self.assertEqual(result["error"], "practitioner_mapping_review")
                self.assertEqual(self.sql("""SELECT COUNT(*),MIN(s.active),MIN(s.deleted)
                    FROM staff s JOIN import_source_practitioner_map m ON m.staff_id=s.id
                    JOIN import_source_practitioners p ON p.id=m.source_practitioner_id
                    WHERE p.source_name='دکتر درمانگر آزمایشی' AND s.role='therapist' AND m.mapping_mode='auto'"""), "1\t0\t0")
                self.assertEqual(self.sql(f"""SELECT COUNT(*),COUNT(DISTINCT s.therapist_id),COUNT(DISTINCT s.clinic_id)
                    FROM physio_sessions s JOIN boghrat_appointment_identity a ON a.session_id=s.id
                    JOIN clinics c ON c.id=s.clinic_id
                    WHERE a.account_key='{account}' AND c.name='Synthetic Imported Clinic' AND c.active=0"""), "2\t1\t1")
                self.assertEqual(self.sql(f"""SELECT COUNT(*) FROM boghrat_timeline_clinics m
                    JOIN clinics c ON c.id=m.clinic_id
                    WHERE m.account_key='{account}' AND c.name='Synthetic Imported Clinic' AND c.active=0"""), "1")
            finally:
                self.sql(f"UPDATE import_connections SET clinic_name=UNHEX('{previous_clinic}') WHERE id=1")
