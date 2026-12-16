from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import psutil
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from send2trash import send2trash

DATA_DIR = Path.home() / ".trips-video-manager"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "trips.db"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".m2ts", ".wmv", ".webm", ".mpg", ".mpeg", ".3gp", ".flv", ".vob", ".ts", ".ogv"}
CHANNELS = {"main": ("Youtube Main", 20 * 60), "backup": ("Youtube Backup", 540 * 60)}
pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="trip-worker")
jobs: dict[str, dict[str, Any]] = {}
scan_jobs: dict[str, dict[str, Any]] = {}
cleanup_jobs: dict[str, dict[str, Any]] = {}
cancel_flags: dict[str, threading.Event] = {}
job_lock = threading.RLock()
app = FastAPI(title="Trips Video Manager", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000"], allow_methods=["*"], allow_headers=["*"])


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL, settings TEXT NOT NULL, result TEXT NOT NULL)")
        conn.execute("INSERT OR IGNORE INTO settings(id,value) VALUES(1,?)", (json.dumps({"source": "", "destination": "", "workflow": "curate", "target": "main", "quality": "1080p", "openAfter": False}),))


init_db()


class ScanRequest(BaseModel):
    source: str
    destination: str
    target: Literal["main", "backup", "both"] = "main"


class RunRequest(ScanRequest):
    scanId: str
    workflow: Literal["curate", "compile", "both_workflows"] = "curate"
    quality: Literal["4k", "1080p", "original"] = "1080p"


class DestinationRequest(BaseModel):
    path: str
    source: str = ""


class DestinationCleanupRequest(DestinationRequest):
    mode: Literal["archive", "clear"]


class SettingsRequest(BaseModel):
    source: str = ""
    destination: str = ""
    workflow: Literal["curate", "compile", "both_workflows"] = "curate"
    target: Literal["main", "backup", "both"] = "main"
    quality: Literal["4k", "1080p", "original"] = "1080p"
    openAfter: bool = False


def safe_directory(path: str, label: str) -> Path:
    if not path or not path.strip():
        raise HTTPException(400, f"{label} folder path is required")
    p = Path(path).expanduser().resolve()
    if not p.exists() or not p.is_dir():
        raise HTTPException(400, f"{label} folder is not available: {p}")
    if not os.access(p, os.R_OK | os.X_OK):
        raise HTTPException(403, f"{label} folder cannot be read")
    return p


def inspect_destination(path: str, source: str = "") -> dict[str, Any]:
    dst = safe_directory(path, "Destination")
    src = Path(source).expanduser().resolve() if source.strip() else None
    can_cleanup = bool(src and src.exists() and src.is_dir() and src != dst and src not in dst.parents and dst not in src.parents)
    safety_message = "" if can_cleanup else "Choose a separate source folder before cleaning this destination."
    try:
        with os.scandir(dst) as entries:
            count = sum(1 for _ in entries)
    except OSError as exc:
        raise HTTPException(403, f"Destination cannot be listed: {exc}")
    return {"path": str(dst), "hasContent": count > 0, "entryCount": count, "canCleanup": can_cleanup, "safetyMessage": safety_message}


def ensure_source_separate(source: str, destination: Path) -> Path:
    src = safe_directory(source, "Source")
    dst = safe_directory(str(destination), "Destination")
    if src == dst or src in dst.parents or dst in src.parents:
        raise RuntimeError("Source and destination folders must be separate and not nested")
    return src


