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




## Task 2 — Find me a slot

### Approach and assumptions

- Scan quarter-hour starts in chronological order and stop at three valid alternatives. A working day has at most 36 candidates, so a simple Python loop is sufficient. Fetch relevant bookings and their attendees before the loop; reuse the half-open overlap helper from Task 1.
- Suggestions are alternatives and may overlap one another. They do not create bookings or reserve availability. Return an empty list for weekends or dates with no availability; allow past dates for deterministic searches and the assignment's sample data.
- Only explicitly listed attendees must be available. A requester/creator is not automatically an attendee. Deduplicate attendee IDs and allow an empty attendee list.
- The intern restriction applies to the requester/creator of the room named exactly `Board Room`; interns may attend a meeting created by another user. Missing room/requester returns 404, missing attendees 400, forbidden room 403, and malformed input or invalid meeting times 422.
- Cleaning blocks only the room, for 15 minutes after meetings strictly longer than 60 minutes. Check both the candidate's buffer and existing meetings' buffers. Cleaning may overlap lunch or extend after 18:30, but the meeting itself must obey working hours and lunch restrictions. Exactly touching interval endpoints remain valid.
- A meeting longer than 30 minutes cannot overlap any part of 13:00–14:00. Ending at 13:00 or starting at 14:00 is allowed.

### Booking consistency and timezone handling

- Booking creation shares the suggestion rules; availability conflicts return 409.
- Keep existing naive-IST storage. Convert timezone-aware input to IST, treat naive input as IST, and reject invalid time boundaries instead of truncating them. Suggestions include `+05:30`.

### Trade-offs and limitations

- A simple Python scan is sufficient for at most 36 starts per day; interval merging or SQL slot generation would add unnecessary complexity.
- No schema changes. Suggestions do not reserve slots; concurrent booking protection belongs to Task 3.

### Validation

- 84 tests passed on in-memory SQLite: 12 existing and 72 added cases covering scheduling rules, boundaries, timezone conversion, and booking consistency.
- PostgreSQL was not tested because environment permissions blocked access.

### AI usage

- Used Claude to inspect the existing code, discuss approaches, implement shared rules and the endpoint, write tests and documentation, and run the SQLite backend suite. No commits or PR were made during this implementation, as requested.
- Rejected the AI-discussed PostgreSQL SQL-generation alternative in favor of the simple 15-minute Python scan: this bounded search does not justify database-specific business logic, and the scan is easier to explain in the follow-up interview.
- With more time: run the same suite against PostgreSQL in an unrestricted environment, then implement atomic booking protection in Task 3. A future UTC-aware storage migration would need a separate compatibility plan for existing timestamps.

## Task 3 — Prevent concurrent double-booking

- On PostgreSQL, booking creation locks the room row with `SELECT FOR UPDATE` before querying availability. With the default `READ COMMITTED` isolation, the next request waits, then reads the committed booking and returns `409` if it conflicts. Commit or session rollback releases the lock.
- A room row exists even when there are no bookings. Locking it lets us reuse the shared half-open interval and cleaning checks without a schema migration. A PostgreSQL exclusion constraint would also cover direct writes, but would require encoding the cleaning rule in the schema.
- Booking requests for the same room wait even for disjoint times. Future booking writers must follow the same locking protocol. Attendee checks still use meeting time only, and simultaneous bookings in different rooms can still race for the same attendee. Suggestions remain advisory, and SQLite has no room lock.
- On PostgreSQL before the fix, the regression reproduced two `201` responses and two saved bookings. After the fix, all 85 tests passed on PostgreSQL, including the regression, back-to-back bookings, and cleaning buffer checks.
- Used Claude to compare locking options, write the regression and fix, document test setup, and run the final suite. The PostgreSQL reproduction was run from the developer's terminal.

## Task 4 — Find a slot UI

- Reused the page's date picker and the existing APIs. The app has no signed-in user, so the **Book as** selection supplies the requester and creator. Attendees are selected separately. Claude initially proposed an optional title field. I dropped it to keep the form within Task 4 and used the title `Meeting`.
- Suggestions show office time in IST. Booking sends the original start and end timestamps. The form disables submissions during requests, clears stale suggestions on a 409, and lets the user run the same search again. A successful booking refreshes the selected day's booking list.
- Verified in Chrome against the running app with seeded SQLite data. Confirmed ordered suggestions, successful booking and list refresh, a weekend with no availability, and the Board Room error for an intern. Booked a suggested time in a second tab, then clicked the original suggestion and confirmed the conflict message and updated availability on retry.
- `npm run build` passed. The SQLite backend suite passed 84 tests and skipped the PostgreSQL concurrency test. The frontend has no test or lint script.
- Used Claude to inspect the API and UI, implement the form and booking flow, verify the browser scenarios, and document the changes.
