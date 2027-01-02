"""The release's test runner: a faster run must never hide a failure, because deploy.sh trusts its exit code."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PASSING = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    def test_b(self): pass\n"


class ParallelRunnerTests(unittest.TestCase):
    def run_suite(self, **modules):
        with tempfile.TemporaryDirectory() as folder:
            for name, source in modules.items():
                Path(folder, f"test_{name}.py").write_text(source, "utf-8")
            return subprocess.run([sys.executable, str(ROOT / "tests/run_parallel.py"), "--tests", folder, "--jobs", "2"],
                                  capture_output=True, text=True, timeout=60, cwd=ROOT)

    def test_every_module_runs_and_the_total_is_reported(self):
        skipped = "import unittest\nclass T(unittest.TestCase):\n    @unittest.skip('no tool')\n    def test_c(self): pass\n"
        result = self.run_suite(one=PASSING, two=PASSING, three=skipped)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Ran 5 tests", result.stdout)
        self.assertIn("OK (skipped=1)", result.stdout)

    def test_one_failure_fails_the_run_and_is_shown_with_its_output(self):
        failing = ("import unittest\nclass T(unittest.TestCase):\n    def test_price(self):\n"
                   "        print('clue from the test')\n        self.assertEqual(1, 2)\n")
        result = self.run_suite(one=PASSING, two=failing)
        self.assertEqual(result.returncode, 1)
        self.assertIn("test_price", result.stdout)
        self.assertIn("1 != 2", result.stdout)
        self.assertIn("clue from the test", result.stdout)
        self.assertIn("FAILED", result.stdout)

    def test_output_of_passing_modules_is_left_out(self):
        noisy = PASSING.replace("def test_a(self): pass", "def test_a(self): print('payments notify rejected')")
        self.assertNotIn("payments notify rejected", self.run_suite(one=noisy).stdout)

    def test_a_module_that_cannot_be_imported_fails_the_run(self):
        result = self.run_suite(one=PASSING, two="import no_such_module_here\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no_such_module_here", result.stdout)

    def test_a_process_that_dies_fails_the_run(self):
        """Out of memory on the server looks like this."""
        dying = "import os, unittest\nclass T(unittest.TestCase):\n    def test_a(self): os._exit(0)\n"
        result = self.run_suite(one=PASSING, two=dying)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAILED", result.stdout)

    def test_finding_no_tests_fails_the_run(self):
        self.assertEqual(self.run_suite().returncode, 1)

    def test_passwords_are_hashed_cheaply_in_the_runner_only(self):
        check = ("import unittest\nfrom app.auth import hash_password, verify_password\nclass T(unittest.TestCase):\n"
                 "    def test_a(self):\n        stored = hash_password('a long passphrase')\n"
                 "        self.assertTrue(stored.startswith('scrypt$16$'), stored[:14])\n"
                 "        self.assertTrue(verify_password('a long passphrase', stored))\n"
                 "        self.assertFalse(verify_password('another passphrase', stored))\n")
        result = self.run_suite(one=check)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # A fresh process, as the site is started: this must stay at full strength.
        site = subprocess.run([sys.executable, "-c", "from app.auth import hash_password; print(hash_password('x' * 12))"],
                              capture_output=True, text=True, timeout=60, cwd=ROOT)
        self.assertTrue(site.stdout.startswith("scrypt$16384$8$1$"), site.stdout + site.stderr)


if __name__ == "__main__":
    unittest.main()
