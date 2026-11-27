import hashlib
import re

from app.providers.base import StoryboardProvider
from app.core.storyboard_stages import STORYBOARD_STAGES
from app.schemas.storyboard import (
    AnimationInstruction,
    NarrationAudio,
    NarrationVoiceOptions,
    SceneConnection,
    Scene,
    SceneElement,
    ScenePosition,
    Storyboard,
)


def _sentences(source_text: str) -> list[str]:
    return [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text)
        if len(sentence.strip()) > 18
    ]


def _domain(source_text: str) -> str:
    text = source_text.lower()
    if re.search(r"\b(payment|payments|checkout|transaction|billing|card)\b", text):
        return "payment"
    if re.search(r"\b(artificial intelligence|machine learning|neural network|inference|training|model)\b|\bai\b", text):
        return "ai"
    if re.search(r"\b(cloud|microservice|api gateway|infrastructure|serverless)\b", text):
        return "cloud"
    return "process"


def _domain_scenes(domain: str) -> list[tuple[str, str, list[str], str]]:
    if domain == "payment":
        return [
            (STORYBOARD_STAGES[0], "user-flow", ["Customer", "Order total", "Checkout"], "slide-in"),
            (STORYBOARD_STAGES[1], "data-flow", ["Card details", "Secure token", "Payment gateway"], "fade-in"),
            (STORYBOARD_STAGES[2], "process-flow", ["Gateway", "Bank decision", "Authorization"], "scale-in"),
            (STORYBOARD_STAGES[3], "architecture", ["Capture", "Merchant account", "Ledger"], "highlight"),
            (STORYBOARD_STAGES[4], "summary", ["Payment complete", "Receipt", "Notification"], "emphasis"),
        ]
    if domain == "cloud":
        return [
            (STORYBOARD_STAGES[0], "user-flow", ["Customer", "Web interface", "API gateway"], "slide-in"),
            (STORYBOARD_STAGES[1], "process-flow", ["Request", "Authentication", "Permission"], "highlight"),
            (STORYBOARD_STAGES[2], "architecture", ["API gateway", "App services", "Worker"], "scale-in"),
            (STORYBOARD_STAGES[3], "data-flow", ["Service", "Cloud database", "Monitoring"], "fade-in"),
            (STORYBOARD_STAGES[4], "summary", ["Traffic", "Scalable cloud", "Healthy service"], "emphasis"),
        ]
    if domain == "ai":
        return [
            (STORYBOARD_STAGES[0], "data-flow", ["Input data", "Preparation", "Training set"], "fade-in"),
            (STORYBOARD_STAGES[1], "process-flow", ["Training set", "Learning model", "Pattern"], "scale-in"),
            (STORYBOARD_STAGES[2], "user-flow", ["User prompt", "Inference service", "AI model"], "slide-in"),
            (STORYBOARD_STAGES[3], "architecture", ["Context", "Prediction", "Useful result"], "highlight"),
            (STORYBOARD_STAGES[4], "comparison", ["Model output", "Feedback", "Refined model"], "emphasis"),
        ]
    return []


def _animation(
    motion: str,
    delay: int = 0,
    direction: str = "left",
    duration: int = 500,
    loop: bool = False,
) -> AnimationInstruction:
    return AnimationInstruction(
        type=motion,
        delay=delay,
        direction=direction,
        duration=duration,
        loop=loop,
    )


def _scene_narration(title: str, visual_type: str, labels: list[str]) -> str:
    visible_labels = [label for label in labels if label.strip()]
    if not visible_labels:
        return f"{title}."
    if len(visible_labels) == 1:
        return f"{title}. The scene shows {visible_labels[0]}."

    if visual_type in ("user-flow", "process-flow", "data-flow"):
        sequence = " then ".join(visible_labels)
        return f"{title}. Follow {sequence}."
    if visual_type == "architecture":
        components = ", ".join(visible_labels[:-1]) + f", and {visible_labels[-1]}"
        return f"{title}. {components} work together in this stage."
    if visual_type == "comparison":
        return (
            f"{title}. Compare {visible_labels[0]} with {visible_labels[1]}, "
            f"then see {visible_labels[-1]}."
        )

    outcomes = ", ".join(visible_labels[:-1]) + f", and {visible_labels[-1]}"
    return f"{title}. Together, {outcomes} show the outcome."


