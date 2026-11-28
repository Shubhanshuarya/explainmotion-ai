import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.motion_planner import MotionPlanAction
from app.schemas.storyboard import AnimationInstruction, AnimationSpec, Scene, Storyboard

PROJECT_FPS = 24


class AnimationValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sceneId: str
    code: str
    message: str


class AnimationValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    staticSceneCount: int
    issues: list[AnimationValidationIssue] = Field(default_factory=list)


class TimelineValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    issues: list[AnimationValidationIssue] = Field(default_factory=list)


class TimelineScene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sceneId: str
    title: str
    narration: str
    startFrame: int
    endFrame: int
    durationFrames: int
    startTime: float
    endTime: float
    duration: float


class TimelineSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sceneId: str
    targetId: str
    kind: Literal["audio", "word", "sentence"]
    text: str | None = None
    assetId: str | None = None
    startFrame: int
    endFrame: int
    localStartFrame: int
    localEndFrame: int
    startTime: float
    endTime: float


class TimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sceneId: str
    targetId: str
    effect: str
    startFrame: int
    endFrame: int
    startTime: float
    endTime: float
    loop: bool = False
    dependencies: list[str] = Field(default_factory=list)
    narrationSync: TimelineSegment | None = None


class MasterTimeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fps: int = PROJECT_FPS
    durationFrames: int
    duration: float
    scenes: list[TimelineScene] = Field(default_factory=list)
    narration: list[TimelineSegment] = Field(default_factory=list)
    events: list[TimelineEvent] = Field(default_factory=list)


def seconds_to_frames(seconds: float, fps: int = PROJECT_FPS) -> int:
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Timeline seconds must be a finite non-negative value")
    if fps <= 0:
        raise ValueError("Timeline FPS must be greater than zero")
    return math.floor(seconds * fps + 0.5)


def duration_to_frames(seconds: float, fps: int = PROJECT_FPS) -> int:
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Timeline duration must be a finite non-negative value")
    if fps <= 0:
        raise ValueError("Timeline FPS must be greater than zero")
    return math.ceil(seconds * fps)


def _legacy_instruction_frames(
    instruction: AnimationInstruction,
    fps: int,
) -> tuple[int, int]:
    start = seconds_to_frames(instruction.delay / 1000, fps)
    duration = max(1, seconds_to_frames(instruction.duration / 1000, fps))
    return start, start + duration


def _scene_animation_specs(scene: Scene) -> list[tuple[str, AnimationSpec]]:
    specs: list[tuple[str, AnimationSpec]] = []
    for element in scene.elements:
        specs.extend((f"element:{element.id}", spec) for spec in element.animationSpec)
    for connection in scene.connections:
        specs.extend((f"connection:{connection.id}", spec) for spec in connection.animationSpec)
    return specs


def _scene_duration_frames(scene: Scene, fps: int) -> int:
    duration_frames = duration_to_frames(scene.duration, fps)
    audio = scene.narrationAudio
    if (
        audio
        and audio.generationStatus == "ready"
        and audio.audioAssetUrl
        and audio.audioDuration > 0
    ):
        duration_frames = max(duration_frames, duration_to_frames(audio.audioDuration, fps))

    for _, spec in _scene_animation_specs(scene):
        duration_frames = max(duration_frames, spec.startFrame + spec.durationFrames)

    for element in scene.elements:
        if not element.animationSpec:
            for instruction in element.animations:
                if not instruction.loop:
                    _, end = _legacy_instruction_frames(instruction, fps)
                    duration_frames = max(duration_frames, end)
    for connection in scene.connections:
        if not connection.animationSpec:
            for instruction in connection.animations:
                if not instruction.loop:
                    _, end = _legacy_instruction_frames(instruction, fps)
                    duration_frames = max(duration_frames, end)

    _, transition_end = _legacy_instruction_frames(scene.transition, fps)
    duration_frames = max(duration_frames, transition_end)
    if scene.camera.effect != "none" and scene.camera.endTime is not None:
        duration_frames = max(duration_frames, duration_to_frames(scene.camera.endTime, fps))
    if scene.characterAnimation.endTime is not None:
        duration_frames = max(
            duration_frames,
            duration_to_frames(scene.characterAnimation.endTime, fps),
        )
    for viseme in scene.characterAnimation.visemes:
        duration_frames = max(duration_frames, duration_to_frames(viseme.endTime, fps))
    return max(1, duration_frames)


def _time_interval(
    start_seconds: float,
    end_seconds: float,
    fps: int,
) -> tuple[int, int]:
    start = seconds_to_frames(start_seconds, fps)
    end = seconds_to_frames(end_seconds, fps)
    if end_seconds > start_seconds:
        end = max(start + 1, end)
    return start, end


