import logging
import uuid
from types import TracebackType

import aiobotocore.session

from app.config import settings

logger = logging.getLogger(__name__)


def build_resume_key(vacancy_id: uuid.UUID, application_id: uuid.UUID) -> str:
    return f"vacancies/{vacancy_id}/{application_id}.pdf"


class ObjectStorageClient:
    def __init__(self) -> None:
        session = aiobotocore.session.get_session()
        self._client_ctx = session.create_client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
        )
        self._client = None

    async def __aenter__(self) -> "ObjectStorageClient":
        self._client = await self._client_ctx.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self._client_ctx.__aexit__(exc_type, exc_val, exc_tb)
        self._client = None

    async def upload_pdf(self, object_key: str, file_bytes: bytes) -> None:
        await self._client.put_object(
            Bucket=settings.RESUME_PDF_BUCKET,
            Key=object_key,
            Body=file_bytes,
            ContentType="application/pdf",
        )

    async def download_pdf(self, object_key: str) -> bytes:
        response = await self._client.get_object(
            Bucket=settings.RESUME_PDF_BUCKET, Key=object_key
        )
        async with response["Body"] as stream:
            return await stream.read()

    async def delete_object(self, object_key: str) -> None:
        try:
            await self._client.delete_object(
                Bucket=settings.RESUME_PDF_BUCKET, Key=object_key
            )
        except Exception:
            logger.warning("Failed to delete object %s, skipping", object_key)
