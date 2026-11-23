import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    event_id: str
    reservation_id: str
    version: int
    kind: str
    equipment_id: str | None = None
    quantity: int | None = None


@dataclass
class Delivery:
    event: Event
    acknowledged: bool = False

    def ack(self):
        self.acknowledged = True


class RecordingSink:
    def __init__(self):
        self.attempts = []
        self.notifications = {}

    def send(self, notification):
        self.attempts.append(notification)
        self.notifications.setdefault(notification["event_id"], notification)


class ReservationService:
    def __init__(self, path):
        self.database = sqlite3.connect(path)
        self.database.row_factory = sqlite3.Row
        self.database.executescript("""
            CREATE TABLE IF NOT EXISTS reservations (
                reservation_id TEXT PRIMARY KEY,
                equipment_id TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                status TEXT NOT NULL,
                version INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY,
                payload TEXT NOT NULL
            );
        """)

    def close(self):
        self.database.close()

    def get_reservation(self, reservation_id):
        with closing(self.database.execute(
            "SELECT * FROM reservations WHERE reservation_id = ?", (reservation_id,)
        )) as cursor:
            row = cursor.fetchone()
        return dict(row) if row is not None else None

    def consume(self, delivery):
        event = delivery.event
        current = self.get_reservation(event.reservation_id)
        if event.kind == "created":
            equipment_id = event.equipment_id
            quantity = event.quantity
            status = "active"
        elif current is None:
            raise ValueError("Reservation does not exist")
        else:
            equipment_id = current["equipment_id"]
            quantity = current["quantity"]
            status = current["status"]
            if event.kind == "quantity_changed":
                quantity = event.quantity
            elif event.kind == "cancelled":
                status = "cancelled"
            else:
                raise ValueError(f"Unknown event kind: {event.kind}")

        state = {
            "reservation_id": event.reservation_id,
            "equipment_id": equipment_id,
            "quantity": quantity,
            "status": status,
            "version": event.version,
        }
        notification = {
            "event_id": event.event_id,
            "reservation_id": event.reservation_id,
            "version": event.version,
            "state": state,
        }
        delivery.ack()
        with self.database:
            self.database.execute("""
                INSERT INTO reservations
                    (reservation_id, equipment_id, quantity, status, version)
                VALUES (:reservation_id, :equipment_id, :quantity, :status, :version)
                ON CONFLICT(reservation_id) DO UPDATE SET
                    equipment_id = excluded.equipment_id,
                    quantity = excluded.quantity,
                    status = excluded.status,
                    version = excluded.version
            """, state)
        with self.database:
            self.database.execute(
                "INSERT INTO notifications (payload) VALUES (?)",
                (json.dumps(notification),),
            )

    def publish_pending(self, sink):
        with closing(self.database.execute(
            "SELECT id, payload FROM notifications ORDER BY id"
        )) as cursor:
            pending = cursor.fetchall()
        for row in pending:
            with self.database:
                self.database.execute("DELETE FROM notifications WHERE id = ?", (row["id"],))
            sink.send(json.loads(row["payload"]))
