from __future__ import annotations

from typing import Any

from agent_service.app.graph.utils import build_failed_payload
from agent_service.app.llm.client import LLMConfigurationError, LLMInvocationError, LLMRateLimitError
from agent_service.app.schemas import AnalysisErrorPayload, AnalysisRequest, AnalysisSuccessPayload


class AnalysisService:
    def __init__(self, graph: Any, llm_client: Any, tracer: Any, analysis_timeout_seconds: int = 180) -> None:
        self._graph = graph
        self._llm_client = llm_client
        self._tracer = tracer
        self._analysis_timeout_seconds = analysis_timeout_seconds

    @property
    def llm_ready(self) -> bool:
        return bool(getattr(self._llm_client, "available", False))

    async def analyze(self, request: AnalysisRequest) -> AnalysisSuccessPayload | AnalysisErrorPayload:
        with self._tracer.start_as_current_span("analysis.run") as span:
            span.set_attribute("application_id", str(request.application_id))
            span.set_attribute("timeout_seconds", self._analysis_timeout_seconds)

            try:
                initial_state = {
                    "application_id": str(request.application_id),
                    "vacancy": request.vacancy.model_dump(),
                    "resume_text": request.resume.text,
                    "iteration": 0,
                    "warnings": [],
                    "structure_revision_requests": {},
                    "logic_revision_requests": {},
                }
                final_state = await self._graph.ainvoke(initial_state, {"recursion_limit": 64})
                final_payload = final_state.get("final_result")
                if final_payload is None:
                    raise RuntimeError("Graph did not produce final_result.")
                span.set_attribute("final_status", "processed")
                span.set_attribute("arbitration_iterations", final_state.get("iteration", 0))
                return AnalysisSuccessPayload.model_validate(final_payload)
            except LLMConfigurationError as exc:
                span.set_attribute("final_status", "failed")
                span.set_attribute("failure_reason", f"LLM_CONFIG_ERROR: {exc}")
                return AnalysisErrorPayload.model_validate(
                    build_failed_payload(request.application_id)
                )
            except LLMInvocationError as exc:
                span.set_attribute("final_status", "failed")
                span.set_attribute("failure_reason", f"LLM_INVOCATION_ERROR: {exc}")
                return AnalysisErrorPayload.model_validate(
                    build_failed_payload(request.application_id)
                )
            except LLMRateLimitError as exc:
                span.set_attribute("final_status", "failed")
                span.set_attribute("failure_reason", f"LLM_RATE_LIMIT: {exc}")
                return AnalysisErrorPayload.model_validate(
                    build_failed_payload(request.application_id)
                )
            except Exception as exc:
                span.set_attribute("final_status", "failed")
                span.set_attribute("failure_reason", f"ANALYSIS_FAILED: {exc}")
                return AnalysisErrorPayload.model_validate(
                    build_failed_payload(request.application_id)
                )
