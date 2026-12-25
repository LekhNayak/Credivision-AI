"""File storage. Local disk in development. S3 (Mumbai) when deployed (D-10)."""

from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.crypto import sign


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key is outside the storage folder")
        return path

    def put(self, key: str, data: bytes, mime: str) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self.path(key).read_bytes()

    def signed_url(self, key: str, mime: str, ttl_seconds: int = 300) -> str:
        return f"/api/v1/files/{sign({'key': key, 'mime': mime}, 'file', ttl_seconds)}"

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


class S3Storage:
    """Needs the `s3` extra and a private bucket. Not used in v1's local-only setup (OD-06)."""

    def __init__(self, settings: Settings) -> None:
        import boto3

        self.bucket = settings.s3_bucket
        self.client: Any = boto3.client("s3", region_name=settings.s3_region)

    def put(self, key: str, data: bytes, mime: str) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=mime,
            ServerSideEncryption="AES256",
        )

    def get(self, key: str) -> bytes:
        body: bytes = self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        return body

    def signed_url(self, key: str, mime: str, ttl_seconds: int = 300) -> str:
        url: str = self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key, "ResponseContentType": mime},
            ExpiresIn=ttl_seconds,
        )
        return url

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)
