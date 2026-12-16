#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
python3 - <<'PY'
from pathlib import Path
import secrets, base64

target = Path('.env')
if target.exists():
    print('Existing .env kept. Check ADMIN_PASSWORD, SECRET_KEY and COOKIE_SECURE before starting.')
else:
    settings = {
        'ADMIN_PASSWORD': secrets.token_urlsafe(24),
        'SECRET_KEY': secrets.token_hex(32),
        'COOKIE_SECURE': 'true',
        'ADMIN_TOTP_SECRET': base64.b32encode(secrets.token_bytes(20)).decode(),
    }
    lines = Path('.env.example').read_text().splitlines()
    with target.open('x') as output:
        for line in lines:
            key = line.partition('=')[0]
            print(f'{key}={settings[key]}' if key in settings else line, file=output)
    print('Created a private .env for HTTPS. Enroll ADMIN_TOTP_SECRET in an authenticator before signing in.')
PY
