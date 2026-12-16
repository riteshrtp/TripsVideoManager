# Trips Video Manager

Local-first desktop browser app for sorting and compiling trip footage. The React dashboard talks to a Python service on `127.0.0.1`; scanning, copying, FFmpeg encoding, SQLite history, and system metrics all stay on the computer.

## Requirements

- Python 3.10+
- Node.js 20+
- FFmpeg and FFprobe available on `PATH`

On macOS, install FFmpeg with `brew install ffmpeg`. On other systems install an FFmpeg build and ensure both `ffmpeg` and `ffprobe` resolve from a terminal.

## Start

Run `./start.sh`. The script creates the Python virtual environment, installs the API dependencies and frontend packages on first launch, starts the local API and Vite dashboard, and opens `http://127.0.0.1:5173`.

For development in separate terminals:

```sh
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd frontend && npm install
cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm run dev
```

Settings and run history are stored in `~/.trips-video-manager/trips.db`.

## Workflows

- **Curate files:** copies clips into channel and set folders, with camera or fallback timestamps in output names.
- **Compile videos:** encodes a single MP4 per set, retaining source footage unchanged.
- **Curate + compile:** does both in each set folder.

Main sets target 20 minutes; Backup sets target 9 hours. Planning is independent when both are selected. Files sort by container capture metadata, then filesystem creation time, then a recognizable date in the filename. Scans run in the background and show indexing/probe progress, elapsed time, remaining-time estimates, file counts, and bytes indexed. The completed dashboard shows trip statistics and plan totals; it only lists individual files when the scan finds unreadable or over-limit exceptions. Each run writes into a new `Trips_Run_<timestamp>_<id>` directory to prevent accidental replacement.

An in-progress scan reconnects after refreshing the page, closing and reopening the tab, or restarting the browser, and can be stopped from the scan progress panel. The API process must remain running; stopping its shell command clears the in-memory scan state.

When you select a destination that already contains items, the app asks whether to archive them, move them to the system Trash, or keep them. Archive creates an `Archived_YYYY-MM-DD_HH-mm-ss` folder inside the destination and moves existing top-level items into it. Cleanup indexes file counts and bytes in the background and shows progress. Once archive or clear finishes successfully, the source scan starts automatically. The destination cannot be the source folder, inside it, or an ancestor of it. Before each item is moved, its resolved path is checked against the source; overlapping items are skipped. Cleanup operates on destination entries only and does not modify source footage.

During processing, separate progress bars show set completion, copied bytes/files and transfer speed, and encoded clips/media time and output bytes. Elapsed time and estimated remaining time update while the job runs.

Compilation normalizes each clip to a 16:9 canvas using fit and black padding, then joins normalized H.264/AAC segments into an MP4. 1080p uses an 8 Mbps SDR reference bitrate; 4K uses 40 Mbps. These follow [YouTube's current upload encoding recommendations](https://support.google.com/youtube/answer/1722171) for standard frame-rate SDR footage. Higher frame rates and HDR footage can benefit from different settings; this app currently uses SDR-oriented output.

## API

The FastAPI service exposes interactive docs at `http://127.0.0.1:8000/docs` and health status at `/api/health`. It only binds to loopback by default.

## Self-checks

```sh
backend/.venv/bin/python -m unittest discover -s backend/tests -v
python3 -m compileall -q backend/app backend/tests
cd frontend && npm run build
```

## Safety and limitations

The app does not upload to YouTube or alter source clips. Scan cancellation takes effect during discovery and between video probes; processing cancellation takes effect between file encodes/copies. Compilation re-encodes every segment and can take substantial time and disk space, particularly at 4K. A codec/decode error is recorded against its set and the run continues where safe. Original quality chooses the largest source dimensions in a set up to 4K and avoids upscaling dimensions beyond the chosen canvas. Interlaced footage is not guaranteed to be perfectly deinterlaced; advanced HDR preservation and processing-run resume are outside this first release.

## Project layout

```text
.
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   └── main.py             FastAPI API, scan planner, background jobs, FFmpeg, SQLite
│   ├── tests/
│   │   └── test_core.py         Folder safety, planning, and cleanup checks
│   └── requirements.txt        Python dependencies
├── frontend/
│   ├── src/
│   │   ├── App.tsx             React + TypeScript dashboard and progress UI
│   │   ├── main.tsx            Frontend entry point
│   │   └── styles.css          Dashboard styles
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.ts          Vite dev server and local API proxy
├── start.sh                    Local launcher
├── README.md                   Setup and user guide
├── DEVELOPMENT.md              Developer workflow and local data notes
├── ARCHITECTURE.md             Runtime, data flow, and safety boundaries
└── PRD.md                      Product requirements and acceptance criteria
```
