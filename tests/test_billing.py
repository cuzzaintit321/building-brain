from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.access import password_hash

ROOT = Path(__file__).resolve().parents[1]


def load_backend(monkeypatch, data_dir: Path, **overrides):
    values = {
        'DATA_DIR': str(data_dir),
        'ADMIN_PASSWORD': 'strong-admin-pass-1234',
        'SECRET_KEY': 's' * 40,
        'COOKIE_SECURE': 'true',
        'WORKSPACE_USERS': '{}',
        'BILLING_PILOT_ENABLED': 'false',
    }
    values.update({key: str(value) for key, value in overrides.items()})
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    spec = importlib.util.spec_from_file_location(
        f'backend_billing_{data_dir.name}', ROOT / 'backend' / 'main.py'
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def authenticated_client(module):
    client = TestClient(module.app, base_url='https://billing.example')
    response = client.post('/api/login', json={'password': 'strong-admin-pass-1234'})
    assert response.status_code == 200
    return client


def billing_env():
    return {
        'BILLING_PILOT_ENABLED': 'true',
        'BILLING_PUBLIC_URL': 'https://billing.example',
        'STRIPE_SECRET_KEY': 'sk_test_fixture',
        'STRIPE_WEBHOOK_SECRET': 'whsec_fixture',
        'STRIPE_PORTAL_CONFIGURATION': 'bpc_fixture',
        'STRIPE_PRICE_STARTER_MONTHLY': 'price_starter_monthly',
    }


class StripeResponse:
    def __init__(self, result):
        self.result = result

    def raise_for_status(self):
        return None

    def json(self):
        return self.result


def sign_event(payload: bytes, secret='whsec_fixture', timestamp=None):
    timestamp = int(time.time()) if timestamp is None else timestamp
    digest = hmac.new(
        secret.encode(), str(timestamp).encode() + b'.' + payload, hashlib.sha256
    ).hexdigest()
    return f't={timestamp},v1={digest}'


def test_billing_is_off_by_default_and_workspace_admin_only(monkeypatch, tmp_path):
    salt = 'a' * 32
    viewer_hash = salt + ':' + password_hash('viewer-password-123', salt)
    module = load_backend(
        monkeypatch,
        tmp_path,
        WORKSPACE_USERS=json.dumps(
            {'viewer': {'role': 'viewer', 'hash': viewer_hash}}
        ),
    )
    with authenticated_client(module) as client:
        status = client.get('/api/billing/status')
        assert status.status_code == 200
        assert status.json()['enabled'] is False
        assert status.json()['subscriptions'] == []
        assert client.get('/billing').status_code == 200
        assert client.post(
            '/api/billing/checkout',
            json={'plan': 'starter'},
            headers={'Origin': 'https://billing.example'},
        ).status_code == 503

    with TestClient(module.app, base_url='https://billing.example') as viewer:
        assert viewer.post(
            '/api/login',
            json={'username': 'viewer', 'password': 'viewer-password-123'},
        ).status_code == 200
        assert viewer.get('/api/billing/status').status_code == 403
        assert viewer.get('/billing').status_code == 403


def test_checkout_status_and_portal_use_only_mocked_test_mode_stripe(monkeypatch, tmp_path):
    module = load_backend(monkeypatch, tmp_path, **billing_env())
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        if url.endswith('/customers'):
            return StripeResponse({'id': 'cus_fixture'})
        if '/subscriptions?' in url:
            return StripeResponse(
                {'data': []}
                if len([call for call in calls if '/subscriptions?' in call[1]]) == 1
                else {
                    'data': [
                        {
                            'status': 'trialing',
                            'cancel_at_period_end': False,
                            'items': {'data': [{'price': {'id': 'price_starter_monthly'}}]},
                        }
                    ]
                }
            )
        if url.endswith('/checkout/sessions'):
            return StripeResponse(
                {'id': 'cs_fixture', 'url': 'https://checkout.stripe.com/c/pay_fixture'}
            )
        if url.endswith('/billing_portal/sessions'):
            return StripeResponse({'url': 'https://billing.stripe.com/p/session_fixture'})
        raise AssertionError(f'Unexpected Stripe request: {method} {url}')

    monkeypatch.setattr('httpx.request', fake_request)
    with authenticated_client(module) as client:
        headers = {'Origin': 'https://billing.example'}
        checkout = client.post(
            '/api/billing/checkout',
            json={'plan': 'starter', 'interval': 'monthly'},
            headers=headers,
        )
        assert checkout.status_code == 200, checkout.text
        assert checkout.json()['url'] == 'https://checkout.stripe.com/c/pay_fixture'
        create_session = next(call for call in calls if call[1].endswith('/checkout/sessions'))
        assert create_session[2]['data']['subscription_data[trial_period_days]'] == '14'
        assert create_session[2]['data']['success_url'] == 'https://billing.example/billing'
        assert create_session[2]['headers']['Idempotency-Key']

        status = client.get('/api/billing/status')
        assert status.status_code == 200
        assert status.json()['subscriptions'] == [
            {'plan': 'starter:monthly', 'status': 'trialing', 'cancel_at_period_end': False}
        ]
        portal = client.post('/api/billing/portal', headers=headers)
        assert portal.status_code == 200
        assert portal.json()['url'] == 'https://billing.stripe.com/p/session_fixture'
        assert all('sk_test_fixture' == call[2]['headers']['Authorization'].removeprefix('Bearer ') for call in calls)


def test_live_keys_bad_origins_and_unconfigured_prices_fail_closed(monkeypatch, tmp_path):
    env = billing_env()
    env['STRIPE_SECRET_KEY'] = 'sk_live_never_use'
    module = load_backend(monkeypatch, tmp_path, **env)
    calls = []
    monkeypatch.setattr('httpx.request', lambda *args, **kwargs: calls.append(args))
    with authenticated_client(module) as client:
        assert client.post(
            '/api/billing/checkout',
            json={'plan': 'starter'},
            headers={'Origin': 'https://billing.example'},
        ).status_code == 503
        assert client.post(
            '/api/billing/checkout',
            json={'plan': 'starter'},
            headers={'Origin': 'https://attacker.example'},
        ).status_code == 403
        assert client.post(
            '/api/billing/checkout',
            json={'plan': 'professional'},
            headers={'Origin': 'https://billing.example'},
        ).status_code == 503
    assert calls == []

    env['STRIPE_SECRET_KEY'] = 'sk_test_fixture'
    module = load_backend(monkeypatch, tmp_path / 'test-key', **env)
    with authenticated_client(module) as client:
        assert client.post(
            '/api/billing/checkout',
            json={'plan': 'professional'},
            headers={'Origin': 'https://billing.example'},
        ).status_code == 422


def test_webhook_signature_workspace_binding_and_idempotency(monkeypatch, tmp_path):
    module = load_backend(monkeypatch, tmp_path, **billing_env())
    event = {
        'id': 'evt_fixture',
        'type': 'customer.subscription.updated',
        'livemode': False,
        'data': {'object': {'customer': 'cus_fixture'}},
    }
    payload = json.dumps(event, separators=(',', ':')).encode()
    signature = sign_event(payload)

    with authenticated_client(module) as client:
        invalid = client.post(
            '/api/billing/webhook',
            content=payload,
            headers={'Stripe-Signature': 't=1,v1=bad'},
        )
        assert invalid.status_code == 400
        oversized = client.post(
            '/api/billing/webhook',
            content=b'x' * (1024 * 1024 + 1),
        )
        assert oversized.status_code == 413
        unknown = client.post(
            '/api/billing/webhook',
            content=payload,
            headers={'Stripe-Signature': signature},
        )
        assert unknown.status_code == 200
        assert unknown.json()['ignored'] is True

        with module.db() as connection:
            connection.execute(
                'UPDATE billing_workspace SET customer=? WHERE id=1', ('cus_fixture',)
            )
        first = client.post(
            '/api/billing/webhook',
            content=payload,
            headers={'Stripe-Signature': signature},
        )
        second = client.post(
            '/api/billing/webhook',
            content=payload,
            headers={'Stripe-Signature': signature},
        )
        assert first.json() == {'received': True, 'duplicate': False}
        assert second.json() == {'received': True, 'duplicate': True}

        live = dict(event, id='evt_live', livemode=True)
        live_payload = json.dumps(live, separators=(',', ':')).encode()
        ignored = client.post(
            '/api/billing/webhook',
            content=live_payload,
            headers={'Stripe-Signature': sign_event(live_payload)},
        )
        assert ignored.json()['ignored'] is True


def test_active_subscription_prevents_duplicate_checkout(monkeypatch, tmp_path):
    module = load_backend(monkeypatch, tmp_path, **billing_env())
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url))
        assert '/subscriptions?' in url
        return StripeResponse(
            {
                'data': [
                    {
                        'status': 'active',
                        'items': {'data': [{'price': {'id': 'price_starter_monthly'}}]},
                    }
                ],
                'has_more': False,
            }
        )

    monkeypatch.setattr('httpx.request', fake_request)
    with authenticated_client(module) as client:
        client.get('/api/billing/status')
        with module.db() as connection:
            connection.execute(
                'UPDATE billing_workspace SET customer=? WHERE id=1', ('cus_existing',)
            )
        result = client.post(
            '/api/billing/checkout',
            json={'plan': 'starter'},
            headers={'Origin': 'https://billing.example'},
        )
        assert result.status_code == 409
        assert len(calls) == 1


