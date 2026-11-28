import asyncio

import pytest

from app.providers.demo_provider import DemoProvider
from app.schemas.storyboard import (
    AnimationSpec,
    NarrationAudio,
    Scene,
    SceneElement,
    ScenePosition,
    Storyboard,
    SubtitleSegment,
    WordTimestamp,
)
from app.services.animation_timeline import (
    PROJECT_FPS,
    build_master_timeline,
    duration_to_frames,
    seconds_to_frames,
    validate_animation_storyboard,
    validate_master_timeline,
)


def _storyboard(*scenes: Scene) -> Storyboard:
    return Storyboard(
        id="timeline-test",
        title="Timeline test",
        description="A frame timing test",
        targetAudience="Testers",
        totalDuration=sum(scene.duration for scene in scenes),
        scenes=list(scenes),
    )


def _scene(scene_id: str, duration: int = 2) -> Scene:
    return Scene(
        id=scene_id,
        order=1,
        title=f"Scene {scene_id}",
        narration="First sentence. Second sentence.",
        visualPrompt="A source-grounded visual.",
        duration=duration,
        subtitles=[
            SubtitleSegment(text="First sentence.", startTime=0, endTime=1),
            SubtitleSegment(text="Second sentence.", startTime=1, endTime=2),
        ],
        narrationAudio=NarrationAudio(
            sceneId=scene_id,
            narrationText="First sentence. Second sentence.",
            voiceId="marin",
            assetId=f"audio-{scene_id}",
            audioAssetUrl=f"/audio/{scene_id}.wav",
            audioDuration=2,
            wordTimestamps=[
                WordTimestamp(word="First", startTime=0, endTime=0.5),
                WordTimestamp(word="sentence.", startTime=0.5, endTime=1),
            ],
            generationStatus="ready",
        ),
    )


def test_seconds_and_durations_convert_to_project_frames():
    assert PROJECT_FPS == 24
    assert seconds_to_frames(0.125) == 3
    assert seconds_to_frames(1) == 24
    assert duration_to_frames(0.101) == 3

    with pytest.raises(ValueError, match="non-negative"):
        seconds_to_frames(-0.1)


def test_master_timeline_has_contiguous_scene_and_narration_frames():
    first = _scene("scene-1", duration=2)
    first.narrationAudio.audioDuration = 3
    first.subtitles[-1].endTime = 3
    second = _scene("scene-2", duration=4)
    timeline = build_master_timeline(_storyboard(first, second))

    assert [(scene.startFrame, scene.endFrame) for scene in timeline.scenes] == [
        (0, 72),
        (72, 168),
    ]
    assert timeline.durationFrames == 168
    assert timeline.duration == 7
    assert timeline.narration[0].kind == "audio"
    assert (timeline.narration[0].startFrame, timeline.narration[0].endFrame) == (0, 72)
    first_sentences = [
        segment for segment in timeline.narration
        if segment.sceneId == "scene-1" and segment.kind == "sentence"
    ]
    assert first_sentences[0].endFrame == first_sentences[1].startFrame
    assert timeline.narration[1].kind == "word"
    assert (timeline.narration[1].startFrame, timeline.narration[1].endFrame) == (0, 12)
    assert validate_master_timeline(_storyboard(first, second)).valid


def test_scene_duration_change_recomputes_master_offsets_without_mutating_local_tracks():
    first = _scene("scene-1", duration=2)
    first.narrationAudio.audioDuration = 3
    first.subtitles[-1].endTime = 3
    second = _scene("scene-2", duration=4)
    storyboard = _storyboard(first, second)
    initial = build_master_timeline(storyboard)
    original_word_timestamps = first.narrationAudio.wordTimestamps.copy()
    original_subtitles = first.subtitles.copy()

    first.duration = 5
    updated = build_master_timeline(storyboard)

    assert updated.scenes[0].endFrame == 120
    assert updated.scenes[1].startFrame == 120
    shifted_word = next(
        segment for segment in updated.narration
        if segment.sceneId == "scene-1" and segment.kind == "word"
    )
    initial_word = next(
        segment for segment in initial.narration
        if segment.sceneId == "scene-1" and segment.kind == "word"
    )
    assert shifted_word.localStartFrame == initial_word.localStartFrame
    assert first.narrationAudio.wordTimestamps == original_word_timestamps
    assert first.subtitles == original_subtitles


def test_timeline_validation_reports_overlapping_narration_segments():
    scene = _scene("scene-1", duration=2)
    scene.subtitles = [
        SubtitleSegment(text="First", startTime=0, endTime=1.2),
        SubtitleSegment(text="Second", startTime=1, endTime=2),
    ]

    report = validate_master_timeline(_storyboard(scene))

    assert not report.valid
    assert any(issue.code == "NARRATION_SEGMENTS_OVERLAP" for issue in report.issues)


def test_animation_specs_are_included_in_the_visual_timeline():
    scene = _scene("scene-1")
    scene.elements = [
        SceneElement(
            id="client",
            type="client",
            label="Client",
            position=ScenePosition(x=20, y=50),
            animationSpec=[
                AnimationSpec(
                    action="move",
                    startFrame=12,
                    durationFrames=24,
                    fromValue=ScenePosition(x=20, y=50),
                    toValue=ScenePosition(x=80, y=50),
                )
            ],
        )
    ]
    timeline = build_master_timeline(_storyboard(scene))
    event = next(event for event in timeline.events if event.targetId == "element:client")

    assert (event.startFrame, event.endFrame) == (12, 36)


def test_animation_timeline_validation_for_demo_storyboard():
    storyboard = asyncio.run(
        DemoProvider().generate(
            "A customer submits a checkout payment. The gateway authorizes the transaction.",
            "General audience",
            60,
        )
    )

    report = validate_animation_storyboard(storyboard)
    timeline = build_master_timeline(storyboard)

    assert report.valid
    assert report.staticSceneCount == 0
    assert timeline.duration >= sum(scene.duration for scene in storyboard.scenes)
    assert timeline.events
    assert timeline.scenes[0].sceneId == storyboard.scenes[0].id
