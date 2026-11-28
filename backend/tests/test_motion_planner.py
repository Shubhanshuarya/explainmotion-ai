import asyncio
import json

import pytest
from pydantic import ValidationError

from app.providers.openai_llm import (
    OpenAIInvalidStructuredOutputError,
    OpenAIResponseError,
)
from app.schemas.motion_planner import (
    FPS,
    MotionPlan,
    MotionPlanAction,
    MotionPlanElement,
    MotionPlannerInput,
    MotionPosition,
)
from app.schemas.storyboard import NarrationAudio, Scene, WordTimestamp
from app.services.motion_planner import MotionPlanner


SCENARIOS = [
    {
        "name": "water cycle",
        "title": "The water cycle",
        "narration": (
            "Sun heats ocean water. Vapor rises and condenses into clouds. "
            "Rain falls back to rivers and oceans."
        ),
        "movingLabels": {"Vapor": (50, 42)},
        "elements": [
            ("sun", "Sun", 15, 25),
            ("ocean", "Ocean water", 25, 75),
            ("vapor", "Vapor", 45, 60),
            ("clouds", "Clouds", 65, 30),
            ("rain", "Rain", 80, 55),
            ("river", "River", 75, 80),
        ],
        "connections": [
            ("heats", "sun", "ocean"),
            ("evaporates", "ocean", "vapor"),
            ("condenses", "vapor", "clouds"),
            ("precipitates", "clouds", "rain"),
            ("collects", "rain", "river"),
        ],
        "expectedAction": "move",
        "expectedLabel": "Vapor",
    },
    {
        "name": "API request lifecycle",
        "title": "API request lifecycle",
        "narration": (
            "The client sends a request packet to the gateway. The gateway "
            "authorizes it before the service reads the database. A response "
            "returns to the client."
        ),
        "movingLabels": {
            "Request packet": (78, 42),
            "Response": (18, 68),
        },
        "elements": [
            ("client", "Client", 12, 50),
            ("request", "Request packet", 25, 42),
            ("gateway", "Gateway", 40, 50),
            ("auth", "Authorization service", 55, 30),
            ("database", "Database", 75, 50),
            ("response", "Response", 80, 68),
        ],
        "connections": [
            ("sends", "client", "gateway"),
            ("authorizes", "gateway", "auth"),
            ("reads", "auth", "database"),
            ("returns", "database", "client"),
        ],
        "expectedAction": "move",
        "expectedLabel": "Request packet",
    },
    {
        "name": "plant growth",
        "title": "Plant growth",
        "narration": (
            "The seed absorbs water and sunlight. A shoot emerges and grows "
            "into a plant."
        ),
        "movingLabels": {"Shoot": (60, 32)},
        "elements": [
            ("seed", "Seed", 45, 72),
            ("water", "Water", 25, 42),
            ("sunlight", "Sunlight", 80, 25),
            ("shoot", "Shoot", 60, 55),
            ("plant", "Plant", 65, 32),
        ],
        "connections": [
            ("absorbs-water", "water", "seed"),
            ("absorbs-light", "sunlight", "seed"),
            ("sprouts", "seed", "shoot"),
            ("grows", "shoot", "plant"),
        ],
        "expectedAction": "move",
        "expectedLabel": "Shoot",
    },
]


def make_scene(scenario: dict) -> Scene:
    return Scene(
        id=scenario["name"].replace(" ", "-"),
        order=1,
        title=scenario["title"],
        narration=scenario["narration"],
        visualPrompt=f"Explain {scenario['title']} using clear object-level motion.",
        visualType="process-flow",
        duration=10,
        elements=[
            {
                "id": element_id,
                "type": "component",
                "label": label,
                "position": {"x": x, "y": y},
            }
            for element_id, label, x, y in scenario["elements"]
        ],
        connections=[
            {
                "id": connection_id,
                "sourceId": source_id,
                "targetId": target_id,
                "label": connection_id.replace("-", " "),
            }
            for connection_id, source_id, target_id in scenario["connections"]
        ],
    )


