# Satisfying AI Clipper

Turn a long video into a few vertical Shorts, using AI that runs on your own computer.

Paste a link, and the app transcribes the video, finds promising moments, scores them with a local vision-language model, and renders up to five of the best as 1080 × 1920 clips. Each clip comes with a score and an explanation of why it was picked.

**Status:** working single-user prototype, developed on macOS. Use it only with footage you own or have permission to use.

## Features

- **Link to Shorts in one step.** Import a video from the dashboard and the whole pipeline runs in the background with live progress.
- **Finds moments by feeling.** The local model reads the whole transcript for funny, tense, surprising, emotional and satisfying moments, and keeps the build-up and the payoff together.
- **Selective by design.** At most five Shorts per video, best first, with overlapping moments removed.
- **Explained picks.** The AI scores hook, humor, storytelling, visual interest, completeness and dialogue, and says why.
- **Simple library.** Search your originals, open one to see its Shorts, then play or download them.
- **Ready for YouTube.** The local model writes a title, description and hashtags for every Short. Edit them, then copy them into the upload form.
- **Resumable.** Interrupted jobs are detected at startup, and finished work is reused.
- **Local AI.** Transcription and scoring run on your machine, with no paid AI API.

## How it works

```mermaid
flowchart LR
    A[Import video] --> B[Transcribe and detect scenes]
    B --> C[Language model reads the transcript for moments]
    C --> D[Shortlist 10 across different feelings]
    D --> E[Vision model checks up to 4 frames each]
    E --> F[Language model scores each moment]
    F --> G[Keep up to 5]
    G --> I[Write titles and descriptions]
    I --> H[Render 9:16 Shorts]
```

The model reads the transcript three minutes at a time and points at the lines where a moment starts, peaks and ends. Code then sets the clip length to 20–50 seconds and removes overlaps, because a small model is better at spotting moments than at timing them. The shortlist takes the best of each feeling in turn.

Running a vision model on every scene is slow, so it only looks at the shortlist. Rule-based candidates (dialogue, emotion words, editing pace, length) fill any free places, which also covers videos with little speech.

In one real run, a 30-minute video with 490 scenes produced 632 candidate moments. The shortlist needed 39 frames instead of all 490 scenes, and the run took about 7 minutes on a MacBook Air. That time excludes download, transcription and scene detection, and 12 of the 39 frames had already been analyzed.

The final ranking blends two scores, one from finding the moment and one from the closer check, and a moment needs 60 out of 100 to pass. If none pass, only the single best moment is rendered. The viral score shown in the app is from the closer check alone, so it can be below 60 for a selected clip. It is an estimate, not a prediction of views.

## Technology

| Area | Tools |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, SQLite |
| Frontend | React 19, TypeScript, Vite |
| Video | FFmpeg, PySceneDetect, OpenCV, yt-dlp |
| Speech | faster-whisper (`small`) |
| Vision and scoring | Ollama running `qwen3.5:4b` |
| Checks | pytest, Ruff, oxlint, TypeScript |

## Setup

You need Python 3.13, Node.js with npm, FFmpeg (including `ffprobe`) and [Ollama](https://ollama.com). From the repository root:

```bash
python3.13 -m venv venv
venv/bin/python -m pip install -r backend/requirements-dev.txt
(cd frontend && npm ci)
ollama pull qwen3.5:4b
```

On macOS, `brew install ffmpeg` installs FFmpeg. The Whisper model (about 480 MB) downloads the first time you transcribe a video. The Ollama model takes about 4 GB.

## Run

Start Ollama, then:

```bash
./start.sh
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Logs are written to `logs/`. To stop both servers:

```bash
./stop.sh
```

<details>
<summary>Run each server in its own terminal</summary>

Backend, from the repository root:

```bash
venv/bin/uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend:

```bash
cd frontend
npm run dev
```

Stop each with Ctrl+C. Ctrl+Z only pauses a server and leaves its port in use, which makes `./start.sh` report "Ports already in use".

</details>

## Make your first Shorts

1. Open **Import**, paste a video link, name it, and confirm you have the rights to use it.
2. Choose **Import and process video**, and keep the servers running until it finishes.
3. Open **Library** and select the video. Its Shorts are listed best first.
4. Play a Short, check its title and description, and download it. The file is named after the title, so YouTube can fill that in for you.

The upload text for every Short is also saved in `media/videos/video_<id>/results/youtube_uploads.json`. To change the writing style, edit [`shorts_metadata.txt`](backend/app/prompts/shorts_metadata.txt).

If processing stops partway, open the video in **Library** and choose **Resume and make Shorts**.

Local files can be uploaded through the API with `POST /api/videos/upload`. With the backend running, see the [API reference](http://127.0.0.1:8000/docs).

## Configuration

Set these as environment variables before starting the backend. `.env` files are not loaded automatically. All settings are in [`backend/app/core/config.py`](backend/app/core/config.py).

| Variable | Default | Purpose |
|---|---|---|
| `PIPELINE_MAX_SHORTS` | `5` | Most Shorts made and shown per video |
| `PIPELINE_MIN_VIRAL_SCORE` | `60` | Ranking score a moment needs to pass |
| `PIPELINE_EVALUATION_LIMIT` | `10` | Moments the AI scores per video |
| `PIPELINE_VISION_FRAMES_PER_CANDIDATE` | `4` | Most frames checked per moment |
| `WHISPER_MODEL` | `small` | Speech model (`tiny`, `base` or `small`) |
| `OLLAMA_MODEL` | `qwen3.5:4b` | Vision and scoring model |
| `OLLAMA_KEEP_ALIVE` | `1m` | How long the model stays in memory when idle |

## Data and privacy

Videos and clips are stored in `media/`, and the database in `backend/data/`. Both are excluded from Git. Importing from a link uses the internet; transcription, analysis and rendering run locally.

## Known limitations

- **Transcript quality limits the picks.** Noisy or overlapping speech is still sometimes misheard, and the AI then scores those moments low.
- **Feelings come from words only.** Tone of voice, laughter and faces are not analyzed, so moments that depend on them can be missed.
- **Scores are not validated** against real audience data.
- **No subtitles or clip trimming** yet.
- **One local user.** There are no accounts, and jobs run inside the web server.

## Roadmap

1. **Better understanding:** more accurate transcripts, and a hand-labeled set of clips to measure whether changes improve the picks.
2. **Deeper emotion detection:** add tone of voice, laughter and facial reactions, and let creators filter by feeling.
3. **Creator tools:** subtitles, trimming, narration and direct publishing to YouTube.
4. **Learning from results:** use a creator's own retention and view data to improve ranking.
5. **Hosted service:** accounts, PostgreSQL, object storage, a job queue with separate GPU workers, monitoring, and rights and abuse controls.

## Project structure

```text
backend/app/
  api/                 HTTP routes
  core/                settings, database, logging
  integrations/        Ollama client
  models/, schemas/    database tables and API types
  prompts/             editable AI prompts
  services/            video, scene, scoring and clip logic
    pipeline/          the 13 processing stages and their runner
backend/tests/
frontend/src/
  api/                 backend requests
  hooks/               library, pipeline and page state
  pages/, components/  Home, Import and Scenes
  library/             Library, Shorts feed and player
```

## Development

```bash
venv/bin/ruff check backend
venv/bin/pytest
(cd frontend && npm run lint && npm run build)
```

Backend tests use a temporary database and stand-ins for the AI and video tools, so they don't need Ollama.
