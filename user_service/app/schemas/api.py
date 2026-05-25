import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class VacancyListItemResponse(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime


class VacancyCreateRequest(BaseModel):
    title: str
    required_skills: list[str] = Field(min_length=1)
    important_skills: list[str] = Field(min_length=1)
    nice_to_have_skills: list[str] = Field(min_length=1)
    responsibilities: list[str] = Field(min_length=1)
    min_experience_years: int = Field(ge=0)


class ApplicationAcceptedResponse(BaseModel):
    application_id: uuid.UUID
    vacancy_id: uuid.UUID
    status: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ErrorResponse(BaseModel):
    error: ErrorDetail
