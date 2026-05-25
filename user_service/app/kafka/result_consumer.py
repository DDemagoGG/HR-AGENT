import asyncio
import logging

from aiokafka import AIOKafkaConsumer
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.session import AsyncSessionLocal
from app.kafka.schemas import AnalysisResultMessage
from app.services.application_service import ApplicationService

logger = logging.getLogger(__name__)

_consumer_task: asyncio.Task | None = None


async def _process_message(session: AsyncSession, raw_value: bytes) -> None:
    try:
        message = AnalysisResultMessage.model_validate_json(raw_value)
    except ValidationError as e:
        logger.error("Invalid analysis result message: %s", e)
        return

    service = ApplicationService(session)
    await service.handle_analysis_result(message)
    await session.commit()


async def _consume_loop() -> None:
    consumer = AIOKafkaConsumer(
        settings.KAFKA_ANALYSIS_RESULTS_TOPIC,
        bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
        group_id=settings.KAFKA_CONSUMER_GROUP,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
    )
    await consumer.start()
    logger.info("Kafka result consumer started")
    try:
        async for msg in consumer:
            try:
                async with AsyncSessionLocal() as session:
                    await _process_message(session, msg.value)
                await consumer.commit()
            except Exception:
                logger.exception(
                    "Failed to process analysis result message, topic=%s partition=%s offset=%s",
                    msg.topic, msg.partition, msg.offset,
                )
    finally:
        await consumer.stop()
        logger.info("Kafka result consumer stopped")


async def start_consumer() -> None:
    global _consumer_task
    _consumer_task = asyncio.create_task(_consume_loop())


async def stop_consumer() -> None:
    global _consumer_task
    if _consumer_task is not None:
        _consumer_task.cancel()
        try:
            await _consumer_task
        except asyncio.CancelledError:
            pass
        _consumer_task = None
