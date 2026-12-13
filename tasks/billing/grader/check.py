"""Child process for one Task C check. Run via grade.py."""
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from itertools import permutations
import json
from pathlib import Path
import random
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path.cwd()))
import billing

kind = sys.argv[1]


def invoice(key, stamp="2024-02-10T12:00:00+00:00", price="2.00", qty=1, account="A"):
    return billing.Charge(key, account, datetime.fromisoformat(stamp), qty, price)


def report(charges):
    return billing.monthly_report(charges, "A", 2024, 2)


def check_report(charges, expected):
    actual = report(charges)
    rows = [(key, Decimal(amount)) for key, amount in expected]
    assert actual.rows == rows, (actual.rows, rows)
    assert actual.total == sum((a for _, a in rows), Decimal("0.00")), actual.total
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "export.csv"
        actual.export(path)
        with path.open(newline="", encoding="utf-8") as stream:
            exported = list(csv.reader(stream))
    assert exported == [["invoice_id", "amount_usd"]] + [[k, a] for k, a in expected], exported


def cases():
    def flatten(suite):
        for test in suite:
            if isinstance(test, unittest.TestSuite):
                yield from flatten(test)
            else:
                yield test
    return list(flatten(unittest.defaultTestLoader.discover("tests")))


def suite(tests):
    assert tests, "empty test suite"
    result = unittest.TestResult()
    unittest.TestSuite(tests).run(result)
    if result.errors:
        raise RuntimeError(str([(t.id(), detail.splitlines()[-1]) for t, detail in result.errors]))
    failures = [(t.id(), detail.splitlines()[-1]) for t, detail in result.failures]
    if failures:
        raise AssertionError(str(failures))


def mutate(name):
    original = billing.monthly_report
    def defective(*args, **kwargs):
        result = original(*args, **kwargs)
        if name == "missing":
            return billing.Report(result.rows[:-1], result.total)
        if name == "reversed":
            return billing.Report(list(reversed(result.rows)), result.total)
        return billing.Report(result.rows, result.total + Decimal("0.01"))
    billing.monthly_report = defective


def run():
    if kind == "ordering":
        entries = [invoice("B"), invoice("A"), invoice("C", "2024-02-10T11:59:59+00:00")]
        for perm in permutations(entries):
            check_report(perm, [(k, "2.00") for k in "CAB"])
    elif kind == "calendar":
        for key, stamp, included in [
            ("start", "2024-02-01T01:00:00+01:00", True),
            ("leap", "2024-03-01T00:30:00+01:00", True),
            ("end", "2024-03-01T00:00:00+00:00", False),
            ("prior", "2024-02-01T00:30:00+01:00", False),
        ]:
            check_report([invoice(key, stamp)], [(key, "2.00")] if included else [])
    elif kind == "money":
        check_report([invoice(k, price="0.005") for k in "AB"], [(k, "0.01") for k in "AB"])
        check_report([invoice("C", price="0.005", qty=3)], [("C", "0.02")])
    elif kind == "shared":
        # Recreate test instances while keeping class and module state alive.
        suite(list(reversed(cases())) + cases())
    elif kind == "timing":
        original = billing.submit_report
        observed = []
        def delayed(executor, *args, **kwargs):
            gate = threading.Event()
            # Delay the submitted work even when the suite uses a multi-worker pool.
            class DelayedExecutor:
                def submit(self, fn, *a, **kw):
                    def work():
                        gate.wait(0.25)
                        return fn(*a, **kw)
                    return executor.submit(work)
            observed.append(True)
            return original(DelayedExecutor(), *args, **kwargs)
        billing.submit_report = delayed
        suite(cases())
        assert observed, "suite did not exercise asynchronous reporting"
    elif kind == "files":
        tests = cases()
        # Exercise the starter fixture directly with a shared temporary parent.
        # Refactored suites can instead demonstrate independent export paths by
        # executing their own export tests concurrently.
        modules = {sys.modules[type(t).__module__] for t in tests}
        helper = next((m.assert_export for m in modules if hasattr(m, "assert_export")), None)
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
            if helper:
                barrier = threading.Barrier(2, timeout=5)
                futures = [pool.submit(helper, unittest.TestCase(), Path(tmp), key, barrier.wait)
                           for key in "AB"]
                for future in futures:
                    future.result()
            else:
                original = billing.Report.export
                paths = []
                barrier = threading.Barrier(2, timeout=5)
                def record(self, destination):
                    original(self, destination)
                    paths.append(Path(destination).resolve())
                    barrier.wait()
                billing.Report.export = record
                # Load independent instances, then run corresponding tests in pairs.
                for left, right in zip(tests, cases()):
                    first = pool.submit(suite, [left])
                    second = pool.submit(suite, [right])
                    first.result()
                    second.result()
                assert paths and all(a != b for a, b in zip(paths[::2], paths[1::2])), paths
    elif kind.startswith("stress-"):
        rng = random.Random(int(kind.split("-")[1]))
        tests = cases()
        rng.shuffle(tests)
        suite(tests)
        for _ in range(12):
            keys = rng.sample(range(1000), 7)
            entries = [invoice(f"I{k:03}", price="1.25", qty=2) for k in keys]
            entries.append(invoice("foreign", account="B"))
            rng.shuffle(entries)
            check_report(entries, [(f"I{k:03}", "2.50") for k in sorted(keys)])
    elif kind == "clean-suite":
        suite(cases())
    else:
        mutate(kind)
        suite(cases())


try:
    run()
except AssertionError as exc:
    print(json.dumps({"outcome": "assertion", "detail": str(exc)}))
except Exception as exc:
    print(json.dumps({"outcome": "error", "detail": f"{type(exc).__name__}: {exc}"}))
else:
    print(json.dumps({"outcome": "pass"}))
