from pydantic import BaseModel, ConfigDict, Field

from app.schemas.storyboard import Scene, Storyboard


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


class TimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sceneId: str
    targetId: str
    effect: str
    startTime: float
    endTime: float
    loop: bool = False


class MasterTimeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    duration: float
    scenes: list[dict] = Field(default_factory=list)
    events: list[TimelineEvent] = Field(default_factory=list)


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
        if not meaningful:
            static_scenes += 1

        if scene.narrationAudio and scene.narrationAudio.audioDuration > 0:
            if scene.narrationAudio.audioDuration > scene.duration + 1:
                scene_issues.append("Narration exceeds the scene duration")

        ordered_subtitles = sorted(scene.subtitles, key=lambda subtitle: subtitle.startTime)
        for previous, current in zip(ordered_subtitles, ordered_subtitles[1:]):
            if current.startTime < previous.endTime:
                scene_issues.append("Subtitle segments overlap on the master timeline")

        for element in scene.elements:
            if element.position is not None and (
                element.position.x < 0 or element.position.x > 100
                or element.position.y < 0 or element.position.y > 100
            ):
                scene_issues.append(f"Layer position for {element.id} is outside the canvas")
            for instruction in element.animations:
                finish_ms = instruction.delay + instruction.duration
                if finish_ms > scene.duration * 1000:
                    scene_issues.append(
                        f"Animation for {element.id} exceeds the scene timeline"
                    )
                    break
        for layer in scene.foregroundLayers:
            if layer.position is not None and (
                layer.position.x < 0 or layer.position.x > 100
                or layer.position.y < 0 or layer.position.y > 100
            ):
                scene_issues.append(f"Foreground layer {layer.id} is outside the canvas")
        if scene.visualAsset and not scene.visualAsset.assetId:
            scene_issues.append("Visual asset is missing an asset ID")

        for issue in dict.fromkeys(scene_issues):
            issues.append(
                AnimationValidationIssue(
                    sceneId=scene.id,
                    code="TIMELINE_INVALID" if "timeline" in issue.lower() else "SCENE_INVALID",
                    message=issue,
                )
            )

    return AnimationValidationReport(
        valid=not issues,
        staticSceneCount=static_scenes,
        issues=issues,
    )


def build_master_timeline(storyboard: Storyboard) -> MasterTimeline:
    events: list[TimelineEvent] = []
    scene_tracks: list[dict] = []
    elapsed = 0.0

    for scene in storyboard.scenes:
        duration = scene.duration
        if scene.narrationAudio and scene.narrationAudio.audioDuration > duration:
            duration = scene.narrationAudio.audioDuration

        scene_tracks.append({
            "sceneId": scene.id,
            "startTime": elapsed,
            "endTime": elapsed + duration,
            "title": scene.title,
            "narration": scene.narration,
        })

        for element in scene.elements:
            for instruction in element.animations:
                start = elapsed + instruction.delay / 1000
                events.append(TimelineEvent(
                    sceneId=scene.id,
                    targetId=f"element:{element.id}",
                    effect=instruction.type,
                    startTime=start,
                    endTime=start + instruction.duration / 1000,
                    loop=instruction.loop,
                ))

        for connection in scene.connections:
            for instruction in connection.animations:
                start = elapsed + instruction.delay / 1000
                events.append(TimelineEvent(
                    sceneId=scene.id,
                    targetId=f"connection:{connection.id}",
                    effect=instruction.type,
                    startTime=start,
                    endTime=start + instruction.duration / 1000,
                    loop=instruction.loop,
                ))

        elapsed += duration

    return MasterTimeline(duration=elapsed, scenes=scene_tracks, events=events)
