from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.motion_planner import MotionPlan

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
AlignmentStatus = Literal["estimated", "provider", "whisperx", "failed"]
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
    "bounce",
    "float",
    "reveal",
    "rotate",
    "follow-path",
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
CameraEffect = Literal["none", "zoom-in", "zoom-out", "pan", "follow-object"]
CameraDirection = Literal["left", "right", "up", "down", "none"]
LipSyncViseme = Literal["rest", "aa", "ee", "ih", "oh", "oo", "fv", "bmp"]
CharacterExpression = Literal["neutral", "happy", "focused", "surprised", "concerned"]
GestureEffect = Literal["none", "wave", "point", "nod", "shrug", "count", "emphasize"]


class LipSyncVisemeEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    viseme: LipSyncViseme
    startTime: float = Field(default=0, ge=0)
    endTime: float = Field(default=0, ge=0)


class CharacterAnimation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gesture: GestureEffect = "none"
    expression: CharacterExpression = "neutral"
    lipSync: bool = False
    startTime: float = Field(default=0, ge=0)
    endTime: float | None = Field(default=None, ge=0)
    visemes: list[LipSyncVisemeEvent] = Field(default_factory=list)


class SoundEffect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    assetUrl: str | None = None
    startTime: float = Field(default=0, ge=0)
    volume: float = Field(default=0.5, ge=0, le=1)
    duration: float = Field(default=1, ge=0)


class MusicTrack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    assetUrl: str | None = None
    startTime: float = Field(default=0, ge=0)
    volume: float = Field(default=0.15, ge=0, le=1)
    loop: bool = True


class CameraInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effect: CameraEffect = "none"
    startTime: float = Field(default=0, ge=0)
    endTime: float | None = Field(default=None, ge=0)
    startScale: float = Field(default=1, ge=0.5, le=3)
    endScale: float = Field(default=1, ge=0.5, le=3)
    direction: CameraDirection = "none"
    targetObjectId: str | None = None


class SubtitleSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    startTime: float = Field(ge=0)
    endTime: float = Field(ge=0)

    @model_validator(mode="after")
    def validate_order(self):
        if self.endTime < self.startTime:
            raise ValueError("Subtitle endTime must not precede startTime")
        return self


class WordTimestamp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    word: str
    startTime: float = Field(ge=0)
    endTime: float = Field(ge=0)


class AnimationInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: MotionType
    duration: int = Field(default=500, ge=0, le=10000)
    delay: int = Field(default=0, ge=0, le=30000)
    direction: AnimationDirection = "left"
    distance: int = Field(default=24, ge=0, le=500)
    loop: bool = False
    startTime: float | None = Field(default=None, ge=0)
    endTime: float | None = Field(default=None, ge=0)
    easing: Literal["linear", "ease-in", "ease-out", "ease-in-out"] = "ease-out"
    targetObjectId: str | None = None


class ScenePosition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)


class AnimationSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "move",
        "scale",
        "rotate",
        "fade",
        "reveal",
        "draw",
        "pulse",
        "followPath",
    ]
    startFrame: int = Field(ge=0)
    durationFrames: int = Field(ge=1)
    fromValue: float | ScenePosition | None = None
    toValue: float | ScenePosition | None = None
    path: list[ScenePosition] = Field(default_factory=list)
    easing: Literal["linear", "ease-in", "ease-out", "ease-in-out"] = "linear"
    loop: bool = False

    @model_validator(mode="after")
    def validate_action_values(self):
        if self.action == "move":
            if not isinstance(self.fromValue, ScenePosition) or not isinstance(
                self.toValue, ScenePosition
            ):
                raise ValueError("move animations require fromValue and toValue positions")
        elif self.action == "followPath":
            if self.fromValue is not None or self.toValue is not None:
                raise ValueError("followPath animations cannot have numeric or position values")
            if len(self.path) < 2:
                raise ValueError("followPath animations require at least two path points")
        else:
            if self.path:
                raise ValueError(f"{self.action} animations cannot include a path")
            if not isinstance(self.fromValue, (int, float)) or not isinstance(
                self.toValue, (int, float)
            ):
                raise ValueError(f"{self.action} animations require numeric fromValue and toValue")
            if self.action in ("fade", "reveal", "draw", "pulse") and any(
                not 0 <= value <= 1 for value in (self.fromValue, self.toValue)
            ):
                raise ValueError(f"{self.action} values must be between 0 and 1")
            if self.action == "scale" and any(
                value <= 0 for value in (self.fromValue, self.toValue)
            ):
                raise ValueError("scale values must be greater than zero")
        if self.loop and self.action != "pulse":
            raise ValueError("Only pulse animations can loop")
        return self


class VisualLayer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    asset: str | None = None
    type: Literal["background", "image", "particle", "svg", "text"] = "image"
    zIndex: int = Field(default=1, ge=0)
    position: ScenePosition | None = None
    animations: list[AnimationInstruction] = Field(default_factory=list)


class SceneElement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    label: str
    role: ElementRole = "component"
    position: ScenePosition | None = None
    animations: list[AnimationInstruction] = Field(default_factory=list)
    animationSpec: list[AnimationSpec] = Field(default_factory=list)
    pathData: str | None = None


class SceneConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    sourceId: str
    targetId: str
    label: str = ""
    pathData: str | None = None
    animationSpec: list[AnimationSpec] = Field(default_factory=list)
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
    wordTimestamps: list[WordTimestamp] = Field(default_factory=list)
    alignmentStatus: AlignmentStatus = "estimated"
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


