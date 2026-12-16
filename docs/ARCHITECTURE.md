# Architecture

## Runtime

The Vite development server serves the responsive React/TypeScript UI on port 5173 on the local network and proxies `/api` requests to a loopback-only FastAPI server on port 8000. FastAPI uses worker threads for recursive scans and long-running processing, so browser requests continue to be served during large jobs. The dashboard bootstrap endpoint restores shared scan and run state for any connected browser. A heartbeat endpoint tracks active browser clients by device label and LAN IP, and the dashboard shows reachable host URLs. A WebSocket metrics endpoint is also exposed for future event-driven UI updates.

## Data flow

1. Selecting a destination triggers a shallow top-level check. If it is non-empty, the UI offers Archive, Clear (move to Trash), or Keep. For cleanup, a background worker recursively measures files and bytes, then archives each top-level item into a timestamped folder or sends it to the operating system Trash. Progress is polled by job ID. Cleanup rechecks that source and destination are separate before mutation.
2. A background source scan recursively indexes files, reports discovery progress, probes candidates using FFprobe, resolves capture ordering, calculates source size and destination free space, and creates per-channel plans. The API returns aggregate statistics and capped exception details rather than sending the full clip catalog to the browser. The completed scan snapshot is stored in SQLite for refreshes and app restarts. A cancel endpoint sets a flag checked during discovery and between probes.
3. The review confirms aggregate statistics, warnings, workflow, channel and quality. Clip and set lists stay hidden during normal use.
4. The job endpoint queues an isolated run directory. A background file signature pass checks that candidate files have not changed since the scan.
5. Curate copies are collision-safe, chunked for live byte and speed progress, and retain file metadata. Compilation normalizes each clip into a temporary H.264/AAC segment while FFmpeg progress reports per-clip status and encoded media time, then stream-copies segments into a compatible MP4.
6. Run summaries, trip profiles, completed scan snapshots, job checkpoints, settings, and access records are persisted in a local SQLite database under the user's home directory. Theme is stored as a host preference and restored during dashboard bootstrap; records created before theme support default to Light.

## Appearance settings

The frontend entry point builds a Material UI theme from the selected Light or Dark mode. The active mode is applied to the document root, where CSS custom properties provide matching page, surface, border, text, accent, success, and chart colors. This keeps both MUI components and custom dashboard elements aligned. The selection is included in the existing settings API and SQLite record, so it is available to browsers connected to the same host. Light is the default for new and older settings records.

## Safety boundaries

- API binds only to `127.0.0.1`; the UI server is available to devices on the same network. Client presence expires after 90 seconds without a heartbeat.
- Source and destination must be separate, non-nested folders. This is enforced for scans, before destination cleanup, and before each cleanup item is moved.
- Destination cleanup is explicit and handles only the destination's immediate children. Archive moves those items into a timestamped child folder; Clear uses the operating system Trash. Each item's resolved path is checked to prevent cleanup from operating on the source or an ancestor of it, including through symlinks.
- App media operations only read source files.
- Each output run receives a new unique directory.
- Output filenames never replace an existing file.
- A changed source scan is rejected before processing.
- Inaccessible directories fail the scan with an error instead of being silently omitted; unreadable-video details are capped while total counts remain accurate.
- Settings are not written until their saved values have loaded, avoiding a first-render race that could replace them with defaults.
- The light/dark preference is validated as part of settings and trip profiles; unsupported values fall back to Light in the UI.
- Failed or cancelled encodes remove temporary segments and incomplete output files.
- Interrupted runs can be resumed after source verification. Completed sets are marked in the run folder, intact copies are reused, and unfinished encodes are rebuilt.
- Optional PINs are hashed before storage and unlocked through expiring browser tokens. Disconnected client IDs are denied by the API.

## Deliberate first-release limits

The native folder picker depends on a local desktop session; path entry remains available if it is not. Active scans and destination cleanup are not resumed after an API restart; completed scan snapshots and processing run checkpoints are durable. Scan cancellation is checked during discovery and between probes; processing cancellation is checked at clip boundaries. A failed compilation is reported as partial without hiding successful copies or other sets. Destination cleanup reports per-item failures and waits for an explicit scan action.

Backend checks live in `backend/tests/` and run with `python -m unittest discover -s backend/tests -v` from the repository root using the project environment. Frontend TypeScript checks and bundling run with `npm run build` from `frontend/`.
