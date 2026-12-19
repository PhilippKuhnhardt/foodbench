import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from foodbench.cli import load_env


class LoadEnvTest(unittest.TestCase):
    def test_reads_keys_and_keeps_variables_already_set(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text(
                "# comment\n\nFB_A=plain\nexport FB_B=\"quoted value\"\nFB_C='x=y'\nFB_SET=from-file\nnot a pair\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"FB_SET": "from-shell"}):
                load_env(path)
                self.assertEqual(os.environ["FB_A"], "plain")
                self.assertEqual(os.environ["FB_B"], "quoted value")
                self.assertEqual(os.environ["FB_C"], "x=y")
                self.assertEqual(os.environ["FB_SET"], "from-shell")

    def test_missing_file_is_fine(self) -> None:
        load_env(Path("/nonexistent/.env"))


if __name__ == "__main__":
    unittest.main()
