import pytest


def test_list_bookings_for_date(client):
    res = client.get("/bookings", params={"date": "2026-12-07"})
    assert res.status_code == 200
    bookings = res.json()
    assert len(bookings) == 8
    starts = [b["start"] for b in bookings]
    assert starts == sorted(starts)


def test_list_bookings_for_room(client):
    res = client.get("/bookings", params={"date": "2026-12-07", "room_id": 3})
    assert [b["title"] for b in res.json()] == ["Standup sync", "Retro"]


def test_create_booking(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 2,
            "title": "Pairing",
            "attendee_ids": [2, 6],
            "start": "2026-12-07T15:00:00",
            "end": "2026-12-07T15:30:00",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["room"]["name"] == "Huddle"
    assert {a["name"] for a in body["attendees"]} == {"Ben", "Farah"}


def test_back_to_back_booking_is_allowed(client):
    # The Focus Room has a seeded booking from 10:00 to 11:00 that day.
    res = client.post(
        "/bookings",
        json={
            "room_id": 1,
            "creator_id": 1,
            "attendee_ids": [1],
            "start": "2026-12-08T11:00:00",
            "end": "2026-12-08T12:00:00",
        },
    )
    assert res.status_code == 201, res.text


def test_overlapping_booking_is_rejected(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 1,
            "creator_id": 1,
            "attendee_ids": [1],
            "start": "2026-12-07T10:30:00",
            "end": "2026-12-07T11:00:00",
        },
    )
    assert res.status_code == 409


def test_end_must_be_after_start(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 1,
            "creator_id": 1,
            "start": "2026-12-07T11:00:00",
            "end": "2026-12-07T10:00:00",
        },
    )
    assert res.status_code == 422


def test_unknown_room(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 99,
            "creator_id": 1,
            "start": "2026-12-07T10:00:00",
            "end": "2026-12-07T11:00:00",
        },
    )
    assert res.status_code == 404


def test_unknown_attendee(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 1,
            "attendee_ids": [42],
            "start": "2026-12-07T15:00:00",
            "end": "2026-12-07T15:30:00",
        },
    )
    assert res.status_code == 400


@pytest.mark.parametrize("start,end", [
    ("2026-12-10T09:15:00", "2026-12-10T09:45:00"),
    ("2026-12-10T18:15:00", "2026-12-10T18:45:00"),
    ("2026-12-12T10:00:00", "2026-12-12T10:30:00"),
    ("2026-12-10T23:30:00", "2026-12-11T00:00:00"),
    ("2026-12-10T10:01:00", "2026-12-10T10:31:00"),
    ("2026-12-10T10:00:01", "2026-12-10T10:30:01"),
    ("2026-12-10T10:00:00.000001", "2026-12-10T10:30:00.000001"),
    ("2026-12-10T10:00:00", "2026-12-10T10:14:00"),
    ("2026-12-10T10:00:00", "2026-12-10T10:16:00"),
    ("2026-12-10T14:00:00", "2026-12-10T18:15:00"),
    ("2026-12-10T12:30:00", "2026-12-10T13:15:00"),
    ("2026-12-10T13:45:00", "2026-12-10T14:30:00"),
])
def test_direct_booking_cannot_bypass_meeting_rules(client, start, end):
    response = client.post("/bookings", json={
        "room_id": 3, "creator_id": 3, "start": start, "end": end,
    })
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("start,end,expected_start", [
    ("2026-12-10T04:00:00Z", "2026-12-10T04:30:00Z", "2026-12-10T09:30:00"),
    ("2026-12-09T23:30:00-04:00", "2026-12-10T00:00:00-04:00", "2026-12-10T09:00:00"),
    ("2026-12-09T23:30:00-05:00", "2026-12-10T00:00:00-05:00", "2026-12-10T10:00:00"),
    ("2026-12-10T09:30:00+05:30", "2026-12-10T10:00:00+05:30", "2026-12-10T09:30:00"),
])
def test_booking_converts_offsets_before_validation(client, start, end, expected_start):
    response = client.post("/bookings", json={
        "room_id": 3, "creator_id": 3, "start": start, "end": end,
    })
    if expected_start.endswith("09:00:00"):
        assert response.status_code == 422
    else:
        assert response.status_code == 201, response.text
        assert response.json()["start"] == expected_start


@pytest.mark.parametrize("start,end", [
    ("12:30", "13:00"), ("12:45", "13:15"), ("13:00", "13:30"),
    ("14:00", "14:45"), ("17:00", "18:30"),
])
def test_direct_booking_valid_boundaries(client, start, end):
    response = client.post("/bookings", json={
        "room_id": 3, "creator_id": 3,
        "start": f"2026-12-10T{start}:00", "end": f"2026-12-10T{end}:00",
    })
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("room,creator,attendees,status", [
    (2, 4, [], 403), (2, 3, [4], 201), (3, 999, [], 404),
])
def test_direct_booking_roles_and_creator(client, room, creator, attendees, status):
    response = client.post("/bookings", json={
        "room_id": room, "creator_id": creator, "attendee_ids": attendees,
        "start": "2026-12-10T10:00:00", "end": "2026-12-10T10:30:00",
    })
    assert response.status_code == status


@pytest.mark.parametrize("room,start,end,attendees", [
    (1, "11:30", "12:00", []),  # Seeded 90-minute meeting needs cleaning until 11:45.
    (3, "15:00", "15:30", [1]),  # Asha is in another room.
])
def test_direct_booking_conflicts(client, room, start, end, attendees):
    response = client.post("/bookings", json={
        "room_id": room, "creator_id": 3, "attendee_ids": attendees,
        "start": f"2026-12-07T{start}:00", "end": f"2026-12-07T{end}:00",
    })
    assert response.status_code == 409, response.text


def test_direct_booking_checks_candidate_cleaning(client):
    later = client.post("/bookings", json={
        "room_id": 3, "creator_id": 3,
        "start": "2026-12-10T10:45:00", "end": "2026-12-10T11:15:00",
    })
    assert later.status_code == 201
    candidate = client.post("/bookings", json={
        "room_id": 3, "creator_id": 3,
        "start": "2026-12-10T09:30:00", "end": "2026-12-10T10:45:00",
    })
    assert candidate.status_code == 409


def test_booking_in_utc_blocks_ist_suggestions(client):
    response = client.post("/bookings", json={
        "room_id": 3, "creator_id": 3,
        "start": "2026-12-10T04:00:00Z", "end": "2026-12-10T04:30:00Z",
    })
    assert response.status_code == 201
    suggestions = client.post("/rooms/3/suggest", json={
        "requester_id": 3, "duration_minutes": 30, "date": "2026-12-10",
    })
    assert suggestions.status_code == 200
    assert suggestions.json()["slots"][0]["start"] == "2026-12-10T10:00:00+05:30"
