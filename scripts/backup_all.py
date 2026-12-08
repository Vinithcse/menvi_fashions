import subprocess
import sys


for script in ('backup_postgres.py', 'backup_media.py'):
    result = subprocess.run([sys.executable, f'/app/scripts/{script}'], check=False)
    if result.returncode:
        raise SystemExit(result.returncode)
