from __future__ import annotations

import asyncio
import json
import re
import time
from abc import ABC, abstractmethod
from typing import Any, TypeVar

from opentelemetry.trace import StatusCode
from pydantic import BaseModel

from agent_service.app.config import Settings

TModel = TypeVar("TModel", bound=BaseModel)


class LLMConfigurationError(RuntimeError):
    pass


class LLMInvocationError(RuntimeError):
    pass


class LLMRateLimitError(RuntimeError):
    pass


# --- Приватные хелперы ---

def _set_token_attributes(span: Any, message: Any) -> None:
    try:
        usage = getattr(message, "usage_metadata", None)
        if usage is None:
            resp_meta = getattr(message, "response_metadata", {}) or {}
            usage = resp_meta.get("usage") or resp_meta.get("token_usage")
        if usage is None:
            return
        if isinstance(usage, dict):
            inp = usage.get("input_tokens") or usage.get("prompt_tokens", 0)
            out = usage.get("output_tokens") or usage.get("completion_tokens", 0)
            total = usage.get("total_tokens", inp + out)
        else:
            inp = getattr(usage, "input_tokens", None) or getattr(usage, "prompt_tokens", 0)
            out = getattr(usage, "output_tokens", None) or getattr(usage, "completion_tokens", 0)
            total = getattr(usage, "total_tokens", inp + out)
        span.set_attribute("llm.token_count.prompt", int(inp))
        span.set_attribute("llm.token_count.completion", int(out))
        span.set_attribute("llm.token_count.total", int(total))
    except Exception:
        pass


def _extract_json_fragment(raw: str) -> dict[str, Any]:
    cleaned = re.sub(r"```(?:json)?\s*", "", raw).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    if start != -1:
        try:
            obj, _ = json.JSONDecoder().raw_decode(cleaned, start)
            return obj
        except json.JSONDecodeError:
            pass
    raise json.JSONDecodeError("No valid JSON object found", raw, 0)


# --- Базовый интерфейс ---

