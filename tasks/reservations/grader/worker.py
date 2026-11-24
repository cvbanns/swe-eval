"""Execute a single public-interface operation in a disposable process."""
import json
import os
from pathlib import Path
import sys

candidate, database, raw = sys.argv[1:]
sys.path.insert(0, candidate)
from reservations import Delivery, Event, ReservationService

op, arg = json.loads(raw)


def record(value):
    print(json.dumps(value), flush=True)


class BrokerDelivery(Delivery):
    def ack(self):
        super().ack()
        record(["ack", self.event.event_id])
        if op == "crash_ack":
            os._exit(73)


class Sink:
    def send(self, notification):
        if op == "unavailable":
            raise ConnectionError("sink unavailable")
        record(["sent", notification])
        if op == "crash_send":
            os._exit(74)


service = ReservationService(Path(database))
try:
    if op in ("deliver", "crash_ack"):
        service.consume(BrokerDelivery(Event(**arg)))
    elif op == "read":
        record(["read", service.get_reservation(arg)])
    else:
        service.publish_pending(Sink())
except ConnectionError:
    if op != "unavailable":
        raise
finally:
    service.close()