def test_separate_installations_keep_tenant_data_and_uploads_isolated(monkeypatch, tmp_path):
    first = load_backend(monkeypatch, tmp_path / 'tenant-a')
    with authenticated_client(first) as client_a:
        prop_a = client_a.post('/api/properties', json={'name': 'Tenant A'}).json()['id']
        upload_a = client_a.post(
            '/api/documents',
            data={'property_id': prop_a},
            files={'file': ('private.txt', b'Only tenant A content.')},
        )
        assert upload_a.status_code in (200, 201)
        doc_a = upload_a.json()['id']
        first_data = client_a.get(f'/api/documents/{doc_a}/download')
        assert first_data.content == b'Only tenant A content.'
        assert client_a.get('/api/billing/status').json()['has_customer'] is False
        with first.db() as connection:
            connection.execute(
                'UPDATE billing_workspace SET customer=? WHERE id=1', ('cus_tenant_a',)
            )

        second = load_backend(monkeypatch, tmp_path / 'tenant-b')
        with authenticated_client(second) as client_b:
            prop_b = client_b.post('/api/properties', json={'name': 'Tenant B'}).json()['id']
            upload_b = client_b.post(
                '/api/documents',
                data={'property_id': prop_b},
                files={'file': ('private.txt', b'Only tenant B content.')},
            )
            assert upload_b.status_code in (200, 201)
            doc_b = upload_b.json()['id']
            assert client_b.get(f'/api/documents/{doc_b}/download').content == b'Only tenant B content.'
            assert 'Tenant A' not in {
                item['name'] for item in client_b.get('/api/properties').json()
            }
            assert client_b.get('/api/billing/status').json()['has_customer'] is False
            assert 'Tenant B' not in {
                item['name'] for item in client_a.get('/api/properties').json()
            }

        assert first_data.content == b'Only tenant A content.'
    assert first.DB != second.DB
    assert first.UPLOADS != second.UPLOADS
