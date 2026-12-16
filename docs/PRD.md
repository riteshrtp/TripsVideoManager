# Trips Video Manager — Product Requirements Document

**Status:** Implemented first release; maintained as product specification
**Product type:** Local-first web application  
**Audience:** Codex or a developer implementing the application  
**Date:** 2026-12-17

## 1. Product summary

Trips Video Manager helps organize video footage after a trip. The user chooses a source folder (which may contain nested folders), a destination, a workflow, and one or both YouTube channel targets. The app scans readable video files, orders them by capture time, plans duration-limited sets, and then copies and/or compiles footage according to the selected workflow.

The application is intended to run locally on the user's computer. Its browser interface provides a modern Material UI dashboard with Light and Dark appearance options; a local Python service performs file scanning, metadata extraction, copying, compilation, and system monitoring. Source footage must remain untouched.

## 2. Goals

- Make post-trip video organization repeatable and easy to review.
- Support nested source folders and a broad range of video formats supported by FFmpeg/FFprobe.
- Organize footage into duration-limited sets for YouTube Main and YouTube Backup.
- Offer curation, compilation, or both.
- Let the user preview the plan and monitor a run.
- Show live CPU, memory, folder-size, and destination-drive information.
- Provide coordinated Light and Dark dashboard themes, with Light as the default.
- Keep media processing local unless the user explicitly chooses otherwise in a future version.

## 3. Non-goals

- Uploading or publishing videos to YouTube.
- Editing individual clips or adding titles, music, transitions, or effects.
- Deleting or modifying source footage.
- Guaranteeing support for every codec/container combination; unsupported or unreadable files must be reported.
- Cloud storage, multi-user accounts, or remote job execution in the first release.

## 4. Users and primary workflow

The primary user is a creator who returns from a trip with footage in one folder, possibly organized into nested camera folders, and needs files arranged for one or both channels.

1. Choose the source folder.
2. Choose the destination folder.
3. Select a workflow: Curate, Compile, or Curate + Compile.
4. Select a channel target: YouTube Main, YouTube Backup, or YouTube Main + Backup.
5. Scan and review detected files, metadata, durations, and planned sets.
6. For compile workflows, select output quality: 4K, 1080p, or Original.
7. Start processing and watch progress, logs, and live system/storage metrics.
8. Review a summary of created folders/files and any skipped or failed inputs.

## 5. Functional requirements

### 5.1 Source and destination

- The user can select a source directory and a destination directory using a native folder picker where available, with a path-entry fallback.
- Source scanning is recursive and includes nested subfolders.
- The destination must contain these channel folders:
  - `Youtube Main`
  - `Youtube Backup`
- Create a selected channel folder if it does not exist.
- Create output set folders inside the relevant channel folder.
- Validate that source and destination are accessible and that the destination has sufficient free space for the planned work where an estimate is possible.
- Prevent the destination from being the source itself or a subfolder of the source, to avoid rescanning outputs or accidental recursive copying.
- Also reject a destination that is an ancestor of the source. Source and destination must be separate, non-nested folders for scans and destination cleanup.
- When the selected destination is non-empty, offer Archive, Clear (move to system Trash), or Keep before proceeding. Archive creates `Archived_YYYY-MM-DD_HH-mm-ss` inside the destination and moves its existing top-level items there; Clear moves those items to the system Trash.
- Show cleanup indexing and move progress, including item count, recursively indexed file count, bytes measured/moved, elapsed time, current path, and move percentage. After Archive, Clear, or Keep, wait for the user to press Scan folders; folder selection and cleanup never start scans automatically.
- Source files are read-only from the app's perspective.

### 5.2 Video discovery and metadata

- Discover files recursively and use FFprobe to determine whether each file contains a readable video stream; do not rely solely on filename extensions.
- Attempt to process any format supported by the installed FFmpeg build.
- Display unreadable, corrupt, or unsupported files in a reviewable warning list. Do not silently omit them.
- Extract duration, dimensions, frame rate, video/audio codec, and available capture timestamp metadata.
- Sort clips oldest first by camera capture timestamp (EXIF/container metadata when available).
- Timestamp fallback order: filesystem creation/birth time, then filename-based date/time when recognizable, then deterministic filename ordering. Clearly label which timestamp source was used.
- Keep deterministic ordering for files with equal or missing timestamps.

