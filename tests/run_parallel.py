"""Run the test suite in several processes: python tests/run_parallel.py [--jobs N]

scripts/deploy.sh trusts the exit code: 0 only when tests were found and every one passed.
Each test module runs whole in one process (every test makes its own temporary database).
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAX_JOBS = 4
JOB_MEMORY_KB = 400 * 1024   # kept free for each process: the live site runs on the same machine

_output = None   # this worker's captured output


def default_jobs():
    jobs = min(MAX_JOBS, os.cpu_count() or 1)
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
        free = next(int(line.split()[1]) for line in lines if line.startswith("MemAvailable:"))
        jobs = min(jobs, free // JOB_MEMORY_KB)
    except (OSError, StopIteration):
        pass   # not Linux
    return max(1, jobs)


def start_worker():
    """Catch all output, and make password hashing cheap in this process only."""
    global _output
    _output = tempfile.TemporaryFile()
    os.dup2(_output.fileno(), 1)
    os.dup2(_output.fileno(), 2)
    from app import auth
    auth._N = 2 ** 4   # full strength is a fifth of the suite's time; stored hashes name their own cost


def run_module(folder, filename):
    _output.seek(0)
    _output.truncate()
    suite = unittest.TestLoader().discover(folder, pattern=filename)
    result = unittest.TextTestRunner(stream=sys.stderr).run(suite)
    sys.stdout.flush()
    sys.stderr.flush()
    passed = result.wasSuccessful()
    _output.seek(0)
    return result.testsRun, len(result.skipped), passed, "" if passed else _output.read().decode("utf-8", "replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jobs", type=int, default=default_jobs())
    parser.add_argument("--tests", type=Path, default=ROOT / "tests")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))   # workers start with this path
    # Largest first, so no long module is left running alone at the end.
    modules = sorted(args.tests.glob("test_*.py"), key=lambda path: -path.stat().st_size)
    started, ran, skipped, failed = time.monotonic(), 0, 0, []
    print(f"Running {len(modules)} test modules, {args.jobs} at a time", flush=True)
    with ProcessPoolExecutor(args.jobs, multiprocessing.get_context("spawn"), start_worker) as pool:
        running = {pool.submit(run_module, str(args.tests), path.name): path.name for path in modules}
        for future in as_completed(running):
            name = running[future]
            try:
                count, skips, passed, output = future.result()
            except BrokenProcessPool:
                failed.append(f"{name} (a test process died, perhaps out of memory)")
                continue
            ran, skipped = ran + count, skipped + skips
            if not passed:
                failed.append(name)
                print(f"\n==== {name}\n{output}", flush=True)
    print(f"Ran {ran} tests in {time.monotonic() - started:.1f}s")
    if failed or not ran:
        print("FAILED: " + (", ".join(failed) or "no tests found"))
        return 1
    print(f"OK (skipped={skipped})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
