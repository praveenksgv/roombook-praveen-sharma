import { useEffect, useState } from "react";
import { createBooking, getRooms, getUsers, suggestSlots } from "../api.js";
import { formatTime } from "../dates.js";

const DURATIONS = Array.from({ length: 16 }, (_, index) => (index + 1) * 15);

export default function FindSlotForm({ date, onBooked }) {
  const [options, setOptions] = useState(null);
  const [optionsError, setOptionsError] = useState("");
  const [search, setSearch] = useState({
    roomId: "",
    requesterId: "",
    duration: 30,
    attendees: [],
  });
  const [result, setResult] = useState(null);
  const [pending, setPending] = useState("");

  useEffect(() => {
    Promise.all([getRooms(), getUsers()])
      .then(([rooms, users]) => setOptions({ rooms, users }))
      .catch((error) => setOptionsError(error.message));
  }, []);

  const visibleResult = result?.date === date ? result : null;

  function updateSearch(field, value) {
    setSearch({ ...search, [field]: value });
    setResult(null);
  }

  async function findSlots(event) {
    event.preventDefault();
    if (pending || !date || !search.roomId || !search.requesterId) return;
    setPending("Finding slots…");
    setResult(null);
    try {
      const { slots } = await suggestSlots(search.roomId, {
        requester_id: Number(search.requesterId),
        attendee_ids: search.attendees,
        duration_minutes: search.duration,
        date,
      });
      setResult({ date, slots });
    } catch (error) {
      setResult({ date, error: error.message });
    } finally {
      setPending("");
    }
  }

  async function bookSlot(slot) {
    if (pending || !visibleResult?.slots?.includes(slot)) return;
    setPending("Booking slot…");
    try {
      await createBooking({
        room_id: Number(search.roomId),
        creator_id: Number(search.requesterId),
        title: "Meeting",
        attendee_ids: search.attendees,
        start: slot.start,
        end: slot.end,
      });
      setResult({ date, message: "Meeting booked." });
      onBooked();
    } catch (error) {
      setResult(error.status === 409
        ? { date, error: "That slot is no longer available. Select Find slots to try again." }
        : { ...visibleResult, error: error.message });
    } finally {
      setPending("");
    }
  }

  return (
    <section className="card find-slot">
      <h2>Find a slot</h2>
      {optionsError && <p className="error" role="alert">{optionsError}</p>}
      {!options && !optionsError && <p role="status">Loading rooms and users…</p>}
      {options && (
        <form onSubmit={findSlots}>
          <fieldset className="slot-fields" disabled={pending}>
            <label>
              Room{" "}
              <select required value={search.roomId} onChange={(event) => updateSearch("roomId", event.target.value)}>
                <option value="">Choose a room</option>
                {options.rooms.map((room) => <option key={room.id} value={room.id}>{room.name}</option>)}
              </select>
            </label>
            <label>
              Book as{" "}
              <select required value={search.requesterId} onChange={(event) => updateSearch("requesterId", event.target.value)}>
                <option value="">Choose a person</option>
                {options.users.map((user) => <option key={user.id} value={user.id}>{user.name}</option>)}
              </select>
            </label>
            <label>
              Duration{" "}
              <select value={search.duration} onChange={(event) => updateSearch("duration", Number(event.target.value))}>
                {DURATIONS.map((duration) => <option key={duration} value={duration}>{duration} min</option>)}
              </select>
            </label>
            <fieldset className="slot-attendees">
              <legend>Attendees</legend>
              {options.users.map((user) => (
                <label key={user.id}>
                  <input
                    type="checkbox"
                    checked={search.attendees.includes(user.id)}
                    onChange={(event) => updateSearch("attendees", event.target.checked
                      ? [...search.attendees, user.id]
                      : search.attendees.filter((id) => id !== user.id))}
                  />
                  {user.name}
                </label>
              ))}
            </fieldset>
            <button disabled={!date} type="submit">Find slots</button>
          </fieldset>
        </form>
      )}
      {pending && <p role="status">{pending}</p>}
      {visibleResult?.message && <p role="status">{visibleResult.message}</p>}
      {visibleResult?.error && <p className="error" role="alert">{visibleResult.error}</p>}
      {visibleResult?.slots?.length === 0 && <p role="status">No available slots.</p>}
      {!!visibleResult?.slots?.length && (
        <ul>
          {visibleResult.slots.map((slot) => (
            <li key={slot.start}>
              {formatTime(slot.start)}–{formatTime(slot.end)} IST{" "}
              <button type="button" disabled={!!pending} onClick={() => bookSlot(slot)}>Book</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
