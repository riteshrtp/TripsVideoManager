# Development notes

## Run services

```sh
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

cd frontend
npm install
npm run dev
```

## Build dashboard

```sh
cd frontend
npm run build
```

## Run checks

From the repository root:

```sh
backend/.venv/bin/python -m unittest discover -s backend/tests -v
python3 -m compileall -q backend/app backend/tests
cd frontend && npm run build
```

The core tests cover required folder paths, nested source/destination rejection, shallow destination inspection, duration planning, Archive movement, and the recoverable Trash call. They use temporary directories and mock the operating system Trash operation.

The UI waits for persisted settings to load before writing defaults back to the API, so a slow initial request cannot overwrite saved choices. Folder-picker buttons show when the native dialog is opening and surface a timeout message if the desktop picker does not respond.

## Data and logs

The SQLite database is at `~/.trips-video-manager/trips.db`. FFmpeg stderr is included in actionable per-file/set errors. API request validation errors are returned as readable HTTP details.

Scan, destination-cleanup, and processing jobs use the in-memory thread pool in `backend/app/main.py`; the browser polls their status endpoints. The active scan ID is kept in browser local storage so refreshing, closing and reopening the tab, or restarting the browser reconnects to the running scan. The API process must remain running; stopping or restarting it loses active job state, but not persisted settings or completed run history. The user can cancel a scan; cancellation is checked during discovery and between video probes. Destination cleanup uses `send2trash` for the recoverable Clear action. Archive operations stay within the selected destination and use a timestamped `Archived_...` child directory.

## Destination cleanup flow

The UI checks only the destination's immediate children when its path is selected, so it does not recursively traverse a large folder before the user chooses an action. `POST /api/destination/inspect` returns whether it is non-empty, its top-level item count, and whether the source/destination relationship is safe. If cleanup is chosen, `POST /api/destination/cleanup` queues a background task and `GET /api/destination/cleanup/{job_id}` returns indexing and move progress. Archive and Clear both index recursively for file/byte stats before performing item-level operations. A successful cleanup continues into the normal source scan.

Keep source footage outside the destination tree. The API rejects equal or nested source/destination paths before scanning and repeats this validation before destination cleanup and before each item is moved. A cleanup item whose resolved path overlaps the source is skipped, including symlinks that point into or above the source tree. Cleanup handles only destination entries; it does not intentionally edit source files.

## Repository layout

```text
backend/app/main.py       FastAPI endpoints, scan planning, cleanup, and media jobs
backend/requirements.txt  Python runtime dependencies
backend/tests/test_core.py Core unit checks for safety, planning, and cleanup
frontend/src/             React dashboard, entry point, and styles
frontend/package.json     Frontend dependencies and scripts
README.md                 Setup and user guide
PRD.md                    Product requirements
ARCHITECTURE.md           Runtime and data flow
DEVELOPMENT.md            Developer setup and implementation notes
start.sh                  Local launcher
```

## Current quality preset

H.264 High Profile, AAC stereo at 48 kHz, MP4 fast-start, 16:9 black-padded canvas. SDR references use 8 Mbps at 1080p and 40 Mbps at 2160p. The current policy normalizes to the highest source FPS, bounded between 24 and 60 fps.
