import os
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3


def required(name):
    value = os.environ.get(name, '').strip()
    if not value:
        raise RuntimeError(f'Required backup setting is missing: {name}')
    return value


def s3_client():
    endpoint = os.environ.get('BACKUP_S3_ENDPOINT_URL') or os.environ.get('AWS_S3_ENDPOINT_URL') or None
    return boto3.client(
        's3',
        endpoint_url=endpoint,
        region_name=os.environ.get('AWS_S3_REGION_NAME', 'auto'),
        aws_access_key_id=required('AWS_ACCESS_KEY_ID'),
        aws_secret_access_key=required('AWS_SECRET_ACCESS_KEY'),
    )


def prune(client, bucket, prefix, retention_days):
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    paginator = client.get_paginator('list_objects_v2')
    expired = []
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get('Contents', []):
            if item['LastModified'] < cutoff:
                expired.append({'Key': item['Key']})
                if len(expired) == 1000:
                    client.delete_objects(Bucket=bucket, Delete={'Objects': expired, 'Quiet': True})
                    expired = []
    if expired:
        client.delete_objects(Bucket=bucket, Delete={'Objects': expired, 'Quiet': True})


def main():
    database_url = required('DATABASE_URL')
    bucket = required('BACKUP_S3_BUCKET')
    prefix = os.environ.get('BACKUP_S3_PREFIX', 'menvi/postgres/').strip('/') + '/'
    retention_days = int(os.environ.get('BACKUP_RETENTION_DAYS', '30'))
    if retention_days < 14:
        raise RuntimeError('BACKUP_RETENTION_DAYS must be at least 14.')

    now = datetime.now(timezone.utc)
    key = f"{prefix}{now:%Y/%m/%d}/menvi-{now:%Y%m%dT%H%M%SZ}.dump"
    client = s3_client()
    with tempfile.TemporaryDirectory(prefix='menvi-db-backup-') as temp_dir:
        dump_path = Path(temp_dir) / 'database.dump'
        try:
            subprocess.run(
                ['pg_dump', '--format=custom', '--no-owner', '--no-privileges',
                 '--file', str(dump_path), '--dbname', database_url],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'pg_dump failed with exit code {exc.returncode}; details withheld from logs.') from None
        client.upload_file(str(dump_path), bucket, key)
        result = client.head_object(Bucket=bucket, Key=key)
        if result.get('ContentLength') != dump_path.stat().st_size:
            raise RuntimeError('Uploaded PostgreSQL backup size verification failed.')
        print(f'PostgreSQL backup uploaded and size-verified: {key} ({dump_path.stat().st_size} bytes)')
    prune(client, bucket, prefix, retention_days)


if __name__ == '__main__':
    main()