def cleanup_worker(job_id: str, request: dict[str, Any]) -> None:
    state = cleanup_jobs[job_id]
    started = time.monotonic()
    try:
        info = inspect_destination(request["path"], request.get("source", ""))
        if not info["hasContent"] or not info["canCleanup"]:
            raise RuntimeError("Destination is empty or overlaps the source folder")
        dst = Path(info["path"])
        with os.scandir(dst) as entries:
            items = sorted([Path(entry.path) for entry in entries], key=lambda p: p.name.casefold())
        sizes: dict[str, int] = {}
        total_bytes = total_files = indexed = 0
        state["status"] = "running"
        state["progress"].update(stage="index", stageLabel="Measuring destination contents", itemsTotal=len(items), itemsDone=0, filesIndexed=0, bytesIndexed=0, bytesTotal=None, percent=None)
        for item in items:
            item_bytes = item_files = 0
            if item.is_symlink():
                try: item_bytes = item.lstat().st_size
                except OSError: pass
            elif item.is_dir():
                for root, dirs, files in os.walk(item, followlinks=False):
                    dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
                    for name in files:
                        f = Path(root) / name
                        try:
                            st = f.lstat(); item_bytes += st.st_size
                            if not f.is_symlink(): item_files += 1
                        except OSError: pass
                        indexed += 1
                        state["progress"].update(currentPath=str(f), filesIndexed=indexed, bytesIndexed=total_bytes + item_bytes, elapsedSeconds=round(time.monotonic()-started, 1))
            else:
                try: item_bytes = item.stat().st_size; item_files = 1
                except OSError: pass
            sizes[str(item)] = item_bytes
            total_bytes += item_bytes; total_files += item_files
            state["progress"].update(filesIndexed=indexed, bytesIndexed=total_bytes, bytesTotal=None)
        state["progress"].update(stage="move", stageLabel="Moving destination contents", filesIndexed=total_files, bytesIndexed=total_bytes, bytesTotal=total_bytes, percent=0, itemsDone=0)
        archive_path = ""
        if request["mode"] == "archive":
            base = dst / f"Archived_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"
            archive = base; suffix = 1
            while archive.exists():
                archive = dst / f"{base.name}_{suffix}"; suffix += 1
            archive.mkdir()
            archive_path = str(archive)
        errors = []; error_count = 0; moved_bytes = 0; completed = 0
        for item in items:
            state["progress"].update(currentPath=str(item))
            try:
                src = ensure_source_separate(request.get("source", ""), dst)
                item_target = item.resolve()
                if item_target == src or src in item_target.parents or item_target in src.parents:
                    raise RuntimeError("Cleanup item points into the source folder; it was skipped")
                if request["mode"] == "archive": shutil.move(str(item), str(Path(archive_path) / item.name))
                else: send2trash(str(item))
                moved_bytes += sizes.get(str(item), 0)
            except Exception as exc:
                error_count += 1
                if len(errors) < 100: errors.append({"path": str(item), "message": str(exc)})
            completed += 1
            state["progress"].update(itemsDone=completed, itemsTotal=len(items), bytesMoved=moved_bytes, percent=round(completed / max(len(items), 1) * 100, 1), elapsedSeconds=round(time.monotonic()-started, 1), currentPath=str(item))
        state["status"] = "partial" if error_count else "completed"
        state["result"] = {"mode": request["mode"], "archivePath": archive_path, "itemsTotal": len(items), "itemsDone": completed, "filesIndexed": total_files, "bytesMoved": moved_bytes, "errorCount": error_count, "errors": errors, "errorsTruncated": error_count > len(errors)}
        state["progress"].update(stage="done", stageLabel="Destination cleanup complete" if not errors else "Cleanup finished with issues", currentPath="", percent=100, elapsedSeconds=round(time.monotonic()-started, 1))
    except Exception as exc:
        state["status"] = "failed"; state["error"] = str(exc)
        state["progress"].update(stage="failed", stageLabel="Destination cleanup failed", elapsedSeconds=round(time.monotonic()-started, 1))


def parse_creation_time(path: Path) -> float:
    st = path.stat()
    return getattr(st, "st_birthtime", st.st_ctime)


def filename_time(name: str) -> float | None:
    patterns = [r"(20\d{2})[-_]?([01]\d)[-_]?([0-3]\d)[ T_-]?([0-2]\d)[-_:]?([0-5]\d)[-_:]?([0-5]\d)", r"(20\d{2})[-_]?([01]\d)[-_]?([0-3]\d)"]
    for pattern in patterns:
        match = re.search(pattern, name)
        if match:
            parts = [int(x) for x in match.groups()]
            try:
                dt = datetime(*(parts + [0, 0, 0])[:6])
                return dt.timestamp()
            except ValueError:
                continue
    return None


def probe(path: Path) -> dict[str, Any]:
    cmd = ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise ValueError((result.stderr.strip() or "FFprobe could not read this file")[-600:])
    data = json.loads(result.stdout)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise ValueError("No readable video stream found")
    fmt = data.get("format", {})
    tags = {**fmt.get("tags", {}), **video.get("tags", {})}
    capture = None
    for key, value in tags.items():
        if key.lower() in {"creation_time", "date", "com.apple.quicktime.creationdate", "media_create_date", "datetimeoriginal"}:
            try:
                capture = datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
                break
            except ValueError:
                pass
    dur = float(video.get("duration") or fmt.get("duration") or 0)
    fps_text = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        a, b = fps_text.split("/"); fps = float(a) / float(b) if float(b) else 0
    except Exception:
        fps = 0
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    return {"duration": dur, "width": int(video.get("width") or 0), "height": int(video.get("height") or 0), "fps": round(fps, 3), "videoCodec": video.get("codec_name", "unknown"), "audioCodec": audio.get("codec_name") if audio else None, "captureTime": capture}


