"""Exercise the bridge's extraction merge without opening a database."""
import json
from pathlib import Path
import subprocess
import unittest


class ExtractionMergeTest(unittest.TestCase):
    def test_partial_and_empty_results_preserve_existing_verified_values(self):
        bridge = Path(__file__).with_name("bridge.php").read_text()
        start = bridge.index("function mergeImportExtraction(")
        end = bridge.index("function persistStructuredRecord(", start)
        program = bridge[start:end] + """
[$new,$old]=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);
echo json_encode(mergeImportExtraction($new,$old),JSON_THROW_ON_ERROR);
"""
        field = {"form_name": "Synthetic", "field_name": "Answer", "field_value": "Existing"}
        previous = {
            "history": "Synthetic history",
            "history_summary": {"events": [{"appointment_code": "101"}]},
            "forms": {"Synthetic": "Existing"},
            "form_fields": [field],
            "sections": {"Medication": "Existing"},
            "profile": {"phone_home": "synthetic"},
            "section_status": {"ehr_medications": "complete", "history": "complete"},
            "complete": True,
        }
        incoming = {
            "history": "",
            "history_summary": {"events": []},
            "forms": {"Synthetic": ""},
            "form_fields": [{**field, "field_value": ""}],
            "sections": {"Note": "New", "Medication": ""},
            "profile": {"phone_home": "", "occupation": "New"},
            "section_status": {"history": "empty", "profile_notes": "complete", "documents": "browser_timeout"},
            "complete": False,
        }
        response = subprocess.run(
            ["php", "-r", program],
            input=json.dumps([incoming, previous]), text=True, capture_output=True, check=True,
        )
        merged = json.loads(response.stdout)
        for key in ("history", "history_summary", "forms", "form_fields", "complete"):
            self.assertEqual(merged[key], previous[key])
        self.assertEqual(merged["sections"], {"Note": "New", "Medication": "Existing"})
        self.assertEqual(merged["profile"], {"phone_home": "synthetic", "occupation": "New"})
        self.assertEqual(merged["section_status"]["ehr_medications"], "complete")
        self.assertEqual(merged["section_status"]["documents"], "browser_timeout")
