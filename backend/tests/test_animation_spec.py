import pytest
from pydantic import ValidationError

from app.schemas.storyboard import AnimationSpec, Scene


def test_animation_spec_accepts_supported_frame_actions():
    animation = AnimationSpec.model_validate({
        "action": "followPath",
        "startFrame": 4,
        "durationFrames": 12,
        "path": [{"x": 10, "y": 20}, {"x": 80, "y": 20}],
    })

    assert animation.action == "followPath"
    assert len(animation.path) == 2


def test_animation_spec_rejects_unknown_or_malformed_actions():
    with pytest.raises(ValidationError):
        AnimationSpec.model_validate({
            "action": "execute",
            "startFrame": 0,
            "durationFrames": 10,
        })
    with pytest.raises(ValidationError):
        AnimationSpec.model_validate({
            "action": "move",
            "startFrame": 0,
            "durationFrames": 10,
            "fromValue": {"x": -1, "y": 20},
            "toValue": {"x": 80, "y": 20},
        })
    with pytest.raises(ValidationError):
        AnimationSpec.model_validate({
            "action": "scale",
            "startFrame": 0,
            "durationFrames": 10,
            "fromValue": 0,
            "toValue": 1,
        })
    with pytest.raises(ValidationError):
        AnimationSpec.model_validate({
            "action": "fade",
            "startFrame": 0,
            "durationFrames": 10,
            "fromValue": 0,
            "toValue": 1,
            "script": "arbitrary code",
        })


def test_scene_rejects_animation_outside_its_frame_range():
    with pytest.raises(ValidationError, match="frame range"):
        Scene(
            id="scene-1",
            order=1,
            title="Bounded animation",
            narration="A server responds to a client.",
            visualPrompt="Client server flow",
            duration=2,
            elements=[{
                "id": "packet",
                "type": "packet",
                "label": "Response",
                "animationSpec": [{
                    "action": "move",
                    "startFrame": 47,
                    "durationFrames": 2,
                    "fromValue": {"x": 80, "y": 50},
                    "toValue": {"x": 20, "y": 50},
                }],
            }],
        )
