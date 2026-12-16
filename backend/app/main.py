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
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import psutil
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

APP_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path.home() / ".trips-video-manager"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "trips.db"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".m2ts", ".wmv", ".webm", ".mpg", ".mpeg", ".3gp", ".flv", ".vob", ".ts", ".ogv"}
CHANNELS = {"main": ("Youtube Main", 20 * 60), "backup": ("Youtube Backup", 540 * 60)}
pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="trip-worker")
jobs: dict[str, dict[str, Any]] = {}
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
    workflow: Literal["curate", "compile", "both_workflows"] = "curate"
    quality: Literal["4k", "1080p", "original"] = "1080p"
    files: list[dict[str, Any]]
    plan: list[dict[str, Any]]


class SettingsRequest(BaseModel):
    source: str = ""
    destination: str = ""
    workflow: Literal["curate", "compile", "both_workflows"] = "curate"
    target: Literal["main", "backup", "both"] = "main"
    quality: Literal["4k", "1080p", "original"] = "1080p"
    openAfter: bool = False


def safe_directory(path: str, label: str) -> Path:
    p = Path(path).expanduser().resolve()
    if not p.exists() or not p.is_dir():
        raise HTTPException(400, f"{label} folder is not available: {p}")
    if not os.access(p, os.R_OK | os.X_OK):
        raise HTTPException(403, f"{label} folder cannot be read")
    return p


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


