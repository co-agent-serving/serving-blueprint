import subprocess
import unittest
from pathlib import Path


class ReferenceLayoutTests(unittest.TestCase):
    def test_reference_maps_exist(self):
        root = Path(__file__).resolve().parents[1]
        names = {"vllm", "vllm-ascend", "sglang", "pypto-serving"}
        directory = Path("references/engines")
        gitlinks = subprocess.check_output(
            ["git", "ls-files", "--stage", "--", str(directory)], cwd=root, text=True,
        )
        configured = subprocess.check_output(
            ["git", "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$"],
            cwd=root, text=True,
        )
        expected = {str(directory / name) for name in names}
        self.assertEqual({row.split("\t")[1] for row in gitlinks.splitlines() if row.startswith("160000 ")}, expected)
        self.assertEqual({row.split(maxsplit=1)[1] for row in configured.splitlines()}, expected)
        for name in names:
            self.assertTrue((root / directory / f"{name}.md").is_file())


if __name__ == "__main__":
    unittest.main()