def scan_folder(source: str, destination: str, on_progress=None, cancelled=None) -> dict[str, Any]:
    src, dst = safe_directory(source, "Source"), safe_directory(destination, "Destination")
    if src == dst or src in dst.parents or dst in src.parents:
        raise HTTPException(400, "Source and destination folders must be separate and not nested")
    clips, warnings = [], []
    unreadable_count = 0
    candidates = []
    signature = []
    totals = 0
    discovered = 0
    scan_started = time.monotonic()

    def update(**values):
        if on_progress:
            on_progress({"elapsedSeconds": round(time.monotonic() - scan_started, 1), **values})

    update(stage="discover", stageLabel="Finding files", currentPath=str(src), filesDiscovered=0, scannedBytes=0, totalBytes=0, videoCandidates=0, filesProbed=0, readableVideos=0, unreadableVideos=0, percent=None)
    def walk_error(exc: OSError) -> None:
        raise exc

    for root, dirs, files in os.walk(src, onerror=walk_error):
        if cancelled and cancelled.is_set(): raise ScanCancelled()
        dirs[:] = sorted([d for d in dirs if not (Path(root) / d).is_symlink()], key=str.casefold)
        for name in files:
            if cancelled and cancelled.is_set(): raise ScanCancelled()
            path = Path(root) / name
            discovered += 1
            try:
                stat = path.stat()
                totals += stat.st_size
            except OSError:
                stat = None
            if path.suffix.lower() in VIDEO_EXTENSIONS:
                candidates.append(path)
                if stat:
                    signature.append((str(path.relative_to(src)), stat.st_size, stat.st_mtime_ns))
                else:
                    signature.append((str(path.relative_to(src)), -1, -1))
            if discovered % 16 == 0:
                update(stage="discover", stageLabel="Finding files", currentPath=str(path), filesDiscovered=discovered, scannedBytes=totals, totalBytes=0, videoCandidates=len(candidates), filesProbed=0, readableVideos=0, unreadableVideos=0, percent=None)
        update(stage="discover", stageLabel="Finding files", currentPath=root, filesDiscovered=discovered, scannedBytes=totals, totalBytes=0, videoCandidates=len(candidates), filesProbed=0, readableVideos=0, unreadableVideos=0, percent=None)
    total_video_bytes = 0
    probe_started = time.monotonic()
    update(stage="probe", stageLabel="Checking video files", currentPath="", filesDiscovered=discovered, scannedBytes=totals, totalBytes=totals, videoCandidates=len(candidates), filesProbed=0, readableVideos=0, unreadableVideos=0, percent=100 if not candidates else 0)
    for index, path in enumerate(candidates, 1):
        if cancelled and cancelled.is_set(): raise ScanCancelled()
        try:
            meta = probe(path)
            if meta["duration"] <= 0:
                raise ValueError("Video duration could not be determined")
            if meta["captureTime"]:
                ts, source_name = meta["captureTime"], "Camera metadata"
            else:
                try:
                    ts, source_name = parse_creation_time(path), "File creation time"
                except OSError:
                    if (ft := filename_time(path.name)) is not None:
                        ts, source_name = ft, "Filename"
                    else:
                        ts, source_name = 0.0, "Filename order"
            stat = path.stat()
            total_video_bytes += stat.st_size
            clips.append({"id": str(uuid.uuid5(uuid.NAMESPACE_URL, str(path))), "path": str(path), "name": path.name, "relativePath": str(path.relative_to(src)), "size": stat.st_size, "timestamp": ts, "timestampSource": source_name, **meta, "warning": None})
        except Exception as exc:
            unreadable_count += 1
            if len(warnings) < 100:
                warnings.append({"path": str(path), "name": path.name, "message": str(exc)})
        probe_elapsed = max(.1, time.monotonic() - probe_started)
        probe_rate = index / probe_elapsed
        update(stage="probe", stageLabel="Checking video files", currentPath=str(path), filesDiscovered=discovered, scannedBytes=totals, totalBytes=totals, videoCandidates=len(candidates), filesProbed=index, readableVideos=len(clips), unreadableVideos=unreadable_count, percent=round(index * 100 / len(candidates)) if candidates else 100, etaSeconds=round((len(candidates) - index) / probe_rate) if probe_rate else None)
    clips.sort(key=lambda c: (c["timestamp"], c["name"].casefold(), c["path"].casefold()))
    return {"source": str(src), "destination": str(dst), "clips": clips, "warnings": warnings, "unreadableCount": unreadable_count, "sourceSize": totals, "videoSize": total_video_bytes, "fileCount": discovered, "fileSignature": sorted(signature), "freeSpace": shutil.disk_usage(dst).free, "scannedAt": time.time()}


