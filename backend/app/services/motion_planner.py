import logging
import re
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.providers.openai_llm import OpenAIInvalidStructuredOutputError
from app.schemas.motion_planner import (
    FPS,
    MotionPlan,
    MotionPlanAction,
    MotionPlanElement,
    MotionPlannerAsset,
    MotionPlannerInput,
    MotionPlannerRelationship,
    MotionPlannerWordTimestamp,
    MotionPosition,
    NarrationSyncReference,
)
from app.schemas.storyboard import AnimationSpec, Scene, ScenePosition

logger = logging.getLogger(__name__)

_MOTION_PLANNER_INSTRUCTIONS = """You are ExplainMotion AI's object-level motion planner.
Create one deterministic frame animation plan for the supplied scene. Return data only
conforming to the requested schema. Use ONLY these action names: move, scale, rotate,
fade, reveal, draw, pulse, followPath. Never provide code, scripts, camera instructions,
or unsupported actions. Animate the supplied elements and relationships meaningfully:
move objects when they travel or change state, draw relationship lines to show flow,
and pulse a specific object for emphasis. Do not solve motion with generic scene zoom or
pan effects. Use supplied asset IDs, labels, types, and roles exactly, include each asset
once, and do not invent elements or relationships. Keep each element's startPosition equal to its
supplied position; change its endPosition only when a move action describes that change.
For connections, startPosition and endPosition must remain their source and target
positions; animate them with draw, not move. All frames are scene-relative at 24 fps and
within durationFrames. startFrame, endFrame, and durationFrames must agree. Use
positions from 0 to 100. Action dependencies refer to other action IDs and must finish
before the dependent action starts. Narration references must quote an exact contiguous
fragment of the supplied narration and include the corresponding scene-relative frame
interval. Use easing linear, ease-in, ease-out, or ease-in-out. Only pulse actions may
loop."""

T = TypeVar("T", bound=BaseModel)


class StructuredLLM(Protocol):
    async def generate_structured(
        self,
        *,
        instructions: str,
        input_text: str,
        output_model: type[T],
    ) -> T: ...


class MotionPlanValidationError(ValueError):
    pass


