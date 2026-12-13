"""Run one baseline trigger per process; exit 1 for a contract mismatch."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
from pathlib import Path
import sys
import tempfile
import threading
import unittest

starter = Path(__file__).resolve().parents[1] / "starter"
sys.path[:0] = [str(starter), str(starter / "tests")]
from test_billing import LedgerTests, assert_async_report, assert_export, charge, report


def shared():
    suite = unittest.TestSuite(LedgerTests(name) for name in ("test_insert", "test_empty"))
    result = unittest.TestResult()
    suite.run(result)
    if result.errors:
        raise RuntimeError(result.errors)
    if result.failures:
        raise AssertionError(result.failures[0][1].splitlines()[-1] + " (empty fixture retained X)")


def ordering():
    charges = [charge("B"), charge("A"), charge("C", "2024-02-10T11:59:59+00:00")]
    for sequence in permutations(charges):
        unittest.TestCase().assertEqual([i for i, _ in report(sequence).rows], ["C", "A", "B"])


def timing():
    gate = threading.Event()
    with ThreadPoolExecutor(1) as executor:
        executor.submit(gate.wait, 5)
        try:
            assert_async_report(unittest.TestCase(), executor)
        finally:
            gate.set()


def calendar():
    charges = [charge("inside", "2024-03-01T00:30:00+01:00"),
               charge("outside", "2024-02-01T00:30:00+01:00")]
    unittest.TestCase().assertEqual([i for i, _ in report(charges).rows], ["inside"])


def money():
    result = report([charge("A", price="0.005"), charge("B", price="0.005")])
    unittest.TestCase().assertEqual(str(result.total), "0.02")


def files():
    # A waits for B to finish writing. B reads and cleans up after A's read.
    a_written, b_written, a_finished = (threading.Event() for _ in range(3))
    def wait(event):
        if not event.wait(5):
            raise RuntimeError("fixture synchronization timed out")
    def hold_a():
        a_written.set()
        wait(b_written)
    def hold_b():
        b_written.set()
        wait(a_finished)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
        a = pool.submit(assert_export, unittest.TestCase(), Path(tmp), "A", hold_a)
        wait(a_written)
        b = pool.submit(assert_export, unittest.TestCase(), Path(tmp), "B", hold_b)
        try:
            a.result()
        finally:
            a_finished.set()
            b.result()


if __name__ == "__main__":
    cases = {f.__name__: f for f in (shared, ordering, timing, calendar, money, files)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=cases)
    case = parser.parse_args().case
    try:
        cases[case]()
    except AssertionError as exc:
        print(f"{case}: {exc}")
        sys.exit(1)
    print(f"{case}: passed")
