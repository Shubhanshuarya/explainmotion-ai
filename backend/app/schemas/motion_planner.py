from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FPS = 24

MotionActionName = Literal[
    "move",
    "scale",
    "rotate",
    "fade",
    "reveal",
    "draw",
    "pulse",
    "followPath",
]
MotionEasing = Literal["linear", "ease-in", "ease-out", "ease-in-out"]


class StrictMotionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MotionPosition(StrictMotionModel):
    x: int = Field(ge=0, le=100)
    y: int = Field(ge=0, le=100)


class MotionPlannerAsset(StrictMotionModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    kind: Literal["element", "connection"]
    elementType: str = Field(min_length=1)
    role: str = Field(min_length=1)
    startPosition: MotionPosition


class MotionPlannerRelationship(StrictMotionModel):
    id: str = Field(min_length=1)
    sourceId: str = Field(min_length=1)
    targetId: str = Field(min_length=1)
    label: str = ""


class MotionPlannerWordTimestamp(StrictMotionModel):
    word: str = Field(min_length=1)
    startTime: float = Field(ge=0)
    endTime: float = Field(ge=0)

    @model_validator(mode="after")
    def validate_order(self):
        if self.endTime < self.startTime:
            raise ValueError("Narration word endTime must not precede startTime")
        return self


class MotionPlannerInput(StrictMotionModel):
    sceneDescription: str = Field(min_length=1)
    narration: str
    durationSeconds: int = Field(ge=2, le=60)
    visualStyle: str = Field(min_length=1)
    availableAssets: list[MotionPlannerAsset]
    elementRelationships: list[MotionPlannerRelationship]
    narrationWordTimestamps: list[MotionPlannerWordTimestamp] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_assets_and_relationships(self):
        asset_ids = [asset.id for asset in self.availableAssets]
        if len(set(asset_ids)) != len(asset_ids):
            raise ValueError("Available asset IDs must be unique")
        assets = {asset.id: asset for asset in self.availableAssets}
        relationship_ids = [
            relationship.id for relationship in self.elementRelationships
        ]
        if len(set(relationship_ids)) != len(relationship_ids):
            raise ValueError("Relationship IDs must be unique")
        for relationship in self.elementRelationships:
            relationship_asset = assets.get(relationship.id)
            source = assets.get(relationship.sourceId)
            target = assets.get(relationship.targetId)
            if (
                relationship_asset is None
                or relationship_asset.kind != "connection"
                or source is None
                or target is None
                or source.kind != "element"
                or target.kind != "element"
            ):
                raise ValueError("Relationships must reference available scene assets")
        return self


class NarrationSyncReference(StrictMotionModel):
    text: str = Field(min_length=1)
    startFrame: int = Field(ge=0)
    endFrame: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_frame_range(self):
        if self.endFrame <= self.startFrame:
            raise ValueError("Narration sync endFrame must follow startFrame")
        return self


class MotionPlanElement(StrictMotionModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    kind: Literal["element", "connection"]
    startPosition: MotionPosition
    endPosition: MotionPosition


class MotionPlanAction(StrictMotionModel):
    id: str = Field(min_length=1)
    elementId: str = Field(min_length=1)
    action: MotionActionName
    startFrame: int = Field(ge=0)
    endFrame: int = Field(ge=1)
    durationFrames: int = Field(ge=1)
    startPosition: MotionPosition | None = None
    endPosition: MotionPosition | None = None
    fromValue: int | float | None = None
    toValue: int | float | None = None
    path: list[MotionPosition] = Field(default_factory=list)
    easing: MotionEasing = "ease-out"
    dependencies: list[str] = Field(default_factory=list)
    narrationSync: NarrationSyncReference | None = None
    loop: bool = False

    @model_validator(mode="after")
    def validate_action(self):
        if self.endFrame <= self.startFrame:
            raise ValueError("Action endFrame must follow startFrame")
        if self.durationFrames != self.endFrame - self.startFrame:
            raise ValueError("durationFrames must equal endFrame - startFrame")
        if len(set(self.dependencies)) != len(self.dependencies):
            raise ValueError("Action dependencies must be unique")
        if self.id in self.dependencies:
            raise ValueError("An action cannot depend on itself")

        if self.action == "move":
            if self.startPosition is None or self.endPosition is None:
                raise ValueError("move actions require startPosition and endPosition")
            if self.startPosition == self.endPosition:
                raise ValueError("move actions must change the object's position")
            if self.fromValue is not None or self.toValue is not None or self.path:
                raise ValueError("move actions cannot include values or a path")
        elif self.action == "followPath":
            if len(self.path) < 2:
                raise ValueError("followPath actions require at least two path points")
            if len({(point.x, point.y) for point in self.path}) < 2:
                raise ValueError("followPath actions must include distinct path points")
            if (
                self.startPosition is not None
                or self.endPosition is not None
                or self.fromValue is not None
                or self.toValue is not None
            ):
                raise ValueError("followPath actions only use path points")
        else:
            if (
                self.startPosition is not None
                or self.endPosition is not None
                or self.path
                or not isinstance(self.fromValue, (int, float))
                or isinstance(self.fromValue, bool)
                or not isinstance(self.toValue, (int, float))
                or isinstance(self.toValue, bool)
            ):
                raise ValueError(
                    f"{self.action} actions require numeric fromValue/toValue only"
                )
            if self.action in ("fade", "reveal", "draw", "pulse") and any(
                not 0 <= value <= 1 for value in (self.fromValue, self.toValue)
            ):
                raise ValueError(f"{self.action} values must be between 0 and 1")
            if self.fromValue == self.toValue:
                raise ValueError(f"{self.action} actions must change their value")
            if self.action == "scale" and any(
                value <= 0 for value in (self.fromValue, self.toValue)
            ):
                raise ValueError("scale values must be greater than zero")
            if self.action == "scale" and any(
                value > 10 for value in (self.fromValue, self.toValue)
            ):
                raise ValueError("scale values must not exceed 10")
            if self.action == "rotate" and any(
                abs(value) > 3600 for value in (self.fromValue, self.toValue)
            ):
                raise ValueError("rotation values must be within -3600 to 3600 degrees")

        if self.loop and self.action != "pulse":
            raise ValueError("Only pulse actions can loop")
        if self.narrationSync and (
            self.startFrame >= self.narrationSync.endFrame
            or self.endFrame <= self.narrationSync.startFrame
        ):
            raise ValueError("Action frames must overlap its narration sync reference")
        return self


class MotionPlan(StrictMotionModel):
    fps: Literal[24] = FPS
    durationFrames: int = Field(ge=1)
    elements: list[MotionPlanElement]
    actions: list[MotionPlanAction]
    fallbackUsed: bool = False
    fallbackReason: Literal["invalid_llm_output", "llm_unavailable"] | None = None

    @model_validator(mode="after")
    def validate_references(self):
        element_ids = [element.id for element in self.elements]
        if len(set(element_ids)) != len(element_ids):
            raise ValueError("Motion plan element IDs must be unique")
        action_ids = [action.id for action in self.actions]
        if len(set(action_ids)) != len(action_ids):
            raise ValueError("Motion plan action IDs must be unique")
        known_elements = set(element_ids)
        known_actions = set(action_ids)
        for action in self.actions:
            if action.elementId not in known_elements:
                raise ValueError(f"Unknown action elementId: {action.elementId}")
            unknown_dependencies = set(action.dependencies) - known_actions
            if unknown_dependencies:
                raise ValueError(
                    f"Unknown action dependencies: {sorted(unknown_dependencies)}"
                )
            for dependency_id in action.dependencies:
                dependency = next(
                    item for item in self.actions if item.id == dependency_id
                )
                if dependency.endFrame > action.startFrame:
                    raise ValueError(
                        "Action dependencies must finish before dependent actions start"
                    )
            if action.endFrame > self.durationFrames:
                raise ValueError("Action exceeds the motion plan frame range")
            if action.narrationSync and (
                action.narrationSync.endFrame > self.durationFrames
            ):
                raise ValueError("Narration sync exceeds the motion plan frame range")
        acted_on = {action.elementId for action in self.actions}
        if known_elements - acted_on:
            raise ValueError("Every motion plan element must have at least one action")
        if self.fallbackUsed != (self.fallbackReason is not None):
            raise ValueError("fallbackUsed and fallbackReason must agree")
        return self
