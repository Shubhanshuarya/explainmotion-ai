import math
from typing import Literal

from app.schemas.storyboard import Scene, SceneConnection, ScenePosition, VisualType

VisualComposition = Literal[
    "process-flow",
    "architecture",
    "data-flow",
    "timeline",
    "comparison",
    "sequence-diagram",
]

SUPPORTED_VISUAL_TYPES: tuple[VisualType, ...] = (
    "user-flow",
    "architecture",
    "process-flow",
    "data-flow",
    "timeline",
    "comparison",
    "sequence-diagram",
    "summary",
)


def select_visual_composition(visual_type: VisualType) -> VisualComposition:
    if visual_type == "user-flow":
        return "process-flow"
    if visual_type == "summary":
        return "timeline"
    return visual_type


def _layout_positions(
    composition: VisualComposition, count: int
) -> list[ScenePosition]:
    if count == 0:
        return []
    if composition == "data-flow":
        points = [(50, 12 + index * 76 / max(1, count - 1)) for index in range(count)]
    elif composition == "timeline":
        points = [
            (
                10 + index * 80 / max(1, count - 1),
                43 if index % 2 == 0 else 62,
            )
            for index in range(count)
        ]
    elif composition == "comparison":
        if count == 1:
            points = [(50, 50)]
        elif count == 2:
            points = [(27, 50), (73, 50)]
        else:
            points = [(24, 43), (76, 43), (50, 78)]
            points.extend(
                (20 + (index - 3) * 60 / max(1, count - 4), 20 if index % 2 else 80)
                for index in range(3, count)
            )
    elif composition == "architecture":
        points = [(50, 50)]
        points.extend(
            (
                50 + 34 * math.cos(-math.pi / 2 + index * 2 * math.pi / (count - 1)),
                50 + 34 * math.sin(-math.pi / 2 + index * 2 * math.pi / (count - 1)),
            )
            for index in range(count - 1)
        )
    elif composition == "sequence-diagram":
        points = [
            (12 + index * 76 / max(1, count - 1), 15)
            for index in range(count)
        ]
    else:
        points = [
            (10 + index * 80 / max(1, count - 1), 50)
            for index in range(count)
        ]
    return [ScenePosition(x=x, y=y) for x, y in points]


def _default_connection_pairs(
    composition: VisualComposition, count: int
) -> list[tuple[int, int]]:
    if count < 2:
        return []
    if composition == "architecture":
        return [(0, index) for index in range(1, count)]
    if composition == "comparison" and count == 3:
        return [(0, 2), (1, 2)]
    return [(index, index + 1) for index in range(count - 1)]


def compose_scene(scene: Scene) -> Scene:
    composed = scene.model_copy(deep=True)
    composition = select_visual_composition(composed.visualType)
    positions = _layout_positions(composition, len(composed.elements))
    for index, element in enumerate(composed.elements):
        if composition == "sequence-diagram" and element.position is not None:
            element.position = ScenePosition(x=element.position.x, y=15)
        elif element.position is None:
            element.position = positions[index]

    if not composed.connections:
        pairs = _default_connection_pairs(composition, len(composed.elements))
        composed.connections = [
            SceneConnection(
                id=f"{composed.id}-connection-{index + 1}",
                sourceId=composed.elements[source].id,
                targetId=composed.elements[target].id,
                pathData=(
                    f"M {composed.elements[source].position.x} "
                    f"{composed.elements[source].position.y} "
                    f"L {composed.elements[target].position.x} "
                    f"{composed.elements[target].position.y}"
                ),
            )
            for index, (source, target) in enumerate(pairs)
        ]
    return composed
