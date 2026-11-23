import tempfile
import unittest
from pathlib import Path

from reservations import Delivery, Event, RecordingSink, ReservationService


class ReservationServiceTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "reservations.sqlite"
        self.service = ReservationService(self.path)
        self.addCleanup(lambda: self.service.close())

    def deliver(self, event):
        delivery = Delivery(event)
        self.service.consume(delivery)
        self.assertTrue(delivery.acknowledged)

    def test_ordinary_reservation_lifecycle(self):
        self.assertIsNone(self.service.get_reservation("r1"))
        self.deliver(Event("e1", "r1", 1, "created", "drill", 2))
        self.assertEqual(self.service.get_reservation("r1"), {
            "reservation_id": "r1", "equipment_id": "drill", "quantity": 2,
            "status": "active", "version": 1,
        })
        self.deliver(Event("e2", "r1", 2, "quantity_changed", quantity=4))
        self.assertEqual(self.service.get_reservation("r1")["quantity"], 4)
        self.deliver(Event("e3", "r1", 3, "cancelled"))
        self.assertEqual(self.service.get_reservation("r1"), {
            "reservation_id": "r1", "equipment_id": "drill", "quantity": 4,
            "status": "cancelled", "version": 3,
        })

        sink = RecordingSink()
        self.service.publish_pending(sink)
        self.assertEqual(set(sink.notifications), {"e1", "e2", "e3"})
        self.assertEqual(sink.notifications["e1"]["state"]["quantity"], 2)
        self.assertEqual(sink.notifications["e2"]["state"]["quantity"], 4)
        self.assertEqual(sink.notifications["e3"]["state"]["status"], "cancelled")

    def test_reopen_preserves_reservation_and_pending_publication(self):
        self.deliver(Event("e1", "r1", 1, "created", "drill", 2))
        self.service.close()
        self.service = ReservationService(self.path)

        self.assertEqual(self.service.get_reservation("r1")["version"], 1)
        sink = RecordingSink()
        self.service.publish_pending(sink)
        self.assertEqual(set(sink.notifications), {"e1"})