def plan_sets(files: list[dict[str, Any]], target: str) -> list[dict[str, Any]]:
    modes = ["main", "backup"] if target == "both" else [target]
    plans: list[dict[str, Any]] = []
    for channel in modes:
        label, limit = CHANNELS[channel]
        sets: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []; total = 0.0
        for clip in files:
            duration = float(clip["duration"])
            if current and total + duration > limit:
                sets.append(current); current, total = [], 0.0
            current.append(clip); total += duration
            if duration > limit:
                sets.append(current); current, total = [], 0.0
        if current: sets.append(current)
        for index, group in enumerate(sets, 1):
            seconds = sum(float(c["duration"]) for c in group)
            minutes = int((seconds + 59) // 60)
            plans.append({"channel": channel, "channelFolder": label, "setNumber": index, "setName": f"Video_Set_{index}_{minutes}_minutes", "duration": seconds, "limit": limit, "overLimit": seconds > limit, "clips": [c["id"] for c in group]})
    return plans


def summarize_scan(data: dict[str, Any], plans: list[dict[str, Any]], target: str) -> dict[str, Any]:
    clips = data["clips"]
    total_duration = sum(c["duration"] for c in clips)
    modes = ["main", "backup"] if target == "both" else [target]
    exceptions = []
    exception_count = data.get("unreadableCount", len(data["warnings"]))
    for warning in data["warnings"]:
        if len(exceptions) < 100:
            exceptions.append({"type": "unreadable", **warning})
    for clip in clips:
        channels = [CHANNELS[m][0] for m in modes if clip["duration"] > CHANNELS[m][1]]
        if channels:
            exception_count += 1
            if len(exceptions) < 100:
                exceptions.append({"type": "over_limit", "name": clip["name"], "path": clip["relativePath"], "duration": clip["duration"], "channels": channels, "message": f"This clip exceeds the {', '.join(channels)} set limit and will be placed alone."})
    plan_summary = []
    for mode in modes:
        channel_plans = [p for p in plans if p["channel"] == mode]
        plan_summary.append({"channel": mode, "channelFolder": CHANNELS[mode][0], "setCount": len(channel_plans), "clipAssignments": sum(len(p["clips"]) for p in channel_plans), "plannedDuration": sum(p["duration"] for p in channel_plans), "overLimitSets": sum(bool(p["overLimit"]) for p in channel_plans)})
    codec_counts: dict[str, int] = {}
    resolution_counts: dict[str, int] = {}
    for clip in clips:
        codec_counts[clip["videoCodec"]] = codec_counts.get(clip["videoCodec"], 0) + 1
        resolution = f"{clip['width']}×{clip['height']}"
        resolution_counts[resolution] = resolution_counts.get(resolution, 0) + 1
    return {
        "source": data["source"], "destination": data["destination"], "scannedAt": data["scannedAt"],
        "stats": {"fileCount": data["fileCount"], "videoCandidates": len(clips) + exception_count, "readableVideos": len(clips), "unreadableVideos": exception_count, "sourceBytes": data["sourceSize"], "videoBytes": data["videoSize"], "totalDuration": total_duration, "averageDuration": total_duration / len(clips) if clips else 0, "longestDuration": max((c["duration"] for c in clips), default=0), "averageFps": sum(c["fps"] for c in clips) / len(clips) if clips else 0, "codecCounts": codec_counts, "resolutionCounts": resolution_counts},
        "freeSpace": data["freeSpace"], "planSummary": plan_summary, "exceptionCount": exception_count, "exceptions": exceptions, "exceptionsTruncated": exception_count > len(exceptions),
    }


def current_video_signature(source: str, on_progress=None) -> list[tuple[str, int, int]]:
    src = safe_directory(source, "Source")
    signature = []
    files_seen = 0
    scan_started = time.monotonic()
    def walk_error(exc: OSError) -> None:
        raise exc
    for root, dirs, files in os.walk(src, onerror=walk_error):
        dirs[:] = sorted([d for d in dirs if not (Path(root) / d).is_symlink()], key=str.casefold)
        for name in files:
            files_seen += 1
            path = Path(root) / name
            if path.suffix.lower() in VIDEO_EXTENSIONS:
                try:
                    stat = path.stat()
                    signature.append((str(path.relative_to(src)), stat.st_size, stat.st_mtime_ns))
                except OSError:
                    signature.append((str(path.relative_to(src)), -1, -1))
            if on_progress and files_seen % 16 == 0:
                on_progress({"stage": "verify", "stageLabel": "Verifying source files", "filesDiscovered": files_seen, "currentPath": str(path), "elapsedSeconds": round(time.monotonic() - scan_started, 1), "percent": None})
    return sorted(signature)


class ScanCancelled(Exception):
    pass


def scan_worker(scan_id: str, request: dict[str, Any]) -> None:
    state = scan_jobs[scan_id]
    state.update({"status": "running", "startedMonotonic": time.monotonic()})

    def progress(values: dict[str, Any]) -> None:
        state["progress"] = values

    try:
        data = scan_folder(request["source"], request["destination"], progress, state["cancel"])
        plans = plan_sets(data["clips"], request["target"])
        summary = {**summarize_scan(data, plans, request["target"]), "target": request["target"]}
        state.update({"status": "completed", "result": {**data, "warnings": [], "plans": plans}, "summary": summary, "finishedAt": time.time()})
        state["progress"].update({"stage": "complete", "stageLabel": "Scan complete", "percent": 100, "elapsedSeconds": round(time.monotonic() - state["startedMonotonic"], 1)})
    except ScanCancelled:
        state.update({"status": "cancelled", "finishedAt": time.time()})
    except HTTPException as exc:
        state.update({"status": "failed", "error": exc.detail, "finishedAt": time.time()})
    except Exception as exc:
        state.update({"status": "failed", "error": str(exc), "finishedAt": time.time()})


def unique_path(path: Path) -> Path:
    if not path.exists(): return path
    for n in range(2, 10000):
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
        if not candidate.exists(): return candidate
    raise RuntimeError(f"Could not find a safe filename for {path.name}")


def make_destination_name(clip: dict[str, Any]) -> str:
    stamp = datetime.fromtimestamp(float(clip["timestamp"])).strftime("%Y-%m-%d_%H-%M-%S")
    return f"{stamp}_{Path(clip['name']).stem}{Path(clip['name']).suffix}"


def ffmpeg_compile(clips: list[dict[str, Any]], output: Path, quality: str, temp_dir: Path, cancelled: threading.Event, progress: dict[str, Any]) -> None:
    if quality == "4k": width, height, bitrate = 3840, 2160, "40M"
    elif quality == "1080p": width, height, bitrate = 1920, 1080, "8M"
    else:
        width = min(3840, max(2, max(c["width"] for c in clips)))
        height = int(width * 9 / 16)
        if max(c["height"] for c in clips) < height: height = max(2, max(c["height"] for c in clips))
        width = int(height * 16 / 9)
        bitrate = "40M" if width >= 3000 else "8M" if width >= 1800 else "5M"
    fps = min(60, max(24, round(max((float(c.get("fps", 30)) for c in clips), default=30))))
    normalized = []
    completed_seconds = float(progress.get("encodeVideoSecondsDone", 0))
    completed_bytes = int(progress.get("encodedBytes", 0))
    for i, clip in enumerate(clips):
        if cancelled.is_set(): raise InterruptedError("Cancelled")
        temp = temp_dir / f"segment_{i:05d}.mp4"
        vfilter = f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,fps={fps},setsar=1,format=yuv420p"
        has_audio = bool(clip.get("audioCodec"))
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", clip["path"]]
        if not has_audio: cmd += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={float(clip['duration']):.3f}"]
        cmd += ["-vf", vfilter, "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", str(int(bitrate[:-1]) * 2) + "M", "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", "-shortest", str(temp)]
        with tempfile.TemporaryFile(mode="w+t") as error_log:
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=error_log, text=True, bufsize=1)
            last_seconds = 0.0
            if process.stdout:
                for line in process.stdout:
                    if cancelled.is_set():
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                        raise InterruptedError("Cancelled")
                    key, _, value = line.strip().partition("=")
                    if key == "out_time_us":
                        current_seconds = min(float(clip["duration"]), max(0, int(value) / 1_000_000))
                        last_seconds = max(last_seconds, current_seconds)
                        overall_seconds = completed_seconds + last_seconds
                        elapsed = max(.1, time.monotonic() - float(progress.get("encodeStartedMonotonic", time.monotonic())))
                        speed = overall_seconds / elapsed
                        remaining = max(0, float(progress.get("encodeVideoSecondsTotal", 0)) - overall_seconds)
                        progress.update({"currentFile": clip["name"], "encodeCurrentPercent": round(last_seconds * 100 / max(.1, clip["duration"])), "encodeVideoSecondsDone": overall_seconds, "encodePercent": round(overall_seconds * 100 / max(.1, float(progress.get("encodeVideoSecondsTotal", 0)))), "etaSeconds": round(remaining / speed) if speed > 0 else None, "encodedBytes": completed_bytes + (temp.stat().st_size if temp.exists() else 0)})
            return_code = process.wait()
            error_log.seek(0)
            error_text = error_log.read()
        if return_code: raise RuntimeError(f"Encode failed for {clip['name']}: {(error_text or '')[-500:]}")
        normalized.append(temp)
        completed_bytes += temp.stat().st_size
        completed_seconds += float(clip["duration"])
        progress.update({"operation": f"Encoded {i + 1} of {len(clips)} clips", "currentFile": clip["name"], "encoded": progress.get("encoded", 0) + 1, "encodeClipsCompleted": progress.get("encodeClipsCompleted", 0) + 1, "encodeVideoSecondsDone": completed_seconds, "encodeCurrentPercent": 100, "encodePercent": round(completed_seconds * 100 / max(.1, float(progress.get("encodeVideoSecondsTotal", 0))))})
    concat_file = temp_dir / "concat.txt"
    concat_file.write_text("".join(f"file '{str(p).replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\n" for p in normalized))
    res = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", "-movflags", "+faststart", str(output)], capture_output=True, text=True)
    if res.returncode: raise RuntimeError(f"Could not assemble compiled video: {(res.stderr or '')[-500:]}")


