import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from queue import Queue
from time import monotonic, sleep

import pytest
from sqlalchemy import select, text

from app.db import get_db
from app.main import app
from app.models import Booking, Room


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="Requires TEST_DATABASE_URL pointing to an isolated PostgreSQL *_test database",
)
def test_concurrent_overlapping_bookings_only_one_succeeds(client, database_sessions, monkeypatch):
    """Exercise real HTTP handlers and separate PostgreSQL transactions."""
    request_pids = Queue()

    def request_db():
        with database_sessions() as db:
            # Bound failures so a broken locking implementation cannot hang pytest.
            db.execute(text("SET LOCAL statement_timeout = '15s'"))
            request_pids.put(db.scalar(text("SELECT pg_backend_pid()")))
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, request_db)
    payload = {
        "room_id": 3,
        "attendee_ids": [],
        "title": "Concurrent booking",
        "start": "2026-12-10T10:00:00",
        "end": "2026-12-10T10:30:00",
    }

    with database_sessions() as blocker, ThreadPoolExecutor(max_workers=2) as workers:
        # Hold the room row while both requests arrive. Before the fix, both
        # requests pass availability and wait on the INSERT's foreign-key check.
        # With the fix, they wait on the room lock BEFORE reading availability.
        # This forces the race without mocking the booking checks or relying on
        # two requests happening to run at the same instant.
        blocker.execute(select(Room).where(Room.id == 3).with_for_update())
        try:
            requests = [
                workers.submit(client.post, "/bookings", json={**payload, "creator_id": creator})
                for creator in (1, 2)
            ]
            pids = [request_pids.get(timeout=5) for _ in requests]
            assert len(set(pids)) == 2, "Requests must use separate database connections"

            deadline = monotonic() + 5
            while True:
                blocked = [
                    bool(blocker.scalar(text("SELECT pg_blocking_pids(:pid)"), {"pid": pid}))
                    for pid in pids
                ]
                if all(blocked):
                    break
                if any(request.done() for request in requests):
                    pytest.fail("A request finished before both database transactions were waiting")
                if monotonic() >= deadline:
                    pytest.fail("Both requests did not reach the database lock within 5 seconds")
                sleep(0.01)
        finally:
            blocker.rollback()

        responses = [request.result(timeout=20) for request in requests]

    with database_sessions() as db:
        saved = db.scalars(select(Booking).where(
            Booking.room_id == 3,
            Booking.start == datetime.fromisoformat(payload["start"]),
        )).all()

    statuses = sorted(response.status_code for response in responses)
    assert statuses == [201, 409], (
        f"Expected one success and one conflict; got {statuses}, "
        f"{len(saved)} saved bookings, responses={[response.text for response in responses]}"
    )
    assert len(saved) == 1
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["detail"] == "Room is already booked or needs cleaning for that time"
