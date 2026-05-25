from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from agent_service.app.graph.nodes import AnalysisNodes
from agent_service.app.graph.state import AnalysisState

_ANALYSIS_AGENTS = ("meta_extractor", "skill_matcher", "responsibility_detector", "doubt_agent")


def build_analysis_graph(
    llm_client: Any,
    tracer: Any,
    max_arbitr_iterations: int,
    max_structure_iterations: int,
    settings: Any = None,
) -> Any:
    nodes = AnalysisNodes(
        llm_client=llm_client,
        tracer=tracer,
        max_arbitr_iterations=max_arbitr_iterations,
        w_responsibilities=getattr(settings, "rating_responsibilities_weight", None) or 0.4,
        w_must_have=getattr(settings, "rating_must_have_skills_weight", None) or 0.4,
        w_important=getattr(settings, "rating_important_skills_weight", None) or 0.4,
        w_nice_to_have=getattr(settings, "rating_nice_to_have_skills_weight", None) or 0.2,
    )
    builder = StateGraph(AnalysisState)

    builder.add_node("prepare_input", nodes.prepare_input)
    builder.add_node("meta_extractor", nodes.meta_extractor)
    builder.add_node("skill_matcher", nodes.skill_matcher)
    builder.add_node("responsibility_detector", nodes.responsibility_detector)
    builder.add_node("doubt_agent", nodes.doubt_agent)
    builder.add_node("validate_structure", nodes.validate_structure)
    builder.add_node("arbitr_agent", nodes.arbitr_agent)
    builder.add_node("fail_analysis", nodes.fail_analysis)
    builder.add_node("calculate_auto_flags", nodes.calculate_auto_flags)
    builder.add_node("calculate_scoring", nodes.calculate_scoring)
    builder.add_node("short_description_builder", nodes.short_description_builder)
    builder.add_node("finalize_result", nodes.finalize_result)

    # Fan-out: prepare_input запускает всех 4 агентов параллельно
    for agent in _ANALYSIS_AGENTS:
        builder.add_edge("prepare_input", agent)

    # Fan-in: все 4 агента сходятся в validate_structure
    for agent in _ANALYSIS_AGENTS:
        builder.add_edge(agent, "validate_structure")

    def route_after_structure(state: AnalysisState) -> str | list[Send]:
        if state.get("structure_revision_requests"):
            if state.get("structure_iteration", 0) > max_structure_iterations:
                return "fail_analysis"
            agents = set(state.get("structure_revision_requests", {}))
            return [Send(agent, state) for agent in _ANALYSIS_AGENTS if agent in agents]
        return "arbitr_agent"

    def route_after_arbitr(state: AnalysisState) -> str | list[Send]:
        logic_revisions = state.get("logic_revision_requests", {})
        if not logic_revisions:
            return "calculate_auto_flags"
        if state.get("arbitr_iteration", 0) > max_arbitr_iterations:
            return "calculate_auto_flags"
        return [Send(agent, state) for agent in _ANALYSIS_AGENTS if agent in logic_revisions]

    builder.add_edge(START, "prepare_input")

    builder.add_conditional_edges(
        "validate_structure",
        route_after_structure,
        {
            "arbitr_agent": "arbitr_agent",
            "fail_analysis": "fail_analysis",
        },
    )
    builder.add_conditional_edges(
        "arbitr_agent",
        route_after_arbitr,
        {
            "calculate_auto_flags": "calculate_auto_flags",
        },
    )
    builder.add_edge("calculate_auto_flags", "calculate_scoring")
    builder.add_edge("calculate_scoring", "short_description_builder")
    builder.add_edge("short_description_builder", "finalize_result")
    builder.add_edge("finalize_result", END)

    return builder.compile()