def scan_folder(source: str, destination: str) -> dict[str, Any]:
    src, dst = safe_directory(source, "Source"), safe_directory(destination, "Destination")
    if src == dst or src in dst.parents:
        raise HTTPException(400, "Destination cannot be the source folder or inside it")
    clips, warnings = [], []
    candidates = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted([d for d in dirs if not (Path(root) / d).is_symlink()], key=str.casefold)
        for name in files:
            path = Path(root) / name
            if path.suffix.lower() in VIDEO_EXTENSIONS:
                candidates.append(path)
    for path in candidates:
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
            clips.append({"id": str(uuid.uuid5(uuid.NAMESPACE_URL, str(path))), "path": str(path), "name": path.name, "relativePath": str(path.relative_to(src)), "size": stat.st_size, "modifiedTime": stat.st_mtime_ns, "timestamp": ts, "timestampSource": source_name, **meta, "warning": None})
        except Exception as exc:
            warnings.append({"path": str(path), "name": path.name, "message": str(exc)})
    clips.sort(key=lambda c: (c["timestamp"], c["name"].casefold(), c["path"].casefold()))
    totals = 0
    for root, _, files in os.walk(src):
        for name in files:
            try: totals += (Path(root) / name).stat().st_size
            except OSError: pass
    return {"source": str(src), "destination": str(dst), "clips": clips, "warnings": warnings, "sourceSize": totals, "freeSpace": shutil.disk_usage(dst).free, "scannedAt": time.time()}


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
            plans.append({"channel": channel, "channelFolder": label, "setNumber": index, "setName": f"Video_Set_{index}_{minutes}_minutes", "duration": seconds, "limit": limit, "overLimit": seconds > limit, "clips": [c["id"] for c in group], "fileNames": [c["name"] for c in group]})
    return plans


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
    for i, clip in enumerate(clips):
        if cancelled.is_set(): raise InterruptedError("Cancelled")
        temp = temp_dir / f"segment_{i:05d}.mp4"
        vfilter = f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,fps={fps},setsar=1,format=yuv420p"
        has_audio = bool(clip.get("audioCodec"))
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", clip["path"]]
        if not has_audio: cmd += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={float(clip['duration']):.3f}"]
        cmd += ["-vf", vfilter, "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", str(int(bitrate[:-1]) * 2) + "M", "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", "-shortest", str(temp)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode: raise RuntimeError(f"Encode failed for {clip['name']}: {(res.stderr or '')[-500:]}")
        normalized.append(temp)
        progress.update({"operation": f"Encoded {i + 1} of {len(clips)} clips", "encoded": progress.get("encoded", 0) + 1})
    concat_file = temp_dir / "concat.txt"
    concat_file.write_text("".join(f"file '{str(p).replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\n" for p in normalized))
    res = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", "-movflags", "+faststart", str(output)], capture_output=True, text=True)
    if res.returncode: raise RuntimeError(f"Could not assemble compiled video: {(res.stderr or '')[-500:]}")


def run_worker(job_id: str, request: dict[str, Any]) -> None:
    cancel = cancel_flags[job_id]
    state = jobs[job_id]
    clips_by_id = {c["id"]: c for c in request["files"]}
    started = datetime.now().astimezone().isoformat()
    state.update({"status": "running", "startedAt": started, "operation": "Preparing output", "progress": {"completed": 0, "copied": 0, "encoded": 0, "failed": 0, "total": len(request["plan"])}})
    outputs, errors = [], []
    run_root = Path(request["destination"]).expanduser().resolve() / f"Trips_Run_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{job_id[:6]}"
    try:
        for set_plan in request["plan"]:
            if cancel.is_set(): break
            target = run_root / set_plan["channelFolder"] / set_plan["setName"]
            target.mkdir(parents=True, exist_ok=False)
            group = [clips_by_id[x] for x in set_plan["clips"] if x in clips_by_id]
            if request["workflow"] in ("curate", "both_workflows"):
                for clip in group:
                    if cancel.is_set(): break
                    try:
                        name = make_destination_name(clip)
                        dest = unique_path(target / name)
                        shutil.copy2(clip["path"], dest)
                        outputs.append(str(dest)); state["progress"]["copied"] += 1
                    except Exception as exc:
                        errors.append({"file": clip["name"], "error": str(exc)}); state["progress"]["failed"] += 1
                    state["operation"] = f"Copied {clip['name']}"
            if cancel.is_set(): break
            if request["workflow"] in ("compile", "both_workflows"):
                try:
                    output = unique_path(target / f"{set_plan['setName']}.mp4")
                    temp_dir = target / ".encoding"; temp_dir.mkdir()
                    ffmpeg_compile(group, output, request["quality"], temp_dir, cancel, state["progress"])
                    shutil.rmtree(temp_dir, ignore_errors=True)
                    outputs.append(str(output))
                except InterruptedError:
                    break
                except Exception as exc:
                    errors.append({"set": set_plan["setName"], "error": str(exc)}); state["progress"]["failed"] += 1
            state["progress"]["completed"] += 1
            state["operation"] = f"Completed {set_plan['channelFolder']} / {set_plan['setName']}"
        status = "cancelled" if cancel.is_set() else "partial" if errors else "completed"
        result = {"outputs": outputs, "errors": errors, "runFolder": str(run_root), "settings": {k: request[k] for k in ("source", "destination", "workflow", "target", "quality")}, "plan": request["plan"], "warnings": [f"{p['setName']} exceeds the target duration" for p in request["plan"] if p["overLimit"]]}
        state.update({"status": status, "finishedAt": datetime.now().astimezone().isoformat(), "result": result, "operation": status.title()})
        with db() as conn:
            conn.execute("INSERT INTO runs(id,started_at,finished_at,status,settings,result) VALUES(?,?,?,?,?,?)", (job_id, started, state["finishedAt"], status, json.dumps(result["settings"]), json.dumps(result)))
    except Exception as exc:
        state.update({"status": "failed", "error": str(exc), "finishedAt": datetime.now().astimezone().isoformat(), "operation": "Run failed"})
        with db() as conn:
            conn.execute("INSERT OR REPLACE INTO runs(id,started_at,finished_at,status,settings,result) VALUES(?,?,?,?,?,?)", (job_id, started, state["finishedAt"], "failed", json.dumps({k: request.get(k) for k in ("source", "destination", "workflow", "target", "quality")}), json.dumps({"error": str(exc), "outputs": outputs, "errors": errors})))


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
            return {"path": result.stdout.strip().rstrip("/")}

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


@app.post("/api/jobs")
def start_job(req: RunRequest):
    scan_result = scan_folder(req.source, req.destination)
    current_by_id = {c["id"]: c for c in scan_result["clips"]}
    scanned_by_id = {c["id"]: c for c in req.files}
    if set(current_by_id) != set(scanned_by_id): raise HTTPException(409, "The source files changed since the scan. Rescan before starting.")
    for clip_id, current in current_by_id.items():
        old = scanned_by_id[clip_id]
        if current["size"] != old.get("size") or current["modifiedTime"] != old.get("modifiedTime") or abs(current["duration"] - float(old.get("duration", 0))) > .01:
            raise HTTPException(409, "A source file changed since the scan. Rescan before starting.")
    if req.plan != plan_sets(scan_result["clips"], req.target): raise HTTPException(409, "The plan changed since the scan. Rescan before starting.")
    job_id = str(uuid.uuid4())
    request = req.model_dump()
    with job_lock:
        jobs[job_id] = {"id": job_id, "status": "queued", "operation": "Queued", "progress": {"completed": 0, "copied": 0, "encoded": 0, "failed": 0, "total": len(req.plan)}, "logs": []}
        cancel_flags[job_id] = threading.Event()
    pool.submit(run_worker, job_id, request)
    return jobs[job_id]


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in jobs: raise HTTPException(404, "Run not found")
    return jobs[job_id]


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
