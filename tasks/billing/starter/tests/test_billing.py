import csv
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from billing import Charge, monthly_report, submit_report


def charge(invoice="X", posted="2024-02-10T12:00:00+00:00", price="2.00"):
    return Charge(invoice, "A", datetime.fromisoformat(posted), 1, price)


def report(charges):
    return monthly_report(charges, "A", 2024, 2)


class LedgerTests(unittest.TestCase):
    charges = []

    def test_empty(self):
        self.assertEqual(report(self.charges).rows, [])

    def test_insert(self):
        self.charges.append(charge())
        self.assertEqual(report(self.charges).total, Decimal("2.00"))


def assert_async_report(test, executor):
    future = submit_report(executor, [charge()], "A", 2024, 2)
    test.assertTrue(future.done(), "report still pending")
    test.assertEqual(future.result().rows, [("X", Decimal("2.00"))])


def assert_export(test, parent, invoice, after_write=lambda: None):
    path = parent / "report.csv"
    report([charge(invoice)]).export(path)
    after_write()
    with path.open(newline="", encoding="utf-8") as stream:
        test.assertEqual(list(csv.reader(stream))[1:], [[invoice, "2.00"]])
    path.unlink()


class ReportTests(unittest.TestCase):
    def test_async(self):
        with ThreadPoolExecutor(1) as executor:
            assert_async_report(self, executor)

    def test_export(self):
        with tempfile.TemporaryDirectory() as directory:
            assert_export(self, Path(directory), "X")

    def test_single_line(self):
        self.assertEqual(report([charge()]).rows, [("X", Decimal("2.00"))])