def create_valid_plan(planner_input: MotionPlannerInput, scenario: dict) -> MotionPlan:
    positions = {
        asset.id: asset.startPosition for asset in planner_input.availableAssets
    }
    element_labels = {
        asset.id: asset.label
        for asset in planner_input.availableAssets
        if asset.kind == "element"
    }
    target_positions = scenario["movingLabels"]
    plan_elements = []
    actions = []
    element_action_ids = {}

    for index, asset in enumerate(
        asset for asset in planner_input.availableAssets if asset.kind == "element"
    ):
        start = asset.startPosition
        destination = start
        for label, (x, y) in target_positions.items():
            if asset.label == label:
                destination = MotionPosition(x=x, y=y)
                break
        action_id = f"object-{index}"
        element_action_ids[asset.id] = action_id
        plan_elements.append(
            MotionPlanElement(
                id=asset.id,
                label=asset.label,
                kind="element",
                startPosition=start,
                endPosition=destination,
            )
        )
        narration_sync = None
        narration_start = planner_input.narration.casefold().find(
            asset.label.casefold()
        )
        if narration_start >= 0:
            narration_sync = {
                "text": planner_input.narration[
                    narration_start:narration_start + len(asset.label)
                ],
                "startFrame": 0,
                "endFrame": 12,
            }
        action = (
            MotionPlanAction(
                id=action_id,
                elementId=asset.id,
                action="move",
                startFrame=0,
                endFrame=12,
                durationFrames=12,
                startPosition=start,
                endPosition=destination,
                easing="ease-in-out",
                narrationSync=narration_sync,
            )
            if destination != start
            else MotionPlanAction(
                id=action_id,
                elementId=asset.id,
                action="pulse",
                startFrame=0,
                endFrame=12,
                durationFrames=12,
                fromValue=0,
                toValue=1,
                easing="ease-in-out",
                narrationSync=narration_sync,
            )
        )
        actions.append(action)

    for index, relationship in enumerate(planner_input.elementRelationships):
        source = positions[relationship.sourceId]
        target = positions[relationship.targetId]
        plan_elements.append(
            MotionPlanElement(
                id=relationship.id,
                label=next(
                    asset.label
                    for asset in planner_input.availableAssets
                    if asset.id == relationship.id
                ),
                kind="connection",
                startPosition=source,
                endPosition=target,
            )
        )
        actions.append(
            MotionPlanAction(
                id=f"connection-{index}",
                elementId=relationship.id,
                action="draw",
                startFrame=12,
                endFrame=24,
                durationFrames=12,
                fromValue=0,
                toValue=1,
                easing="linear",
                dependencies=[
                    element_action_ids[relationship.sourceId],
                    element_action_ids[relationship.targetId],
                ],
            )
        )

    assert set(element_labels) == set(element_action_ids)
    return MotionPlan(
        durationFrames=planner_input.durationSeconds * FPS,
        elements=plan_elements,
        actions=actions,
    )


class PlannedLLM:
    def __init__(
        self,
        scenario: dict,
        *,
        invalid_action: bool = False,
        invalid_dependency: bool = False,
    ):
        self.scenario = scenario
        self.invalid_action = invalid_action
        self.invalid_dependency = invalid_dependency
        self.request: dict | None = None

    async def generate_structured(
        self,
        *,
        instructions: str,
        input_text: str,
        output_model: type,
    ):
        self.request = json.loads(input_text)
        planner_input = MotionPlannerInput.model_validate(self.request)
        plan = create_valid_plan(planner_input, self.scenario).model_dump(mode="json")
        if self.invalid_action:
            plan["actions"][0]["action"] = "zoom"
        if self.invalid_dependency:
            draw_action = next(
                action for action in plan["actions"] if action["action"] == "draw"
            )
            draw_action["startFrame"] = 0
            draw_action["endFrame"] = 12
            draw_action["durationFrames"] = 12
        return plan


class InvalidJsonLLM:
    async def generate_structured(
        self,
        *,
        instructions: str,
        input_text: str,
        output_model: type,
    ):
        raise OpenAIInvalidStructuredOutputError(
            "The provider returned invalid structured JSON."
        )


class SchemaRejectedLLM:
    async def generate_structured(
        self,
        *,
        instructions: str,
        input_text: str,
        output_model: type,
    ):
        raise OpenAIResponseError("The provider rejected the requested schema.")


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda item: item["name"])
def test_motion_planner_uses_scene_context_and_creates_object_actions(scenario: dict):
    scene = make_scene(scenario)
    llm = PlannedLLM(scenario)

    plan = asyncio.run(MotionPlanner(llm).plan_scene(scene))

    assert llm.request is not None
    assert llm.request["narration"] == scenario["narration"]
    assert llm.request["visualStyle"].startswith("process-flow;")
    assert llm.request["elementRelationships"]
    assert not plan.fallbackUsed
    assert plan.durationFrames == scene.duration * FPS
    assert any(action.action == "draw" for action in plan.actions)
    moving_asset = next(
        element
        for element in scene.elements
        if element.label == scenario["expectedLabel"]
    )
    assert any(
        action.action == scenario["expectedAction"]
        for action in plan.actions
        if action.elementId == moving_asset.id
    )
    assert any(action.dependencies for action in plan.actions)
    assert any(action.narrationSync for action in plan.actions)
    assert moving_asset.animationSpec
    assert scene.motionPlan == plan
    assert scene.camera.effect == "none"


