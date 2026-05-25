from __future__ import annotations

import json
import logging
from collections import OrderedDict
from typing import Any

from aiokafka import AIOKafkaProducer

logger = logging.getLogger(__name__)


class KafkaResultProducer:
    """Реальный Kafka-продюсер для публикации результатов анализа."""

    def __init__(self, bootstrap_servers: str, topic: str) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._topic = topic
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap_servers,
            value_serializer=lambda v: json.dumps(v, default=str).encode(),
        )
        await self._producer.start()
        logger.info("Kafka producer started, broker=%s", self._bootstrap_servers)

    async def stop(self) -> None:
        if self._producer is not None:
            await self._producer.stop()
            self._producer = None
            logger.info("Kafka producer stopped")

    async def send(self, payload: dict[str, Any]) -> None:
        if self._producer is None:
            raise RuntimeError("KafkaResultProducer is not started.")
        await self._producer.send_and_wait(self._topic, value=payload)
        logger.debug("Published result to topic=%s application_id=%s", self._topic, payload.get("application_id"))


class InMemoryKafkaProducer:
    """Mock-продюсер для локальной разработки и тестирования через HTTP-эндпоинты."""

    def __init__(self, limit: int = 200) -> None:
        self._limit = max(1, limit)
        self._storage: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def send(self, payload: dict[str, Any]) -> None:
        key = str(payload.get("application_id", ""))
        self._storage[key] = payload
        self._storage.move_to_end(key)
        while len(self._storage) > self._limit:
            self._storage.popitem(last=False)

    def get(self, application_id: str) -> dict[str, Any] | None:
        result = self._storage.get(str(application_id))
        return dict(result) if result is not None else None

    def list_results(self) -> list[dict[str, Any]]:
        return [dict(item) for item in reversed(self._storage.values())]