### 5.3 Workflow choices

Present three clearly explained choices:

1. **Curate files** — copy individual video files into set folders and rename them. Do not compile.
2. **Compile videos** — create one compiled video file per planned set. Do not copy individual source files into output folders.
3. **Curate + compile** — copy and rename individual video files into set folders and also create one compiled video file per set.

For Options 2 and 3, the compiled file belongs in its corresponding set folder. Option 1 contains only the copied individual clips. The app must never move or delete original source files.

### 5.4 Channel targets and set limits

Offer three channel target choices:

- **YouTube Main** — maximum target duration 20 minutes per set.
- **YouTube Backup** — maximum target duration 9 hours (540 minutes) per set.
- **YouTube Main + Backup** — run the planning/output process for both channel folders using each channel's limit.

Planning is performed independently per channel. In combined mode, a clip can therefore appear in both channel outputs (copied/compiled as selected).

- Sort clips oldest first before planning sets.
- Fill each set in that order while keeping its total duration at or below the channel limit when possible.
- Never split an individual source clip.
- If the next clip would exceed the limit, start a new set.
- If a single clip itself exceeds the limit, place it alone in a set and continue with a new set for following clips. Flag it as over-limit; do not truncate it.
- Empty scans produce no sets and a clear message.
- Use measured durations; display the expected total duration for each set.

### 5.5 Naming

Set folder names use the pattern:

`Video_Set_<N>_<TOTAL_MINUTES>`

Example: `Video_Set_1_537_minutes`. Duration is the sum of clip durations, represented in minutes (round up to the next whole minute for naming). The UI should also show precise duration (hours, minutes, seconds).

For copied clips, rename based on the original camera capture date/time where available, preserving a useful original basename and file extension. Recommended pattern:

`YYYY-MM-DD_HH-mm-ss_<original-base-name>.<ext>`

If metadata is unavailable, use the chosen fallback timestamp. If names collide, append a stable numeric suffix without overwriting files. Keep the original filename visible in the plan and run history.

Compiled file naming should identify the set, for example `Video_Set_1_537_minutes.mp4`. The actual container/extension must match the selected encoding output.

### 5.6 Compilation and export quality

- Options 2 and 3 expose export choices:
  - **4K (2160p)** — scale to fit within 3840×2160.
  - **1080p** — scale to fit within 1920×1080.
  - **Original** — preserve each source's resolution where possible; normalize output as required to compile a single file.
- Use a 16:9 output canvas for all three quality choices.
- Preserve the complete source image without stretching. Fit the image inside the 16:9 canvas and add black bars (pillarbox/letterbox) where necessary. Never crop content unless added as a future explicit option.
- Preserve aspect ratio when scaling. Do not upscale Original mode by default.
- Use an MP4 container with broadly compatible H.264 video and AAC audio output by default.
- Provide a quality/bitrate preset aligned with YouTube's current recommended upload guidance; exact codec settings should be confirmed against current YouTube recommendations during implementation.
- Show estimated output size when feasible and explain that actual size varies with content and encoding.
- Compilation may require re-encoding to normalize mixed resolution, frame rate, aspect ratio, codecs, or audio. The app should use a safe, compatible pipeline and report per-file failures.
- If audio is absent in some clips, handle it consistently without failing the entire set.
- If a clip cannot be decoded/encoded, record the failure and continue where safe; the run summary must distinguish complete, partial, and failed sets.

**Original quality meaning:** retain source resolution as far as a single output permits. If a set contains differing resolutions, use the highest source resolution up to the selected output ceiling, without upscaling lower-resolution clips. Keep a consistent output frame size and frame rate within each compiled file.

### 5.7 Dashboard and live monitoring

The dashboard should use a clean, responsive Material UI design and show:

- CPU usage percentage and a live time-series graph.
- RAM usage (used/total and percentage), refreshed periodically.
- Selected source path and recursively calculated total size.
- Selected destination path and available free space on its drive.
- Scan, destination-cleanup, and run state and progress (files scanned, copied, encoded, completed, failed, and bytes moved during cleanup).
- Current operation and elapsed time.
- Warnings for low destination space, over-limit individual clips, and unreadable videos.
- A consistent palette across dashboard panels, forms, status indicators, dialogs, charts, and settings in both themes.

