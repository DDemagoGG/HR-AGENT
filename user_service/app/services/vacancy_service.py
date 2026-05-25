import logging
import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Vacancy
from app.db.repositories.vacancy_repository import VacancyCreateData, VacancyListItem, VacancyRepository
from app.storage.object_storage_client import ObjectStorageClient

logger = logging.getLogger(__name__)


class VacancyValidationError(Exception):
    pass


@dataclass
class CreateVacancyData:
    title: str
    required_skills: list[str]
    important_skills: list[str]
    nice_to_have_skills: list[str]
    responsibilities: list[str]
    min_experience_years: int


class VacancyService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = VacancyRepository(session)

    async def create_vacancy(self, data: CreateVacancyData) -> Vacancy:
        if not data.title.strip():
            raise VacancyValidationError("title must not be empty")
        if data.min_experience_years < 0:
            raise VacancyValidationError("min_experience_years must be >= 0")
        if not data.required_skills:
            raise VacancyValidationError("required_skills must not be empty")
        if not data.important_skills:
            raise VacancyValidationError("important_skills must not be empty")
        if not data.nice_to_have_skills:
            raise VacancyValidationError("nice_to_have_skills must not be empty")
        if not data.responsibilities:
            raise VacancyValidationError("responsibilities must not be empty")

        return await self._repo.create(
            VacancyCreateData(
                title=data.title.strip(),
                required_skills=data.required_skills,
                important_skills=data.important_skills,
                nice_to_have_skills=data.nice_to_have_skills,
                responsibilities=data.responsibilities,
                min_experience_years=data.min_experience_years,
            )
        )

    async def get_vacancies(self) -> list[VacancyListItem]:
        return await self._repo.get_list()

    async def get_vacancy(self, vacancy_id: uuid.UUID) -> Vacancy | None:
        return await self._repo.get_by_id(vacancy_id)

    async def delete_vacancy(self, vacancy_id: uuid.UUID) -> None:
        pdf_keys = await self._repo.delete(vacancy_id)

        async with ObjectStorageClient() as storage:
            for key in pdf_keys:
                await storage.delete_object(key)
