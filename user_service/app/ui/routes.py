import logging
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.templating import Jinja2Templates

from app.db.session import AsyncSession, get_db_session
from app.schemas.api import ErrorDetail, ErrorResponse, VacancyCreateRequest
from app.services.application_service import ApplicationService
from app.services.vacancy_service import CreateVacancyData, VacancyService, VacancyValidationError
from app.storage.object_storage_client import ObjectStorageClient

logger = logging.getLogger(__name__)

router = APIRouter()
templates: Jinja2Templates | None = None  # injected from main.py


def _404(request: Request) -> Response:
    return templates.TemplateResponse("errors/404.html", {"request": request}, status_code=404)


# ─── Root ────────────────────────────────────────────────────────────────────

@router.get("/")
async def index():
    return RedirectResponse("/vacancies", status_code=303)


# ─── Vacancies ───────────────────────────────────────────────────────────────

@router.get("/vacancies")
async def vacancy_list(request: Request, session: AsyncSession = Depends(get_db_session)):
    service = VacancyService(session)
    vacancies = await service.get_vacancies()
    return templates.TemplateResponse("vacancies/list.html", {"request": request, "vacancies": vacancies})


@router.get("/vacancies/new")
async def vacancy_new(request: Request):
    return templates.TemplateResponse(
        "vacancies/new.html",
        {
            "request": request,
            "form": {
                "title": "",
                "required_skills": [],
                "important_skills": [],
                "nice_to_have_skills": [],
                "responsibilities": [],
                "min_experience_years": None,
            },
            "errors": {},
        },
    )


@router.post("/vacancies")
async def vacancy_create(body: VacancyCreateRequest, session: AsyncSession = Depends(get_db_session)):
    service = VacancyService(session)
    try:
        vacancy = await service.create_vacancy(
            CreateVacancyData(
                title=body.title,
                required_skills=body.required_skills,
                important_skills=body.important_skills,
                nice_to_have_skills=body.nice_to_have_skills,
                responsibilities=body.responsibilities,
                min_experience_years=body.min_experience_years,
            )
        )
    except VacancyValidationError as e:
        error = ErrorResponse(
            error=ErrorDetail(
                code="VACANCY_VALIDATION_ERROR",
                message="Vacancy form contains invalid data",
                details={"fields": {"error": str(e)}},
            )
        )
        return JSONResponse(status_code=400, content=error.model_dump())

    await session.commit()
    return JSONResponse(
        status_code=201,
        content={
            "vacancy": {
                "id": str(vacancy.id),
                "title": vacancy.title,
                "required_skills": vacancy.required_skills,
                "important_skills": vacancy.important_skills,
                "nice_to_have_skills": vacancy.nice_to_have_skills,
                "responsibilities": vacancy.responsibilities,
                "min_experience_years": vacancy.min_experience_years,
                "created_at": vacancy.created_at.isoformat(),
            },
            "redirect_url": "/vacancies",
        },
    )


@router.get("/vacancies/{vacancy_id}")
async def vacancy_detail(
    request: Request, vacancy_id: uuid.UUID, session: AsyncSession = Depends(get_db_session)
):
    service = VacancyService(session)
    vacancy = await service.get_vacancy(vacancy_id)
    if vacancy is None:
        return _404(request)
    return templates.TemplateResponse(
        "vacancies/detail.html", {"request": request, "vacancy": vacancy}
    )


@router.post("/vacancies/{vacancy_id}/delete")
async def vacancy_delete(
    request: Request, vacancy_id: uuid.UUID, session: AsyncSession = Depends(get_db_session)
):
    service = VacancyService(session)
    vacancy = await service.get_vacancy(vacancy_id)
    if vacancy is None:
        return _404(request)
    await service.delete_vacancy(vacancy_id)
    await session.commit()
    return RedirectResponse("/vacancies", status_code=303)


# ─── Applications ─────────────────────────────────────────────────────────────

@router.get("/vacancies/{vacancy_id}/applications")
async def application_list(
    request: Request, vacancy_id: uuid.UUID, session: AsyncSession = Depends(get_db_session)
):
    vacancy_service = VacancyService(session)
    vacancy = await vacancy_service.get_vacancy(vacancy_id)
    if vacancy is None:
        return _404(request)

    app_service = ApplicationService(session)
    applications = await app_service.get_processed_applications(vacancy_id)
    return templates.TemplateResponse(
        "applications/list.html",
        {"request": request, "vacancy": vacancy, "applications": applications},
    )


@router.get("/applications/{application_id}/resume")
async def application_resume(
    request: Request, application_id: uuid.UUID, session: AsyncSession = Depends(get_db_session)
):
    app_service = ApplicationService(session)
    pdf_key = await app_service.get_application_pdf_key(application_id)
    if pdf_key is None:
        return _404(request)

    try:
        async with ObjectStorageClient() as storage:
            pdf_bytes = await storage.download_pdf(pdf_key)
    except Exception:
        logger.exception("Failed to download PDF for application_id=%s", application_id)
        return templates.TemplateResponse(
            "errors/file_unavailable.html", {"request": request}, status_code=500
        )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=\"resume.pdf\""},
    )
