from datetime import datetime

import pytest
from sqlalchemy import func, select

from app.models import Booking, User

DAY = "2026-12-10"  # An unseeded Thursday, so each test states all its conflicts.


def suggest(client, room=3, **changes):
    payload = {"requester_id": 3, "attendee_ids": [], "duration_minutes": 30, "date": DAY}
    payload.update(changes)
    return client.post(f"/rooms/{room}/suggest", json=payload)


def add_booking(db, start, end, room=3, attendees=(), day=DAY):
    db.add(Booking(
        room_id=room, creator_id=3, title="Test meeting",
        start=datetime.fromisoformat(f"{day}T{start}"),
        end=datetime.fromisoformat(f"{day}T{end}"),
        attendees=[db.get(User, uid) for uid in attendees],
    ))
    db.commit()


def starts(response):
    assert response.status_code == 200, response.text
    return [slot["start"][11:16] for slot in response.json()["slots"]]


def test_first_three_exact_slots_without_creating_bookings(client, db):
    before = db.scalar(select(func.count()).select_from(Booking))
    response = suggest(client, duration_minutes=45)
    assert response.json() == {"slots": [
        {"start": f"{DAY}T09:30:00+05:30", "end": f"{DAY}T10:15:00+05:30"},
        {"start": f"{DAY}T09:45:00+05:30", "end": f"{DAY}T10:30:00+05:30"},
        {"start": f"{DAY}T10:00:00+05:30", "end": f"{DAY}T10:45:00+05:30"},
    ]}
    assert db.scalar(select(func.count()).select_from(Booking)) == before


@pytest.mark.parametrize("busy_end,expected", [
    ("17:30", ["17:45", "18:00"]), ("17:45", ["18:00"]), ("18:00", []),
])
def test_fewer_than_three_and_closing_boundary(client, db, busy_end, expected):
    # Legacy long booking intentionally bypasses creation policy; it still blocks.
    add_booking(db, "09:30", busy_end)
    response = suggest(client)
    assert starts(response) == expected
    if expected:
        assert response.json()["slots"][-1]["end"] == f"{DAY}T18:30:00+05:30"


@pytest.mark.parametrize("day", ["2026-12-12", "2026-12-13"])
def test_weekends(client, day):
    assert starts(suggest(client, date=day)) == []


@pytest.mark.parametrize("duration", [-15, 0, 1, 14, 16, 241, 255, 30.5, True, "30"])
def test_invalid_duration(client, duration):
    assert suggest(client, duration_minutes=duration).status_code == 422


@pytest.mark.parametrize("duration,expected", [(15, ["09:30", "09:45", "10:00"]), (240, ["14:00", "14:15", "14:30"])])
def test_duration_limits(client, duration, expected):
    assert starts(suggest(client, duration_minutes=duration)) == expected


@pytest.mark.parametrize("changes,status", [
    ({"date": "not-a-date"}, 422), ({"requester_id": 999}, 404), ({"attendee_ids": [999]}, 400),
])
def test_invalid_requests(client, changes, status):
    assert suggest(client, **changes).status_code == status


def test_unknown_room(client):
    assert suggest(client, room=999).status_code == 404


@pytest.mark.parametrize("requester,attendees,room,status", [
    (4, [], 2, 403), (4, [], 3, 200), (3, [4], 2, 200),
])
def test_intern_restriction(client, requester, attendees, room, status):
    assert suggest(client, room=room, requester_id=requester, attendee_ids=attendees).status_code == status


@pytest.mark.parametrize("attendees,expected", [([1], "10:30"), ([1, 1], "10:30"), ([2], "09:30"), ([], "09:30")])
def test_attendee_conflicts_across_rooms(client, db, attendees, expected):
    add_booking(db, "09:30", "10:30", room=1, attendees=[1])
    assert starts(suggest(client, attendee_ids=attendees))[0] == expected


def test_requester_not_automatically_an_attendee(client, db):
    add_booking(db, "09:30", "10:30", room=1, attendees=[3])
    assert starts(suggest(client))[0] == "09:30"
    assert starts(suggest(client, attendee_ids=[3]))[0] == "10:30"


@pytest.mark.parametrize("start,end,expected", [
    ("10:00", "11:00", ["09:30", "11:00", "11:15"]),
    ("09:30", "10:00", ["10:00", "10:15", "10:30"]),
    ("09:00", "10:00", ["10:00", "10:15", "10:30"]),
    ("09:30", "10:45", ["11:00", "11:15", "11:30"]),
])
def test_room_overlap_and_existing_cleaning(client, db, start, end, expected):
    add_booking(db, start, end)
    assert starts(suggest(client)) == expected


@pytest.mark.parametrize("duration,expected", [(60, "09:30"), (75, "11:30")])
def test_candidate_cleaning_blocks_next_meeting(client, db, duration, expected):
    add_booking(db, "10:45", "11:30")
    assert starts(suggest(client, duration_minutes=duration))[0] == expected


def test_candidate_cleaning_may_touch_next_meeting(client, db):
    add_booking(db, "11:00", "11:30")
    assert starts(suggest(client, duration_minutes=75))[0] == "09:30"


def test_attendees_do_not_need_cleaning(client, db):
    add_booking(db, "09:30", "10:45", room=1, attendees=[1])
    assert starts(suggest(client, attendee_ids=[1]))[0] == "10:45"


@pytest.mark.parametrize("duration,expected", [
    (30, ["12:15", "12:30", "12:45"]), (45, ["12:15", "14:00", "14:15"]),
])
def test_lunch_overlap_and_boundaries(client, db, duration, expected):
    add_booking(db, "09:30", "12:00")
    assert starts(suggest(client, duration_minutes=duration)) == expected


def test_cleaning_can_overlap_lunch(client, db):
    add_booking(db, "09:30", "11:30")
    assert starts(suggest(client, duration_minutes=75))[0] == "11:45"


def test_cleaning_can_extend_after_closing(client, db):
    add_booking(db, "09:30", "17:00", room=1, attendees=[1])
    response = suggest(client, duration_minutes=90, attendee_ids=[1])
    assert starts(response) == ["17:00"]
    assert response.json()["slots"][0]["end"] == f"{DAY}T18:30:00+05:30"


def test_booking_crossing_date_boundary_is_loaded(client, db):
    add_booking(db, "23:00", "23:30", day="2026-12-09")
    booking = db.scalars(select(Booking).where(Booking.title == "Test meeting")).one()
    booking.end = datetime.fromisoformat(f"{DAY}T09:45")
    db.commit()
    assert starts(suggest(client))[0] == "10:00"


def test_each_suggestion_can_be_booked_independently(client, db):
    response = suggest(client, attendee_ids=[1, 2], duration_minutes=75)
    assert response.status_code == 200
    for slot in response.json()["slots"]:
        booked = client.post("/bookings", json={
            "room_id": 3, "creator_id": 3, "attendee_ids": [1, 2], **slot,
        })
        assert booked.status_code == 201, booked.text
        db.delete(db.get(Booking, booked.json()["id"]))
        db.commit()
