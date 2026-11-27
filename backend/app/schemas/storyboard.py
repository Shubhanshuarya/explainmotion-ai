from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

VisualType = Literal[
    "user-flow",
    "architecture",
    "process-flow",
    "data-flow",
    "timeline",
    "comparison",
    "sequence-diagram",
    "summary",
]
AnimationType = Literal["fade-in", "slide-in", "highlight"]
VisualAssetStatus = Literal["disabled", "pending", "ready", "stale", "failed"]
NarrationAudioStatus = Literal["disabled", "pending", "ready", "stale", "failed"]
MotionType = Literal[
    "fade-in",
    "fade-out",
    "slide-in",
    "slide-out",
    "scale-in",
    "zoom-in",
    "zoom-out",
    "character-move",
    "arrow-move",
    "path-draw",
    "highlight",
    "emphasis",
    "pulse",
    "flow",
]
AnimationDirection = Literal["left", "right", "up", "down"]
ElementRole = Literal[
    "actor",
    "transaction",
    "service",
    "data",
    "decision",
    "model",
    "output",
    "metric",
    "component",
]


class AnimationInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: MotionType
    duration: int = Field(default=500, ge=0, le=10000)
    delay: int = Field(default=0, ge=0, le=30000)
    direction: AnimationDirection = "left"
    distance: int = Field(default=24, ge=0, le=500)
    loop: bool = False


class ScenePosition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)


class SceneElement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    label: str
    role: ElementRole = "component"
    position: ScenePosition | None = None
    animations: list[AnimationInstruction] = Field(default_factory=list)
    pathData: str | None = None


class SceneConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    sourceId: str
    targetId: str
    label: str = ""
    pathData: str | None = None
    animations: list[AnimationInstruction] = Field(
        default_factory=lambda: [AnimationInstruction(type="path-draw", duration=650)]
    )


class VisualAsset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assetId: str
    url: str
    contentType: Literal["image/png"] = "image/png"
    animations: list[AnimationInstruction] = Field(
        default_factory=lambda: [AnimationInstruction(type="fade-in", duration=500)]
    )


class NarrationAudio(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sceneId: str
    narrationText: str
    voiceId: str
    assetId: str | None = None
    audioAssetUrl: str | None = None
    audioDuration: float = Field(default=0, ge=0)
    generationStatus: NarrationAudioStatus = "disabled"
    generationError: str | None = None


class NarrationVoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str


class NarrationVoiceOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    defaultVoice: str
    voices: list[NarrationVoice]


class SceneAnnotation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    position: ScenePosition
    kind: Literal["note", "highlight", "warning"] = "note"
    animations: list[AnimationInstruction] = Field(
        default_factory=lambda: [AnimationInstruction(type="fade-in", duration=350)]
    )


class Scene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    order: int = Field(ge=1)
    title: str
    narration: str
    visualPrompt: str
    visualType: VisualType = "architecture"
    duration: int = Field(default=10, ge=2, le=60)
    animation: AnimationType = "fade-in"
    transition: AnimationInstruction = Field(
        default_factory=lambda: AnimationInstruction(type="fade-in", duration=400)
    )
    elements: list[SceneElement] = Field(default_factory=list)
    connections: list[SceneConnection] = Field(default_factory=list)
    annotations: list[SceneAnnotation] = Field(default_factory=list)
    visualAsset: VisualAsset | None = None
    imageGenerationStatus: VisualAssetStatus = "disabled"
    imageGenerationError: str | None = None
    narrationAudio: NarrationAudio | None = None

    @model_validator(mode="after")
    def add_legacy_element_animations(self):
        element_ids = {element.id for element in self.elements}
        if len(element_ids) != len(self.elements):
            raise ValueError("Scene element IDs must be unique")
        for connection in self.connections:
            if connection.sourceId not in element_ids or connection.targetId not in element_ids:
                raise ValueError("Scene connections must reference existing element IDs")

        for index, element in enumerate(self.elements):
            if not element.animations:
                element.animations = [
                    AnimationInstruction(type=self.animation, delay=index * 180)
                ]
        return self

class Storyboard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    description: str
    targetAudience: str
    totalDuration: int = Field(ge=1)
    scenes: list[Scene] = Field(min_length=1)

class GenerateRequest(BaseModel):
    sourceText: str = Field(min_length=20)
    audience: str = "Non-technical business stakeholders"
    duration: int = Field(default=90, ge=15, le=300)

class RegenerateRequest(BaseModel):
    sourceText: str = Field(min_length=20)
    storyboard: Storyboard
    sceneId: str
    mode: Literal["visual_only", "narration_only", "visual_and_narration", "creative_interpretation"] = "visual_and_narration"
    instruction: str = "Make this scene clearer and more engaging."


class RegenerateVisualRequest(BaseModel):
    scene: Scene


class RegenerateNarrationRequest(BaseModel):
    scene: Scene
    voiceId: str = Field(min_length=1, max_length=64)
