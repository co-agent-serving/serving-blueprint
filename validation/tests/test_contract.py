import json
import unittest
from pathlib import Path


class ContractTests(unittest.TestCase):
    def test_contract_lists_required_task_files_and_final_evidence(self):
        root = Path(__file__).parents[2]
        contract = json.loads((root / "contract.json").read_text())
        self.assertIn("goal.md", contract["files"])
        self.assertIn("serving_spec.yaml", contract["files"])
        self.assertIn("evidence/final/summary.json", contract["evidence"])


if __name__ == "__main__":
    unittest.main()