def _timeline_event(
    *,
    scene_id: str,
    target_id: str,
    effect: str,
    scene_start: int,
    scene_end: int,
    local_start: int,
    local_end: int,
    fps: int,
    loop: bool = False,
    dependencies: list[str] | None = None,
    narration_sync: TimelineSegment | None = None,
) -> TimelineEvent | None:
    if local_start >= scene_end - scene_start:
        return None
    start = scene_start + max(0, local_start)
    end = scene_start + min(scene_end - scene_start, max(local_start + 1, local_end))
    return TimelineEvent(
        sceneId=scene_id,
        targetId=target_id,
        effect=effect,
        startFrame=start,
        endFrame=end,
        startTime=start / fps,
        endTime=end / fps,
        loop=loop,
        dependencies=dependencies or [],
        narrationSync=narration_sync,
    )


def _add_legacy_events(
    events: list[TimelineEvent],
    scene: Scene,
    target_id: str,
    instructions: list[AnimationInstruction],
    scene_start: int,
    scene_end: int,
    fps: int,
) -> None:
    for instruction in instructions:
        start, end = _legacy_instruction_frames(instruction, fps)
        event = _timeline_event(
            scene_id=scene.id,
            target_id=target_id,
            effect=instruction.type,
            scene_start=scene_start,
            scene_end=scene_end,
            local_start=start,
            local_end=end,
            fps=fps,
            loop=instruction.loop,
        )
        if event is not None:
            events.append(event)


def _motion_plan_metadata(
    scene: Scene,
) -> dict[tuple[str, str, int, int], MotionPlanAction]:
    if scene.motionPlan is None:
        return {}
    return {
        (action.elementId, action.action, action.startFrame, action.endFrame): action
        for action in scene.motionPlan.actions
    }


def _add_visual_events(
    events: list[TimelineEvent],
    scene: Scene,
    scene_start: int,
    scene_end: int,
    fps: int,
) -> None:
    plan_actions = _motion_plan_metadata(scene)
    for target_id, spec in _scene_animation_specs(scene):
        element_id = target_id.split(":", 1)[1]
        plan = plan_actions.get((
            element_id,
            spec.action,
            spec.startFrame,
            spec.startFrame + spec.durationFrames,
        ))
        event = _timeline_event(
            scene_id=scene.id,
            target_id=target_id,
            effect=spec.action,
            scene_start=scene_start,
            scene_end=scene_end,
            local_start=spec.startFrame,
            local_end=spec.startFrame + spec.durationFrames,
            fps=fps,
            loop=spec.loop,
            dependencies=list(plan.dependencies) if plan else [],
            narration_sync=None,
        )
        if event is not None:
            if plan and plan.narrationSync:
                local_start, local_end = _time_interval(
                    plan.narrationSync.startFrame / fps,
                    plan.narrationSync.endFrame / fps,
                    fps,
                )
                event.narrationSync = TimelineSegment(
                    sceneId=scene.id,
                    targetId=f"narration:{element_id}",
                    kind="word",
                    text=plan.narrationSync.text,
                    startFrame=scene_start + local_start,
                    endFrame=scene_start + local_end,
                    localStartFrame=local_start,
                    localEndFrame=local_end,
                    startTime=(scene_start + local_start) / fps,
                    endTime=(scene_start + local_end) / fps,
                )
            events.append(event)

    for element in scene.elements:
        if not element.animationSpec:
            _add_legacy_events(
                events, scene, f"element:{element.id}", element.animations,
                scene_start, scene_end, fps,
            )
    for connection in scene.connections:
        if not connection.animationSpec:
            _add_legacy_events(
                events, scene, f"connection:{connection.id}", connection.animations,
                scene_start, scene_end, fps,
            )

    _add_legacy_events(
        events, scene, f"scene:{scene.id}", [scene.transition],
        scene_start, scene_end, fps,
    )

    camera = scene.camera
    if camera.effect != "none" and camera.endTime is not None:
        start, end = _time_interval(camera.startTime, camera.endTime, fps)
        event = _timeline_event(
            scene_id=scene.id,
            target_id=f"camera:{scene.id}",
            effect=camera.effect,
            scene_start=scene_start,
            scene_end=scene_end,
            local_start=start,
            local_end=end,
            fps=fps,
        )
        if event is not None:
            events.append(event)

    character = scene.characterAnimation
    if character.gesture != "none" or character.expression != "neutral" or character.lipSync:
        character_end = character.endTime
        if character_end is None:
            character_end = (scene_end - scene_start) / fps
        start, end = _time_interval(character.startTime, character_end, fps)
        event = _timeline_event(
            scene_id=scene.id,
            target_id=f"character:{scene.id}",
            effect=f"gesture:{character.gesture}",
            scene_start=scene_start,
            scene_end=scene_end,
            local_start=start,
            local_end=end,
            fps=fps,
        )
        if event is not None:
            events.append(event)
    if character.lipSync:
        for index, viseme in enumerate(character.visemes):
            start, end = _time_interval(viseme.startTime, viseme.endTime, fps)
            event = _timeline_event(
                scene_id=scene.id,
                target_id=f"character:{scene.id}:viseme:{index}",
                effect=f"viseme:{viseme.viseme}",
                scene_start=scene_start,
                scene_end=scene_end,
                local_start=start,
                local_end=end,
                fps=fps,
            )
            if event is not None:
                events.append(event)


