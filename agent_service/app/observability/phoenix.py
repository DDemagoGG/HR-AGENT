from __future__ import annotations

from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from agent_service.app.config import Settings

_TRACING_CONFIGURED = False


def setup_tracing(settings: Settings) -> trace.Tracer:
    global _TRACING_CONFIGURED

    service_name = "agent_service"
    if settings.phoenix_enabled and not _TRACING_CONFIGURED:
        provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
        exporter = OTLPSpanExporter(endpoint=settings.phoenix_endpoint)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        try:
            trace.set_tracer_provider(provider)
            _TRACING_CONFIGURED = True
        except Exception:
            # Another provider may already be set in tests or parent process.
            pass

    return trace.get_tracer(service_name)


def set_span_attributes(span: Any, attributes: dict[str, Any]) -> None:
    for key, value in attributes.items():
        if value is None:
            continue
        span.set_attribute(key, value)

