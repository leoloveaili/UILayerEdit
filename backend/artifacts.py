"""Immutable S3 objects and a disposable, hash-verified file cache."""
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


class ArtifactUnavailable(Exception):
    pass


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def matches_record(path, sha, size):
    try:
        return path.stat().st_size == size and file_hash(path) == sha
    except (FileNotFoundError, IsADirectoryError):
        return False


class S3Artifacts:
    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    @classmethod
    def from_env(cls):
        bucket = os.getenv("GAMEUI_S3_BUCKET")
        if not bucket:
            return None
        client = boto3.client(
            "s3", endpoint_url=os.getenv("GAMEUI_S3_ENDPOINT") or None,
            region_name=os.getenv("GAMEUI_S3_REGION") or "us-east-1",
            aws_access_key_id=os.getenv("GAMEUI_S3_ACCESS_KEY") or None,
            aws_secret_access_key=os.getenv("GAMEUI_S3_SECRET_KEY") or None,
            config=Config(signature_version="s3v4", connect_timeout=4, read_timeout=30,
                          retries={"total_max_attempts": 3}, s3={"addressing_style": "path"}),
        )
        return cls(client, bucket)

    def upload(self, project, run, path, sha):
        key = f"projects/{project}/runs/{run}/sha256/{sha}"
        try:
            with path.open("rb") as data:
                self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        except (ClientError, BotoCoreError) as error:
            raise ArtifactUnavailable("对象存储写入失败。请检查存储服务配置。") from error
        return key, sha, path.stat().st_size

    def materialize(self, record, target):
        target = Path(target)
        sha, size = record["sha256"], record["size_bytes"]
        if matches_record(target, sha, size):
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with NamedTemporaryFile(dir=target.parent, delete=False) as output:
                tmp = Path(output.name)
                self.client.download_fileobj(self.bucket, record["object_key"], output)
            if not matches_record(tmp, sha, size):
                raise ArtifactUnavailable("制品完整性校验失败。")
            try:
                os.replace(tmp, target)
            except PermissionError as error:
                # Windows may refuse to replace a verified copy opened by a concurrent reader.
                if not matches_record(target, sha, size):
                    raise ArtifactUnavailable("制品缓存暂时无法更新。") from error
        except (ClientError, BotoCoreError) as error:
            raise ArtifactUnavailable("对象存储读取失败。请检查存储服务与对象。") from error
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
        return target
