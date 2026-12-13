import csv
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class Charge:
    invoice_id: str
    account: str
    posted: datetime
    quantity: int
    unit_price: str


@dataclass
class Report:
    rows: list
    total: Decimal

    def export(self, destination):
        with destination.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["invoice_id", "amount_usd"])
            writer.writerows(self.rows)


def monthly_report(charges, account, year, month):
    rows = []
    for charge in charges:
        if charge.account != account or (charge.posted.year, charge.posted.month) != (year, month):
            continue
        amount = (Decimal(charge.unit_price) * charge.quantity).quantize(Decimal("0.01"))
        rows.append((charge.invoice_id, amount))
    return Report(rows, sum((amount for _, amount in rows), Decimal("0.00")))


def submit_report(executor, charges, account, year, month):
    return executor.submit(monthly_report, charges, account, year, month)
