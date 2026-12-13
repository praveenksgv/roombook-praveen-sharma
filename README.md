# RoomBook

A small meeting-room booking app: FastAPI backend, React frontend.

The task is in [ASSIGNMENT.md](ASSIGNMENT.md).

## Requirements

- Python 3.11+
- Node 18+
- Optional: Docker (for PostgreSQL). Without it, the backend uses a local SQLite file.

## Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed          # resets the database and loads sample data
uvicorn app.main:app --reload
```

The API runs on http://localhost:8000. Interactive docs are at http://localhost:8000/docs.

### Using PostgreSQL instead of SQLite

```bash
docker compose up -d
export DATABASE_URL=postgresql+psycopg://roombook:roombook@localhost:5432/roombook
python -m app.seed
uvicorn app.main:app --reload
```

### Settings

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./roombook.db` | SQLAlchemy database URL |
| `SIMULATED_LATENCY_MS` | `800` | Adds a random 0–N ms delay to GET requests, to make local dev behave more like a real network. Set to `0` to turn it off. |

### Tests

```bash
cd backend
pytest
```

By default, tests use an in-memory SQLite database with the same sample data as `app/seed.py`.

#### PostgreSQL tests (required for concurrency)

The concurrency test uses separate PostgreSQL connections and row locks. It is
skipped on SQLite; a passing SQLite suite does not verify double-booking protection.

From the repository root, start PostgreSQL and create a dedicated test database
once (skip `createdb` if `roombook_test` already exists):

```bash
docker compose up -d db
docker compose exec db pg_isready -U roombook -d roombook
docker compose exec db createdb -U roombook roombook_test
```

Wait until `pg_isready` reports `accepting connections` before creating the database.
Then run the full backend suite against PostgreSQL:

```bash
cd backend
source .venv/bin/activate
export TEST_DATABASE_URL='postgresql+psycopg://roombook:roombook@localhost:5432/roombook_test'
python -m pytest -q
```

To run only the concurrency regression test, in the same shell:

```bash
python -m pytest tests/test_booking_concurrency.py -v
```

`TEST_DATABASE_URL` must use `postgresql+psycopg` and a database name ending in
`_test`. The fixtures create, seed, and remove a unique schema for each test;
the test database user needs permission to create schemas. Development data in
`roombook` is not reset. Do not run `python -m app.seed` for test setup. Setting
`DATABASE_URL` alone does not select the test database. No running backend or
frontend server is needed.

The concurrency regression checks that simultaneous overlapping bookings return
one `201` and one `409`, with exactly one booking stored.

If your Docker host port differs from `5432`, adjust the URL accordingly. To
return to the default SQLite tests:

```bash
unset TEST_DATABASE_URL
python -m pytest -q
```

## Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server proxies `/api/*` to the backend on port 8000.

## Sample data

`python -m app.seed` loads 6 users, 3 rooms and a few bookings. Most bookings are on **Monday 2026-12-07**, and there are some on the days around it. The frontend opens on that date.

| id | User | Role |
|---|---|---|
| 1 | Asha | employee |
| 2 | Ben | employee |
| 3 | Chen | manager |
| 4 | Divya | intern |
| 5 | Eli | employee |
| 6 | Farah | employee |

| id | Room | Capacity |
|---|---|---|
| 1 | Focus Room | 4 |
| 2 | Board Room | 12 |
| 3 | Huddle | 6 |

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/rooms` | |
| GET | `/rooms/{id}` | |
| POST | `/rooms` | `{name, capacity}` |
| GET | `/users` | |
| GET | `/bookings?date=YYYY-MM-DD&room_id=` | Both filters optional |
| POST | `/bookings` | `{room_id, creator_id, title, attendee_ids, start, end}`; validates scheduling rules; returns `409` for room/cleaning or attendee conflicts |
| POST | `/rooms/{id}/suggest` | `{requester_id, attendee_ids, duration_minutes, date}`; returns the earliest three valid alternatives, or fewer |

### Examples

```bash
curl -s "localhost:8000/bookings?date=2026-12-07&room_id=3"
```

```bash
curl -s -X POST localhost:8000/bookings \
  -H 'Content-Type: application/json' \
  -d '{"room_id": 3, "creator_id": 2, "title": "Pairing", "attendee_ids": [2],
       "start": "2026-12-07T12:15:00+05:30", "end": "2026-12-07T12:45:00+05:30"}'
```

### Find a slot

```bash
curl -s -X POST localhost:8000/rooms/3/suggest \
  -H 'Content-Type: application/json' \
  -d '{"requester_id": 3, "attendee_ids": [1, 2], "duration_minutes": 45, "date": "2026-12-07"}'
```
