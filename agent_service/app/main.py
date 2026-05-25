from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

import uvicorn

from fastapi import FastAPI, HTTPException

from agent_service.app.config import Settings
from agent_service.app.graph.builder import build_analysis_graph
from agent_service.app.kafka_consumer import KafkaAnalysisConsumer
from agent_service.app.kafka_producer import InMemoryKafkaProducer, KafkaResultProducer
from agent_service.app.llm.client import BaseLLMClient, create_llm_client
from agent_service.app.observability.phoenix import setup_tracing
from agent_service.app.routers.debug import router as debug_router
from agent_service.app.schemas import AnalysisRequest
from agent_service.app.service import AnalysisService


logger = logging.getLogger(__name__)

def create_app(settings: Settings | None = None, llm_client: BaseLLMClient | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate_rating_weights()
    tracer = setup_tracing(settings)
    llm_client = llm_client or create_llm_client(settings, tracer)

    graph = build_analysis_graph(
        llm_client=llm_client,
        tracer=tracer,
        max_arbitr_iterations=settings.max_arbitr_iterations,
        max_structure_iterations=settings.max_structure_iterations,
        settings=settings,
    )
    analysis_service = AnalysisService(
        graph=graph,
        llm_client=llm_client,
        tracer=tracer,
        analysis_timeout_seconds=settings.analysis_timeout_seconds,
    )

    if settings.kafka_enabled:
        result_producer: KafkaResultProducer | InMemoryKafkaProducer = KafkaResultProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
            topic=settings.kafka_analysis_results_topic,
        )

        async def handle_request(request: AnalysisRequest) -> None:
            try:
                result = await analysis_service.analyze(request)
                await result_producer.send(result.model_dump(mode="json"))
                logger.info(
                    "Published result application_id=%s status=%s",
                    request.application_id,
                    result.status,
                )
            except Exception:
                logger.exception("Failed to analyze or publish result, application_id=%s", request.application_id)

        kafka_consumer: KafkaAnalysisConsumer | None = KafkaAnalysisConsumer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
            topic=settings.kafka_analysis_requests_topic,
            group_id=settings.kafka_consumer_group,
            on_message=handle_request,
        )
    else:
        result_producer = InMemoryKafkaProducer(limit=settings.result_store_limit)
        kafka_consumer = None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.kafka_enabled:
            await result_producer.start()
            await kafka_consumer.start()
        try:
            yield
        finally:
            if settings.kafka_enabled:
                await kafka_consumer.stop()
                await result_producer.stop()

    app = FastAPI(
        title="Resume Analysis Agent Service",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(debug_router)
    app.state.settings = settings
    app.state.llm_client = llm_client
    app.state.analysis_service = analysis_service
    app.state.producer = result_producer

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "llm_ready": analysis_service.llm_ready,
            "phoenix_enabled": settings.phoenix_enabled,
            "kafka_enabled": settings.kafka_enabled,
        }

    @app.post("/mock/analysis/request")
    async def analysis_request_sync(payload: AnalysisRequest) -> dict[str, Any]:
        result = await analysis_service.analyze(payload)
        data = result.model_dump(mode="json")
        if isinstance(result_producer, InMemoryKafkaProducer):
            result_producer.send(data)
        return data

    @app.get("/mock/analysis/result/{application_id}")
    def get_analysis_result(application_id: str) -> dict[str, Any]:
        if not isinstance(result_producer, InMemoryKafkaProducer):
            raise HTTPException(status_code=400, detail="Mock endpoints unavailable when Kafka is enabled.")
        result = result_producer.get(application_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Result not found.")
        return result

    @app.get("/mock/analysis/results")
    def list_analysis_results() -> dict[str, Any]:
        if not isinstance(result_producer, InMemoryKafkaProducer):
            raise HTTPException(status_code=400, detail="Mock endpoints unavailable when Kafka is enabled.")
        return {"results": result_producer.list_results()}

    return app


app = create_app()


if __name__ == "__main__":
    settings = Settings.from_env()
    uvicorn.run(
        "agent_service.app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,
    )