def copy_with_progress(clip: dict[str, Any], destination: Path, cancelled: threading.Event, progress: dict[str, Any], stage_started: float) -> None:
    partial = destination.with_name(destination.name + f".partial-{uuid.uuid4().hex[:8]}")
    copied = 0
    base_bytes = int(progress.get("copyBytes", 0))
    try:
        with open(clip["path"], "rb") as source, open(partial, "xb") as target:
            while True:
                if cancelled.is_set():
                    raise InterruptedError("Cancelled")
                block = source.read(8 * 1024 * 1024)
                if not block:
                    break
                target.write(block)
                copied += len(block)
                total = base_bytes + copied
                elapsed = max(.1, time.monotonic() - stage_started)
                speed = total / elapsed
                remaining = max(0, int(progress.get("copyBytesTotal", 0)) - total)
                progress.update({"currentFile": clip["name"], "currentFileBytes": copied, "currentFileSize": clip["size"], "copyBytes": total, "copyPercent": round(total * 100 / max(1, int(progress.get("copyBytesTotal", 0)))), "copySpeedBytesPerSecond": int(speed), "etaSeconds": round(remaining / speed) if speed > 0 else None})
        shutil.copystat(clip["path"], partial)
        os.replace(partial, destination)
        progress.update({"filesCopied": int(progress.get("filesCopied", 0)) + 1, "currentFileBytes": clip["size"]})
    except Exception:
        try: partial.unlink(missing_ok=True)
        except OSError: pass
        progress.update({"copyBytes": base_bytes, "copyPercent": round(base_bytes * 100 / max(1, int(progress.get("copyBytesTotal", 0)))), "currentFileBytes": 0})
        raise