Metrics should refresh periodically (target 1–2 seconds) while the app is open. Folder size scanning can be expensive; calculate asynchronously, show progress or “calculating,” and allow refresh. Destination selection must only inspect immediate children; recursively index destination contents only after the user chooses Archive or Clear. Do not freeze the interface during scans or media jobs.

### 5.8 Preview and confirmation

Before starting a run, show a statistics-first review screen with:

- Aggregate input file/video counts, source and video bytes, total runtime, formats/resolutions, and estimated output size.
- Planned set counts and total duration for each selected channel.
- Output folder pattern.
- Chosen channels, workflow, and compile quality.
- Space estimates and relevant warnings.

Keep individual file/set previews hidden during normal use. Show only exceptions (such as unreadable or over-limit clips) when the scan finds them. Require an explicit start action after summary review. If the plan changes because files changed between scan and execution, ask the user to rescan.

### 5.9 Progress, errors, and run history

- Long-running scans, copies, and encodes execute as background jobs.
- Persist completed scan snapshots locally. Active scans reconnect after browser refresh while the API remains running; processing runs interrupted by an app restart can be resumed after source verification.
- Show stage-level progress and per-file status, including queued, processing, completed, skipped, and failed.
- Provide a readable activity log and actionable error messages.
- Support cancellation with a visible Cancelling state, current file, and estimated wait to the next safe stop when progress data allows. Preserve completed output with the run marked cancelled.
- Record run history locally, including settings, source/destination, timestamps, outputs, warnings, and failures.
- Avoid overwriting existing files. Offer safe behavior: create a unique run subfolder or prompt the user to choose skip/rename/replace. Default to a unique run subfolder.
- Provide a way to open the output location from a completed run.
- Resume interrupted processing runs after verifying the source signature. Reuse completed sets and intact copied files; rebuild any unfinished encoded set. Never resume a user-cancelled run automatically.

### 5.10 Settings

Persist locally:

- Last-used source and destination paths.
- Default workflow, channel target, and export quality.
- Appearance theme: Light or Dark, defaulting to Light.
- Filename and set naming preferences if exposed.
- Monitoring refresh interval.
- Whether to open the output folder after completion.
- Named trip profiles for folders and workflow choices.

Settings should be editable and have sensible defaults. The selected appearance is restored across refreshes and browsers connected to the same host, and may be included in saved trip profiles. Existing settings records without a theme use Light. Do not store credentials because no external service integration is required.
- LAN access may be protected with an optional PIN. Show active browser devices with their detected platform/browser and IP; allow renaming, disconnecting, and reconnecting them.

### 5.11 Existing destination contents

- On destination selection or path change, check only whether the folder has immediate children and count them. Do not recursively enumerate a large destination before the user chooses what to do.
- If the destination is non-empty, present three explicit choices: **Archive existing contents**, **Clear (move to Trash)**, or **Keep existing folder and continue**.
- Archive creates a unique `Archived_YYYY-MM-DD_HH-mm-ss` directory inside the destination and moves every existing top-level item into it. Resolve timestamp collisions with a suffix.
- Clear sends each existing top-level item to the operating system Trash using a recoverable trash operation.
- Before either mutation, validate again that source and destination are separate and not nested. Never move or trash source footage.
- Run recursive indexing and item moves in a background job. Show indeterminate progress while indexing and determinate per-item progress while moving, with file count, bytes indexed/moved, elapsed time, current path, and errors.
- After a fully successful Archive or Clear, report completion and wait for the user to start a scan explicitly. If cleanup has errors, report them and wait for the user to continue manually.

## 6. Recommended architecture

Build a local-first web application:

```
React + TypeScript + Material UI (browser interface)
                    │ HTTP / WebSocket on localhost
                    ▼
             Python FastAPI service
       ┌────────────┼───────────────┐
       │            │               │
  Scan/metadata  Job manager   System metrics
       │            │               │
 FFprobe/FFmpeg  Copy/encode      psutil
       └────────────┼───────────────┘
                    ▼
             Local filesystem
       SQLite run history and settings
```

