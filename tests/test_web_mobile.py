import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient


def test_shared_records_and_order_conflict(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('ADMIN_PASSWORD', 'workspace-test')
    monkeypatch.setenv('SECRET_KEY', 'integration-only')
    monkeypatch.setenv('COOKIE_SECURE', 'true')
    spec = importlib.util.spec_from_file_location('shared_test', Path(__file__).resolve().parents[1]/'backend/main.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with TestClient(module.app, base_url='https://testserver') as web, \
            TestClient(module.app, base_url='https://testserver') as mobile:
        assert 'sync-workspace' in web.get('/').text
        assert mobile.patch('/api/orders/1/status', json={}).status_code == 401
        assert mobile.get('/api/sync').status_code == 401
        for client in (web, mobile):
            assert client.post('/api/login', json={'password': 'workspace-test'}).is_success
        def revision(client):
            response = client.get('/api/sync')
            assert response.headers['cache-control']=='no-store'
            return response.json()['revision']
        start = revision(mobile)
        pid = web.post('/api/properties', json={'name': 'South'}).json()['id']
        assert revision(mobile)>start
        assert any(p['id']==pid for p in mobile.get('/api/properties').json())
        order = {'property_id': pid, 'title': 'Fix leak'}
        before = revision(web)
        oid = mobile.post('/api/orders', json=order).json()['id']
        assert revision(web)>before
        url = f'/api/orders/{oid}'
        assert web.put(url, json=dict(order, assignee='Lee')).is_success
        change = {'property_id': pid, 'previous': 'Open', 'status': 'In Progress'}
        assert mobile.patch(url + '/status', json={**change, 'property_id': pid + 1}).status_code == 409
        assert mobile.patch(url+'/status', json=change).is_success
        last = revision(mobile)
        assert web.put(url, json=dict(order,previous_status='Open')).status_code == 409
        assert mobile.patch(url+'/status', json=change).status_code == 409
        assert revision(web)==last
        assert mobile.patch(url+'/status', json=dict(change,previous='In Progress',status='Completed')).is_success
        row = web.get(f'/api/orders?property_id={pid}').json()[0]
        assert row['assignee']=='Lee' and row['completed_at'] and row['status']=='Completed'
        assert mobile.post('/api/notes', data={'property_id':pid,'text':'Done'}).is_success
        assert web.get(f'/api/notes?property_id={pid}').json()[0]['text']=='Done'
        assert mobile.post('/api/logout').is_success
        assert mobile.get('/api/properties').status_code==401
        assert web.get('/api/properties').is_success


def test_security_headers_and_asset_scope(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('ADMIN_PASSWORD', 'workspace-test')
    monkeypatch.setenv('SECRET_KEY', 'integration-only')
    monkeypatch.setenv('COOKIE_SECURE', 'true')
    spec = importlib.util.spec_from_file_location('security_test', Path(__file__).resolve().parents[1]/'backend/main.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with TestClient(module.app, base_url='https://testserver') as client:
        denied = client.get('/api/assets')
        assert denied.status_code == 401
        assert denied.headers['cache-control'] == 'no-store'
        assert denied.headers['x-content-type-options'] == 'nosniff'
        assert denied.headers['x-frame-options'] == 'DENY'
        assert denied.headers['strict-transport-security'] == 'max-age=31536000'
        assert client.post('/api/login', json={'password': 'workspace-test'}).is_success
        a = client.post('/api/properties', json={'name': 'A'}).json()['id']
        b = client.post('/api/properties', json={'name': 'B'}).json()['id']
        asset = {'property_id': a, 'name': 'Pump'}
        aid = client.post('/api/assets', json=asset).json()['id']
        assert client.put(f'/api/assets/{aid}', json=dict(asset, property_id=b)).status_code == 409
        assert client.put(f'/api/assets/{aid}', json=dict(asset, name='Pump 2')).is_success
        assert any(x['id'] == aid and x['name'] == 'Pump 2' for x in client.get(f'/api/assets?property_id={a}').json())
        assert not any(x['id'] == aid for x in client.get(f'/api/assets?property_id={b}').json())


def test_workspace_roles(tmp_path, monkeypatch):
    import hashlib
    import json
    salt = bytes(range(16))
    digest = hashlib.pbkdf2_hmac('sha256', b'test-only-password', salt, 600000)
    users = {'sam': {'role': 'viewer', 'hash': salt.hex() + ':' + digest.hex()}}
    monkeypatch.setenv('WORKSPACE_USERS', json.dumps(users))
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('ADMIN_PASSWORD', 'workspace-test')
    monkeypatch.setenv('SECRET_KEY', 'integration-only')
    spec = importlib.util.spec_from_file_location('roles_test', Path(__file__).resolve().parents[1]/'backend/main.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with TestClient(module.app, base_url='https://testserver') as client:
        assert client.post('/api/login', json={'username':'sam','password':'workspace-test'}).status_code == 401
        assert client.post('/api/login', json={'username':'sam','password':'test-only-password'}).is_success
        assert client.get('/api/session').json()['role'] == 'viewer'
        assert client.get('/api/orders').is_success
        assert client.post('/api/properties', json={'name':'Denied'}).status_code == 403
        assert client.patch('/api/orders/1/status', json={}).status_code == 403
        module.USERS['sam']['role'] = 'technician'
        assert client.patch('/api/orders/1/status', json={}).status_code == 422
        assert client.delete('/api/documents/1').status_code == 403
        del module.USERS['sam']
        assert client.get('/api/orders').status_code == 401


def test_team_lifecycle(tmp_path, monkeypatch):
    import time

    import pyotp
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('ADMIN_PASSWORD', 'temporary-admin')
    monkeypatch.setenv('SECRET_KEY', 'temporary-signing-key')
    monkeypatch.setenv('WORKSPACE_USERS', '{}')
    admin_seed = pyotp.random_base32()
    monkeypatch.setenv('ADMIN_TOTP_SECRET', admin_seed)
    fake_now = [1_700_000_010.0]
    monkeypatch.setattr(time, 'time', lambda: fake_now[0])
    spec = importlib.util.spec_from_file_location('team_test', Path(__file__).resolve().parents[1]/'backend/main.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    headers = {'X-Workspace-Action':'team'}
    with TestClient(module.app, headers=headers) as admin, TestClient(module.app, headers=headers) as member:
        assert member.get('/api/team').status_code == 403
        login = {'password':'temporary-admin'}
        assert admin.post('/api/login', json=login).status_code == 401
        login['code'] = pyotp.TOTP(admin_seed).at(fake_now[0])
        assert admin.post('/api/login', json=login).is_success
        assert member.post('/api/login', json=login).status_code == 401
        invite = {'username':'pat','role':'viewer'}
        assert admin.post('/api/team/invite', json=invite, headers={'Sec-Fetch-Site':'cross-site'}).status_code == 403
        token = admin.post('/api/team/invite', json=invite).json()['token']
        assert admin.post('/api/team/invite', json=invite).status_code == 409
        seed = pyotp.random_base32()
        payload = {'token': token, 'seed': seed, 'password': 'example-long-password', 'code': pyotp.TOTP(seed).at(fake_now[0])}
        assert member.post('/api/enroll', json=payload).is_success
        assert member.post('/api/enroll', json=payload).status_code == 400
        assert all(x not in admin.get('/api/team').text for x in [token,seed,payload['password']])
        credentials = {'username': 'pat', 'password': payload['password']}
        assert member.post('/api/login',json=credentials).status_code == 401
        credentials['code'] = pyotp.TOTP(seed).at(fake_now[0])
        assert member.post('/api/login',json=credentials).is_success
        assert member.get('/api/properties').is_success
        assert member.post('/api/team/pat/reset').status_code == 403
        assert member.post('/api/properties',json={'name':'Test'}).status_code == 403
        payload['token'] = admin.post('/api/team/pat/reset').json()['token']
        assert member.get('/api/properties').status_code == 401
        with module.db() as c:
            c.execute('UPDATE members SET expires=0')
        assert member.post('/api/enroll',json=payload).status_code == 400
        payload['token'] = admin.post('/api/team/pat/reset').json()['token']
        payload['seed'] = pyotp.random_base32()
        fake_now[0] += 30.0
        payload['code'] = pyotp.TOTP(payload['seed']).at(fake_now[0])
        assert member.post('/api/enroll',json=payload).is_success
        credentials['code'] = pyotp.TOTP(payload['seed']).at(fake_now[0])
        assert member.post('/api/login',json=credentials).is_success
        assert admin.post('/api/team/pat/remove').is_success
        assert member.get('/api/properties').status_code == 401
        cookie = admin.cookies['session']
        assert admin.post('/api/logout').is_success
        admin.cookies.set('session',cookie)
        assert admin.get('/api/team').status_code == 403


def test_independent_installations_and_recovery(tmp_path, monkeypatch):
    import snapshot

    def boot(folder, key):
        monkeypatch.setenv("DATA_DIR", str(folder))
        monkeypatch.setenv("ADMIN_PASSWORD", "example-password")
        monkeypatch.setenv("SECRET_KEY", key)
        monkeypatch.setenv("WORKSPACE_USERS", "{}")
        monkeypatch.delenv("ADMIN_TOTP_SECRET", raising=False)
        spec = importlib.util.spec_from_file_location("instance", Path(__file__).resolve().parents[1]/"backend/main.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return TestClient(module.app, headers={"X-Workspace-Action":"team"})

    login = {"password":"example-password"}
    with boot(tmp_path/"one", "key-one") as first, boot(tmp_path/"two", "key-two") as second:
        assert first.post("/api/login", json=login).is_success
        cookie = first.cookies["session"]
        second.cookies.set("session", cookie)
        assert second.get("/api/properties").status_code == 401
        second.cookies.clear()
        assert second.post("/api/login", json=login).is_success
        pid = first.post("/api/properties", json={"name":"Private Building"}).json()["id"]
        doc = first.post("/api/documents", data={"property_id":pid},
                         files={"file":("record.txt", b"Sample maintenance record")}).json()["id"]
        assert "Private Building" not in second.get("/api/properties").text
        download = f"/api/documents/{doc}/download"
        assert second.get(download).status_code == 404
        assert first.post("/api/team/invite", json={"username":"alex", "role":"viewer"}).is_success
        assert second.get("/api/team").json()["members"] == []
        archive = tmp_path/"backup.zip"
        with archive.open("xb") as f:
            snapshot.backup(tmp_path/"one"/snapshot.DB_NAME, f)
        snapshot.restore(archive, tmp_path/"recovered")
        with boot(tmp_path/"recovered", "key-one") as restored:
            restored.cookies.set("session", cookie)
            assert restored.get("/api/properties").status_code == 401
            restored.cookies.clear()
            assert restored.post("/api/login", json=login).is_success
            assert restored.get(download).content == b"Sample maintenance record"
            assert restored.get("/api/team").json()["members"][0]["status"] == "expired"
        assert first.get(download).is_success


def test_workspace_provisioning(tmp_path):
    import socket

    import pytest

    from scripts.provision import provision
    def free_port():
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]
    port = free_port()
    first = provision(tmp_path, "north", port)
    with pytest.raises(FileExistsError):
        provision(tmp_path, "north", port)
    with pytest.raises(ValueError):
        provision(tmp_path, "south", port)
    with pytest.raises(ValueError):
        provision(tmp_path, "../invalid", port)
    other = free_port()
    while other == port:
        other = free_port()
    second = provision(tmp_path, "south", other)
    for path, selected in [(first,port), (second,other)]:
        assert (path/".env").stat().st_mode & 0o777 == 0o600
        assert f"127.0.0.1:{selected}:8000" in (path/"compose.yaml").read_text()
        assert (path/"backend/access.py").exists()
    assert (first/".env").read_text() != (second/".env").read_text()