def run_worker(job_id: str, request: dict[str, Any]) -> None:
    cancel = cancel_flags[job_id]
    state = jobs[job_id]
    clips_by_id = {c["id"]: c for c in request["files"]}
    started = datetime.now().astimezone().isoformat()
    run_started = time.monotonic()
    should_copy = request["workflow"] in ("curate", "both_workflows")
    should_encode = request["workflow"] in ("compile", "both_workflows")
    copy_clips = [clips_by_id[cid] for p in request["plan"] for cid in p["clips"]] if should_copy else []
    encode_clips = [clips_by_id[cid] for p in request["plan"] for cid in p["clips"]] if should_encode else []
    progress = {"stage": "verify", "completed": 0, "setsCompleted": 0, "setsTotal": len(request["plan"]), "filesCopied": 0, "filesToCopy": len(copy_clips), "copyBytes": 0, "copyBytesTotal": sum(c["size"] for c in copy_clips), "copyPercent": 0, "encoded": 0, "encodeClipsCompleted": 0, "encodeClipsTotal": len(encode_clips), "encodeVideoSecondsDone": 0, "encodeVideoSecondsTotal": sum(c["duration"] for c in encode_clips), "encodePercent": 0, "encodeCurrentPercent": 0, "encodedBytes": 0, "failed": 0, "elapsedSeconds": 0, "etaSeconds": None, "currentFile": "", "currentSet": ""}
    state.update({"status": "running", "startedAt": started, "startedMonotonic": run_started, "operation": "Verifying source files", "progress": progress})
    outputs, errors = [], []
    output_count = 0
    error_count = 0

    def remember_output(path: str) -> None:
        nonlocal output_count
        output_count += 1
        if len(outputs) < 100:
            outputs.append(path)

    def remember_error(error: dict[str, Any]) -> None:
        nonlocal error_count
        error_count += 1
        if len(errors) < 100:
            errors.append(error)
    run_root = Path(request["destination"]).expanduser().resolve() / f"Trips_Run_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{job_id[:6]}"
    try:
        state["progress"]["operation"] = "Verifying source files"
        current_signature = current_video_signature(request["source"], lambda values: state["progress"].update(values))
        if current_signature != request["expectedSignature"]:
            raise RuntimeError("Source files changed since the scan. Scan the folder again before starting.")
        state["progress"].update({"stage": "copy" if should_copy else "encode", "percent": 0, "verifyPercent": 100})
        copy_started = time.monotonic()
        encode_started = None
        for set_plan in request["plan"]:
            if cancel.is_set(): break
            target = run_root / set_plan["channelFolder"] / set_plan["setName"]
            target.mkdir(parents=True, exist_ok=False)
            group = [clips_by_id[x] for x in set_plan["clips"] if x in clips_by_id]
            state["progress"]["currentSet"] = f"{set_plan['channelFolder']} · Set {set_plan['setNumber']} of {sum(p['channel'] == set_plan['channel'] for p in request['plan'])}"
            if should_copy:
                state["progress"]["stage"] = "copy"
                for clip in group:
                    if cancel.is_set(): break
                    try:
                        name = make_destination_name(clip)
                        dest = unique_path(target / name)
                        copy_with_progress(clip, dest, cancel, state["progress"], copy_started)
                        remember_output(str(dest))
                    except InterruptedError:
                        break
                    except Exception as exc:
                        remember_error({"file": clip["name"], "error": str(exc)}); state["progress"]["failed"] += 1
                    state["operation"] = f"Copying {clip['name']}"
            if cancel.is_set(): break
            if should_encode:
                state["progress"].update({"stage": "encode", "etaSeconds": None})
                if encode_started is None:
                    encode_started = time.monotonic()
                    state["progress"]["encodeStartedMonotonic"] = encode_started
                output: Path | None = None
                try:
                    output = unique_path(target / f"{set_plan['setName']}.mp4")
                    temp_dir = target / ".encoding"; temp_dir.mkdir()
                    ffmpeg_compile(group, output, request["quality"], temp_dir, cancel, state["progress"])
                    shutil.rmtree(temp_dir, ignore_errors=True)
                    remember_output(str(output))
                except InterruptedError:
                    break
                except Exception as exc:
                    if output is not None:
                        try: output.unlink(missing_ok=True)
                        except OSError: pass
                    remember_error({"set": set_plan["setName"], "error": str(exc)}); state["progress"]["failed"] += 1
                finally:
                    shutil.rmtree(target / ".encoding", ignore_errors=True)
            state["progress"]["completed"] += 1
            state["progress"]["setsCompleted"] += 1
            state["operation"] = f"Completed {set_plan['channelFolder']} / {set_plan['setName']}"
        status = "cancelled" if cancel.is_set() else "partial" if errors else "completed"
        over_limit_count = 0
        over_limit_warnings = []
        for item in request["plan"]:
            if item["overLimit"]:
                over_limit_count += 1
                if len(over_limit_warnings) < 100:
                    over_limit_warnings.append(f"{item['setName']} exceeds the target duration")
        result = {"outputs": outputs, "outputCount": output_count, "outputsTruncated": output_count > len(outputs), "errors": errors, "errorCount": error_count, "errorsTruncated": error_count > len(errors), "runFolder": str(run_root), "settings": {k: request[k] for k in ("source", "destination", "workflow", "target", "quality")}, "planSummary": request["planSummary"], "warnings": over_limit_warnings, "warningCount": over_limit_count, "warningsTruncated": over_limit_count > len(over_limit_warnings)}
        state.update({"status": status, "finishedAt": datetime.now().astimezone().isoformat(), "result": result, "operation": status.title()})
        state["progress"].update({"stage": status, "etaSeconds": 0})
        with db() as conn:
            conn.execute("INSERT INTO runs(id,started_at,finished_at,status,settings,result) VALUES(?,?,?,?,?,?)", (job_id, started, state["finishedAt"], status, json.dumps(result["settings"]), json.dumps(result)))
    except Exception as exc:
        state.update({"status": "failed", "error": str(exc), "finishedAt": datetime.now().astimezone().isoformat(), "operation": "Run failed"})
        with db() as conn:
            conn.execute("INSERT OR REPLACE INTO runs(id,started_at,finished_at,status,settings,result) VALUES(?,?,?,?,?,?)", (job_id, started, state["finishedAt"], "failed", json.dumps({k: request.get(k) for k in ("source", "destination", "workflow", "target", "quality")}), json.dumps({"error": str(exc), "outputs": outputs, "errors": errors})))
    finally:
        state["progress"]["elapsedSeconds"] = round(time.monotonic() - run_started, 1)