class MotionPlanner:
    def __init__(self, llm: StructuredLLM | None = None):
        self.llm = llm

    async def plan_scene(self, scene: Scene) -> MotionPlan:
        planner_input = self._build_input(scene)
        if self.llm is None:
            plan = self._fallback(planner_input, "llm_unavailable")
        else:
            try:
                output = await self.llm.generate_structured(
                    instructions=_MOTION_PLANNER_INSTRUCTIONS,
                    input_text=planner_input.model_dump_json(),
                    output_model=MotionPlan,
                )
                plan = MotionPlan.model_validate(output)
                self._validate_against_input(plan, planner_input)
            except (
                OpenAIInvalidStructuredOutputError,
                ValidationError,
                MotionPlanValidationError,
            ) as exc:
                logger.warning(
                    "Motion plan output invalid; scene_id=%s error_type=%s",
                    scene.id,
                    type(exc).__name__,
                )
                plan = self._fallback(planner_input, "invalid_llm_output")

        self._apply_plan(scene, plan)
        scene.motionPlan = plan
        return plan

    @staticmethod
    def _build_input(scene: Scene) -> MotionPlannerInput:
        element_count = len(scene.elements)
        positions: dict[str, MotionPosition] = {}
        assets: list[MotionPlannerAsset] = []
        for index, element in enumerate(scene.elements):
            fallback_x = 50 if element_count == 1 else round(
                15 + index * 70 / max(1, element_count - 1)
            )
            point = element.position or ScenePosition(x=fallback_x, y=58)
            position = MotionPosition(
                x=max(0, min(100, round(point.x))),
                y=max(0, min(100, round(point.y))),
            )
            positions[element.id] = position
            assets.append(
                MotionPlannerAsset(
                    id=element.id,
                    label=element.label,
                    kind="element",
                    elementType=element.type,
                    role=element.role,
                    startPosition=position,
                )
            )

        relationships: list[MotionPlannerRelationship] = []
        for connection in scene.connections:
            source = positions.get(connection.sourceId)
            target = positions.get(connection.targetId)
            if source is None or target is None:
                continue
            connection_id = f"connection:{connection.id}"
            assets.append(
                MotionPlannerAsset(
                    id=connection_id,
                    label=connection.label or f"{connection.sourceId} to {connection.targetId}",
                    kind="connection",
                    elementType="connection",
                    role="connection",
                    startPosition=source,
                )
            )
            relationships.append(
                MotionPlannerRelationship(
                    id=connection_id,
                    sourceId=connection.sourceId,
                    targetId=connection.targetId,
                    label=connection.label,
                )
            )

        timestamps = (
            scene.narrationAudio.wordTimestamps
            if scene.narrationAudio is not None
            else []
        )
        return MotionPlannerInput(
            sceneDescription=f"{scene.title}. {scene.visualPrompt}",
            narration=scene.narration,
            durationSeconds=scene.duration,
            visualStyle=f"{scene.visualType}; {scene.visualPrompt}",
            availableAssets=assets,
            elementRelationships=relationships,
            narrationWordTimestamps=[
                MotionPlannerWordTimestamp(
                    word=item.word,
                    startTime=item.startTime,
                    endTime=item.endTime,
                )
                for item in timestamps
            ],
        )

    @staticmethod
    def _validate_against_input(
        plan: MotionPlan,
        planner_input: MotionPlannerInput,
    ) -> None:
        expected_duration = planner_input.durationSeconds * FPS
        if plan.durationFrames != expected_duration:
            raise MotionPlanValidationError(
                "Motion plan durationFrames must match the scene duration at 24 fps."
            )

        assets = {asset.id: asset for asset in planner_input.availableAssets}
        planned_elements = {element.id: element for element in plan.elements}
        if planned_elements.keys() != assets.keys():
            raise MotionPlanValidationError(
                "Motion plan elements must exactly match the available asset IDs."
            )
        for asset_id, asset in assets.items():
            planned = planned_elements[asset_id]
            if planned.label != asset.label or planned.kind != asset.kind:
                raise MotionPlanValidationError(
                    f"Motion plan changed the identity of asset {asset_id}."
                )
            if planned.startPosition != asset.startPosition:
                raise MotionPlanValidationError(
                    f"Motion plan changed the initial position of asset {asset_id}."
                )

        actions_by_element: dict[str, list[MotionPlanAction]] = {
            asset_id: [] for asset_id in assets
        }
        for action in plan.actions:
            actions_by_element[action.elementId].append(action)
            if action.narrationSync and action.narrationSync.text not in planner_input.narration:
                raise MotionPlanValidationError(
                    "Narration sync text must be an exact fragment of the scene narration."
                )

        for asset_id, actions in actions_by_element.items():
            if not actions:
                raise MotionPlanValidationError(
                    f"Motion plan has no object-level action for asset {asset_id}."
                )
            asset = assets[asset_id]
            element = planned_elements[asset_id]
            moves = sorted(
                (action for action in actions if action.action == "move"),
                key=lambda action: action.startFrame,
            )
            if asset.kind == "connection":
                if moves or any(
                    action.action not in ("draw", "fade", "pulse")
                    for action in actions
                ):
                    raise MotionPlanValidationError(
                        "Connections only support draw, fade, and pulse actions."
                    )
                if not any(action.action == "draw" for action in actions):
                    raise MotionPlanValidationError(
                        f"Relationship {asset_id} must have a draw action."
                    )
                relationship = next(
                    item
                    for item in planner_input.elementRelationships
                    if item.id == asset_id
                )
                source_position = assets[relationship.sourceId].startPosition
                target_position = assets[relationship.targetId].startPosition
                if (
                    element.startPosition != source_position
                    or element.endPosition != target_position
                ):
                    raise MotionPlanValidationError(
                        f"Connection {asset_id} must retain its relationship endpoints."
                    )
            elif moves:
                if moves[0].startPosition != element.startPosition:
                    raise MotionPlanValidationError(
                        f"First move for {asset_id} must start at the element startPosition."
                    )
                if moves[-1].endPosition != element.endPosition:
                    raise MotionPlanValidationError(
                        f"Last move for {asset_id} must end at the element endPosition."
                    )
            elif element.startPosition != element.endPosition:
                raise MotionPlanValidationError(
                    f"Element {asset_id} cannot change position without a move action."
                )

    @staticmethod
    def _fallback(
        planner_input: MotionPlannerInput,
        reason: Literal["invalid_llm_output", "llm_unavailable"],
    ) -> MotionPlan:
        duration_frames = planner_input.durationSeconds * FPS
        assets = planner_input.availableAssets
        assets_by_id = {asset.id: asset for asset in assets}
        element_assets = [asset for asset in assets if asset.kind == "element"]
        relationship_assets = [
            asset for asset in assets if asset.kind == "connection"
        ]
        total_slots = max(1, len(element_assets) + len(relationship_assets) + 1)
        slot_size = max(1, duration_frames // total_slots)
        action_duration = max(1, min(18, slot_size))
        plan_elements = [
            MotionPlanElement(
                id=asset.id,
                label=asset.label,
                kind=asset.kind,
                startPosition=asset.startPosition,
                endPosition=asset.startPosition,
            )
            for asset in assets
        ]
        elements_by_id = {element.id: element for element in plan_elements}
        actions: list[MotionPlanAction] = []
        entrance_ids: dict[str, str] = {}

        for index, asset in enumerate(element_assets):
            narration_sync = MotionPlanner._narration_sync(
                planner_input, asset.label
            )
            start_frame = (
                narration_sync.startFrame
                if narration_sync
                else min(index * slot_size, duration_frames - 1)
            )
            end_frame = min(start_frame + action_duration, duration_frames)
            end_position = asset.startPosition
            start_position = MotionPosition(
                x=max(0, end_position.x - 7) if end_position.x >= 7 else min(100, end_position.x + 7),
                y=end_position.y,
            )
            action_id = f"enter-{asset.id}"
            dependencies = []
            if index:
                previous = actions[-1]
                if previous.endFrame <= start_frame:
                    dependencies.append(previous.id)
            actions.append(
                MotionPlanAction(
                    id=action_id,
                    elementId=asset.id,
                    action="move",
                    startFrame=start_frame,
                    endFrame=end_frame,
                    durationFrames=end_frame - start_frame,
                    startPosition=start_position,
                    endPosition=end_position,
                    easing="ease-out",
                    dependencies=dependencies,
                    narrationSync=narration_sync,
                )
            )
            entrance_ids[asset.id] = action_id
            elements_by_id[asset.id].startPosition = start_position

        relationship_by_id = {
            relationship.id: relationship
            for relationship in planner_input.elementRelationships
        }
        relationship_action_ids: list[tuple[str, str]] = []
        for index, asset in enumerate(relationship_assets):
            narration_sync = MotionPlanner._narration_sync(
                planner_input, asset.label
            )
            start_frame = narration_sync.startFrame if narration_sync else min(
                (len(element_assets) + index) * slot_size,
                duration_frames - 1,
            )
            end_frame = min(start_frame + action_duration, duration_frames)
            relationship = relationship_by_id[asset.id]
            dependencies = [
                entrance_ids[element_id]
                for element_id in (relationship.sourceId, relationship.targetId)
                if element_id in entrance_ids
                and next(
                    action.endFrame
                    for action in actions
                    if action.id == entrance_ids[element_id]
                )
                <= start_frame
            ]
            action_id = f"draw-{asset.id}"
            actions.append(
                MotionPlanAction(
                    id=action_id,
                    elementId=asset.id,
                    action="draw",
                    startFrame=start_frame,
                    endFrame=end_frame,
                    durationFrames=end_frame - start_frame,
                    fromValue=0,
                    toValue=1,
                    easing="ease-in-out",
                    dependencies=dependencies,
                    narrationSync=narration_sync,
                )
            )
            elements_by_id[asset.id].endPosition = assets_by_id[
                relationship.targetId
            ].startPosition
            relationship_action_ids.append((action_id, asset.id))

        if element_assets:
            focus_asset = element_assets[-1]
            if relationship_action_ids:
                last_relationship_id = relationship_action_ids[-1][1]
                focus_relationship = relationship_by_id[last_relationship_id]
                focus_asset = assets_by_id[focus_relationship.targetId]
            narration_sync = MotionPlanner._narration_sync(
                planner_input, focus_asset.label
            )
            start_frame = narration_sync.startFrame if narration_sync else min(
                (len(element_assets) + len(relationship_assets)) * slot_size,
                duration_frames - 1,
            )
            end_frame = min(start_frame + action_duration, duration_frames)
            dependencies = []
            if relationship_action_ids:
                last_relationship_action = next(
                    action
                    for action in actions
                    if action.id == relationship_action_ids[-1][0]
                )
                if last_relationship_action.endFrame <= start_frame:
                    dependencies.append(last_relationship_action.id)
            actions.append(
                MotionPlanAction(
                    id=f"highlight-{focus_asset.id}",
                    elementId=focus_asset.id,
                    action="pulse",
                    startFrame=start_frame,
                    endFrame=end_frame,
                    durationFrames=end_frame - start_frame,
                    fromValue=0,
                    toValue=1,
                    easing="ease-in-out",
                    dependencies=dependencies,
                    narrationSync=narration_sync,
                )
            )

        return MotionPlan(
            durationFrames=duration_frames,
            elements=plan_elements,
            actions=actions,
            fallbackUsed=True,
            fallbackReason=reason,
        )

    @staticmethod
    def _narration_sync(
        planner_input: MotionPlannerInput,
        label: str,
    ) -> NarrationSyncReference | None:
        narration = planner_input.narration
        if not narration or not label.strip():
            return None
        match = re.search(re.escape(label), narration, flags=re.IGNORECASE)
        if match is None:
            return None
        total_frames = planner_input.durationSeconds * FPS
        start_index, end_index = match.span()
        narration_words = list(re.finditer(r"\S+", narration))
        if len(narration_words) == len(planner_input.narrationWordTimestamps):
            word_indexes = [
                index
                for index, word in enumerate(narration_words)
                if word.start() < end_index and word.end() > start_index
            ]
            if word_indexes:
                first = planner_input.narrationWordTimestamps[word_indexes[0]]
                last = planner_input.narrationWordTimestamps[word_indexes[-1]]
                start_frame = round(first.startTime * FPS)
                end_frame = round(last.endTime * FPS)
            else:
                start_frame = end_frame = 0
        else:
            start_frame = round(start_index / max(1, len(narration)) * total_frames)
            end_frame = round(end_index / max(1, len(narration)) * total_frames)
        start_frame = min(total_frames - 1, max(0, start_frame))
        end_frame = min(total_frames, max(start_frame + 1, end_frame))
        return NarrationSyncReference(
            text=match.group(0),
            startFrame=start_frame,
            endFrame=end_frame,
        )

    @staticmethod
    def _apply_plan(scene: Scene, plan: MotionPlan) -> None:
        actions_by_element: dict[str, list[MotionPlanAction]] = {}
        for action in plan.actions:
            actions_by_element.setdefault(action.elementId, []).append(action)

        elements = {element.id: element for element in scene.elements}
        connections = {
            f"connection:{connection.id}": connection
            for connection in scene.connections
        }
        for plan_element in plan.elements:
            specs = [
                MotionPlanner._to_animation_spec(action)
                for action in actions_by_element[plan_element.id]
            ]
            if plan_element.kind == "connection":
                connection = connections[plan_element.id]
                connection.animationSpec = specs
                continue
            element = elements[plan_element.id]
            element.position = ScenePosition(
                x=plan_element.startPosition.x,
                y=plan_element.startPosition.y,
            )
            element.animationSpec = specs

    @staticmethod
    def _to_animation_spec(action: MotionPlanAction) -> AnimationSpec:
        if action.action == "move":
            from_value = action.startPosition.model_dump()
            to_value = action.endPosition.model_dump()
        elif action.action == "followPath":
            from_value = None
            to_value = None
        else:
            from_value = action.fromValue
            to_value = action.toValue
        return AnimationSpec.model_validate(
            {
                "action": action.action,
                "startFrame": action.startFrame,
                "durationFrames": action.durationFrames,
                "fromValue": from_value,
                "toValue": to_value,
                "path": [point.model_dump() for point in action.path],
                "easing": action.easing,
                "loop": action.loop,
            }
        )

