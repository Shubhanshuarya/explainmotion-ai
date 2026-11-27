import asyncio

from app.providers.demo_provider import DemoProvider
from app.core.storyboard_stages import STORYBOARD_STAGES
from app.schemas.storyboard import Scene


def test_demo_generation_is_deterministic_and_input_aware():
    provider = DemoProvider()
    payment_text = "A customer enters card details at checkout. The payment gateway sends a secure token to the bank. The bank authorizes the transaction and the merchant receives confirmation."
    first = asyncio.run(provider.generate(payment_text, "Customers", 60))
    second = asyncio.run(provider.generate(payment_text, "Customers", 60))

    assert first.model_dump() == second.model_dump()
    assert first.title == "How an online payment works"
    assert tuple(scene.title for scene in first.scenes) == STORYBOARD_STAGES
    assert tuple(scene.order for scene in first.scenes) == (1, 2, 3, 4, 5)
    assert len({(scene.title, scene.visualType, tuple(element.label for element in scene.elements)) for scene in first.scenes}) == len(first.scenes)
    assert all(scene.narration.startswith(f"{scene.title}.") for scene in first.scenes)
    for scene in first.scenes:
        visible_labels = [element.label for element in scene.elements if element.label]
        assert all(label in scene.narration for label in visible_labels)
        assert all(label in scene.visualPrompt for label in visible_labels)
    assert any(
        instruction.type == "path-draw"
        for scene in first.scenes
        for connection in scene.connections
        for instruction in connection.animations
    )
    assert all(
        element.position is not None
        for scene in first.scenes
        for element in scene.elements
    )
    assert all(
        connection.sourceId in {element.id for element in scene.elements}
        and connection.targetId in {element.id for element in scene.elements}
        for scene in first.scenes
        for connection in scene.connections
    )
    assert all(
        any(
            instruction.type == "pulse" and instruction.loop
            for element in scene.elements
            for instruction in element.animations
        )
        for scene in first.scenes
    )
    assert all(
        any(instruction.type == "path-draw" and not instruction.loop for instruction in connection.animations)
        and any(instruction.type == "flow" and instruction.loop for instruction in connection.animations)
        for scene in first.scenes
        for connection in scene.connections
    )
    assert all(
        [element.animations[0].delay for element in scene.elements]
        == sorted(element.animations[0].delay for element in scene.elements)
        for scene in first.scenes
    )


def test_demo_generation_uses_distinct_domain_compositions():
    provider = DemoProvider()
    examples = {
        "payment": "A payment card authorizes an online checkout transaction.",
        "cloud": "Cloud services use a gateway, microservices, and a database.",
        "ai": "Artificial intelligence trains a model and serves an inference result.",
        "process": "A team receives a request. The team reviews the request. The team delivers an outcome.",
    }

    boards = {
        domain: asyncio.run(provider.generate(text, "General audience", 60))
        for domain, text in examples.items()
    }

    assert {board.title for board in boards.values()} == {
        "How an online payment works",
        "How the cloud system works",
        "How artificial intelligence works",
        "How the process works",
    }
    assert all(
        tuple(scene.title for scene in board.scenes) == STORYBOARD_STAGES
        for board in boards.values()
    )
    assert len({tuple(scene.visualType for scene in board.scenes) for board in boards.values()}) == 4
    assert all(
        scene.transition.type in ("fade-in", "slide-in")
        and all(element.animations and element.position is not None for element in scene.elements)
        and any(
            any(animation.type == "pulse" and animation.loop for animation in element.animations)
            for element in scene.elements
        )
        and scene.connections
        for board in boards.values()
        for scene in board.scenes
    )


def test_demo_regeneration_preserves_scene_animation_data():
    provider = DemoProvider()
    board = asyncio.run(
        provider.generate(
            "A customer enters a card at checkout. The bank authorizes the payment.",
            "General audience",
            30,
        )
    )
    original = board.scenes[0]
    regenerated = asyncio.run(
        provider.regenerate("source", original, "visual_only", "Simplify the visual")
    )

    assert regenerated.visualPrompt.startswith("Simplify the visual.")
    assert regenerated.narration == original.narration
    assert regenerated.elements == original.elements
    assert regenerated.transition == original.transition

    narration_only = asyncio.run(
        provider.regenerate("source", original, "narration_only", "Mention an unrelated topic")
    )
    assert all(
        element.label in narration_only.narration
        for element in original.elements
        if element.label
    )
    assert "unrelated topic" not in narration_only.narration
    assert narration_only.connections == original.connections
    assert narration_only.transition == original.transition


def test_demo_narration_uses_explicit_browser_voice_without_generated_audio():
    provider = DemoProvider()
    options = provider.narration_voice_options()
    scene = Scene(
        id="scene-demo",
        order=1,
        title="Demo scene",
        narration="The browser reads this scene.",
        visualPrompt="An editable demo visual.",
    )

    updated = asyncio.run(provider.regenerate_narration(scene, "browser"))

    assert options.defaultVoice == "browser"
    assert [voice.id for voice in options.voices] == ["browser"]
    assert updated.narrationAudio is not None
    assert updated.narrationAudio.generationStatus == "disabled"
    assert updated.narrationAudio.audioAssetUrl is None
