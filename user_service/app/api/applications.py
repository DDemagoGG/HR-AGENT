import logging
import uuid

from fastapi import APIRouter, Depends, UploadFile
from fastapi.responses import JSONResponse

from app.api import API_V1_PREFIX
from app.db.session import AsyncSession, get_db_session
from app.kafka.schemas import AnalysisResultMessage
from app.schemas.api import ApplicationAcceptedResponse, ErrorDetail, ErrorResponse
from app.services.application_service import AcceptResumeError, AcceptResumeException, ApplicationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix=API_V1_PREFIX)

_ERROR_STATUS: dict[str, int] = {
    AcceptResumeError.VACANCY_NOT_FOUND.value: 404,
    AcceptResumeError.RESUME_FILE_EMPTY.value: 400,
    AcceptResumeError.RESUME_FILE_NOT_PDF.value: 415,
    AcceptResumeError.TEXT_EXTRACTION_FAILED.value: 422,
    AcceptResumeError.PDF_STORAGE_FAILED.value: 503,
    AcceptResumeError.ANALYSIS_REQUEST_FAILED.value: 503,
}


def _error(code: str, message: str, details: dict | None = None) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, details=details or {}))
    status = _ERROR_STATUS.get(code, 500)
    return JSONResponse(status_code=status, content=body.model_dump())


@router.post(
    "/vacancies/{vacancy_id}/upload_resume",
    status_code=202,
    response_model=ApplicationAcceptedResponse,
)
async def upload_resume(
    vacancy_id: uuid.UUID,
    resume_file: UploadFile | None = None,
    session: AsyncSession = Depends(get_db_session),
):
    if resume_file is None:
        return _error("RESUME_FILE_REQUIRED", "Field resume_file is required")

    pdf_bytes = await resume_file.read()

    service = ApplicationService(session)
    try:
        application = await service.accept_resume(vacancy_id, pdf_bytes)
    except AcceptResumeException as e:
        details = {}
        if e.reason == AcceptResumeError.VACANCY_NOT_FOUND:
            details = {"vacancy_id": str(vacancy_id)}
        return _error(e.reason, e.reason.replace("_", " ").capitalize(), details)
    except Exception:
        logger.exception("Unexpected error while accepting resume for vacancy_id=%s", vacancy_id)
        return _error("INTERNAL_ERROR", "Unexpected internal error", {})

    await session.commit()

    return ApplicationAcceptedResponse(
        application_id=application.id,
        vacancy_id=application.vacancy_id,
        status=application.status,
    )


@router.post("/test/analysis_result", status_code=200)
async def test_receive_analysis_result(
    message: AnalysisResultMessage,
    session: AsyncSession = Depends(get_db_session),
):
    service = ApplicationService(session)
    await service.handle_analysis_result(message)
    await session.commit()
    return {"ok": True}
