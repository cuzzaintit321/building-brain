"""Security and reliability regression tests across backend, app, FacilityGuard, and snapshot recovery."""
from __future__ import annotations

import base64
import importlib.util
import json
import stat
import zipfile
from pathlib import Path

import httpx
import pyotp
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def _load_backend(monkeypatch, tmp_path: Path, **env_overrides):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('ADMIN_PASSWORD', env_overrides.pop('ADMIN_PASSWORD', 'strong-admin-pass-1234'))
    monkeypatch.setenv('SECRET_KEY', env_overrides.pop('SECRET_KEY', 's' * 40))
    monkeypatch.setenv('COOKIE_SECURE', env_overrides.pop('COOKIE_SECURE', 'true'))
    monkeypatch.setenv('WORKSPACE_USERS', env_overrides.pop('WORKSPACE_USERS', '{}'))
    monkeypatch.delenv('ADMIN_TOTP_SECRET', raising=False)
    monkeypatch.delenv('APP_ENV', raising=False)
    for k, v in env_overrides.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location(
        f'backend_sec_{tmp_path.name}', ROOT / 'backend' / 'main.py'
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_production_mode_rejects_weak_or_placeholder_secrets(tmp_path, monkeypatch):
    for bad_secret, bad_password in [
        ('short', 'strong-admin-pass-1234'),
        ('s' * 40, 'short'),
        ('s' * 40, 'changeme'),
        ('REPLACE_WITH_SECRET', 'strong-admin-pass-1234'),
    ]:
        with pytest.raises(RuntimeError):
            _load_backend(
                monkeypatch,
                tmp_path,
                APP_ENV='production',
                SECRET_KEY=bad_secret,
                ADMIN_PASSWORD=bad_password,
            )


def test_backend_security_headers_cookie_flags_and_health(tmp_path, monkeypatch):
    module = _load_backend(monkeypatch, tmp_path, APP_ENV='production')
    with TestClient(module.app, base_url='https://testserver') as client:
        assert client.get('/health').status_code == 200
        assert client.get('/health/ready').status_code == 200
        assert client.get('/openapi.json').status_code == 404
        assert client.get('/docs').status_code == 404

        home = client.get('/')
        assert home.status_code == 200
        assert home.headers['x-content-type-options'] == 'nosniff'
        assert home.headers['x-frame-options'] == 'DENY'
        assert home.headers['referrer-policy'] == 'same-origin'
        assert home.headers['cross-origin-opener-policy'] == 'same-origin'
        assert 'content-security-policy' in home.headers
        assert 'strict-transport-security' in home.headers

        resp = client.post('/api/login', json={'password': 'strong-admin-pass-1234'})
        assert resp.status_code == 200
        cookie_header = resp.headers.get('set-cookie', '').lower()
        assert 'httponly' in cookie_header
        assert 'samesite=lax' in cookie_header
        assert 'secure' in cookie_header

        assert client.post('/api/properties', json={'name': 'Cross'}, headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403


def test_backend_upload_sanitization_and_path_traversal_protection(tmp_path, monkeypatch):
    module = _load_backend(monkeypatch, tmp_path)
    with TestClient(module.app, base_url='https://testserver') as client:
        assert client.post('/api/login', json={'password': 'strong-admin-pass-1234'}).is_success
        pid = client.post('/api/properties', json={'name': 'North'}).json()['id']

        assert client.get('/api/notes', params={'property_id': 99999}).status_code == 404

        uploaded = client.post(
            '/api/documents',
            data={'property_id': pid},
            files={'file': ('..\\..\\manual.txt', b'Verified safety notes.')},
        )
        assert uploaded.status_code == 201 or uploaded.status_code == 200
        did = uploaded.json()['id']
        assert uploaded.json()['name'] == 'manual.txt'

        dl = client.get(f'/api/documents/{did}/download')
        assert dl.status_code == 200
        assert dl.headers['content-security-policy'] == 'sandbox'

        # Missing physical file returns 404 cleanly rather than 500.
        stored_name = module.row('SELECT filename FROM documents WHERE id=?', (did,))['filename']
        (module.UPLOADS / stored_name).unlink()
        assert client.get(f'/api/documents/{did}/download').status_code == 404

        # Tampered DB filename outside UPLOADS is rejected cleanly.
        with module.db() as c:
            c.execute('UPDATE documents SET filename=? WHERE id=?', ('../../etc/passwd', did))
        assert client.get(f'/api/documents/{did}/download').status_code == 404
        assert client.delete(f'/api/documents/{did}').status_code == 404


def test_backend_enroll_rate_limit(tmp_path, monkeypatch):
    module = _load_backend(monkeypatch, tmp_path)
    with TestClient(module.app, base_url='https://testserver') as client:
        seed = pyotp.random_base32()
        payload = {
            'token': 'a' * 48,
            'password': 'valid-long-password-123',
            'seed': seed,
            'code': pyotp.TOTP(seed).now(),
        }
        statuses = [client.post('/api/enroll', json=payload).status_code for _ in range(21)]
        assert statuses[:20] == [400] * 20
        assert statuses[20] == 429


def test_app_basic_auth_and_security_headers(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('APP_PASSWORD', 'testing-password')
    monkeypatch.setenv('APP_USER', 'admin')
    monkeypatch.setenv('AI_PROVIDER', 'none')
    from app.main import app

    with TestClient(app) as anon:
        assert anon.get('/healthz').status_code == 200
        assert anon.get('/health/ready').status_code == 200
        for path in ('/', '/facilityguard', '/api/overview', '/api/facilityguard/overview?property_id=1'):
            res = anon.get(path)
            assert res.status_code == 401
            assert res.headers['x-content-type-options'] == 'nosniff'
            assert res.headers['x-frame-options'] == 'DENY'


def test_app_upload_traversal_and_facilityguard_csv_neutralization(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('APP_PASSWORD', 'testing-password')
    monkeypatch.setenv('APP_USER', 'admin')
    monkeypatch.setenv('AI_PROVIDER', 'none')
    from app.db import db
    from app.main import app

    headers = {'Authorization': 'Basic ' + base64.b64encode(b'admin:testing-password').decode()}
    with TestClient(app, headers=headers) as client:
        pid = client.post('/api/properties', json={'name': 'Alpha'}).json()['id']
        bid = client.post('/api/buildings', json={'property_id': pid, 'name': 'Main'}).json()['id']

        assert client.post('/api/documents/upload', data={'property_id': pid}, files={'file': ('.pdf', b'abc')}).status_code == 422

        up = client.post(
            '/api/documents/upload',
            data={'property_id': pid, 'building_id': str(bid)},
            files={'file': ('..\\..\\guide.txt', b'Boiler shutdown procedure.')},
        )
        assert up.status_code == 201
        doc_id = up.json()['id']
        assert up.json()['filename'] == 'guide.txt'

        with db() as con:
            con.execute('UPDATE documents SET filename=? WHERE id=?', ('../escape.txt', doc_id))
        assert client.get(f'/api/documents/{doc_id}/file').status_code == 404
        assert client.delete(f'/api/documents/{doc_id}').status_code == 404
        with db() as con:
            assert con.execute('SELECT id FROM documents WHERE id=?', (doc_id,)).fetchone() is not None

        wo = client.post(
            '/api/facilityguard/work-orders',
            json={'property_id': pid, 'building_id': bid, 'title': '=CMD("calc")', 'description': '+1+1'},
        )
        assert wo.status_code == 201
        csv_resp = client.get('/api/facilityguard/report.csv', params={'property_id': pid})
        assert csv_resp.status_code == 200
        assert "'=CMD" in csv_resp.text
        assert "'+1+1" in csv_resp.text


def test_app_ai_rejects_unsafe_url_schemes(monkeypatch):
    from app.ai import ask_llm

    sample = [{'reference': 1, 'source_label': 'manual.txt', 'scope': 'This building', 'page_number': 1, 'body': 'Valve V-1.'}]
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setenv('OLLAMA_BASE_URL', 'file:///etc/passwd')
    answer, mode, err = ask_llm('Where is V-1?', sample)
    assert mode == 'search'
    assert err is not None and 'AI synthesis unavailable' in err
    assert 'Valve V-1' in answer

    called = {}

    class FakeClient:
        def __init__(self, **kwargs):
            called['kwargs'] = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            raise httpx.ConnectError('offline')

    monkeypatch.setenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434')
    monkeypatch.setattr(httpx, 'Client', FakeClient)
    _, mode2, _ = ask_llm('Where is V-1?', sample)
    assert mode2 == 'search'
    assert called['kwargs']['timeout'] == 35.0
    assert called['kwargs']['follow_redirects'] is False


def test_snapshot_rejects_zip_slip_and_symlinks(tmp_path):
    from snapshot import restore

    zip_slip = tmp_path / 'slip.zip'
    with zipfile.ZipFile(zip_slip, 'w') as zf:
        zf.writestr('../escape.txt', b'owned')
        zf.writestr('manifest.json', json.dumps({'../escape.txt': '0' * 64}))
    with pytest.raises(ValueError):
        restore(zip_slip, tmp_path / 'out1')
    assert not (tmp_path / 'out1').exists()
    assert not (tmp_path / 'escape.txt').exists()

    sym_zip = tmp_path / 'sym.zip'
    with zipfile.ZipFile(sym_zip, 'w') as zf:
        info = zipfile.ZipInfo('uploads/link')
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, '/etc/passwd')
        zf.writestr('manifest.json', json.dumps({}))
    with pytest.raises(ValueError):
        restore(sym_zip, tmp_path / 'out2')
    assert not (tmp_path / 'out2').exists()
