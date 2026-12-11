from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .models import Booking, Room, User

IST = ZoneInfo("Asia/Kolkata")
STEP = timedelta(minutes=15)


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """Return whether two half-open time ranges overlap."""
    return a_start < b_end and b_start < a_end


def office_datetime(value: datetime) -> datetime:
    """The existing database stores naive IST; naive API input also means IST."""
    if value.tzinfo is not None:
        value = value.astimezone(IST)
    return value.replace(tzinfo=None)


def working_hours(day: date) -> tuple[datetime, datetime]:
    return datetime.combine(day, time(9, 30)), datetime.combine(day, time(18, 30))


def meeting_error(start: datetime, end: datetime) -> str | None:
    duration = end - start
    if not STEP <= duration <= timedelta(minutes=240) or duration % STEP:
        return "Duration must be 15–240 minutes in multiples of 15"
    if start.second or start.microsecond or start.minute % 15:
        return "Start must fall on a 15-minute boundary"
    opening, closing = working_hours(start.date())
    if start.weekday() >= 5 or start < opening or end > closing:
        return "Meeting must fit within weekday working hours (09:30–18:30 IST)"
    if duration > timedelta(minutes=30) and overlaps(
        start, end, datetime.combine(start.date(), time(13)), datetime.combine(start.date(), time(14))
    ):
        return "Meetings longer than 30 minutes cannot overlap lunch (13:00–14:00 IST)"
    return None


def room_end(start: datetime, end: datetime) -> datetime:
    return end + STEP if end - start > timedelta(minutes=60) else end


def load_participants(db: Session, room_id: int, requester_id: int, attendee_ids: list[int]):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    requester = db.get(User, requester_id)
    if requester is None:
        raise HTTPException(status_code=404, detail="Requester or creator not found")
    ids = set(attendee_ids)
    attendees = list(db.scalars(select(User).where(User.id.in_(ids))).all())
    if len(attendees) != len(ids):
        raise HTTPException(status_code=400, detail="Unknown attendee")
    if requester.role == "intern" and room.name == "Board Room":
        raise HTTPException(status_code=403, detail="Interns cannot book the Board Room")
    return room, attendees


def load_bookings(db: Session, room_id: int, attendee_ids: set[int], start: datetime, end: datetime):
    # Include meetings crossing the window and buffers on either side. Do not
    # filter solely by booking start date: legacy bookings may cross midnight.
    return list(db.scalars(
        select(Booking)
        .options(selectinload(Booking.attendees))
        .where(
            or_(Booking.room_id == room_id, Booking.attendees.any(User.id.in_(attendee_ids))),
            Booking.end > start - STEP,
            Booking.start < end + STEP,
        )
    ).all())


def conflict_error(start: datetime, end: datetime, room_id: int, attendee_ids: set[int], bookings: list[Booking]) -> str | None:
    for other in bookings:
        if other.room_id == room_id and overlaps(
            start, room_end(start, end), other.start, room_end(other.start, other.end)
        ):
            return "Room is already booked or needs cleaning for that time"
        if attendee_ids.intersection(user.id for user in other.attendees) and overlaps(
            start, end, other.start, other.end
        ):
            return "An attendee is already booked for that time"
    return None


def suggest_slots(day: date, duration_minutes: int, room_id: int, attendee_ids: set[int], bookings: list[Booking]) -> list[dict]:
    start, closing = working_hours(day)
    duration = timedelta(minutes=duration_minutes)
    slots = []
    while start + duration <= closing:
        end = start + duration
        if meeting_error(start, end) is None and conflict_error(start, end, room_id, attendee_ids, bookings) is None:
            slots.append({"start": start.replace(tzinfo=IST), "end": end.replace(tzinfo=IST)})
            if len(slots) == 3:
                break
        start += STEP
    return slots
