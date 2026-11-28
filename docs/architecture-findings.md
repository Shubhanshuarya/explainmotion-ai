# ExplainMotion AI: Generation Pipeline Findings

## Scope

This document records the baseline findings used to scope the deterministic Remotion implementation. The current renderer architecture is documented in [architecture.md](./architecture.md). The repository also contains unrelated pre-existing uncommitted changes, so the baseline may differ from the committed revision.

## 1. Current architecture

```text
User source text, audience, duration
             |
             v
React editor (App.tsx) -- POST /api/storyboards/generate
             |
             v
FastAPI -- provider factory
             |
             +-- DemoProvider
             |     deterministic, topic/template-based storyboard
             |     SVG diagram layers; browser speech; no generated images/audio
             |
             +-- StoryboardGenerator
                   OpenAI Responses API -> structured storyboard
                   scene composition and SVG layer creation
                   Images API -> one PNG per scene
                   Speech API -> WAV narration per scene
             |
             v
Storyboard JSON: ordered Scene objects, assets, narration, animation instructions
             |
       +-----+----------------+
       v                      v
React SceneRenderer      Remotion Player preview
(GSAP/WAAPI, live)        (separate, simplified)
       |
       +-- browser playback/audio controls

Export: POST /api/exports/render -> Python FFmpeg renderer -> MP4 -> optional GIF
```

### Pipeline walkthrough

1. **User input:** [App.tsx](../frontend/src/App.tsx) collects source text, audience, and duration, then calls [api.ts](../frontend/src/api.ts).
2. **API and provider selection:** [storyboards.py](../backend/app/api/storyboards.py) accepts the request and runs [agent_orchestrator.py](../backend/app/services/agent_orchestrator.py). [provider_factory.py](../backend/app/services/provider_factory.py) selects demo or OpenAI generation. If an OpenAI mode is selected without a configured key, the factory falls back to demo.
3. **LLM and storyboard:** In OpenAI mode, [openai_llm.py](../backend/app/providers/openai_llm.py) requests structured output conforming to the Pydantic schema. [storyboard_generator.py](../backend/app/services/storyboard_generator.py) validates sequential scene order, composes scenes, and requests image and narration generation concurrently.
4. **Scene and image assets:** [storyboard.py](../backend/app/schemas/storyboard.py) models scenes as structured objects. [visual_composer.py](../backend/app/services/visual_composer.py) selects layouts and positions elements; [scene_decomposition.py](../backend/app/services/scene_decomposition.py) creates SVG layer assets. [visual_asset_generator.py](../backend/app/services/visual_asset_generator.py) generates and caches one PNG illustration per scene.
5. **Audio:** [narration_audio_generator.py](../backend/app/services/narration_audio_generator.py) creates and caches WAV narration, measures its duration, and stores word/subtitle timings. Demo mode instead uses browser speech.
6. **Animation and timing:** Animation instructions, camera settings, subtitles, and audio metadata are part of the scene schema. [animation_timeline.py](../backend/app/services/animation_timeline.py) validates scenes and can assemble animation events into a master timeline.
7. **Preview:** [SceneRenderer.tsx](../frontend/src/SceneRenderer.tsx) is the live React renderer. [animationEngine.ts](../frontend/src/animationEngine.ts) applies browser animations; GSAP is used for some continuous motion. [RemotionStoryboard.tsx](../frontend/src/RemotionStoryboard.tsx) provides a separate, simplified frame-based preview.
8. **Export:** The frontend submits the storyboard to the export endpoint. [export_renderer.py](../backend/app/services/export_renderer.py) uses FFmpeg to produce MP4 and optionally converts it to GIF.

## 2. Existing architecture and dependencies

- **Frontend:** React, TypeScript, and Vite; `@remotion/player` and `remotion` for the secondary preview; GSAP and browser animation APIs for live motion.
- **Backend:** FastAPI and Pydantic; LangGraph for orchestration; the OpenAI SDK for LLM, image, and speech services.
- **Export:** External FFmpeg executable required for MP4/GIF.
- **Optional alignment dependency:** WhisperX is referenced in configuration, but the inspected code does not invoke it to align generated speech.
- **Storage:** Generated PNG and WAV assets are stored in configured backend directories and served as static files. There is no project database; the frontend holds edits and playback state in the browser session.

