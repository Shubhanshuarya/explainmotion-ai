# ExplainMotion AI

Turn a typed topic into an editable, narrated, animated explainer video with a quiz, and optionally into an AI-generated presenter video.

You choose a topic, an audience and a length in seconds. The app plans the video like a teacher, writes it scene by scene, adds a voice and captions, and renders an MP4. Every project is saved as plain files in a library, so you can reopen it, edit one sentence and export again.

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Cost and safety controls](#cost-and-safety-controls)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [API](#api)
- [Data and storage](#data-and-storage)
- [Testing](#testing)
- [Limitations](#limitations)
- [Documentation](#documentation)

## What it does

| Area | Capability |
| --- | --- |
| **Plan** | Describe a topic, audience and length in seconds. GPT picks a teaching approach and a presenter, then proposes a short outline of scenes with one idea each. You edit the plan before anything is written. |
| **Scenes** | Each scene is written in one of six teaching layouts: hook, steps, animated demo, equation, comparison and recap. Narration length follows a word budget derived from the requested length, so a 10-second request stays close to 10 seconds. |
| **Voice and captions** | GPT text-to-speech reads each scene. Captions show one sentence at a time, and scene length follows the real audio. |
| **Edit** | Change titles, narration and on-screen text, reorder scenes, switch voices, or regenerate a single scene with a written instruction. |
| **Watch and export** | Preview in the browser and download the explainer as an MP4 (Remotion). GIF export is available when FFmpeg is installed. |
| **Quiz** | Generate 5 to 10 multiple-choice questions from the finished video, each with a short explanation. |
| **AI video (optional)** | Generate a presenter video with Gemini, either as one video for the whole topic or scene by scene. Videos longer than 15 seconds are made as equal parts and joined into one file. |
| **Library** | Every project is saved in its own folder and listed under **My videos**, where you can search, reopen, watch and delete. |

## How it works

```text
Topic + audience + seconds
        |
        v
  Plan (GPT) ----> editable outline
        |
        v
  Scenes (GPT) --> six teaching layouts, word-budgeted to the length
        |
        v
  Voice (GPT TTS) + captions --> timing follows the real audio
        |
        v
  Preview / MP4 (Remotion) ----> quiz (GPT) ----> optional AI video (Gemini)
        |
        v
  results/<id>/  (JSON + media files)
```

**Text, voice and quiz use OpenAI. Only the optional AI video uses Gemini.**

Components:

- **Frontend:** React, TypeScript and Vite. Guided flow: Topic, Plan, Scenes, with tabs for Edit scenes, AI video, Watch and Quiz.
- **Backend:** FastAPI with Pydantic schemas. A LangGraph pipeline coordinates understanding, storyboard, decomposition, animation planning, alignment, validation and delivery.
- **Rendering:** the browser preview and the MP4 export use the same Remotion composition.
- **AI video:** Gemini makes at most 15 seconds per call. A GPT-drawn reference image keeps the presenter consistent across parts. Parts are joined by a built-in pure-Python MP4 merger (no FFmpeg and no re-encoding), and a speech check compares what a clip says with its script.

## Cost and safety controls

- **Nothing paid runs automatically.** Gemini is called only after you click **Generate** and confirm a popup that shows the quality, the number of calls and a rough estimate.
- **Two quality options:** **Cheaper** (360p, for checking the script and character) and **Good quality** (720p, for sharing).
- **Resume without double paying.** Parts already generated for the same prompt and quality are reused. If one part fails, a second click pays only for the missing ones.
- **Character control.** Edit the character description or click **New character image** to redraw the presenter reference. Editing the character text also redraws it automatically.
- **Secrets stay on the server.** API keys live only in `backend/.env` and never reach the frontend.

Price figures shown in the interface are estimates. Check your provider's billing page before quoting costs.

## Requirements

- Python 3.10 or newer
- Node.js 20 or newer and npm
- An **OpenAI API key** for the guided flow (plan, scenes, voice, quiz)
- A **Gemini API key** only if you want AI video
- A Remotion-compatible browser (Chrome or Chromium) for MP4 export
- FFmpeg, only for GIF export

## Quick start

Run the backend and frontend in separate terminals from the repository root.

### Backend

macOS or Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

Windows PowerShell:

```powershell
Set-Location backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Then edit `backend/.env` (see [Configuration](#configuration)). For the full guided flow set at least:

```env
AI_PROVIDER=openai
OPENAI_API_KEY=your-key-here
```

Restart the backend after changing `.env`.

### Frontend

```bash
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints (normally `http://localhost:5173`). The frontend calls `http://localhost:8000` by default. Set `VITE_API_BASE_URL` before starting Vite to use another backend.

### First run

1. Open the app and enter a topic, an audience and a length in seconds.
2. Review the plan and click **Create my scenes**.
3. Use **Edit scenes**, **Watch** and **Quiz**. Use **AI video** only when you want a Gemini video.
4. Find everything again under **My videos**.

> `AI_PROVIDER=demo` starts without any key but only supports the original storyboard endpoints. The guided plan, quiz and AI video flow requires `openai`.

## Configuration

All settings are read from `backend/.env`. `.env.example` lists the core variables. The Gemini and storage variables below can be added to your `.env` as needed.

**AI provider and text**

| Variable | Purpose | Default |
| --- | --- | --- |
| `AI_PROVIDER` | `demo`, `openai` or `openai_compatible` | `demo` |
| `OPENAI_API_KEY` | OpenAI key (backend only) | empty |
| `OPENAI_BASE_URL` | API base URL | `https://api.openai.com/v1` |
| `OPENAI_MODEL` | Text model for plans, scripts and quizzes | `gpt-4o-mini` |
| `OPENAI_TIMEOUT_SECONDS` | Request timeout (1 to 300) | `60` |
| `OPENAI_MAX_RETRIES` | SDK retries (0 to 5) | `2` |

**Voice, images and speech check**

| Variable | Purpose | Default |
| --- | --- | --- |
| `OPENAI_SPEECH_MODEL` | Text-to-speech model | `gpt-4o-mini-tts` |
| `OPENAI_SPEECH_VOICE` | Default voice | `marin` |
| `OPENAI_IMAGE_MODEL` | Image model (illustrations, presenter reference) | `gpt-image-1.5` |
| `OPENAI_IMAGE_QUALITY` | `low`, `medium`, `high` or `auto` | `low` |
| `OPENAI_IMAGE_SIZE` | `1024x1024`, `1536x1024`, `1024x1536` or `auto` | `1024x1024` |
| `OPENAI_TRANSCRIBE_MODEL` | Model for the speech check on AI video | `gpt-4o-mini-transcribe` |

**Gemini AI video (optional)**

| Variable | Purpose | Default |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini key (backend only) | empty |
| `GEMINI_VIDEO_MODEL` | Video model | `gemini-omni-1.2-flash` |
| `GEMINI_API_BASE_URL` | API base URL | `https://generativelanguage.googleapis.com/v1beta` |
| `GEMINI_VIDEO_ASPECT_RATIO` | `16:9` or `9:16` | `16:9` |
| `GEMINI_VIDEO_RESOLUTION` | Resolution for **Good quality** | `720p` |
| `GEMINI_VIDEO_POLL_SECONDS` | Polling interval (1 to 60) | `10` |
| `GEMINI_VIDEO_TIMEOUT_SECONDS` | Per-clip timeout (30 to 1800) | `600` |
| `GEMINI_VIDEO_CONCURRENCY` | Parts generated in parallel (1 to 8) | `3` |

**Storage and server**

| Variable | Purpose | Default |
| --- | --- | --- |
| `RESULTS_DIR` | Library of saved projects | `results` |
| `VIDEO_ASSET_DIR` | Copies of every generated AI video | `generated_videos` |
| `VISUAL_ASSET_DIR` | Generated illustrations | `generated_assets` |
| `NARRATION_ASSET_DIR` | Generated narration audio | `generated_audio` |
| `FRONTEND_ORIGIN` | Origin allowed by CORS | `http://localhost:5173` |
| `ALIGNMENT_PROVIDER` | `estimated` or `whisperx` (WhisperX alignment is not run yet) | `estimated` |

Keep real keys only in the ignored `backend/.env`. Never put them in frontend code or commit them. The legacy `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` names are still accepted.

Error handling: an exhausted quota returns HTTP 402 and a temporary rate limit returns HTTP 429 with a `Retry-After` value.

## Project structure

```text
backend/
  app/
    api/storyboards.py                 HTTP endpoints
    core/config.py                     Environment-backed settings
    providers/                         Demo, OpenAI JSON and speech providers
    schemas/storyboard.py              Pydantic storyboard and animation contracts
    services/
      lesson_generator.py              Outline and scene prompts, word budgets
      lesson_storyboard_generator.py   Storyboard assembly and narration timing
      agent_orchestrator.py            LangGraph pipeline
      narration_audio_generator.py     Scene audio and cache
      quiz.py                          Quiz generation
      full_video.py                    Single whole-topic AI video
      scene_video_service.py           Scene-by-scene AI video
      presenter_image.py               Character reference image
      gemini_video_generator.py        Gemini Interactions API client
      mp4_merge.py                     Pure-Python MP4 joiner
      speech_check.py                  Compares speech with the script
      result_store.py                  File-based library
      export_renderer.py               Remotion MP4 and GIF export
  tests/                               Backend tests
frontend/
  src/
    App.tsx, Home.tsx, TopBar.tsx      App shell and guided flow
    OutlineEditor.tsx, LessonView.tsx  Plan and workspace tabs
    LessonEditor.tsx, ScenePreview.tsx Scene editing and preview
    SceneVideoPanel.tsx                Per-scene AI video
    FullVideoPanel.tsx                 Single-video AI video
    QuizPanel.tsx, Library.tsx         Quiz and My videos
    LessonScene.tsx                    Six teaching layouts
    RemotionStoryboard.tsx             Shared preview/export composition
    remotion/entry.tsx                 Remotion entry for server rendering
  tests/                               Frontend unit tests
docs/                                  Architecture notes, demo script, showcase deck
samples/                               Example input
```

## API

Interactive documentation is available at `http://localhost:8000/docs`. All routes below are under `/api` unless noted.

**Planning and storyboards**

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` (no prefix) | Backend health and active provider |
| `POST` | `/storyboards/outline` | Plan the scenes for a topic |
| `POST` | `/storyboards/generate` | Write the full storyboard |
| `POST` | `/storyboards/validate` | Validate durations, narration and animation bounds |
| `POST` | `/storyboards/timeline` | Build the master animation timeline |
| `POST` | `/scenes/regenerate` | Regenerate one scene |
| `POST` | `/scenes/visual/regenerate` | Regenerate one scene's illustration |
| `GET` | `/narration/voices` | List available voices |
| `POST` | `/scenes/narration/regenerate` | Regenerate one scene's audio |
| `POST` | `/exports/render` | Render MP4, or convert to GIF |
| `POST` | `/quiz/generate` | Write a 5 to 10 question quiz |

**AI video (Gemini, paid, user-initiated)**

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/video/config` | Model, resolutions and whether a key is configured |
| `POST` | `/full-video/script` | GPT writes the single-video script and prompt |
| `PUT` | `/results/{id}/full-script` | Save an edited script |
| `POST` | `/full-video/generate` | Generate the whole-topic video (`quality`: `draft` or `final`) |
| `POST` | `/results/{id}/full-video/presenter-image` | Redraw the character reference (GPT image only) |
| `POST` | `/results/{id}/full-video/merge` | Join existing parts into one file (free) |
| `POST` | `/scenes/script/generate` | GPT writes one scene's video prompt |
| `POST` | `/scenes/video/generate` | Generate one scene's video |
| `POST` | `/results/{id}/scene-videos/merge` | Join all scene videos (free) |

**Library**

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/results` | List saved projects |
| `GET` | `/results/{id}` | Load one project |
| `PUT` | `/results/{id}/storyboard` | Save edits |
| `DELETE` | `/results/{id}` | Delete a project and its files |

**Static files (no `/api` prefix):** `/assets`, `/audio`, `/videos` and `/results` serve generated images, narration, AI videos and library files.

Example request to `/api/storyboards/outline`:

```json
{
  "sourceText": "How an API gateway routes a request",
  "audience": "Beginners",
  "duration": 60
}
```

## Data and storage

There is no database. Each project is a folder under `backend/results/<id>/` containing its request, storyboard, script and quiz as JSON, plus the media generated for it (narration, presenter image, AI video parts and joined videos). Every generated AI video is also copied to `backend/generated_videos/<id>/`. Saved data is repaired at startup if an older file has damaged timing.

Back up or mount these folders on persistent storage if you deploy the backend: `results/`, `generated_videos/`, `generated_assets/` and `generated_audio/`. They are git-ignored.

## Testing

Backend (from `backend/`, with the virtual environment active):

```bash
python -m pytest -q
```

Frontend (from `frontend/`):

```bash
npm test          # unit tests
npm run build     # type-check and production build
```

The suites cover timing and word budgets, the MP4 merger, the Gemini client, quiz generation, the library, narration audio and schema validation. They use fakes, so no paid API is called.

## Limitations

- **Input is text only.** Document, spreadsheet and slide-deck input are not implemented.
- **No accounts or collaboration.** Projects are local files with no sign-in, sharing or teams.
- **Templated visuals.** The explainer uses six teaching layouts with animated elements, not free-form animation. The presenter character appears only in the optional AI video.
- **No background music.**
- **AI video varies.** Gemini can change a face or voice slightly between parts, and may garble on-screen text. Review a cheaper draft before generating a good-quality version.
- **Third-party processing.** Text is sent to OpenAI and, for AI video, to Google. Review your data policy before using confidential material.
- **Speech models.** OpenAI documents the current Speech API text-to-speech models as scheduled to shut down on January 6, 2027. Plan to move the speech adapter (`providers/openai_speech.py`) to a replacement before then.
- **GIF export** needs FFmpeg. MP4 export and AI video joining do not.

## Documentation

- [docs/architecture.md](docs/architecture.md): architecture overview (written for the original storyboard pipeline)
- [docs/demo-script.md](docs/demo-script.md): demo walkthrough
- [docs/ExplainMotion-Showcase.pptx](docs/ExplainMotion-Showcase.pptx): showcase deck

## Contributing

Create a branch, keep changes focused, and run both test suites before opening a pull request. Keep secrets out of commits: `.env` files are git-ignored, and a committed secret must be revoked and rotated, since removing it in a later commit is not enough.
