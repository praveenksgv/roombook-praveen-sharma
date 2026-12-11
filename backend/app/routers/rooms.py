from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Room
from ..schemas import RoomIn, RoomOut, SuggestIn, SuggestOut
from ..scheduling import load_bookings, load_participants, suggest_slots, working_hours

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.get("", response_model=list[RoomOut])
def list_rooms(db: Session = Depends(get_db)):
    return db.scalars(select(Room).order_by(Room.id)).all()


@router.get("/{room_id}", response_model=RoomOut)
def get_room(room_id: int, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return room


@router.post("", response_model=RoomOut, status_code=201)
def create_room(payload: RoomIn, db: Session = Depends(get_db)):
    room = Room(name=payload.name, capacity=payload.capacity)
    db.add(room)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A room with that name already exists")
    return room


@router.post("/{room_id}/suggest", response_model=SuggestOut)
def suggest_room_slots(room_id: int, payload: SuggestIn, db: Session = Depends(get_db)):
    room, attendees = load_participants(db, room_id, payload.requester_id, payload.attendee_ids)
    if payload.date.weekday() >= 5:
        return {"slots": []}
    attendee_ids = {user.id for user in attendees}
    opening, closing = working_hours(payload.date)
    bookings = load_bookings(db, room.id, attendee_ids, opening, closing)
    return {"slots": suggest_slots(payload.date, payload.duration_minutes, room.id, attendee_ids, bookings)}
