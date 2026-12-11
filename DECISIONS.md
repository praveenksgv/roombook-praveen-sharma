## Task 1 — Back-to-back bookings

### Cause and fix

`overlaps()` used inclusive comparisons, so two bookings sharing an endpoint were treated as overlapping. I changed both comparisons to strict `<`, following the specified half-open interval semantics `[start, end)`.

This allows a meeting to start exactly when another ends and continues to reject partial overlaps, containment, and identical time ranges. The booking schema already checks that the end is after the start.

### Validation

Added an API regression test that requests 11:00–12:00 in the Focus Room after the seeded 10:00–11:00 booking on 8 December 2026.

The test failed with `409 Conflict` before the fix and passed with `201 Created` afterward. All 12 backend tests passed, including the existing test that rejects overlapping bookings.

### Other issues observed

- **High — Concurrent double-booking.** Two requests can both pass the room availability check before either commits, allowing overlapping bookings for the same room.

- **High — Incorrect timezone handling.** `normalise_datetime()` removes the timezone offset without converting the timestamp to IST. A booking submitted in UTC can therefore be stored at the wrong office-local time.

- **Medium — Missing working-hours and duration validation.** The API checks that the end follows the start, but accepts weekend bookings, times outside office hours, and durations that violate the 15–240 minute range or 15-minute increments.

- **Medium — Attendee conflicts are unchecked.** Booking creation checks whether the room is available but does not check whether attendees already have overlapping bookings in other rooms.

### AI usage

I used AI assistance to trace the booking request, add the regression test, explain the overlap condition, run the backend tests, and review the code for additional issues. I applied the comparison change after reviewing how it handles adjacent, overlapping, and contained intervals.