def _element_role(label: str) -> str:
    text = label.lower()
    if re.search(r"\b(customer|user)\b", text):
        return "actor"
    if re.search(r"\b(bank|authorization|permission|authentication|decision)\b", text):
        return "decision"
    if "model" in text:
        return "model"
    if re.search(r"\b(result|receipt|notification|outcome|prediction)\b", text):
        return "output"
    if re.search(r"\b(card|checkout|order|token|payment|capture|total)\b", text):
        return "transaction"
    if re.search(r"\b(database|ledger|data|training set|context)\b", text):
        return "data"
    if re.search(r"\b(monitoring|traffic|healthy|metric)\b", text):
        return "metric"
    if re.search(r"\b(gateway|service|worker|preparation|cloud)\b", text):
        return "service"
    return "component"


def _positions(visual_type: str, count: int) -> list[ScenePosition]:
    if count == 1:
        points = [(50, 50)]
    elif visual_type == "data-flow":
        points = [(50, 20 + index * 60 / (count - 1)) for index in range(count)]
    elif visual_type == "architecture":
        points = [(50, 24), (25, 74), (75, 74)]
    elif visual_type == "comparison":
        points = [(25, 40), (75, 40), (50, 76)]
    elif visual_type == "summary":
        points = [(25, 32), (75, 32), (50, 74)]
    else:
        points = [(18 + index * 64 / (count - 1), 50) for index in range(count)]
    return [ScenePosition(x=x, y=y) for x, y in points[:count]]


def _connection_pairs(visual_type: str, count: int) -> list[tuple[int, int]]:
    if count < 2:
        return []
    if visual_type in ("architecture", "summary", "comparison") and count == 3:
        return [(0, 2), (1, 2)]
    return [(index, index + 1) for index in range(count - 1)]


def _connection_path(source: ScenePosition, target: ScenePosition) -> str:
    control_x = (source.x + target.x) / 2
    control_y = (source.y + target.y) / 2
    return (
        f"M {source.x} {source.y} "
        f"C {control_x} {source.y}, {control_x} {target.y}, {target.x} {target.y}"
    )


