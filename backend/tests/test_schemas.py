from app.schemas.storyboard import AnimationInstruction, GenerateRequest, Scene
import pytest

def test_generate_request_requires_content():
    with pytest.raises(Exception):
        GenerateRequest(sourceText="short")

def test_generate_request_defaults():
    req = GenerateRequest(sourceText="This is a sufficiently long source description for a storyboard.")
    assert req.duration == 90


def test_animation_loop_is_opt_in():
    assert AnimationInstruction(type="fade-in").loop is False
    assert AnimationInstruction(type="pulse", loop=True).loop is True


def test_scene_normalizes_exit_transition_to_visible_entrance():
    scene = Scene(
        id="scene-1",
        order=1,
        title="Payment",
        narration="A payment is authorized.",
        visualPrompt="A payment flow",
        transition={"type": "fade-out", "duration": 1},
    )
    assert scene.transition.type == "fade-in"
    assert scene.transition.duration == 400


def test_scene_drops_connections_to_unknown_elements():
    scene = Scene(
        id="scene-1",
        order=1,
        title="Payment",
        narration="A payment is authorized.",
        visualPrompt="A payment flow",
        elements=[{"id": "customer", "type": "actor", "label": "Customer"}],
        connections=[{
            "id": "connection-1",
            "sourceId": "customer",
            "targetId": "missing",
            "label": "sends payment",
        }],
    )
    assert scene.connections == []


def test_scene_preserves_connections_with_existing_element_ids():
    scene = Scene(
        id="scene-1",
        order=1,
        title="Payment",
        narration="A payment is authorized.",
        visualPrompt="A payment flow",
        elements=[
            {"id": "customer", "type": "actor", "label": "Customer"},
            {"id": "bank", "type": "service", "label": "Bank"},
        ],
        connections=[{
            "id": "connection-1",
            "sourceId": "customer",
            "targetId": "bank",
            "label": "sends payment",
        }],
    )
    assert len(scene.connections) == 1


def test_scene_supports_camera_subtitles_and_visual_layers():
    scene = Scene(
        id="scene-water",
        order=1,
        title="Water evaporates",
        narration="The sun warms the ocean.",
        visualPrompt="Sun and ocean",
        camera={
            "effect": "zoom-in",
            "startTime": 0,
            "endTime": 6,
            "startScale": 1,
            "endScale": 1.15,
        },
        subtitles=[{"text": "The sun warms the ocean.", "startTime": 0, "endTime": 6}],
        foregroundLayers=[{
            "id": "water-vapor",
            "type": "particle",
            "zIndex": 3,
        }],
    )
    assert scene.camera.effect == "zoom-in"
    assert scene.subtitles[0].endTime == 6
    assert scene.foregroundLayers[0].id == "water-vapor"


def test_scene_supports_character_lipsync_and_sound_tracks():
    scene = Scene(
        id="scene-character",
        order=1,
        title="Character explanation",
        narration="The presenter explains the process.",
        visualPrompt="A presenter gestures beside a process diagram",
        characterAnimation={
            "gesture": "point",
            "expression": "focused",
            "lipSync": True,
            "startTime": 0,
            "endTime": 8,
            "visemes": [
                {"viseme": "aa", "startTime": 0, "endTime": 1},
                {"viseme": "rest", "startTime": 1, "endTime": 8},
            ],
        },
        soundEffects=[{
            "id": "effect-1",
            "label": "Soft highlight",
            "startTime": 1,
            "volume": 0.3,
            "duration": 1,
        }],
        musicTrack={
            "id": "music-1",
            "label": "Ambient educational track",
            "startTime": 0,
            "volume": 0.1,
            "loop": True,
        },
    )
    assert scene.characterAnimation.gesture == "point"
    assert scene.characterAnimation.visemes[0].viseme == "aa"
    assert scene.soundEffects[0].label == "Soft highlight"
    assert scene.musicTrack is not None