def build_master_timeline(
    storyboard: Storyboard,
    fps: int = PROJECT_FPS,
) -> MasterTimeline:
    if fps != PROJECT_FPS:
        raise ValueError(f"Master timeline FPS is fixed at {PROJECT_FPS}")
    scene_tracks: list[TimelineScene] = []
    narration: list[TimelineSegment] = []
    events: list[TimelineEvent] = []
    elapsed_frames = 0

    for scene in storyboard.scenes:
        duration_frames = _scene_duration_frames(scene, fps)
        scene_start = elapsed_frames
        scene_end = scene_start + duration_frames
        scene_tracks.append(TimelineScene(
            sceneId=scene.id,
            title=scene.title,
            narration=scene.narration,
            startFrame=scene_start,
            endFrame=scene_end,
            durationFrames=duration_frames,
            startTime=scene_start / fps,
            endTime=scene_end / fps,
            duration=duration_frames / fps,
        ))

        audio = scene.narrationAudio
        if (
            audio
            and audio.generationStatus == "ready"
            and audio.audioAssetUrl
            and audio.audioDuration > 0
        ):
            local_end = duration_to_frames(audio.audioDuration, fps)
            narration.append(TimelineSegment(
                sceneId=scene.id,
                targetId=f"audio:{audio.assetId or scene.id}",
                kind="audio",
                assetId=audio.assetId,
                startFrame=scene_start,
                endFrame=scene_start + local_end,
                localStartFrame=0,
                localEndFrame=local_end,
                startTime=scene_start / fps,
                endTime=(scene_start + local_end) / fps,
            ))

        if audio and audio.generationStatus == "ready" and audio.audioAssetUrl:
            for index, word in enumerate(audio.wordTimestamps):
                local_start, local_end = _time_interval(word.startTime, word.endTime, fps)
                narration.append(TimelineSegment(
                    sceneId=scene.id,
                    targetId=f"word:{scene.id}:{index}",
                    kind="word",
                    text=word.word,
                    startFrame=scene_start + local_start,
                    endFrame=scene_start + local_end,
                    localStartFrame=local_start,
                    localEndFrame=local_end,
                    startTime=(scene_start + local_start) / fps,
                    endTime=(scene_start + local_end) / fps,
                ))

        for index, subtitle in enumerate(scene.subtitles):
            local_start, local_end = _time_interval(subtitle.startTime, subtitle.endTime, fps)
            narration.append(TimelineSegment(
                sceneId=scene.id,
                targetId=f"subtitle:{scene.id}:{index}",
                kind="sentence",
                text=subtitle.text,
                startFrame=scene_start + local_start,
                endFrame=scene_start + local_end,
                localStartFrame=local_start,
                localEndFrame=local_end,
                startTime=(scene_start + local_start) / fps,
                endTime=(scene_start + local_end) / fps,
            ))

        _add_visual_events(events, scene, scene_start, scene_end, fps)
        elapsed_frames = scene_end

    return MasterTimeline(
        fps=fps,
        durationFrames=elapsed_frames,
        duration=elapsed_frames / fps,
        scenes=scene_tracks,
        narration=narration,
        events=events,
    )