LessonTemplate = Literal["hook", "steps", "stage", "equation", "compare", "recap"]


class LessonItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str = Field(max_length=60)
    detail: str = Field(default="", max_length=140)
    icon: str = Field(default="", max_length=8)
    side: Literal["left", "right"] | None = None


class LessonKeyframe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t: float = Field(ge=0, le=1)
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)


class LessonActor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str = Field(max_length=40)
    emoji: str = Field(default="", max_length=8)
    keyframes: list[LessonKeyframe] = Field(min_length=1, max_length=6)


class LessonArrow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    actorId: str
    dx: float = Field(ge=-1, le=1)
    dy: float = Field(ge=-1, le=1)
    label: str = Field(default="", max_length=40)
    start: float = Field(default=0, ge=0, le=1)
    end: float = Field(default=1, ge=0, le=1)


class Lesson(BaseModel):
    """Editable, template-driven teaching content for one scene."""

    model_config = ConfigDict(extra="forbid")

    template: LessonTemplate
    headline: str = Field(max_length=90)
    subline: str = Field(default="", max_length=160)
    formula: str | None = Field(default=None, max_length=80)
    explain: str = Field(default="", max_length=240)
    example: str = Field(default="", max_length=200)
    takeaway: str = Field(default="", max_length=140)
    items: list[LessonItem] = Field(default_factory=list, max_length=6)
    actors: list[LessonActor] = Field(default_factory=list, max_length=4)
    arrows: list[LessonArrow] = Field(default_factory=list, max_length=6)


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
    audioStart: float | None = Field(default=None, ge=0)
    audioEnd: float | None = Field(default=None, ge=0)
    background: str | None = None
    foregroundLayers: list[VisualLayer] = Field(default_factory=list)
    decompositionStatus: Literal["not-requested", "pending", "ready", "fallback", "failed"] = "not-requested"
    decompositionError: str | None = None
    characterAnimation: CharacterAnimation = Field(default_factory=CharacterAnimation)
    soundEffects: list[SoundEffect] = Field(default_factory=list)
    musicTrack: MusicTrack | None = None
    camera: CameraInstruction = Field(default_factory=CameraInstruction)
    subtitles: list[SubtitleSegment] = Field(default_factory=list)
    transition: AnimationInstruction = Field(
        default_factory=lambda: AnimationInstruction(type="fade-in", duration=400)
    )
    elements: list[SceneElement] = Field(default_factory=list)
    motionPlan: MotionPlan | None = None
    connections: list[SceneConnection] = Field(default_factory=list)
    annotations: list[SceneAnnotation] = Field(default_factory=list)
    visualAsset: VisualAsset | None = None
    imageGenerationStatus: VisualAssetStatus = "disabled"
    imageGenerationError: str | None = None
    narrationAudio: NarrationAudio | None = None
    lesson: Lesson | None = None
    videoScript: str | None = None

    @model_validator(mode="after")
    def add_legacy_element_animations(self):
        element_ids = {element.id for element in self.elements}
        if len(element_ids) != len(self.elements):
            raise ValueError("Scene element IDs must be unique")
        if self.transition.type not in ("fade-in", "slide-in"):
            self.transition = AnimationInstruction(
                type="fade-in",
                duration=400,
                direction=self.transition.direction,
            )
        self.connections = [
            connection
            for connection in self.connections
            if connection.sourceId in element_ids
            and connection.targetId in element_ids
        ]

        for index, element in enumerate(self.elements):
            if not element.animations:
                element.animations = [
                    AnimationInstruction(type=self.animation, delay=index * 180)
                ]
        frame_limit = self.duration * 24
        for animation in (
            spec
            for target in [*self.elements, *self.connections]
            for spec in target.animationSpec
        ):
            if animation.startFrame + animation.durationFrames > frame_limit:
                raise ValueError("Animation exceeds the scene frame range")
        if self.camera.effect != "none":
            if self.camera.endTime is None:
                self.camera.endTime = float(self.duration)
        if self.audioStart is not None and self.audioEnd is not None:
            if self.audioEnd < self.audioStart:
                raise ValueError("Audio endTime must not precede startTime")
        return self

class Storyboard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    description: str
    targetAudience: str
    totalDuration: int = Field(ge=1)
    scenes: list[Scene] = Field(min_length=1)
    resultId: str | None = None
    teachingLevel: str = ""
    presenter: str = ""
    setting: str = ""

class GenerateRequest(BaseModel):
    sourceText: str = Field(min_length=20)
    audience: str = "Non-technical business stakeholders"
    duration: int = Field(default=90, ge=15, le=300)
    outline: "Outline | None" = None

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


class OutlineScene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str = Field(max_length=80)
    goal: str = Field(max_length=200)
    template: LessonTemplate


class Outline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=100)
    description: str = Field(default="", max_length=300)
    flowType: Literal[
        "user-flow", "data-flow", "process-flow", "timeline", "comparison", "architecture", "sequence-diagram"
    ] = "process-flow"
    scenes: list[OutlineScene] = Field(min_length=2, max_length=10)
    teachingLevel: str = Field(default="", max_length=700)
    presenter: str = Field(default="", max_length=900)
    setting: str = Field(default="", max_length=600)
    resultId: str | None = None


class OutlineRequest(BaseModel):
    sourceText: str = Field(min_length=3)
    audience: str = "Student"
    duration: int = Field(default=45, ge=15, le=300)


GenerateRequest.model_rebuild()
