import os
from datetime import datetime, timedelta, timezone

import boto3


def required(name):
    value = os.environ.get(name, '').strip()
    if not value:
        raise RuntimeError(f'Required backup setting is missing: {name}')
    return value


def make_client(endpoint):
    return boto3.client(
        's3',
        endpoint_url=endpoint or None,
        region_name=os.environ.get('AWS_S3_REGION_NAME', 'auto'),
        aws_access_key_id=required('AWS_ACCESS_KEY_ID'),
        aws_secret_access_key=required('AWS_SECRET_ACCESS_KEY'),
    )


def delete_expired(client, bucket, prefix, cutoff):
    paginator = client.get_paginator('list_objects_v2')
    batch = []
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get('Contents', []):
            if item['LastModified'] < cutoff:
                batch.append({'Key': item['Key']})
                if len(batch) == 1000:
                    client.delete_objects(Bucket=bucket, Delete={'Objects': batch, 'Quiet': True})
                    batch = []
    if batch:
        client.delete_objects(Bucket=bucket, Delete={'Objects': batch, 'Quiet': True})


def main():
    source_bucket = required('AWS_STORAGE_BUCKET_NAME')
    backup_bucket = required('BACKUP_S3_BUCKET')
    endpoint = os.environ.get('BACKUP_S3_ENDPOINT_URL') or os.environ.get('AWS_S3_ENDPOINT_URL') or None
    media_prefix = os.environ.get('BACKUP_MEDIA_PREFIX', 'menvi/media/').strip('/') + '/'
    retention_days = int(os.environ.get('BACKUP_RETENTION_DAYS', '30'))
    if retention_days < 14:
        raise RuntimeError('BACKUP_RETENTION_DAYS must be at least 14.')

    client = make_client(endpoint)
    day = datetime.now(timezone.utc)
    dated_prefix = f'{media_prefix}{day:%Y/%m/%d}/'
    copied = 0
    paginator = client.get_paginator('list_objects_v2')
    for page in paginator.paginate(Bucket=source_bucket):
        for item in page.get('Contents', []):
            source_key = item['Key']
            destination_key = f'{dated_prefix}{source_key}'
            client.copy_object(
                Bucket=backup_bucket,
                Key=destination_key,
                CopySource={'Bucket': source_bucket, 'Key': source_key},
                MetadataDirective='COPY',
            )
            copied += 1

    marker = f'{dated_prefix}_SUCCESS'
    client.put_object(Bucket=backup_bucket, Key=marker, Body=f'{copied} objects copied\n'.encode())
    cutoff = day - timedelta(days=retention_days)
    delete_expired(client, backup_bucket, media_prefix, cutoff)
    print(f'Media snapshot completed: {copied} objects copied to {dated_prefix}')


if __name__ == '__main__':
    main()
