import asyncio

from app.providers.demo_provider import DemoProvider
from app.services.agent_orchestrator import ExplainMotionAgentOrchestrator


def test_langgraph_agent_pipeline_runs_all_delivery_stages():
    orchestrator = ExplainMotionAgentOrchestrator(DemoProvider())

    state = asyncio.run(
        orchestrator.run(
            "A payment is authorized and then confirmed.",
            "Business audience",
            60,
        )
    )

    assert state["storyboard"].scenes
    assert all(scene.motionPlan and scene.motionPlan.fallbackUsed for scene in state["storyboard"].scenes)
    assert state["stages"] == [
        "content-understanding",
        "storyboard",
        "scene-decomposition",
        "animation-planning",
        "audio-alignment",
        "validation",
        "delivery",
    ]
    assert state["timeline"]["events"]
