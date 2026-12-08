import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

import boto3
import psycopg


def required(name):
    value = os.environ.get(name, '').strip()
    if not value:
        raise RuntimeError(f'Required restore setting is missing: {name}')
    return value


def main():
    target_url = required('RESTORE_DATABASE_URL')
    object_key = required('BACKUP_OBJECT_KEY')
    bucket = required('BACKUP_S3_BUCKET')
    if required('RESTORE_CONFIRMATION') != 'I_HAVE_SELECTED_AN_EMPTY_SPARE_DATABASE':
        raise RuntimeError('Restore confirmation did not match; no database was changed.')

    target_name = unquote(urlparse(target_url).path.lstrip('/')).lower()
    if target_name == 'menvi_fashions' or not any(word in target_name for word in ('restore', 'test', 'spare')):
        raise RuntimeError('Restore is permitted only to a database named for restore, test, or spare use.')

    with psycopg.connect(target_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public'")
            if cursor.fetchone()[0]:
                raise RuntimeError('Target database is not empty; no restore was started.')

    endpoint = os.environ.get('BACKUP_S3_ENDPOINT_URL') or os.environ.get('AWS_S3_ENDPOINT_URL') or None
    client = boto3.client(
        's3', endpoint_url=endpoint,
        region_name=os.environ.get('AWS_S3_REGION_NAME', 'auto'),
        aws_access_key_id=required('AWS_ACCESS_KEY_ID'),
        aws_secret_access_key=required('AWS_SECRET_ACCESS_KEY'),
    )
    with tempfile.TemporaryDirectory(prefix='menvi-restore-test-') as temp_dir:
        dump_path = Path(temp_dir) / 'database.dump'
        client.download_file(bucket, object_key, str(dump_path))
        try:
            subprocess.run(
                ['pg_restore', '--exit-on-error', '--no-owner', '--no-privileges',
                 '--dbname', target_url, str(dump_path)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'pg_restore failed with exit code {exc.returncode}; details withheld from logs.') from None
    print(f'Restore test completed to the empty spare database: {target_name}')


if __name__ == '__main__':
    main()