@pytest.mark.parametrize(
    "llm",
    [
        InvalidJsonLLM(),
        PlannedLLM(SCENARIOS[1], invalid_action=True),
        PlannedLLM(SCENARIOS[1], invalid_dependency=True),
    ],
    ids=["invalid-json", "unsupported-action", "invalid-dependency"],
)
def test_invalid_llm_output_uses_deterministic_object_level_fallback(llm):
    scene = make_scene(SCENARIOS[1])

    plan = asyncio.run(MotionPlanner(llm).plan_scene(scene))

    assert plan.fallbackUsed
    assert plan.fallbackReason == "invalid_llm_output"
    assert any(action.action == "move" for action in plan.actions)
    assert any(action.action == "draw" for action in plan.actions)
    assert all(element.animationSpec for element in scene.elements)
    assert scene.motionPlan == plan


def test_provider_schema_errors_are_not_hidden_by_fallback():
    scene = make_scene(SCENARIOS[0])

    with pytest.raises(OpenAIResponseError, match="rejected"):
        asyncio.run(MotionPlanner(SchemaRejectedLLM()).plan_scene(scene))


def test_fallback_uses_available_word_timestamps_for_narration_sync():
    scenario = SCENARIOS[1]
    scene = make_scene(scenario)
    words = scenario["narration"].split()
    scene.narrationAudio = NarrationAudio(
        sceneId=scene.id,
        narrationText=scene.narration,
        voiceId="test",
        wordTimestamps=[
            WordTimestamp(
                word=word,
                startTime=index * 0.1,
                endTime=(index + 1) * 0.1,
            )
            for index, word in enumerate(words)
        ],
    )

    plan = asyncio.run(MotionPlanner().plan_scene(scene))

    client_move = next(
        action
        for action in plan.actions
        if action.elementId == "client" and action.action == "move"
    )
    assert client_move.narrationSync is not None
    assert client_move.narrationSync.startFrame == round(0.1 * FPS)
    assert client_move.narrationSync.text.lower() == "client"


def test_motion_plan_rejects_non_integer_frames_and_unapproved_actions():
    with pytest.raises(ValidationError):
        MotionPlanAction.model_validate({
            "id": "bad-frame",
            "elementId": "client",
            "action": "move",
            "startFrame": "0",
            "endFrame": 12,
            "durationFrames": 12,
            "startPosition": {"x": 10, "y": 50},
            "endPosition": {"x": 80, "y": 50},
        })
    with pytest.raises(ValidationError):
        MotionPlanAction.model_validate({
            "id": "bad-action",
            "elementId": "client",
            "action": "zoom",
            "startFrame": 0,
            "endFrame": 12,
            "durationFrames": 12,
            "fromValue": 1,
            "toValue": 2,
        })


@pytest.mark.parametrize(
    "action_fields",
    [
        {
            "action": "move",
            "startPosition": {"x": 10, "y": 20},
            "endPosition": {"x": 80, "y": 20},
        },
        {"action": "scale", "fromValue": 0.8, "toValue": 1.2},
        {"action": "rotate", "fromValue": 0, "toValue": 90},
        {"action": "fade", "fromValue": 0, "toValue": 1},
        {"action": "reveal", "fromValue": 0, "toValue": 1},
        {"action": "draw", "fromValue": 0, "toValue": 1},
        {"action": "pulse", "fromValue": 0, "toValue": 1},
        {
            "action": "followPath",
            "path": [{"x": 10, "y": 20}, {"x": 80, "y": 20}],
        },
    ],
)
def test_motion_planner_accepts_only_registered_action_shapes(action_fields: dict):
    action = MotionPlanAction.model_validate({
        "id": "registered-action",
        "elementId": "object",
        "startFrame": 0,
        "endFrame": 12,
        "durationFrames": 12,
        **action_fields,
    })

    assert action.action == action_fields["action"]
