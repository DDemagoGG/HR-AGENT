import uuid
from dataclasses import dataclass

from datetime import datetime

from sqlalchemy import delete as sa_delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager

from app.db.models import AnalysisResult, Application


@dataclass
class ApplicationCreateData:
    id: uuid.UUID
    vacancy_id: uuid.UUID
    resume_pdf_object_key: str


@dataclass
class AnalysisResultData:
    candidate_full_name: str
    candidate_total_experience_years: int
    candidate_contacts: str
    candidate_education: str
    short_description: str
    rating: int
    skills: list[str]
    similar_experience: list[str]
    same_experience: list[str]
    red_flags: list[str]


class ApplicationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: ApplicationCreateData) -> Application:
        application = Application(
            id=data.id,
            vacancy_id=data.vacancy_id,
            status="sent",
            resume_pdf_object_key=data.resume_pdf_object_key,
        )
        self._session.add(application)
        await self._session.flush()
        return application

    async def update_status(self, application_id: uuid.UUID, status: str) -> None:

        await self._session.execute(
            update(Application)
            .where(Application.id == application_id)
            .values(status=status, updated_at=datetime.utcnow())
        )
        await self._session.flush()

    async def save_analysis_result(
        self, application_id: uuid.UUID, data: AnalysisResultData
    ) -> AnalysisResult | None:
        """Returns None if result already exists (idempotent duplicate)."""
        record = AnalysisResult(
            id=uuid.uuid4(),
            application_id=application_id,
            candidate_full_name=data.candidate_full_name,
            candidate_total_experience_years=data.candidate_total_experience_years,
            candidate_contacts=data.candidate_contacts,
            candidate_education=data.candidate_education,
            short_description=data.short_description,
            rating=data.rating,
            skills=data.skills,
            similar_experience=data.similar_experience,
            same_experience=data.same_experience,
            red_flags=data.red_flags,
            red_flags_count=len(data.red_flags),
        )
        self._session.add(record)
        try:
            await self._session.flush()
        except IntegrityError:
            await self._session.rollback()
            return None
        return record

    async def delete(self, application_id: uuid.UUID) -> None:
        await self._session.execute(
            sa_delete(Application).where(Application.id == application_id)
        )
        await self._session.flush()

    async def get_by_id(self, application_id: uuid.UUID) -> Application | None:
        result = await self._session.execute(
            select(Application).where(Application.id == application_id)
        )
        return result.scalar_one_or_none()

    async def get_processed_by_vacancy(self, vacancy_id: uuid.UUID) -> list[Application]:
        result = await self._session.execute(
            select(Application)
            .where(Application.vacancy_id == vacancy_id, Application.status == "processed")
            .join(Application.analysis_result)
            .options(contains_eager(Application.analysis_result))
            .order_by(
                AnalysisResult.rating.desc(),
                AnalysisResult.red_flags_count.asc(),
            )
        )
        return list(result.scalars().unique().all())

