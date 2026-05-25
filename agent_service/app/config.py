from __future__ import annotations

import os
from dataclasses import dataclass


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _as_float(value: str | None, default: float | None) -> float | None:
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


@dataclass(slots=True)
class Settings:
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # --- LLM (универсальные) ---
    llm_provider: str = "gigachat"
    llm_api_key: str | None = None
    llm_model: str = "GigaChat"
    llm_base_url: str | None = None

    # --- GigaChat-специфичное ---
    gigachat_verify_ssl: bool = False
    gigachat_max_retries: int = 3
    gigachat_retry_base_seconds: float = 1.0
    gigachat_min_request_interval_seconds: float = 0.35

    # --- Observability ---
    phoenix_enabled: bool = False
    phoenix_endpoint: str = "http://phoenix:6006/v1/traces"

    # --- Graph ---
    max_arbitr_iterations: int = 2
    max_structure_iterations: int = 2
    analysis_timeout_seconds: int = 180

    # --- Transport ---
    mock_transport: str = "inmemory_mock"
    result_store_limit: int = 200

    # --- Kafka ---
    kafka_enabled: bool = False
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_analysis_requests_topic: str = "analysis_requests"
    kafka_analysis_results_topic: str = "analysis_results"
    kafka_consumer_group: str = "agent_service"

    # --- Rating weights ---
    rating_responsibilities_weight: float | None = None
    rating_must_have_skills_weight: float | None = None
    rating_important_skills_weight: float | None = None
    rating_nice_to_have_skills_weight: float | None = None

    def validate_rating_weights(self) -> None:
        wr = self.rating_responsibilities_weight
        wmh = self.rating_must_have_skills_weight
        wi = self.rating_important_skills_weight
        wnth = self.rating_nice_to_have_skills_weight

        missing = [
            name for name, val in [
                ("RATING_RESPONSIBILITIES_WEIGHT", wr),
                ("RATING_MUST_HAVE_SKILLS_WEIGHT", wmh),
                ("RATING_IMPORTANT_SKILLS_WEIGHT", wi),
                ("RATING_NICE_TO_HAVE_SKILLS_WEIGHT", wnth),
            ] if val is None
        ]
        if missing:
            raise ValueError(f"Missing required env vars: {', '.join(missing)}")

        if not (0.0 <= wr <= 1.0):
            raise ValueError(f"RATING_RESPONSIBILITIES_WEIGHT must be in [0, 1], got {wr}")
        for name, w in [
            ("RATING_MUST_HAVE_SKILLS_WEIGHT", wmh),
            ("RATING_IMPORTANT_SKILLS_WEIGHT", wi),
            ("RATING_NICE_TO_HAVE_SKILLS_WEIGHT", wnth),
        ]:
            if w < 0:
                raise ValueError(f"{name} must be >= 0, got {w}")
        skill_sum = wmh + wi + wnth
        if abs(skill_sum - 1.0) > 1e-9:
            raise ValueError(
                f"RATING_MUST_HAVE + RATING_IMPORTANT + RATING_NICE_TO_HAVE weights must sum to 1.0, got {skill_sum:.6f}"
            )

    @property
    def llm_ready(self) -> bool:
        return bool(self.llm_api_key)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            app_host=os.getenv("APP_HOST", "0.0.0.0"),
            app_port=_as_int(os.getenv("APP_PORT"), 8000),
            llm_provider=os.getenv("LLM_PROVIDER", "gigachat"),
            llm_api_key=os.getenv("LLM_API_KEY"),
            llm_model=os.getenv("LLM_MODEL", "GigaChat"),
            llm_base_url=os.getenv("LLM_BASE_URL"),
            gigachat_verify_ssl=_as_bool(os.getenv("GIGACHAT_VERIFY_SSL"), False),
            gigachat_max_retries=_as_int(os.getenv("GIGACHAT_MAX_RETRIES"), 3),
            gigachat_retry_base_seconds=_as_float(os.getenv("GIGACHAT_RETRY_BASE_SECONDS"), 1.0),
            gigachat_min_request_interval_seconds=_as_float(
                os.getenv("GIGACHAT_MIN_REQUEST_INTERVAL_SECONDS"), 0.35
            ),
            phoenix_enabled=_as_bool(os.getenv("PHOENIX_ENABLED"), False),
            phoenix_endpoint=os.getenv("PHOENIX_ENDPOINT", "http://phoenix:6006/v1/traces"),
            max_arbitr_iterations=_as_int(os.getenv("MAX_ARBITR_ITERATIONS"), 2),
            max_structure_iterations=_as_int(os.getenv("MAX_STRUCTURE_ITERATIONS"), 2),
            analysis_timeout_seconds=_as_int(os.getenv("ANALYSIS_TIMEOUT_SECONDS"), 180),
            mock_transport=os.getenv("MOCK_TRANSPORT", "inmemory_mock"),
            result_store_limit=_as_int(os.getenv("RESULT_STORE_LIMIT"), 200),
            kafka_enabled=_as_bool(os.getenv("KAFKA_ENABLED"), False),
            kafka_bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
            kafka_analysis_requests_topic=os.getenv("KAFKA_ANALYSIS_REQUESTS_TOPIC", "analysis_requests"),
            kafka_analysis_results_topic=os.getenv("KAFKA_ANALYSIS_RESULTS_TOPIC", "analysis_results"),
            kafka_consumer_group=os.getenv("KAFKA_CONSUMER_GROUP", "agent_service"),
            rating_responsibilities_weight=_as_float(os.getenv("RATING_RESPONSIBILITIES_WEIGHT"), None),
            rating_must_have_skills_weight=_as_float(os.getenv("RATING_MUST_HAVE_SKILLS_WEIGHT"), None),
            rating_important_skills_weight=_as_float(os.getenv("RATING_IMPORTANT_SKILLS_WEIGHT"), None),
            rating_nice_to_have_skills_weight=_as_float(os.getenv("RATING_NICE_TO_HAVE_SKILLS_WEIGHT"), None),
        )