@app.get("/api/health")
def health():
    return {"ok": True, "ffmpeg": shutil.which("ffmpeg") is not None, "ffprobe": shutil.which("ffprobe") is not None, "platform": platform.system()}


@app.get("/api/system")
def system_metrics():
    vm = psutil.virtual_memory()
    return {"cpu": psutil.cpu_percent(interval=None), "memoryUsed": vm.used, "memoryTotal": vm.total, "memoryPercent": vm.percent, "time": time.time()}


@app.get("/api/folder-info")
def folder_info(path: str):
    p = Path(path).expanduser().resolve()
    if not p.exists() or not p.is_dir(): raise HTTPException(400, "Folder is unavailable")
    size = 0
    for root, _, files in os.walk(p):
        for n in files:
            try: size += (Path(root) / n).stat().st_size
            except OSError: pass
    return {"path": str(p), "size": size}


@app.get("/api/destination-space")
def destination_space(path: str):
    p = safe_directory(path, "Destination")
    usage = shutil.disk_usage(p)
    return {"path": str(p), "freeSpace": usage.free, "totalSpace": usage.total}


@app.post("/api/destination/inspect")
def destination_inspect(req: DestinationRequest):
    return inspect_destination(req.path, req.source)


@app.post("/api/destination/cleanup")
def start_destination_cleanup(req: DestinationCleanupRequest):
    info = inspect_destination(req.path, req.source)
    if not info["canCleanup"]:
        raise HTTPException(400, info["safetyMessage"])
    if not info["hasContent"]:
        raise HTTPException(400, "Destination is already empty")
    job_id = str(uuid.uuid4())
    cleanup_jobs[job_id] = {"id": job_id, "status": "queued", "request": req.model_dump(), "progress": {"stage": "queued", "stageLabel": "Queued", "itemsTotal": info["entryCount"], "itemsDone": 0, "filesIndexed": 0, "bytesIndexed": 0, "bytesTotal": None, "bytesMoved": 0, "percent": None, "elapsedSeconds": 0}}
    pool.submit(cleanup_worker, job_id, req.model_dump())
    return {"id": job_id, "status": "queued", "progress": cleanup_jobs[job_id]["progress"]}


@app.get("/api/destination/cleanup/{job_id}")
def get_destination_cleanup(job_id: str):
    state = cleanup_jobs.get(job_id)
    if not state: raise HTTPException(404, "Destination cleanup not found")
    return {"id": job_id, "status": state["status"], "progress": state.get("progress", {}), "result": state.get("result"), "error": state.get("error")}


