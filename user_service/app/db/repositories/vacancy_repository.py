import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Application, Vacancy


@dataclass
class VacancyCreateData:
    title: str
    required_skills: list[str]
    important_skills: list[str]
    nice_to_have_skills: list[str]
    responsibilities: list[str]
    min_experience_years: int


@dataclass
class VacancyListItem:
    id: uuid.UUID
    title: str
    created_at: datetime


class VacancyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: VacancyCreateData) -> Vacancy:
        vacancy = Vacancy(
            id=uuid.uuid4(),
            title=data.title,
            required_skills=data.required_skills,
            important_skills=data.important_skills,
            nice_to_have_skills=data.nice_to_have_skills,
            responsibilities=data.responsibilities,
            min_experience_years=data.min_experience_years,
        )
        self._session.add(vacancy)
        await self._session.flush()
        return vacancy

    async def get_list(self) -> list[VacancyListItem]:
        result = await self._session.execute(
            select(Vacancy.id, Vacancy.title, Vacancy.created_at).order_by(Vacancy.created_at.desc())
        )
        return [VacancyListItem(id=row.id, title=row.title, created_at=row.created_at) for row in result]

    async def get_by_id(self, vacancy_id: uuid.UUID) -> Vacancy | None:
        result = await self._session.execute(
            select(Vacancy).where(Vacancy.id == vacancy_id)
        )
        return result.scalar_one_or_none()

    async def delete(self, vacancy_id: uuid.UUID) -> list[str]:
        """Returns resume_pdf_object_key of related applications before deleting the vacancy."""
        keys_result = await self._session.execute(
            select(Application.resume_pdf_object_key).where(
                Application.vacancy_id == vacancy_id
            )
        )
        pdf_keys = list(keys_result.scalars().all())

        await self._session.execute(
            delete(Vacancy).where(Vacancy.id == vacancy_id)
        )
        await self._session.flush()
        return pdf_keys
