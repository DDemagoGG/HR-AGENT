import uuid
from typing import Literal

from pydantic import BaseModel, Field


class VacancyData(BaseModel):
    title: str
    required_skills: list[str] = Field(min_length=1)
    important_skills: list[str] = Field(min_length=1)
    nice_to_have_skills: list[str] = Field(min_length=1)
    responsibilities: list[str] = Field(min_length=1)
    min_experience_years: int


class ResumeData(BaseModel):
    text: str = Field(min_length=1)


class AnalysisRequestMessage(BaseModel):
    application_id: uuid.UUID
    vacancy: VacancyData
    resume: ResumeData


class CandidateMetadata(BaseModel):
    candidate_full_name: str
    candidate_total_experience_years: int
    candidate_contacts: str
    candidate_education: str


class AnalysisResultData(BaseModel):
    candidate_metadata: CandidateMetadata
    short_description: str
    rating: int = Field(ge=0, le=100)
    skills: list[str]
    similar_experience: list[str]
    same_experience: list[str]
    red_flags: list[str]


class AnalysisResultMessage(BaseModel):
    application_id: uuid.UUID
    status: Literal["processed", "failed"]
    result: AnalysisResultData | None = None