def validate_master_timeline(
    storyboard: Storyboard,
    fps: int = PROJECT_FPS,
) -> TimelineValidationReport:
    timeline = build_master_timeline(storyboard, fps)
    issues: list[AnimationValidationIssue] = []
    scene_ranges = {scene.sceneId: scene for scene in timeline.scenes}
    cursor = 0
    for scene in timeline.scenes:
        if scene.startFrame != cursor:
            issues.append(AnimationValidationIssue(
                sceneId=scene.sceneId,
                code="TIMELINE_GAP_OR_OVERLAP",
                message="Scene boundaries must be contiguous and non-overlapping",
            ))
        if scene.endFrame <= scene.startFrame:
            issues.append(AnimationValidationIssue(
                sceneId=scene.sceneId,
                code="TIMELINE_INVALID",
                message="Scene end frame must be after its start frame",
            ))
        cursor = scene.endFrame
    if cursor != timeline.durationFrames:
        issues.append(AnimationValidationIssue(
            sceneId="storyboard",
            code="TIMELINE_INVALID",
            message="Master duration must equal the final scene boundary",
        ))

    for event in timeline.events:
        scene = scene_ranges[event.sceneId]
        if (
            event.startFrame < scene.startFrame
            or event.endFrame > scene.endFrame
            or event.endFrame <= event.startFrame
        ):
            issues.append(AnimationValidationIssue(
                sceneId=event.sceneId,
                code="VISUAL_EVENT_OUT_OF_RANGE",
                message=f"Visual event {event.targetId} falls outside its scene",
            ))

    segments_by_scene_kind: dict[tuple[str, str], list[TimelineSegment]] = {}
    audio_ranges: dict[str, TimelineSegment] = {}
    for segment in timeline.narration:
        scene = scene_ranges[segment.sceneId]
        if (
            segment.startFrame < scene.startFrame
            or segment.endFrame > scene.endFrame
            or segment.endFrame <= segment.startFrame
        ):
            issues.append(AnimationValidationIssue(
                sceneId=segment.sceneId,
                code="NARRATION_OUT_OF_RANGE",
                message=f"Narration segment {segment.targetId} falls outside its scene",
            ))
        if segment.kind == "audio":
            audio_ranges[segment.sceneId] = segment
        else:
            segments_by_scene_kind.setdefault((segment.sceneId, segment.kind), []).append(segment)

    for (scene_id, kind), segments in segments_by_scene_kind.items():
        ordered = sorted(segments, key=lambda segment: segment.localStartFrame)
        for previous, current in zip(ordered, ordered[1:]):
            if current.localStartFrame < previous.localEndFrame:
                issues.append(AnimationValidationIssue(
                    sceneId=scene_id,
                    code="NARRATION_SEGMENTS_OVERLAP",
                    message=f"{kind.capitalize()} narration segments overlap",
                ))
                break
        audio_range = audio_ranges.get(scene_id)
        if audio_range:
            if any(
                segment.startFrame < audio_range.startFrame
                or segment.endFrame > audio_range.endFrame
                for segment in ordered
            ):
                issues.append(AnimationValidationIssue(
                    sceneId=scene_id,
                    code="NARRATION_OUTSIDE_AUDIO",
                    message=f"{kind.capitalize()} timing falls outside the generated audio duration",
                ))

    return TimelineValidationReport(valid=not issues, issues=issues)


def validate_animation_storyboard(storyboard: Storyboard) -> AnimationValidationReport:
    issues: list[AnimationValidationIssue] = []
    static_scenes = 0

    for scene in storyboard.scenes:
        scene_issues: list[str] = []
        if scene.duration < 2:
            scene_issues.append("Scene duration must be at least 2 seconds")

        instructions = [
            instruction
            for element in scene.elements
            for instruction in element.animations
        ]
        instructions.extend(
            instruction
            for connection in scene.connections
            for instruction in connection.animations
        )
        meaningful = [
            instruction
            for instruction in instructions
            if instruction.type not in ("fade-in",)
        ]
        has_frame_animation = any(
            target.animationSpec
            for target in [*scene.elements, *scene.connections]
        )
        if not meaningful and not has_frame_animation:
            static_scenes += 1

        for element in scene.elements:
            if element.position is not None and (
                element.position.x < 0 or element.position.x > 100
                or element.position.y < 0 or element.position.y > 100
            ):
                scene_issues.append(f"Layer position for {element.id} is outside the canvas")
        for layer in scene.foregroundLayers:
            if layer.position is not None and (
                layer.position.x < 0 or layer.position.x > 100
                or layer.position.y < 0 or layer.position.y > 100
            ):
                scene_issues.append(f"Foreground layer {layer.id} is outside the canvas")
        if scene.visualAsset and not scene.visualAsset.assetId:
            scene_issues.append("Visual asset is missing an asset ID")

        for issue in dict.fromkeys(scene_issues):
            issues.append(AnimationValidationIssue(
                sceneId=scene.id,
                code="SCENE_INVALID",
                message=issue,
            ))

    timeline_report = validate_master_timeline(storyboard)
    issues.extend(timeline_report.issues)
    return AnimationValidationReport(
        valid=not issues,
        staticSceneCount=static_scenes,
        issues=issues,
    )
