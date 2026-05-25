from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from agent_service.app.schemas import ExperienceItem, RedFlagItem, ResponsibilityItem, SkillMatchItem


IGNORED_VACANCY_FIELDS = {"required_experience_years", "experience_years"}


class MetaExtractorLLMOutput(BaseModel):
    full_name: str = "Unknown"
    contacts: str = ""
    education: str = ""
    experience: list[ExperienceItem] = Field(default_factory=list)


class SkillMatchLLMItem(BaseModel):
    skill_id: int
    found: bool = False
    evidence: str = ""


class SkillMatcherLLMOutput(BaseModel):
    required_skills: list[SkillMatchLLMItem] = Field(default_factory=list)
    important_skills: list[SkillMatchLLMItem] = Field(default_factory=list)
    nice_to_have_skills: list[SkillMatchLLMItem] = Field(default_factory=list)


class ResponsibilityLLMItem(BaseModel):
    requirement_id: int
    candidate_expirience: int = Field(default=0, ge=0, le=2)
    evidence: str = ""


class ResponsibilityDetectorLLMOutput(BaseModel):
    responsibilities: list[ResponsibilityLLMItem] = Field(default_factory=list)


class DoubtAgentLLMItem(BaseModel):
    flag_code: str
    evidence: str = ""


class DoubtAgentLLMOutput(BaseModel):
    red_flags: list[DoubtAgentLLMItem] = Field(default_factory=list)


class ExperienceRevisionLLMItem(BaseModel):
    index: int = -1
    place: str = ""
    position: str = ""
    start_date: str = ""
    end_date: str = ""


class MetaExtractorRevisionLLMOutput(BaseModel):
    experience: list[ExperienceRevisionLLMItem] = Field(default_factory=list)


class ArbitrRevisionItem(BaseModel):
    target_id: str = ""
    explanation: str = ""


class ArbitrAgentLLMOutput(BaseModel):
    revision_requests: dict[str, list[ArbitrRevisionItem]] = Field(default_factory=dict)


class ShortDescriptionLLMOutput(BaseModel):
    short_description: str



def _normalize_skill_group(skills: list[str], items: list[SkillMatchLLMItem]) -> list[SkillMatchItem]:
    index = {item.skill_id: item for item in items}
    result = []
    for skill_id, skill_text in enumerate(skills):
        found = index.get(skill_id)
        if found is None:
            result.append(SkillMatchItem(skill=skill_text, found=False, evidence=""))
        else:
            result.append(SkillMatchItem(
                skill=skill_text,
                found=found.found,
                evidence=found.evidence,
            ))
    return result


def normalize_skill_output(
    vacancy: dict[str, Any],
    raw: SkillMatcherLLMOutput,
) -> list[SkillMatchItem]:
    required = _normalize_skill_group(vacancy.get("required_skills", []), raw.required_skills)
    important = _normalize_skill_group(vacancy.get("important_skills", []), raw.important_skills)
    nice_to_have = _normalize_skill_group(vacancy.get("nice_to_have_skills", []), raw.nice_to_have_skills)
    return {"required_skills": required, "important_skills": important, "nice_to_have_skills": nice_to_have}


def normalize_responsibility_output(
    vacancy: dict[str, Any],
    raw: ResponsibilityDetectorLLMOutput,
) -> list[ResponsibilityItem]:
    required = vacancy.get("responsibilities", [])
    index = {item.requirement_id: item for item in raw.responsibilities}
    normalized: list[ResponsibilityItem] = []
    for req_id, text in enumerate(required):
        found = index.get(req_id)
        if found is None:
            normalized.append(ResponsibilityItem(
                responsibility_text=text,
                candidate_expirience=0,
                evidence="",
            ))
        else:
            normalized.append(ResponsibilityItem(
                responsibility_text=text,
                candidate_expirience=found.candidate_expirience,
                evidence=found.evidence,
            ))
    return normalized

