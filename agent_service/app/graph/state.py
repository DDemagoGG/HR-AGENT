from __future__ import annotations

from typing import Any

from typing_extensions import TypedDict


class AnalysisState(TypedDict, total=False):
    application_id: str
    vacancy: dict[str, Any]
    resume_text: str
    metadata_result: dict[str, Any]
    skill_match_result: dict[str, Any]
    responsibility_result: list[dict[str, Any]]
    doubt_result: list[dict[str, Any]]
    structure_revision_requests: dict[str, list[dict[str, str]]]
    logic_revision_requests: dict[str, list[dict[str, str]]]
    scoring_result: dict[str, Any]
    short_description: str
    final_result: dict[str, Any]
    structure_iteration: int
    arbitr_iteration: int
