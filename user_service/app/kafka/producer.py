import logging
import uuid

from aiokafka import AIOKafkaProducer

from app.config import settings
from app.db.models import Vacancy
from app.kafka.schemas import AnalysisRequestMessage, ResumeData, VacancyData

logger = logging.getLogger(__name__)

_producer: AIOKafkaProducer | None = None


async def start_producer() -> None:
    global _producer
    _producer = AIOKafkaProducer(bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS)
    await _producer.start()
    logger.info("Kafka producer started")


async def stop_producer() -> None:
    global _producer
    if _producer is not None:
        await _producer.stop()
        _producer = None
        logger.info("Kafka producer stopped")


async def send_analysis_request(
    application_id: uuid.UUID,
    vacancy: Vacancy,
    resume_text: str,
) -> None:
    message = AnalysisRequestMessage(
        application_id=application_id,
        vacancy=VacancyData(
            title=vacancy.title,
            required_skills=vacancy.required_skills,
            important_skills=vacancy.important_skills,
            nice_to_have_skills=vacancy.nice_to_have_skills,
            responsibilities=vacancy.responsibilities,
            min_experience_years=vacancy.min_experience_years,
        ),
        resume=ResumeData(text=resume_text),
    )

    await _producer.send(
        topic=settings.KAFKA_ANALYSIS_REQUESTS_TOPIC,
        key=str(application_id).encode(),
        value=message.model_dump_json().encode(),
    )
    logger.info("Sent analysis request for application_id=%s", application_id)
