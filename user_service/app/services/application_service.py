import datetime
import logging
import uuid
from enum import StrEnum
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Application
from app.db.repositories.application_repository import (
    AnalysisResultData,
    ApplicationCreateData,
    ApplicationRepository,
)
from app.db.repositories.vacancy_repository import VacancyRepository
from app.kafka.producer import send_analysis_request
from app.kafka.schemas import AnalysisResultMessage
from app.storage.object_storage_client import ObjectStorageClient, build_resume_key
from app.utils.text_extractor import PDFTextExtractionError, extract_text

logger = logging.getLogger(__name__)


def _save_resume_text_locally(vacancy_id: uuid.UUID, application_id: uuid.UUID, text: str) -> None:
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path("local_resume_texts") / "vacancies" / str(vacancy_id) / f"{application_id}_{timestamp}.txt"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        logger.info("Saved resume text locally to %s", path)
    except Exception:
        logger.warning("Failed to save resume text locally to %s", path, exc_info=True)


class AcceptResumeError(StrEnum):
    VACANCY_NOT_FOUND = "VACANCY_NOT_FOUND"
    RESUME_FILE_EMPTY = "RESUME_FILE_EMPTY"
    RESUME_FILE_NOT_PDF = "RESUME_FILE_NOT_PDF"
    PDF_STORAGE_FAILED = "PDF_STORAGE_FAILED"
    TEXT_EXTRACTION_FAILED = "TEXT_EXTRACTION_FAILED"
    ANALYSIS_REQUEST_FAILED = "ANALYSIS_REQUEST_FAILED"


class AcceptResumeException(Exception):
    def __init__(self, reason: AcceptResumeError) -> None:
        self.reason = reason
        super().__init__(reason)


class ApplicationService:
    def __init__(self, session: AsyncSession) -> None:
        self._app_repo = ApplicationRepository(session)
        self._vacancy_repo = VacancyRepository(session)

    async def accept_resume(self, vacancy_id: uuid.UUID, pdf_bytes: bytes) -> Application:
        vacancy = await self._vacancy_repo.get_by_id(vacancy_id)
        if vacancy is None:
            raise AcceptResumeException(AcceptResumeError.VACANCY_NOT_FOUND)

        if not pdf_bytes:
            raise AcceptResumeException(AcceptResumeError.RESUME_FILE_EMPTY)
        if not pdf_bytes.startswith(b"%PDF"):
            raise AcceptResumeException(AcceptResumeError.RESUME_FILE_NOT_PDF)

        application_id = uuid.uuid4()
        object_key = build_resume_key(vacancy_id, application_id)

        async with ObjectStorageClient() as storage:
            try:
                await storage.upload_pdf(object_key, pdf_bytes)
            except Exception:
                logger.exception("Failed to upload PDF to storage, key=%s", object_key)
                raise AcceptResumeException(AcceptResumeError.PDF_STORAGE_FAILED)

            try:
                resume_text = extract_text(pdf_bytes)
            except PDFTextExtractionError:
                logger.warning("Failed to extract text from PDF, key=%s", object_key)
                await storage.delete_object(object_key)
                raise AcceptResumeException(AcceptResumeError.TEXT_EXTRACTION_FAILED)

            if settings.SAVE_LOCAL:
                _save_resume_text_locally(vacancy_id, application_id, resume_text)

        application = await self._app_repo.create(
            ApplicationCreateData(
                id=application_id,
                vacancy_id=vacancy_id,
                resume_pdf_object_key=object_key,
            )
        )

        try:
            await send_analysis_request(application_id, vacancy, resume_text)
        except Exception:
            logger.exception("Failed to send analysis request for application_id=%s", application_id)
            await self._app_repo.delete(application_id)
            raise AcceptResumeException(AcceptResumeError.ANALYSIS_REQUEST_FAILED)

        await self._app_repo.update_status(application_id, "sent")
        return application

    async def get_processed_applications(self, vacancy_id: uuid.UUID) -> list[Application]:
        return await self._app_repo.get_processed_by_vacancy(vacancy_id)

    async def get_application_pdf_key(self, application_id: uuid.UUID) -> str | None:
        application = await self._app_repo.get_by_id(application_id)
        if application is None:
            return None
        return application.resume_pdf_object_key

    async def handle_analysis_result(self, message: AnalysisResultMessage) -> None:
        application = await self._app_repo.get_by_id(message.application_id)

        if application is None:
            logger.error(
                "Received analysis result for unknown application_id=%s", message.application_id
            )
            return

        if message.status == "processed":
            r = message.result
            m = r.candidate_metadata
            saved = await self._app_repo.save_analysis_result(
                message.application_id,
                AnalysisResultData(
                    candidate_full_name=m.candidate_full_name,
                    candidate_total_experience_years=m.candidate_total_experience_years,
                    candidate_contacts=m.candidate_contacts,
                    candidate_education=m.candidate_education,
                    short_description=r.short_description,
                    rating=r.rating,
                    skills=r.skills,
                    similar_experience=r.similar_experience,
                    same_experience=r.same_experience,
                    red_flags=r.red_flags,
                ),
            )
            if saved is None:
                logger.warning(
                    "Duplicate analysis result for application_id=%s, skipping", message.application_id
                )
                return

            await self._app_repo.update_status(message.application_id, "processed")

        elif message.status == "failed":
            await self._app_repo.update_status(message.application_id, "failed")
