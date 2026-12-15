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
        change = dict(property_id=pid, previous='Open', status='In Progress')
        assert mobile.patch(url+'/status', json=dict(change, property_id=pid+1)).status_code == 409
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
