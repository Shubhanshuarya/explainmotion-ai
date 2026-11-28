from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.schemas.storyboard import Storyboard
from app.services.animation_timeline import build_master_timeline


class AgentState(TypedDict, total=False):
    sourceText: str
    audience: str
    duration: int
    outline: object
    storyboard: Storyboard
    stages: list[str]
    timeline: dict


class ExplainMotionAgentOrchestrator:
    def __init__(self, provider):
        self.provider = provider
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(AgentState)
        graph.add_node("understand", self._understand)
        graph.add_node("storyboard", self._storyboard)
        graph.add_node("decompose", self._decompose)
        graph.add_node("animate", self._animate)
        graph.add_node("align_audio", self._align_audio)
        graph.add_node("validate", self._validate)
        graph.add_edge(START, "understand")
        graph.add_edge("understand", "storyboard")
        graph.add_edge("storyboard", "decompose")
        graph.add_edge("decompose", "animate")
        graph.add_edge("animate", "align_audio")
        graph.add_edge("align_audio", "validate")
        graph.add_edge("validate", END)
        return graph.compile()

    def _understand(self, state: AgentState) -> AgentState:
        return {**state, "stages": [*(state.get("stages") or []), "content-understanding"]}

    async def _storyboard(self, state: AgentState) -> AgentState:
        extra = {"outline": state["outline"]} if state.get("outline") else {}
        storyboard = await self.provider.generate(
            state["sourceText"],
            state["audience"],
            state["duration"],
            **extra,
        )
        return {**state, "storyboard": storyboard, "stages": [*(state.get("stages") or []), "storyboard"]}

    def _decompose(self, state: AgentState) -> AgentState:
        storyboard = state["storyboard"]
        for scene in storyboard.scenes:
            if scene.foregroundLayers:
                scene.decompositionStatus = "ready"
            else:
                scene.decompositionStatus = "fallback"
        return {**state, "stages": [*(state.get("stages") or []), "scene-decomposition"]}

    async def _animate(self, state: AgentState) -> AgentState:
        storyboard = state["storyboard"]
        planned_scenes = [
            await self.provider.plan_motion(scene)
            for scene in storyboard.scenes
        ]
        storyboard.scenes = planned_scenes
        return {
            **state,
            "storyboard": storyboard,
            "stages": [*(state.get("stages") or []), "animation-planning"],
        }

    def _align_audio(self, state: AgentState) -> AgentState:
        return {**state, "stages": [*(state.get("stages") or []), "audio-alignment"]}

    def _validate(self, state: AgentState) -> AgentState:
        storyboard = state["storyboard"]
        timeline = build_master_timeline(storyboard)
        return {
            **state,
            "timeline": timeline.model_dump(mode="json"),
            "stages": [*(state.get("stages") or []), "validation", "delivery"],
        }

    async def run(self, source_text: str, audience: str, duration: int, outline=None) -> AgentState:
        state: AgentState = {
            "sourceText": source_text,
            "audience": audience,
            "duration": duration,
        }
        if outline is not None:
            state["outline"] = outline
        return await self.graph.ainvoke(state)