The backend should bind to localhost by default. Use a job manager with persistent job state; SQLite is appropriate for the single-user first release. WebSocket or server-sent events can stream progress and metrics. Keep processing in worker threads/processes so API requests and the UI remain responsive. FFmpeg subprocesses should be cancellable and their output captured for diagnostics.

## 7. Recommended technology stack

- **Frontend:** React, TypeScript, Material UI, Vite.
- **Backend:** Python 3, FastAPI, Pydantic.
- **Video probing/encoding:** FFprobe and FFmpeg subprocesses.
- **System metrics:** psutil.
- **Local persistence:** SQLite, accessed through SQLAlchemy or a lightweight repository layer.
- **Progress transport:** WebSocket or Server-Sent Events.
- **Packaging:** launchable local web app initially; consider a desktop wrapper/installer after the core workflow is proven.

A pure hosted web app is not recommended for the first release because browser access to arbitrary local folders and reliable long-running FFmpeg jobs are constrained. The Python-powered local web app retains local filesystem access while delivering the requested web-based Material UI.

## 8. Quality and operational requirements

- Protect source footage: no source rename, move, delete, or write operations.
- Keep the UI responsive during scans and jobs.
- Handle paths with spaces, Unicode names, large files, nested directories, and removable drives.
- Detect unavailable source/destination drives and surface clear errors.
- Validate available disk space before copy/encode where estimates are available; monitor space during execution.
- Ensure output naming is deterministic and collision-safe.
- Keep logs useful but avoid exposing unrelated file contents.
- Provide an accessible interface with keyboard navigation, readable contrast, and clear status text.
- Make all destructive behavior impossible by default; replacement/deletion must never happen implicitly.
- Work offline after dependencies are installed.

## 9. Acceptance criteria

1. User can select a nested source directory and destination directory.
2. Missing selected channel folders are created automatically.
3. Recursive scan identifies readable video files using FFprobe and reports unreadable files.
4. Files appear oldest-first using capture metadata and documented fallbacks.
5. Main-only planning creates sets of at most 20 minutes except for a single over-limit clip placed alone.
6. Backup-only planning creates sets of at most 540 minutes except for a single over-limit clip placed alone.
7. Combined target independently creates outputs for both channel limits.
8. Curate mode copies and renames clips into set folders and creates no compiled videos.
9. Compile mode creates one compiled file per set and does not copy source clips as separate outputs.
10. Curate + compile mode creates both copied clips and one compiled file per set.
11. Compiled output uses a 16:9 canvas, preserves the whole image without stretching, and adds black bars as needed.
12. Compile quality can be set to 4K, 1080p, or Original.
13. Dashboard displays live CPU, RAM, source size, destination free space, and job progress.
14. User can preview the plan before execution and see run completion/failure details.
15. Source files remain unchanged throughout every workflow.
16. A non-empty destination prompts for Archive, Clear (to system Trash), or Keep before the source scan proceeds.
17. Archive creates a timestamped child folder and moves all existing destination items into it; cleanup progress reports indexing and movement.
18. Cleanup is blocked when source and destination paths overlap in either direction; the user starts source scanning explicitly after cleanup.
19. The user can choose Light or Dark appearance in Settings; Light is the default, the selection persists, and the interface keeps readable contrast and coordinated colors across dashboard and overlay components.

## 10. Open implementation decisions

These can be finalized during implementation without changing the product intent:

- Exact YouTube codec/bitrate recommendations at implementation time.
- Whether 4K export upscales lower-resolution footage (recommended default: no upscaling unless needed for fixed canvas).
- Exact frame-rate normalization policy for mixed-frame-rate sets.
- Packaging approach for Windows/macOS/Linux, based on target platform.
- Whether to expose a manual output-folder naming template in the first release.

## 11. Terminology

- **Clip:** one source video file.
- **Set:** a group of ordered clips planned against a channel duration limit.
- **Curate:** copy and rename individual clips into set folders.
- **Compile:** encode the clips assigned to a set into one video file.
- **Channel target:** YouTube Main, YouTube Backup, or both.