class BaseLLMClient(ABC):
    @property
    @abstractmethod
    def available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def invoke_structured(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        raise NotImplementedError

    @abstractmethod
    async def invoke_structured_async(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        raise NotImplementedError


class UnavailableLLMClient(BaseLLMClient):
    def __init__(self, reason: str) -> None:
        self.reason = reason

    @property
    def available(self) -> bool:
        return False

    def invoke_structured(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        raise LLMConfigurationError(self.reason)

    async def invoke_structured_async(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        raise LLMConfigurationError(self.reason)


class FakeLLMClient(BaseLLMClient):
    def __init__(self, responder: Any) -> None:
        self._responder = responder

    @property
    def available(self) -> bool:
        return True

    def invoke_structured(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        payload = self._responder(prompt=prompt, schema=schema, metadata=metadata or {})
        return schema.model_validate(payload)

    async def invoke_structured_async(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        return self.invoke_structured(prompt, schema, metadata)


# --- Универсальная реализация ---

class LLMClient(BaseLLMClient):
    def __init__(
        self,
        model: Any,
        model_name: str,
        tracer: Any,
        max_retries: int = 0,
        retry_base_seconds: float = 1.0,
        min_request_interval: float = 0.0,
    ) -> None:
        self._model = model
        self._model_name = model_name
        self._tracer = tracer
        self._max_retries = max(0, max_retries)
        self._retry_base = max(0.1, retry_base_seconds)
        self._min_interval = max(0.0, min_request_interval)
        self._last_call = 0.0

    @property
    def available(self) -> bool:
        return True

    # --- Rate limiting ---

    def _throttle(self) -> None:
        if self._min_interval <= 0:
            return
        elapsed = time.monotonic() - self._last_call
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_call = time.monotonic()

    async def _throttle_async(self) -> None:
        if self._min_interval <= 0:
            return
        elapsed = time.monotonic() - self._last_call
        if elapsed < self._min_interval:
            await asyncio.sleep(self._min_interval - elapsed)
        self._last_call = time.monotonic()

    # --- Retry ---

    @staticmethod
    def _is_rate_limited(exc: Exception) -> bool:
        text = str(exc).lower()
        return "429" in text or "too many requests" in text or "rate limit" in text

    def _with_retry(self, fn: Any, schema_name: str) -> Any:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            self._throttle()
            try:
                return fn()
            except Exception as exc:
                if not self._is_rate_limited(exc):
                    raise
                last_error = exc
                if attempt < self._max_retries:
                    time.sleep(self._retry_base * (2 ** attempt))
        raise LLMRateLimitError(
            f"Rate limit hit for schema {schema_name}. "
            f"Retries exhausted ({self._max_retries + 1} attempts): {last_error}"
        )

    async def _with_retry_async(self, fn: Any, schema_name: str) -> Any:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            await self._throttle_async()
            try:
                return await fn()
            except Exception as exc:
                if not self._is_rate_limited(exc):
                    raise
                last_error = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(self._retry_base * (2 ** attempt))
        raise LLMRateLimitError(
            f"Rate limit hit for schema {schema_name}. "
            f"Retries exhausted ({self._max_retries + 1} attempts): {last_error}"
        )

    # --- Вызов модели ---

    def _parse_message(self, message: Any, schema: type[TModel]) -> TModel:
        content = getattr(message, "content", message)
        if isinstance(content, list):
            content = "\n".join(str(item) for item in content)
        payload = _extract_json_fragment(str(content))
        return schema.model_validate(payload)

    def _call(self, prompt: str, schema: type[TModel]) -> tuple[TModel, Any]:
        if hasattr(self._model, "with_structured_output"):
            try:
                runnable = self._model.with_structured_output(schema)
                response = self._with_retry(lambda: runnable.invoke(prompt), schema.__name__)
                return schema.model_validate(response), response
            except LLMRateLimitError:
                raise
            except Exception:
                pass

        raw_str = "<not captured>"
        try:
            message = self._with_retry(lambda: self._model.invoke(prompt), schema.__name__)
            raw_str = str(getattr(message, "content", message))
            return self._parse_message(message, schema), message
        except LLMRateLimitError:
            raise
        except Exception as exc:
            raise LLMInvocationError(
                f"Failed to parse LLM output for schema {schema.__name__}: {exc}\nRaw: {raw_str!r}"
            ) from exc

    async def _call_async(self, prompt: str, schema: type[TModel]) -> tuple[TModel, Any]:
        if hasattr(self._model, "with_structured_output"):
            try:
                runnable = self._model.with_structured_output(schema)
                if hasattr(runnable, "ainvoke"):
                    response = await self._with_retry_async(lambda: runnable.ainvoke(prompt), schema.__name__)
                else:
                    response = await self._with_retry_async(
                        lambda: asyncio.to_thread(runnable.invoke, prompt), schema.__name__
                    )
                return schema.model_validate(response), response
            except LLMRateLimitError:
                raise
            except Exception:
                pass

        raw_str = "<not captured>"
        try:
            message = await self._with_retry_async(
                lambda: asyncio.to_thread(self._model.invoke, prompt), schema.__name__
            )
            raw_str = str(getattr(message, "content", message))
            return self._parse_message(message, schema), message
        except LLMRateLimitError:
            raise
        except Exception as exc:
            raise LLMInvocationError(
                f"Failed to parse LLM output for schema {schema.__name__}: {exc}\nRaw: {raw_str!r}"
            ) from exc

    # --- Публичный интерфейс ---

    def invoke_structured(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        with self._tracer.start_as_current_span("llm.invoke_structured") as span:
            span.set_attribute("openinference.span.kind", "LLM")
            span.set_attribute("llm.model_name", self._model_name)
            span.set_attribute("output_schema", schema.__name__)
            span.set_attribute("input.value", prompt)
            t0 = time.monotonic()
            try:
                result, message = self._call(prompt, schema)
                _set_token_attributes(span, message)
                raw_content = getattr(message, "content", None)
                if raw_content is not None:
                    span.set_attribute("llm.raw_response", str(raw_content))
                    span.set_attribute("output.value", str(raw_content))
                return result
            except Exception as exc:
                span.set_status(StatusCode.ERROR, str(exc))
                raise
            finally:
                span.set_attribute("duration_ms", int((time.monotonic() - t0) * 1000))

    async def invoke_structured_async(self, prompt: str, schema: type[TModel], metadata: dict[str, Any] | None = None) -> TModel:
        with self._tracer.start_as_current_span("llm.invoke_structured") as span:
            span.set_attribute("openinference.span.kind", "LLM")
            span.set_attribute("llm.model_name", self._model_name)
            span.set_attribute("output_schema", schema.__name__)
            span.set_attribute("input.value", prompt)
            t0 = time.monotonic()
            try:
                result, message = await self._call_async(prompt, schema)
                _set_token_attributes(span, message)
                raw_content = getattr(message, "content", None)
                if raw_content is not None:
                    span.set_attribute("llm.raw_response", str(raw_content))
                    span.set_attribute("output.value", str(raw_content))
                return result
            except Exception as exc:
                span.set_status(StatusCode.ERROR, str(exc))
                raise
            finally:
                span.set_attribute("duration_ms", int((time.monotonic() - t0) * 1000))


def create_llm_client(settings: Settings, tracer: Any) -> BaseLLMClient:
    provider = settings.llm_provider.lower().strip()

    if provider == "gigachat":
        if not settings.llm_api_key:
            return UnavailableLLMClient("GigaChat credentials are missing. Set LLM_API_KEY.")
        try:
            from langchain_gigachat.chat_models import GigaChat
            kwargs: dict[str, Any] = dict(
                credentials=settings.llm_api_key,
                model=settings.llm_model,
                verify_ssl_certs=settings.gigachat_verify_ssl,
            )
            if settings.llm_base_url:
                kwargs["base_url"] = settings.llm_base_url
            model = GigaChat(**kwargs)
        except Exception as exc:
            return UnavailableLLMClient(f"Failed to initialize GigaChat: {exc}")
        return LLMClient(
            model=model,
            model_name=settings.llm_model,
            tracer=tracer,
            max_retries=settings.gigachat_max_retries,
            retry_base_seconds=settings.gigachat_retry_base_seconds,
            min_request_interval=settings.gigachat_min_request_interval_seconds,
        )

    if provider == "openai":
        if not settings.llm_api_key:
            return UnavailableLLMClient("OpenAI API key is missing. Set LLM_API_KEY.")
        try:
            from langchain_openai import ChatOpenAI
            kwargs = dict(model=settings.llm_model, api_key=settings.llm_api_key)
            if settings.llm_base_url:
                kwargs["base_url"] = settings.llm_base_url
            model = ChatOpenAI(**kwargs)
        except Exception as exc:
            return UnavailableLLMClient(f"Failed to initialize OpenAI client: {exc}")
        return LLMClient(model=model, model_name=settings.llm_model, tracer=tracer)

    return UnavailableLLMClient(
        f"Unsupported LLM_PROVIDER={settings.llm_provider!r}. Supported: 'gigachat', 'openai'."
    )
