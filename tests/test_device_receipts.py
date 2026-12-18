"""Tests for hardware-scoped device-verified evidence receipts and feedback receipts."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest

from scripts.evidence import sha256, validate_device_receipt

ROOT = Path(__file__).resolve().parents[1]


class DeviceReceiptTests(unittest.TestCase):
    def _sample_receipt(self) -> dict:
        return {
            "schema": 1,
            "receipt_id": "test-receipt-1",
            "maturity": "device-verified",
            "verified_at": "2026-12-17T16:54:00+08:00",
            "hardware": {"chip": "Ascend 910B/A3", "device_count": 2, "topology": "TP2"},
            "software": {"cann_version": "9.0.0", "pypto_revision": "4cfbeb15"},
            "model": {"name": "Qwen3.8-27B", "branch": "a2a3"},
            "verification": {"witness_verified": True, "accuracy_exact_match": True},
            "metrics": {"level2_zero_edit_to_verified_s": 3.879},
        }

    def test_validate_device_receipt_accepts_valid_and_artifact_digest(self) -> None:
        receipt = self._sample_receipt()
        self.assertIs(validate_device_receipt(receipt), receipt)

        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw.json"
            raw.write_text('{"ok": true}', encoding="utf-8")
            rec_path = Path(tmp) / "receipt.json"
            receipt_with_art = {
                **receipt,
                "artifacts": [{"path": "raw.json", "sha256": sha256(raw)}],
            }
            rec_path.write_text(json.dumps(receipt_with_art), encoding="utf-8")
            self.assertEqual(validate_device_receipt(receipt_with_art, evidence_file=rec_path)["receipt_id"], "test-receipt-1")

    def test_validate_device_receipt_rejects_missing_witness_or_accuracy(self) -> None:
        bad_maturity = {**self._sample_receipt(), "maturity": "hypothesis"}
        with self.assertRaisesRegex(ValueError, "device-verified"):
            validate_device_receipt(bad_maturity)

        bad_witness = copy.deepcopy(self._sample_receipt())
        bad_witness["verification"]["witness_verified"] = False
        with self.assertRaisesRegex(ValueError, "witness_verified"):
            validate_device_receipt(bad_witness)

        bad_acc = copy.deepcopy(self._sample_receipt())
        bad_acc["verification"]["accuracy_exact_match"] = False
        with self.assertRaisesRegex(ValueError, "accuracy_exact_match"):
            validate_device_receipt(bad_acc)

    def test_repo_feedback_device_receipts_validate_and_skills_exist(self) -> None:
        receipts = sorted((ROOT / "feedback" / "receipts").glob("*.json"))
        self.assertGreaterEqual(len(receipts), 2)
        for path in receipts:
            payload = json.loads(path.read_text(encoding="utf-8"))
            validate_device_receipt(payload)
        self.assertTrue((ROOT / "skills" / "opt-pypto-serving" / "state-resident-hotswap" / "SKILL.md").is_file())
        self.assertTrue((ROOT / "feedback" / "qwen38-27b-a2a3-tp2-hotswap-attempt.md").is_file())


if __name__ == "__main__":
    unittest.main()
