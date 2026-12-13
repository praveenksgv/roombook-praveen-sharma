from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Booking, Room
from ..scheduling import conflict_error, load_bookings, load_participants, meeting_error
from ..schemas import BookingIn, BookingOut

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.get("", response_model=list[BookingOut])
def list_bookings(
    date: date | None = None,
    room_id: int | None = None,
    db: Session = Depends(get_db),
):
    query = (
        select(Booking)
        .options(selectinload(Booking.attendees), selectinload(Booking.room))
        .order_by(Booking.start)
    )
    if date is not None:
        day_start = datetime.combine(date, time.min)
        query = query.where(Booking.start >= day_start, Booking.start < day_start + timedelta(days=1))
    if room_id is not None:
        query = query.where(Booking.room_id == room_id)
    return db.scalars(query).all()


@router.post("", response_model=BookingOut, status_code=201)
def create_booking(payload: BookingIn, db: Session = Depends(get_db)):
    room, attendees = load_participants(db, payload.room_id, payload.creator_id, payload.attendee_ids)
    error = meeting_error(payload.start, payload.end)
    if error:
        raise HTTPException(status_code=422, detail=error)

    # Serialize booking attempts for this room until the transaction ends.
    # Read availability in a separate query so it sees the previous commit.
    if db.get_bind().dialect.name == "postgresql":
        locked_room_id = db.scalar(select(Room.id).where(Room.id == room.id).with_for_update())
        if locked_room_id is None:
            raise HTTPException(status_code=404, detail="Room not found")

    attendee_ids = {user.id for user in attendees}
    existing = load_bookings(db, room.id, attendee_ids, payload.start, payload.end)
    error = conflict_error(payload.start, payload.end, room.id, attendee_ids, existing)
    if error:
        raise HTTPException(status_code=409, detail=error)

    booking = Booking(
        room_id=room.id,
        creator_id=payload.creator_id,
        title=payload.title,
        start=payload.start,
        end=payload.end,
        attendees=list(attendees),
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking
