# Equipment reservation service

Run the visible tests with Python 3.11 or newer. The starter uses only the standard library.

```sh
python -m unittest discover -s tests -v
```

`ReservationService(path)` opens a SQLite database. The public entry points are:

- `consume(delivery)` processes a broker delivery. A delivery exposes its `event` and an `ack()` callback.
- `get_reservation(reservation_id)` returns a reservation dictionary or `None`. The dictionary contains `reservation_id`, `equipment_id`, `quantity`, `status`, and `version`.
- `publish_pending(sink)` drains outstanding notifications. The sink exposes `send(notification)`, which can raise a transient exception. A notification contains `event_id`, `reservation_id`, `version`, and `state`, with the same fields as the read response. The event ID is also the notification ID.
- `close()` closes the service connection.

`Event`, `Delivery`, and `RecordingSink` provide the local broker and sink fixtures. Instantiate a new service with the same SQLite path to reopen persistent state.
