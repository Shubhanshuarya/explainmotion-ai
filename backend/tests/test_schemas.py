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


def test_scene_rejects_connections_to_unknown_elements():
    with pytest.raises(ValueError, match="existing element IDs"):
        Scene(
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
