from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field



class ResumeData(BaseModel):
    text: str


class VacancyPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    title: str | None = None
    required_skills: list[str] = Field(default_factory=list)
    important_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    min_experience_years: int | None = None


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    application_id: uuid.UUID
    vacancy: VacancyPayload
    resume: ResumeData



class ExperienceItem(BaseModel):
    place: str = ""
    position: str = ""
    start_date: str = ""
    end_date: str = ""


class CandidateMetadata(BaseModel):
    full_name: str = "Unknown"
    total_exp_years: int = 0
    contacts: str = ""
    education: str = ""
    experience: list[ExperienceItem] = Field(default_factory=list)


class SkillMatchItem(BaseModel):
    skill: str
    found: bool
    contexts: list[str] = Field(default_factory=list)
    evidence: str = ""


class SkillsAnalysis(BaseModel):
    required_skills: list[SkillMatchItem] = Field(default_factory=list)
    important_skills: list[SkillMatchItem] = Field(default_factory=list)
    nice_to_have_skills: list[SkillMatchItem] = Field(default_factory=list)


class ResponsibilityItem(BaseModel):
    responsibility_text: str
    candidate_expirience: int = Field(ge=0, le=2)
    contexts: list[str] = Field(default_factory=list)
    evidence: str = ""


class RedFlagItem(BaseModel):
    flag_code: str
    description: str
    evidence: str = ""
    contexts: list[str] = Field(default_factory=list)


class ScoringPayload(BaseModel):
    rating: int
    must_have_count: int
    important_count: int
    nice_to_have_count: int
    responsibilities_count: int
    red_flags_count: int



class ResultCandidateMetadata(BaseModel):
    candidate_full_name: str
    candidate_total_experience_years: int
    candidate_contacts: str
    candidate_education: str


class AnalysisResultData(BaseModel):
    candidate_metadata: ResultCandidateMetadata
    short_description: str
    rating: int
    skills: list[str]
    similar_experience: list[str]
    same_experience: list[str]
    red_flags: list[str]


class AnalysisSuccessPayload(BaseModel):
    application_id: uuid.UUID
    status: Literal["processed"] = "processed"
    result: AnalysisResultData


class AnalysisErrorPayload(BaseModel):
    application_id: uuid.UUID
    status: Literal["failed"] = "failed"
    result: None = None


class StoredResultPayload(BaseModel):
    application_id: Any
    payload: dict[str, Any]
