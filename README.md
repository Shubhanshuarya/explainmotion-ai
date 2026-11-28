# ExplainMotion AI

ExplainMotion turns technical source text into an editable, narrated storyboard with animated scene previews. The repository contains a React/TypeScript frontend and a FastAPI backend. It can run with a deterministic demo provider or an OpenAI-compatible language model.

## Features

- Generate topic-aware storyboards with a scene count driven by source complexity and requested duration. Use understanding, planning, tool selection, evaluation, and delivery as a creation guideline rather than forcing exactly five scenes. Scene details and animations remain grounded in the source.
- Edit scene titles, narration, visual descriptions, and timing; regenerate an individual scene.
- Preview scene-by-scene or play the full storyboard with pause, resume, restart, navigation, and progress.
- Compose source-grounded illustrations with editable diagram labels, annotations, SVG connectors, and independently animated scene elements.
- Select process-flow, architecture, data-flow, timeline, comparison, and sequence-diagram compositions from each scene's visual type.
- Cache scene illustrations by prompt and image settings; regenerate an illustration without regenerating the storyboard.
- Generate and store OpenAI narration audio per scene, select from supported voices, regenerate one scene, preview audio, and control playback, mute, and volume. Browser speech synthesis remains available when generated narration is unavailable.
- Respect the operating system's reduced-motion preference in preview; exports retain the authored animation.
- Maintain a master animation timeline and expose storyboard validation/timeline APIs.
- Plan object-level scene motion from narration, assets, visual style, and relationships using structured LLM output where available; invalid or unavailable plans fall back to deterministic motion.
- Render preview and MP4 from the same deterministic Remotion composition; convert MP4 to GIF with FFmpeg.
- Run a LangGraph agent pipeline for understanding, storyboard, decomposition, animation, alignment, validation, and delivery.
- Use a validated, JSON-only frame animation specification with move, scale, rotate, fade, reveal, draw, pulse, and follow-path actions.
- Edit camera, keyframe, layer, subtitle, character, and sound settings in the storyboard editor.

Demo mode is deterministic, uses SVG-only visuals, and does not call an LLM or image API. Generated image files are stored under the configured backend asset directory and served by FastAPI. Remotion renders MP4 exports using the same frame composition as the preview. Rendering requires Node.js, installed frontend dependencies, and a Remotion-compatible browser; GIF conversion additionally requires FFmpeg. Accounts, collaboration, and persistent projects are not implemented.

## Requirements

- Python 3.10 or newer
- Node.js 20 or newer (LTS recommended) and npm
- Git for Windows/macOS/Linux if you plan to clone or push with Git

## Run locally

Start the backend and frontend in separate terminals from the repository root.

### Backend — Windows PowerShell

```powershell
Set-Location backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### Backend — macOS/Linux

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

The backend reads `backend/.env` from its current working directory. The checked-in `.env.example` uses demo mode, so no API key is needed to get started.

### Frontend

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`). The frontend calls `http://localhost:8000` by default. To use another backend URL, set `VITE_API_BASE_URL` in the frontend environment before starting Vite.

## Configuration

Edit `backend/.env`:

| Variable | Purpose | Default |
| --- | --- | --- |
| `AI_PROVIDER` | `demo`, `openai`, or `openai_compatible` | `demo` |
| `OPENAI_API_KEY` | Backend-only OpenAI API key | Empty |
| `OPENAI_BASE_URL` | OpenAI API base URL | `https://api.openai.com/v1` |
| `OPENAI_MODEL` | Model name sent to the Responses API | `gpt-4o-mini` |
| `OPENAI_TIMEOUT_SECONDS` | Request timeout in seconds | `60` |
| `OPENAI_MAX_RETRIES` | SDK retries for transient and rate-limit errors (`0`-`5`) | `2` |
| `OPENAI_IMAGE_MODEL` | OpenAI image model | `gpt-image-1` |
| `OPENAI_IMAGE_QUALITY` | Image quality (`low`, `medium`, `high`, or `auto`) | `low` |
| `OPENAI_IMAGE_SIZE` | Image dimensions | `1024x1024` |
| `VISUAL_ASSET_DIR` | Persistent backend directory for generated images | `generated_assets` |
| `OPENAI_SPEECH_MODEL` | OpenAI Speech API model | `gpt-4o-mini-tts` |
| `OPENAI_SPEECH_VOICE` | Default narration voice | `marin` |
| `NARRATION_ASSET_DIR` | Persistent backend directory for generated WAV audio and metadata | `generated_audio` |
| `FRONTEND_ORIGIN` | Frontend origin allowed by backend CORS | `http://localhost:5173` |

