from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from agent_service.app.graph.prompts import (
    doubt_agent_prompt,
    meta_extractor_prompt,
    responsibility_detector_prompt,
    skill_matcher_prompt,
)
from agent_service.app.graph.validation import (
    DoubtAgentLLMOutput,
    MetaExtractorLLMOutput,
    ResponsibilityDetectorLLMOutput,
    SkillMatcherLLMOutput,
    normalize_responsibility_output,
    normalize_skill_output,
)

router = APIRouter(prefix="/debug/agent", tags=["debug"])


def _llm_client(request: Request) -> Any:
    client = request.app.state.llm_client
    if not getattr(client, "available", False):
        raise HTTPException(status_code=503, detail="LLM client is not available.")
    return client


# ──────────────────────────────────────────────
# Request bodies
# ──────────────────────────────────────────────

class MetaExtractorRequest(BaseModel):
    resume_text: str


class SkillMatcherRequest(BaseModel):
    resume_text: str
    must_have: list[str] = []
    important: list[str] = []
    nice_to_have: list[str] = []


class ResponsibilityDetectorRequest(BaseModel):
    resume_text: str
    responsibilities: list[str]


class DoubtAgentRequest(BaseModel):
    resume_text: str


# ──────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────

@router.post("/meta-extractor")
async def debug_meta_extractor(body: MetaExtractorRequest, request: Request) -> dict[str, Any]:
    llm = _llm_client(request)
    prompt = meta_extractor_prompt(body.resume_text)
    result: MetaExtractorLLMOutput = await llm.invoke_structured_async(prompt, MetaExtractorLLMOutput)
    return result.model_dump()


@router.post("/skill-matcher")
async def debug_skill_matcher(body: SkillMatcherRequest, request: Request) -> dict[str, Any]:
    llm = _llm_client(request)
    prompt = skill_matcher_prompt(body.resume_text, body.must_have, body.important, body.nice_to_have)
    raw: SkillMatcherLLMOutput = await llm.invoke_structured_async(prompt, SkillMatcherLLMOutput)
    vacancy = {
        "required_skills": body.must_have,
        "important_skills": body.important,
        "nice_to_have_skills": body.nice_to_have,
    }
    normalized = normalize_skill_output(vacancy, raw)
    return {k: [item.model_dump() for item in v] for k, v in normalized.items()}


@router.post("/responsibility-detector")
async def debug_responsibility_detector(body: ResponsibilityDetectorRequest, request: Request) -> dict[str, Any]:
    llm = _llm_client(request)
    prompt = responsibility_detector_prompt(body.resume_text, body.responsibilities)
    raw: ResponsibilityDetectorLLMOutput = await llm.invoke_structured_async(prompt, ResponsibilityDetectorLLMOutput)
    vacancy = {"responsibilities": body.responsibilities}
    normalized = normalize_responsibility_output(vacancy, raw)
    return {"responsibilities": [item.model_dump() for item in normalized]}


@router.post("/doubt-agent")
async def debug_doubt_agent(body: DoubtAgentRequest, request: Request) -> dict[str, Any]:
    llm = _llm_client(request)
    prompt = doubt_agent_prompt(body.resume_text)
    result: DoubtAgentLLMOutput = await llm.invoke_structured_async(prompt, DoubtAgentLLMOutput)
    return result.model_dump()
