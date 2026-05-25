from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str

    KAFKA_BOOTSTRAP_SERVERS: str = "localhost:9092"
    KAFKA_ANALYSIS_REQUESTS_TOPIC: str = "analysis-requests"
    KAFKA_ANALYSIS_RESULTS_TOPIC: str = "analysis-results"
    KAFKA_CONSUMER_GROUP: str = "user-service-group"

    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str
    S3_SECRET_KEY: str
    RESUME_PDF_BUCKET: str = "resumes"
    SAVE_LOCAL: bool = False

    LOG_LEVEL: str = "INFO"


settings = Settings()