For real model and image generation, set `AI_PROVIDER=openai`, provide `OPENAI_API_KEY`, and choose models supported by the Responses and Images APIs. Restart the backend after editing `.env` so the process reloads its settings. Image settings are independently configurable. Generated PNGs are content-addressed by scene prompt, image model, quality, and size, so unchanged illustrations are reused. Mount `VISUAL_ASSET_DIR` on persistent storage in deployments. Image failures are reported in each scene's `imageGenerationStatus` and `imageGenerationError`; the SVG composition remains available. The SDK retries transient and rate-limit failures. Exhausted API quota returns HTTP 402; temporary rate limits return HTTP 429 and a `Retry-After` value. Keep credentials only in the ignored backend `.env`; never place them in frontend code or commit them. `AI_PROVIDER=demo` remains the no-cost, SVG-only mode. Legacy `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` variables are still accepted.

OpenAI narration uses the Speech API through a backend `SpeechProvider`; WAV files and their scene/text/voice/duration metadata are stored under `NARRATION_ASSET_DIR` and served from `/audio/`. Identical scene text, voice, and model reuse the cached audio. Explicit regeneration only targets the selected scene. The frontend playback contract depends on audio URLs and metadata, not on the provider API, so the provider can be replaced without changing frontend playback. OpenAI currently documents `gpt-4o-mini-tts` and voices including `marin` and `cedar`; the Speech API TTS models are scheduled for shutdown on January 6, 2027. Plan to migrate the backend provider before that date. See the [OpenAI text-to-speech guide](https://developers.openai.com/api/docs/guides/text-to-speech), [model page](https://developers.openai.com/api/docs/models/gpt-4o-mini-tts), and [deprecations](https://developers.openai.com/api/docs/deprecations). Demo mode provides explicit browser-native narration and does not call OpenAI.

## Architecture and key files

```text
backend/
  app/
    api/storyboards.py              HTTP endpoints
    core/config.py                  Environment-backed settings
    providers/
      base.py                       Provider interface
      demo_provider.py              Deterministic topic-aware generation
      openai_llm.py                 Official OpenAI SDK and Responses API
      speech.py                     Speech provider interface
      openai_speech.py               OpenAI Speech API adapter
    services/
      storyboard_generator.py       Source-grounded generation and regeneration
      narration_audio_generator.py  Scene audio cache, metadata, and storage
      visual_asset_generator.py     Image API, deduplication, and asset storage
      visual_composer.py            Scene-type selection and SVG diagram layout
    schemas/storyboard.py           Pydantic storyboard and animation contracts
    services/provider_factory.py    Explicit provider selection
  tests/                            Schema and demo-provider tests
frontend/
  src/
    App.tsx                         Editor, narration, and playback state
    audioPlayback.ts                Generated audio and scene-clock synchronization
    RemotionStoryboard.tsx          Shared frame-based preview/export composition
    frameAnimationEngine.ts         Validated deterministic frame animation registry
    remotion/entry.tsx              Remotion composition registry for server rendering
    SceneRenderer.tsx               Legacy SVG/HTML renderer and reduced-motion handling
    animationEngine.ts              Legacy WAAPI registry and scene cleanup
    playbackController.ts           Pause/resume/restart state and progress tracking
    api.ts                          Backend requests
    types.ts                        Frontend storyboard types
    narrationTiming.ts              Caption and narration timing helpers
    scene.css                       Scene and playback styling
  tests/
    animationEngine.test.ts         Timeline, motions, packets, and scene cleanup
    playbackController.test.ts      Playback, pause/resume, and progress
docs/
  architecture.md                   Short architecture overview
  demo-script.md                    Demo walkthrough
samples/
  cloud_architecture.txt            Example input
```

Request flow: frontend → FastAPI route → provider factory → demo or LLM provider → Pydantic validation → frontend renderer. The frontend owns edits and playback state for the current browser session; there is no project database.

### Adding or changing features

- **Add a provider:** implement `StoryboardProvider` in `backend/app/providers/base.py` and register it in `backend/app/services/provider_factory.py`.
- **Change storyboard or animation data:** update `backend/app/schemas/storyboard.py`, keep `frontend/src/types.ts` aligned, and update the renderer and tests.
- **Change animation behavior:** storyboard instructions are scheduled in `frontend/src/animationEngine.ts` and rendered in `frontend/src/SceneRenderer.tsx`. Keep effects driven by scene JSON, register cleanup with the scene transition manager, and honor reduced-motion preferences.
- **Change API configuration:** settings are defined in `backend/app/core/config.py`; example local values belong in `backend/.env.example`, never real credentials.

## API

FastAPI's interactive API documentation is available at `http://localhost:8000/docs`.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Backend health and active provider |
| `POST` | `/api/storyboards/generate` | Generate a storyboard from source text |
| `POST` | `/api/scenes/regenerate` | Regenerate one scene and its illustration when visuals change |
| `POST` | `/api/scenes/visual/regenerate` | Regenerate only a scene's illustration |
| `GET` | `/api/narration/voices` | List voices available for the configured speech model |
| `POST` | `/api/scenes/narration/regenerate` | Regenerate audio for one scene and selected voice |
| `POST` | `/api/storyboards/validate` | Validate scene durations, narration, subtitles, and animation bounds |
| `POST` | `/api/storyboards/timeline` | Build the unified master animation timeline |
| `POST` | `/api/exports/render` | Render MP4 with Remotion or convert it to GIF with FFmpeg |
| `GET` | `/assets/{assetId}.png` | Fetch a cached generated illustration |
| `GET` | `/audio/{assetId}.wav` | Fetch generated scene narration |

Generate request:

```json
{
  "sourceText": "Describe the system or process to explain.",
  "audience": "General audience",
  "duration": 60
}
```

Regeneration takes `sourceText`, the complete `storyboard`, a `sceneId`, a `mode` (`visual_only`, `narration_only`, `visual_and_narration`, or `creative_interpretation`), and an `instruction`.

## Tests and build

Run backend tests from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

On macOS/Linux, activate the virtual environment first, then run `python -m pytest -q`.

Build and type-check the frontend from `frontend/`:

```bash
npm run build
```

Run the frontend animation engine and playback unit tests from `frontend/`:

```bash
npm test
```

## Push this project to GitHub

The repository includes a `.gitignore` for local environments, dependencies, build output, and `.env` files. Create an **empty** GitHub repository (do not initialize it with another README), install Git for your operating system, and open a new terminal at this project folder.

In PowerShell, replace the URL with your own GitHub repository URL:

```powershell
git init
git branch -M main
git add .
git status --short
```

Before committing, confirm that `.env`, `.venv`, `node_modules`, and `dist` are not staged. Then:

```powershell
git commit -m "Initial ExplainMotion AI project"
git remote add origin https://github.com/<YOUR-USERNAME>/<YOUR-REPOSITORY>.git
git push -u origin main
```

For later updates:

```powershell
git status
git add .
git commit -m "Describe your change"
git push
```

If `origin` is already configured, check it with `git remote -v`; update it with `git remote set-url origin <REPOSITORY-URL>` if needed. If a secret was ever committed, removing it in a later commit is not enough—revoke/rotate it and clean the Git history before publishing.
