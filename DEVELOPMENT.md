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

## Data and logs

The SQLite database is at `~/.trips-video-manager/trips.db`. FFmpeg stderr is included in actionable per-file/set errors. API request validation errors are returned as readable HTTP details.

## Current quality preset

H.264 High Profile, AAC stereo at 48 kHz, MP4 fast-start, 16:9 black-padded canvas. SDR references use 8 Mbps at 1080p and 40 Mbps at 2160p. The current policy normalizes to the highest source FPS, bounded between 24 and 60 fps.
