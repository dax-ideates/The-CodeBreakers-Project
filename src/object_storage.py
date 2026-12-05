"""Private S3-compatible storage for hosted uploads and conversations."""

import os
from contextlib import closing, contextmanager
from functools import lru_cache


class StorageError(RuntimeError):
    pass


class StorageConflict(StorageError):
    pass


@contextmanager
def _translate_errors():
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        yield
    except ClientError as error:
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status == 404:
            raise FileNotFoundError("Stored object was not found.") from None
        if status in {409, 412}:
            raise StorageConflict("The stored object changed. Try again.") from None
        raise StorageError("Private storage request failed.") from None
    except BotoCoreError:
        raise StorageError("Private storage is unavailable.") from None


class ObjectStorage:
    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    def upload_url(self, key, size):
        with _translate_errors():
            return self.client.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": key,
                    "ContentType": "application/pdf",
                    "ContentLength": size,
                    "IfNoneMatch": "*",
                },
                ExpiresIn=300,
            )

    def read(self, key, limit):
        with _translate_errors():
            result = self.client.get_object(Bucket=self.bucket, Key=key)
            with closing(result["Body"]) as body:
                if result["ContentLength"] > limit:
                    raise ValueError("Stored object exceeds the size limit.")
                data = body.read(limit + 1)
                if len(data) > limit:
                    raise ValueError("Stored object exceeds the size limit.")
                return data, result["ETag"]

    def write_version(self, key, data, version=None):
        condition = {"IfNoneMatch": "*"} if version is None else {"IfMatch": version}
        with _translate_errors():
            self.client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType="application/json", **condition
            )

    def remove(self, key):
        with _translate_errors():
            self.client.delete_object(Bucket=self.bucket, Key=key)


@lru_cache(maxsize=1)
def object_storage():
    import boto3
    from botocore.config import Config

    bucket = os.getenv("CLEARCLAUSE_S3_BUCKET")
    access_key = os.getenv("CLEARCLAUSE_S3_ACCESS_KEY_ID")
    secret_key = os.getenv("CLEARCLAUSE_S3_SECRET_ACCESS_KEY")
    if not all((bucket, access_key, secret_key)):
        raise StorageError("Private storage is not configured.")

    client = boto3.client(
        "s3",
        endpoint_url=os.getenv("CLEARCLAUSE_S3_ENDPOINT_URL") or None,
        region_name=os.getenv("CLEARCLAUSE_S3_REGION") or None,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"} if os.getenv("CLEARCLAUSE_S3_ENDPOINT_URL") else {},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=5,
            read_timeout=20,
        ),
    )
    return ObjectStorage(client, bucket)
