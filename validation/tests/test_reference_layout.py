import unittest
from pathlib import Path


class ReferenceLayoutTests(unittest.TestCase):
    def test_reference_maps_exist(self):
        root = Path(__file__).parents[2] / "references" / "engines"
        for name in ("vllm", "vllm-ascend", "sglang", "TensorRT-LLM", "pypto-serving"):
            self.assertTrue((root / f"{name}.md").is_file())


if __name__ == "__main__":
    unittest.main()
