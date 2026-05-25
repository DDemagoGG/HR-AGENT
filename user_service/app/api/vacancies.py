import logging

from fastapi import APIRouter, Depends

from app.api import API_V1_PREFIX
from app.db.session import AsyncSession, get_db_session
from app.schemas.api import VacancyListItemResponse
from app.services.vacancy_service import VacancyService

logger = logging.getLogger(__name__)

router = APIRouter(prefix=API_V1_PREFIX)


@router.get("/vacancies", response_model=list[VacancyListItemResponse])
async def vacancy_list(session: AsyncSession = Depends(get_db_session)):
    service = VacancyService(session)
    vacancies = await service.get_vacancies()
    return vacancies