@app.get("/api/pick-folder")
def pick_folder():
    try:
        if platform.system() == "Darwin":
            # Tk's Aqua event loop can hang when initialized from FastAPI's worker
            # thread. Let macOS own the native dialog in its own process instead.
            result = subprocess.run(
                ["/usr/bin/osascript", "-e", 'POSIX path of (choose folder with prompt "Choose a folder")'],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.returncode:
                if "-128" in result.stderr or "User canceled" in result.stderr:
                    return {"path": ""}
                detail = result.stderr.strip() or "macOS could not open the folder picker"
                raise HTTPException(500, detail)
            return {"path": result.stdout.strip().rstrip("/") or "/"}

        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
        folder = filedialog.askdirectory(parent=root, mustexist=True)
        root.destroy()
        return {"path": folder}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(501, f"Native folder picker unavailable: {exc}")


@app.post("/api/scan")
async def scan(req: ScanRequest):
    loop = asyncio.get_running_loop()
    scanned = await loop.run_in_executor(pool, scan_folder, req.source, req.destination)
    scanned["plans"] = plan_sets(scanned["clips"], req.target)
    scanned["target"] = req.target
    return scanned


@app.post("/api/scans")
def start_scan(req: ScanRequest):
    for previous_id, previous in list(scan_jobs.items()):
        if previous.get("status") in {"completed", "failed"}:
            scan_jobs.pop(previous_id, None)
    scan_id = str(uuid.uuid4())
    scan_jobs[scan_id] = {"id": scan_id, "status": "queued", "request": req.model_dump(), "cancel": threading.Event(), "progress": {"stage": "queued", "stageLabel": "Queued", "filesDiscovered": 0, "scannedBytes": 0, "videoCandidates": 0, "filesProbed": 0, "readableVideos": 0, "unreadableVideos": 0, "percent": None, "elapsedSeconds": 0}}
    pool.submit(scan_worker, scan_id, req.model_dump())
    return {"id": scan_id, "status": "queued", "progress": scan_jobs[scan_id]["progress"]}


@app.post("/api/scans/{scan_id}/cancel")
def cancel_scan(scan_id: str):
    state = scan_jobs.get(scan_id)
    if not state: raise HTTPException(404, "Scan not found")
    if state["status"] in {"queued", "running"}:
        state["cancel"].set()
        state["status"] = "cancelling"
    return {"id": scan_id, "status": state["status"]}


@app.get("/api/scans/{scan_id}")
def get_scan(scan_id: str):
    state = scan_jobs.get(scan_id)
    if not state:
        raise HTTPException(404, "Scan not found")
    request = state.get("request", {})
    return {"id": scan_id, "status": state["status"], "source": request.get("source"), "destination": request.get("destination"), "target": request.get("target"), "progress": state.get("progress", {}), "summary": state.get("summary"), "error": state.get("error")}


@app.post("/api/jobs")
def start_job(req: RunRequest):
    scan_state = scan_jobs.get(req.scanId)
    if not scan_state or scan_state.get("status") != "completed":
        raise HTTPException(409, "The scan is not ready. Scan the source folder before starting.")
    scan_result = scan_state["result"]
    if str(Path(req.source).expanduser().resolve()) != scan_result["source"] or str(Path(req.destination).expanduser().resolve()) != scan_result["destination"] or req.target != scan_state["request"]["target"]:
        raise HTTPException(409, "Folder or channel settings changed after the scan. Scan again before starting.")
    scan_summary = scan_state["summary"]
    if scan_summary["stats"]["readableVideos"] == 0:
        raise HTTPException(400, "No readable video files were found in the last scan.")
    job_id = str(uuid.uuid4())
    request = req.model_dump(exclude={"scanId"})
    request["scanId"] = req.scanId
    request["files"] = scan_result["clips"]
    request["plan"] = scan_result["plans"]
    request["planSummary"] = scan_state["summary"]["planSummary"]
    request["expectedSignature"] = scan_result["fileSignature"]
    with job_lock:
        jobs[job_id] = {"id": job_id, "status": "queued", "operation": "Queued", "progress": {"stage": "queued", "setsCompleted": 0, "setsTotal": len(scan_result["plans"]), "filesCopied": 0, "filesToCopy": 0, "copyBytes": 0, "copyBytesTotal": 0, "encodeClipsCompleted": 0, "encodeClipsTotal": 0, "failed": 0, "elapsedSeconds": 0, "etaSeconds": None}, "logs": []}
        cancel_flags[job_id] = threading.Event()
    pool.submit(run_worker, job_id, request)
    return jobs[job_id]


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in jobs: raise HTTPException(404, "Run not found")
    state = jobs[job_id]
    response = {**state, "progress": dict(state["progress"])}
    if state.get("status") in {"queued", "running"} and state.get("startedMonotonic"):
        response["progress"]["elapsedSeconds"] = round(time.monotonic() - state["startedMonotonic"], 1)
    return response


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    if job_id not in jobs: raise HTTPException(404, "Run not found")
    cancel_flags[job_id].set()
    return {"ok": True}


@app.get("/api/history")
def history():
    with db() as conn: rows = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT 100").fetchall()
    return [{"id": r["id"], "startedAt": r["started_at"], "finishedAt": r["finished_at"], "status": r["status"], "settings": json.loads(r["settings"]), "result": json.loads(r["result"])} for r in rows]


@app.get("/api/settings")
def get_settings():
    with db() as conn: row = conn.execute("SELECT value FROM settings WHERE id=1").fetchone()
    return json.loads(row[0])


@app.put("/api/settings")
def save_settings(req: SettingsRequest):
    with db() as conn: conn.execute("UPDATE settings SET value=? WHERE id=1", (req.model_dump_json(),))
    return req.model_dump()


@app.post("/api/open-folder")
def open_folder(payload: dict[str, str]):
    path = Path(payload.get("path", "")).expanduser().resolve()
    if not path.exists(): raise HTTPException(404, "Output folder is no longer available")
    if platform.system() == "Darwin": subprocess.Popen(["open", str(path)])
    elif platform.system() == "Windows": os.startfile(path)  # type: ignore[attr-defined]
    else: subprocess.Popen(["xdg-open", str(path)])
    return {"ok": True}


@app.websocket("/api/stream")
async def stream(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            vm = psutil.virtual_memory()
            with job_lock: snapshot = list(jobs.values())
            await websocket.send_json({"type": "metrics", "cpu": psutil.cpu_percent(interval=None), "memoryUsed": vm.used, "memoryTotal": vm.total, "memoryPercent": vm.percent, "time": time.time(), "jobs": snapshot})
            await asyncio.sleep(1.5)
    except WebSocketDisconnect:
        pass