## 3. Findings

### Scene representation

Scenes are independent objects, not just flattened images. A scene can hold elements, connections, foreground layers, annotations, camera instructions, subtitles, narration, and animation instructions.

The OpenAI image path also attaches one flattened PNG illustration per scene. SVG decomposition creates simple label/layer assets; it does not extract genuinely independent objects from the generated illustration.

### Motion and keyframes

The schema supports timed animation instructions, easing, delays, loops, camera effects, and target IDs. The live preview applies a subset of these instructions through browser animation APIs and GSAP.

This is not a general frame-by-frame keyframe/pose system, and the available motion types are not rendered consistently by every renderer. The timeline UI displays instruction delays and durations as keyframe-like blocks, but these are animation intervals rather than a full keyframe editor.

### Audio timestamps

Generated WAV duration is measured. Word and subtitle timestamps are estimated proportionally from text and total duration, not aligned to actual spoken word boundaries. The `whisperx` option currently changes the reported alignment status when the package is installed; this code does not invoke WhisperX to align the audio.

The schema has scene-level `audioStart` and `audioEnd` fields, but the inspected generation path does not reliably derive storyboard-wide offsets from them. The master timeline builds scene and animation event times, but it does not establish a complete audio-track schedule.

### Preview and export

Preview and export do not use the same renderer:

- The live preview uses React/GSAP/WAAPI and renders structured diagram elements and connections.
- The Remotion preview is separate and simpler; it shows cards, camera scale, subtitles, and a basic character overlay.
- MP4/GIF export uses a Python/FFmpeg path.

### Cause of static slideshow behavior

The export renderer loops the scene PNG as a still frame for the scene duration. It does not render the structured diagram labels, connectors, foreground layers, and animation instructions as the live preview does. It adds limited camera/transition filters; some object-motion paths create `drawbox` overlays rather than animating the actual scene objects. GIF output is converted from this MP4 and inherits the same limitation.

The export path also does not mix declared music and sound-effect assets as those assets. Its sound-layer path uses a generated sine input instead.

## 4. Reusable components

- Scene schema and provider interface.
- Demo/OpenAI provider boundary.
- Visual composition and scene layout helpers.
- Image/audio asset caching and static serving.
- Narration playback and scene-clock synchronization in the browser.
- Live preview animation scheduling and cleanup.
- FFmpeg export endpoint and MP4-to-GIF conversion.

## 5. Recommended incremental changes

1. **Clarify the timing contract.** Specify which values are scene-relative and which are storyboard-relative for animation, subtitles, and audio. Derive offsets from measured audio durations, and report provider alignment only when an aligner actually ran.
2. **Add export-parity tests.** Cover a scene with visible elements, connectors, a foreground layer, camera motion, and narration so the slideshow limitation and future regressions are measurable.
3. **Incrementally improve export rendering.** Render structured scene content and supported motion instead of relying only on a still PNG. Keep the existing image-based output as an explicit fallback for unsupported scenes or assets.
4. **Choose a canonical frame-based scene contract.** Bring the live and Remotion previews into parity before considering Remotion as a shared preview/export renderer. It is not currently a drop-in replacement.
5. **Treat image decomposition as a separate capability.** If users need independently movable parts of generated illustrations, implement real segmentation or layered asset generation; current SVG label cards do not provide it.
6. **Preserve current behavior during migration.** Retain existing schema fields and API behavior while adding timing validation and renderer parity in small, testable steps.

## 6. Risks and dependencies

- **Renderer parity:** The preview is TypeScript/browser-based and export is Python/FFmpeg. Sharing scene JSON alone does not guarantee matching output.
- **External services and tools:** OpenAI generation depends on credentials, provider availability, and supported model/API settings. MP4/GIF export requires FFmpeg. WhisperX is optional and is not currently performing alignment.
- **Schema changes:** Timing changes affect backend Pydantic models, frontend TypeScript types, editors, playback, and export. Keep the two contracts synchronized.
- **Asset availability:** Export reads assets from configured backend directories. Missing images can result in a colored fallback frame; deployments need persistent/configured asset storage.
- **Documentation accuracy:** The architecture documentation describes animation planning and audio alignment as pipeline stages, but the corresponding orchestrator nodes are currently mostly markers, and the inspected alignment implementation estimates timing.
