# Architecture

## Runtime

The Vite development server serves the React/TypeScript UI on port 5173 and proxies `/api` requests to a loopback-only FastAPI server on port 8000. FastAPI uses worker threads for recursive scans and long-running processing, so browser requests continue to be served during large jobs. The dashboard polls live system metrics and run state. A WebSocket metrics endpoint is also exposed for future event-driven UI updates.

## Data flow

1. A background scan task recursively indexes files, reports discovery progress, probes candidates using FFprobe, resolves capture ordering, calculates source size and destination free space, and creates per-channel plans. The API returns aggregate statistics and capped exception details rather than sending the full clip catalog to the browser.
2. The preview confirms aggregate statistics, warnings, workflow, channel and quality. Clip and set lists stay hidden during normal use.
3. The job endpoint queues an isolated run directory. A background file signature pass checks that candidate files have not changed since the scan.
4. Curate copies are collision-safe, chunked for live byte and speed progress, and retain file metadata. Compilation normalizes each clip into a temporary H.264/AAC segment while FFmpeg progress reports per-clip status and encoded media time, then stream-copies segments into a compatible MP4.
5. Run summaries and settings are persisted in a local SQLite database under the user's home directory.

## Safety boundaries

- API binds only to `127.0.0.1`.
- The destination cannot be the source or one of its descendants.
- App media operations only read source files.
- Each output run receives a new unique directory.
- Output filenames never replace an existing file.
- A changed source scan is rejected before processing.

## Deliberate first-release limits

The native folder picker depends on a local desktop session; path entry remains available if it is not. The API currently uses an in-memory queue, while completed history is durable. Cancellation is checked at clip boundaries. A failed compilation is reported as partial without hiding successful copies or other sets.
