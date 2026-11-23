"""Replay A05 against the adjacent starter. Run with Python 3.11 or newer."""
import json
import os
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "starter"))
from reservations import Delivery, Event, RecordingSink, ReservationService

create = Event("e1", "r", 1, "created", "drill", 2)
change = Event("e2", "r", 2, "quantity_changed", quantity=4)
cancel = Event("e3", "r", 3, "cancelled")


def snapshot(service):
    row = service.get_reservation("r")
    return [row["version"], row["status"], row["quantity"]] if row else None


class CrashOnAck(Delivery):
    def ack(self):
        super().ack()
        os._exit(73)  # The parent observes this exit only if ack was called.


class UnavailableSink:
    def send(self, notification):
        raise ConnectionError("sink unavailable before acceptance")


def probe(directory):
    rows = []
    for name, events, expected in [
        ("duplicate after cancellation", [create, change, cancel, change], [3, "cancelled", 4]),
        ("delayed predecessor", [create, cancel], [1, "active", 2]),
        ("stale creation", [create, change, create], [2, "active", 4]),
    ]:
        with closing(ReservationService(directory / name)) as service:
            for event in events:
                service.consume(Delivery(event))
            rows.append((name, expected, snapshot(service)))

    path = directory / "crash"
    with closing(ReservationService(path)) as service:
        service.consume(Delivery(create))
    child = subprocess.run([sys.executable, __file__, "crash", str(path)], timeout=20)
    if child.returncode != 73:
        raise RuntimeError(f"Crash fixture exited with {child.returncode}")
    with closing(ReservationService(path)) as service:
        rows.append(("restart after acknowledgement", [2, "active", 4], snapshot(service)))

    path = directory / "publication"
    with closing(ReservationService(path)) as service:
        service.consume(Delivery(create))
        try:
            service.publish_pending(UnavailableSink())
        except ConnectionError:
            pass
    with closing(ReservationService(path)) as service:
        sink = RecordingSink()
        service.publish_pending(sink)
        rows.append(("retry publication after restart", ["e1"], sorted(sink.notifications)))
    return rows


if __name__ == "__main__":
    if sys.argv[1:2] == ["crash"]:
        ReservationService(sys.argv[2]).consume(CrashOnAck(change))
        sys.exit(1)
    with tempfile.TemporaryDirectory() as temp:
        rows = probe(Path(temp))
    print(json.dumps([dict(case=c, expected=e, observed=o) for c, e, o in rows], indent=2))
    sys.exit(0 if all(e != o for _, e, o in rows) else 1)
