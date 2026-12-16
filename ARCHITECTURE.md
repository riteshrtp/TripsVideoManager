# Architecture

## Runtime

The Vite development server serves the React/TypeScript UI on port 5173 and proxies `/api` requests to a loopback-only FastAPI server on port 8000. FastAPI uses worker threads for recursive scans and long-running processing, so browser requests continue to be served during large jobs. The dashboard polls live system metrics and run state. A WebSocket metrics endpoint is also exposed for future event-driven UI updates.

## Data flow

1. The scan endpoint recursively discovers candidate media, probes candidates using FFprobe, resolves capture ordering, calculates source size and destination free space, and returns per-channel plans.
2. The preview reviews clips, warnings, set assignments, workflow, channel and quality.
3. The job endpoint rescans to reject removed or changed input sets, then queues an isolated run directory.
4. Curate copies are collision-safe and retain metadata with `copy2`. Compilation normalizes each clip into a temporary H.264/AAC segment then stream-copies the segments into a compatible MP4.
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
