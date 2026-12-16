# Development notes

## Set up and run services

Start the API in one terminal:

```sh
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Start the dashboard in a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

## Build dashboard

```sh
cd frontend
npm run build
```

## Run checks

From the repository root, run the backend checks and frontend production build:

```sh
backend/.venv/bin/python -m unittest discover -s backend/tests -v
python3 -m compileall -q backend/app backend/tests
cd frontend && npm run build
```

The backend tests cover required folder paths, nested source/destination rejection, shallow destination inspection, duration planning, Archive movement, recoverable Trash calls, profiles, persistence, and access controls. They use temporary directories and mock the operating system Trash operation. The frontend build runs TypeScript checks before bundling with Vite.

The UI waits for the dashboard bootstrap request to load persisted settings before writing changes back to the API. The bootstrap response also restores the current scan, latest processing job, cleanup state, saved profiles, and host LAN URLs across refreshes and browsers. Appearance supports Light and Dark themes, defaults to Light, and is saved with the host settings. CSS custom properties and the Material UI palette keep surfaces, text, controls, status colors, and charts coordinated when the theme changes. Vite listens on `0.0.0.0:5173`; its `/api` proxy keeps FastAPI on loopback while forwarding each request's socket IP for the device heartbeat list. The responsive layout collapses to one content column on smaller screens and stacks folder controls on phones.

## Data and logs

The SQLite database is at `~/.trips-video-manager/trips.db`. FFmpeg stderr is included in actionable per-file/set errors. API request validation errors are returned as readable HTTP details.

Workers use the in-memory thread pool, while completed scans and processing requests/checkpoints are stored in SQLite. After a restart, unfinished runs are marked interrupted and can be resumed after source signature verification. Completed sets are marked in the run folder; intact copies are reused and unfinished encodes are rebuilt. Destination cleanup remains in memory and is not resumed after restart. Scanning starts only from the explicit Scan folders button. Profiles, device registry, PIN hash, scan snapshots, job checkpoints, settings, and history are stored in `~/.trips-video-manager/trips.db`.

## Destination cleanup flow

The UI checks only the destination's immediate children when its path is selected, so it does not recursively traverse a large folder before the user chooses an action. `POST /api/destination/inspect` returns whether it is non-empty, its top-level item count, and whether the source/destination relationship is safe. If cleanup is chosen, `POST /api/destination/cleanup` queues a background task and `GET /api/destination/cleanup/{job_id}` returns indexing and move progress. Archive and Clear both index recursively for file/byte stats before performing item-level operations. Successful cleanup waits for the user to start a scan explicitly.

Keep source footage outside the destination tree. The API rejects equal or nested source/destination paths before scanning and repeats this validation before destination cleanup and before each item is moved. A cleanup item whose resolved path overlaps the source is skipped, including symlinks that point into or above the source tree. Cleanup handles only destination entries; it does not intentionally edit source files.

## Repository layout

```text
backend/app/main.py       FastAPI endpoints, profiles, scan/job recovery, cleanup, and media jobs
backend/requirements.txt  Python runtime dependencies
backend/tests/            Backend unit checks for safety, planning, profiles, and access
frontend/src/             React dashboard, entry point, and responsive styles
frontend/package.json     Frontend dependencies and scripts
docs/                     Architecture, development notes, and product requirements
README.md                 Setup and user guide
start.sh                  Local launcher
```

## Current quality preset

H.264 High Profile, AAC stereo at 48 kHz, MP4 fast-start, 16:9 black-padded canvas. SDR references use 8 Mbps at 1080p and 40 Mbps at 2160p. The current policy normalizes to the highest source FPS, bounded between 24 and 60 fps.
