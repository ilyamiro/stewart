"""The plugins' tools, `stewart --<tool>`."""
import subprocess
import sys
import unittest

from utils import tools
from utils.constants import PROJECT_DIR


def stewart(*arguments):
    return subprocess.run([sys.executable, str(PROJECT_DIR / "main.py"), *arguments], capture_output=True, text=True,
                          timeout=60)


class Tools(unittest.TestCase):
    """`stewart --<tool>` runs a tool of a plugin, which its manifest names, without starting the assistant."""

    def test_found_in_the_manifests(self):
        self.assertEqual({tool: plugin for tool, plugin in tools.names().items() if tool in ("food", "model")},
                         {"food": "food", "model": "antigravity"})
        self.assertIs(tools.load("food"), sys.modules["plugins.food.food"])

    def test_run(self):
        result = stewart("-l", "en", "--diary", "nope")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("stewart: stewart --diary add"), result.stderr)

    def test_unknown_option(self):
        for option in ("--bogus", "-q"):
            result = stewart(option)
            self.assertEqual((result.returncode, result.stderr), (1, f"stewart: unknown option {option}, see stewart --help\n"))

    def test_listed_in_the_help(self):
        self.assertIn("--soundcloud ...", stewart("--help").stdout)
