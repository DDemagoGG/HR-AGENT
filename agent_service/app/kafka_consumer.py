from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

from aiokafka import AIOKafkaConsumer

from agent_service.app.schemas import AnalysisRequest

logger = logging.getLogger(__name__)


class KafkaAnalysisConsumer:
    """Читает запросы анализа из Kafka и передаёт их в обработчик."""

    def __init__(
        self,
        bootstrap_servers: str,
        topic: str,
        group_id: str,
        on_message: Callable[[AnalysisRequest], Awaitable[None]],
    ) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._topic = topic
        self._group_id = group_id
        self._on_message = on_message
        self._consumer: AIOKafkaConsumer | None = None
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._consumer = AIOKafkaConsumer(
            self._topic,
            bootstrap_servers=self._bootstrap_servers,
            group_id=self._group_id,
            auto_offset_reset="earliest",
            enable_auto_commit=True,
            value_deserializer=lambda v: __import__("json").loads(v.decode()),
        )
        await self._consumer.start()
        logger.info(
            "Kafka consumer started, broker=%s topic=%s group=%s",
            self._bootstrap_servers,
            self._topic,
            self._group_id,
        )
        self._task = asyncio.create_task(self._consume_loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._consumer is not None:
            await self._consumer.stop()
            self._consumer = None
            logger.info("Kafka consumer stopped")

    async def _consume_loop(self) -> None:
        assert self._consumer is not None
        try:
            async for msg in self._consumer:
                await self._handle_message(msg.value)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Kafka consumer loop crashed")

    async def _handle_message(self, payload: dict) -> None:
        print("GET MESSAGE")
        application_id = payload.get("application_id", "<unknown>")
        try:
            request = AnalysisRequest.model_validate(payload)
        except Exception:
            logger.exception("Failed to parse AnalysisRequest, application_id=%s", application_id)
            return

        logger.info("Received application_id=%s", request.application_id)
        await self._on_message(request)