class DemoProvider(StoryboardProvider):
    def narration_voice_options(self) -> NarrationVoiceOptions:
        return NarrationVoiceOptions(
            defaultVoice="browser",
            voices=[{"id": "browser", "name": "Browser voice"}],
        )

    async def regenerate_narration(self, scene: Scene, voice_id: str) -> Scene:
        updated = scene.model_copy(deep=True)
        updated.narrationAudio = NarrationAudio(
            sceneId=scene.id,
            narrationText=scene.narration,
            voiceId=voice_id,
            generationStatus="disabled",
        )
        return updated

    async def generate(self, source_text: str, audience: str, duration: int) -> Storyboard:
        sentences = _sentences(source_text) or [source_text.strip()[:180]]
        domain = _domain(source_text)
        templates = _domain_scenes(domain)
        if not templates:
            visual_types = ["user-flow", "process-flow", "data-flow", "comparison", "summary"]
            motions = ["slide-in", "fade-in", "scale-in", "highlight", "emphasis"]
            count = len(STORYBOARD_STAGES)
            templates = [
                (
                    STORYBOARD_STAGES[index],
                    visual_types[index % len(visual_types)],
                    [
                        ("Goal", "Steps", "Available mechanism", "Observed result", "Response")[index],
                        sentences[index % len(sentences)].rstrip(".!?")[:36],
                        ("Desired outcome", "Planned sequence", "Source mechanism", "Result check", "User-facing outcome")[index],
                    ],
                    motions[index % len(motions)],
                )
                for index in range(count)
            ]

        seed = hashlib.sha256(
            f"{source_text}\0{audience}\0{duration}\0{domain}".encode("utf-8")
        ).hexdigest()
        scene_duration = max(2, min(60, duration // len(templates)))
        scenes = []
        for index, (title, visual_type, labels, motion) in enumerate(templates):
            positions = _positions(visual_type, len(labels))
            element_ids = [f"scene-{index + 1}-node-{item + 1}" for item in range(len(labels))]
            focus_index = (
                0 if visual_type == "architecture"
                else len(labels) - 1 if visual_type in ("data-flow", "comparison", "summary")
                else min(1, len(labels) - 1)
            )
            draw_delay = len(labels) * 280 + 120
            elements = [
                SceneElement(
                    id=element_ids[item],
                    type="component",
                    role=_element_role(label),
                    label=label,
                    position=positions[item],
                    animations=[
                        _animation(
                            motion if item == focus_index else ("slide-in" if item % 2 == 0 else "scale-in"),
                            delay=item * 280,
                            direction=("left", "up", "right")[item % 3],
                            duration=550,
                        ),
                        *(
                            [
                                _animation(
                                    "pulse",
                                    delay=draw_delay + 450,
                                    duration=1600,
                                    loop=True,
                                )
                            ]
                            if item == focus_index
                            else []
                        ),
                    ],
                )
                for item, label in enumerate(labels)
            ]
            connections = [
                SceneConnection(
                    id=f"scene-{index + 1}-connection-{item + 1}",
                    sourceId=element_ids[source_index],
                    targetId=element_ids[target_index],
                    pathData=_connection_path(positions[source_index], positions[target_index]),
                    animations=[
                        _animation("path-draw", delay=draw_delay, duration=700),
                        _animation(
                            "flow",
                            delay=draw_delay + 700,
                            duration=1400,
                            loop=True,
                        ),
                    ],
                )
                for item, (source_index, target_index) in enumerate(
                    _connection_pairs(visual_type, len(labels))
                )
            ]

            transition_type = "slide-in" if index % 2 else "fade-in"
            legacy_animation = motion if motion in ("fade-in", "slide-in", "highlight") else "fade-in"
            scenes.append(
                Scene(
                    id=f"scene-{seed[:10]}-{index + 1}",
                    order=index + 1,
                    title=title,
                    narration=_scene_narration(title, visual_type, labels),
                    visualPrompt=(
                        f"{title}. Show {', '.join(labels)} in a "
                        f"{visual_type.replace('-', ' ')} composition."
                    ),
                    visualType=visual_type,
                    duration=scene_duration,
                    animation=legacy_animation,
                    transition=_animation(transition_type, direction="right"),
                    elements=elements,
                    connections=connections,
                )
            )

        titles = {
            "payment": "How an online payment works",
            "cloud": "How the cloud system works",
            "ai": "How artificial intelligence works",
            "process": "How the process works",
        }
        return Storyboard(
            id=f"demo-{seed[:16]}",
            title=titles[domain],
            description=f"A deterministic {domain} explanation generated in demo mode.",
            targetAudience=audience,
            totalDuration=sum(scene.duration for scene in scenes),
            scenes=scenes,
        )

    async def regenerate_visual(self, scene: Scene) -> Scene:
        updated = scene.model_copy(deep=True)
        updated.visualAsset = None
        updated.imageGenerationStatus = "disabled"
        updated.imageGenerationError = None
        return updated

    async def regenerate(self, source_text: str, scene: Scene, mode: str, instruction: str) -> Scene:
        updated = scene.model_copy(deep=True)
        if mode in ("narration_only", "visual_and_narration", "creative_interpretation"):
            labels = [element.label for element in scene.elements if element.label.strip()]
            updated.narration = _scene_narration(scene.title, scene.visualType, labels)
        if mode in ("visual_only", "visual_and_narration", "creative_interpretation"):
            updated.visualPrompt = f"{instruction}. Visualize: {scene.visualPrompt}"
        return updated
