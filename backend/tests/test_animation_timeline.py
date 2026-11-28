from app.providers.demo_provider import DemoProvider
from app.services.animation_timeline import (
    build_master_timeline,
    validate_animation_storyboard,
)
import asyncio


def test_animation_timeline_validation_and_master_timeline():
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
    assert timeline.scenes[0]["sceneId"] == storyboard.scenes[0].id
