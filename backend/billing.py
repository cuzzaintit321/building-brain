"""Test-mode billing endpoints for one isolated Building Brain installation."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Literal
from urllib.parse import quote, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel


class CheckoutIn(BaseModel):
    plan: Literal['starter', 'professional', 'enterprise']
    interval: Literal['monthly', 'annual'] = 'monthly'


PLANS = {
    'starter': {'monthly': 99, 'annual': 990},
    'professional': {'monthly': 299, 'annual': 2990},
    'enterprise': {'monthly': 799, 'annual': 7990},
}
EVENT_TYPES = {
    'checkout.session.completed',
    'customer.subscription.created',
    'customer.subscription.updated',
    'customer.subscription.deleted',
    'invoice.paid',
    'invoice.payment_failed',
}
MAX_WEBHOOK_BYTES = 1024 * 1024


def verify_signature(payload: bytes, header: str, secret: str, now: int | None = None) -> bool:
    fields = [part.split('=', 1) for part in header.split(',') if '=' in part]
    timestamps = [value for key, value in fields if key == 't']
    signatures = [value for key, value in fields if key == 'v1']
    try:
        if len(timestamps) != 1 or not signatures:
            return False
        timestamp = int(timestamps[0])
        if abs((int(time.time()) if now is None else now) - timestamp) > 300:
            return False
        expected = hmac.new(
            secret.encode(), timestamps[0].encode() + b'.' + payload, hashlib.sha256
        ).hexdigest()
        return any(hmac.compare_digest(expected, signature) for signature in signatures)
    except (ValueError, TypeError):
        return False


def create_billing_router(db, auth) -> APIRouter:
    router = APIRouter(prefix='/api/billing', tags=['billing'])

    def enabled() -> bool:
        return os.getenv('BILLING_PILOT_ENABLED', 'false').strip().lower() == 'true'

    def config(name: str) -> str:
        value = os.getenv(name, '').strip()
        if not value:
            raise HTTPException(503, 'Billing configuration incomplete')
        return value

    def require_test_mode() -> None:
        if not enabled():
            raise HTTPException(503, 'Billing pilot is disabled')
        if not config('STRIPE_SECRET_KEY').startswith(('sk_test_', 'rk_test_')):
            raise HTTPException(503, 'Only Stripe test mode is supported')

    def public_origin() -> str:
        value = config('BILLING_PUBLIC_URL').rstrip('/')
        parsed = urlsplit(value)
        if (
            parsed.scheme != 'https'
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.path not in ('', '/')
            or parsed.query
            or parsed.fragment
        ):
            raise HTTPException(503, 'A public HTTPS origin is required')
        return f'https://{parsed.netloc}'

    def validate_origin(request: Request) -> str:
        expected = public_origin()
        if request.headers.get('origin', '').rstrip('/') != expected:
            raise HTTPException(403, 'Invalid request origin')
        return expected

    def require_admin(actor: dict) -> None:
        if actor.get('role') != 'admin':
            raise HTTPException(403, 'Workspace administrator required')

    def stripe(method: str, path: str, data: dict | None = None, key: str | None = None) -> dict:
        headers = {'Authorization': 'Bearer ' + config('STRIPE_SECRET_KEY')}
        if key:
            headers['Idempotency-Key'] = key
        try:
            response = httpx.request(
                method,
                'https://api.stripe.com/v1/' + path,
                data=data,
                headers=headers,
                timeout=20,
                follow_redirects=False,
            )
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise TypeError('Stripe returned an invalid response')
            return result
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise HTTPException(502, 'Stripe request failed') from exc

    def initialize() -> None:
        with db() as connection:
            connection.execute(
                'CREATE TABLE IF NOT EXISTS billing_workspace '
                '(id INTEGER PRIMARY KEY CHECK(id=1), customer TEXT, checkout TEXT)'
            )
            connection.execute('INSERT OR IGNORE INTO billing_workspace(id) VALUES(1)')

    def price_map() -> dict[str, str]:
        return {
            f'{plan}:{interval}': os.getenv(
                f'STRIPE_PRICE_{plan.upper()}_{interval.upper()}', ''
            ).strip()
            for plan in PLANS
            for interval in ('monthly', 'annual')
        }

    def subscriptions(customer: str) -> dict:
        result = stripe(
            'GET',
            'subscriptions?customer=' + quote(customer, safe='') + '&status=all&limit=100',
        )
        items = result.get('data')
        if (
            not isinstance(items, list)
            or not isinstance(result.get('has_more', False), bool)
            or any(
                not isinstance(item, dict)
                or not isinstance(item.get('status'), str)
                or not isinstance(item.get('items'), dict)
                or not isinstance(item['items'].get('data'), list)
                or any(not isinstance(line, dict) for line in item['items']['data'])
                for item in items
            )
        ):
            raise HTTPException(502, 'Stripe returned an invalid subscription list')
        return result

    @router.get('/status')
    def status(request: Request):
        actor = auth(request)
        require_admin(actor)
        initialize()
        with db() as connection:
            customer = connection.execute(
                'SELECT customer FROM billing_workspace WHERE id=1'
            ).fetchone()[0]
        current = []
        if enabled():
            require_test_mode()
        if enabled() and customer:
            result = subscriptions(customer)
            if result.get('has_more'):
                raise HTTPException(502, 'Stripe returned an incomplete subscription list')
            prices = price_map()
            for item in result.get('data', []):
                items = item.get('items', {}).get('data', [])
                if len(items) != 1:
                    continue
                price = items[0].get('price')
                if not isinstance(price, dict):
                    continue
                matched = next(
                    (plan for plan, configured in prices.items() if configured and configured == price.get('id')),
                    None,
                )
                if matched:
                    current.append(
                        {
                            'plan': matched,
                            'status': item.get('status'),
                            'cancel_at_period_end': bool(item.get('cancel_at_period_end', False)),
                        }
                    )
        return {'enabled': enabled(), 'plans': PLANS, 'subscriptions': current, 'has_customer': bool(customer)}

    @router.post('/checkout')
    def checkout(payload: CheckoutIn, request: Request):
        actor = auth(request)
        require_admin(actor)
        origin = validate_origin(request)
        require_test_mode()
        price = price_map().get(f'{payload.plan}:{payload.interval}')
        if not price:
            raise HTTPException(422, 'Plan price is not configured')
        initialize()
        with db() as connection:
            connection.execute('BEGIN IMMEDIATE')
            customer, previous = connection.execute(
                'SELECT customer,checkout FROM billing_workspace WHERE id=1'
            ).fetchone()
            if not customer:
                identity = hashlib.sha256(
                    (config('SECRET_KEY') + ':' + str(connection.execute('PRAGMA database_list').fetchone()[2])).encode()
                ).hexdigest()
                customer_result = stripe(
                    'POST',
                    'customers',
                    {
                        'description': 'Building Brain isolated workspace',
                        'metadata[application]': 'building-brain',
                    },
                    'building-brain-' + identity,
                )
                customer = customer_result.get('id')
                if not isinstance(customer, str) or not customer.startswith('cus_'):
                    raise HTTPException(502, 'Stripe returned an invalid customer')
                connection.execute('UPDATE billing_workspace SET customer=? WHERE id=1', (customer,))

            existing = subscriptions(customer)
            if existing.get('has_more'):
                raise HTTPException(502, 'Stripe returned an incomplete subscription list')
            active = [
                sub for sub in existing.get('data', [])
                if sub.get('status') not in ('canceled', 'incomplete_expired')
            ]
            if active:
                raise HTTPException(409, 'Manage the existing subscription in the billing portal')
            if previous:
                previous_session = stripe('GET', 'checkout/sessions/' + quote(previous, safe=''))
                if previous_session.get('status') == 'open':
                    stripe('POST', 'checkout/sessions/' + quote(previous, safe='') + '/expire')
                elif previous_session.get('status') == 'complete':
                    raise HTTPException(409, 'Previous checkout completed; review billing status')

            parameters = {
                'mode': 'subscription',
                'customer': customer,
                'line_items[0][price]': price,
                'line_items[0][quantity]': '1',
                'success_url': origin + '/billing',
                'cancel_url': origin + '/billing',
                'subscription_data[metadata][application]': 'building-brain',
                'subscription_data[trial_period_days]': '14',
            }
            if existing.get('data'):
                parameters.pop('subscription_data[trial_period_days]')
            session = stripe('POST', 'checkout/sessions', parameters, secrets.token_hex(24))
            checkout_url = session.get('url')
            session_id = session.get('id')
            if (
                not isinstance(session_id, str)
                or not isinstance(checkout_url, str)
                or urlsplit(checkout_url).scheme != 'https'
                or urlsplit(checkout_url).hostname != 'checkout.stripe.com'
            ):
                raise HTTPException(502, 'Stripe returned an invalid checkout session')
            connection.execute('UPDATE billing_workspace SET checkout=? WHERE id=1', (session_id,))
            return {'url': checkout_url}

    @router.post('/portal')
    def portal(request: Request):
        actor = auth(request)
        require_admin(actor)
        origin = validate_origin(request)
        require_test_mode()
        initialize()
        with db() as connection:
            customer = connection.execute(
                'SELECT customer FROM billing_workspace WHERE id=1'
            ).fetchone()[0]
        if not customer:
            raise HTTPException(409, 'No billing customer')
        result = stripe(
            'POST',
            'billing_portal/sessions',
            {
                'customer': customer,
                'configuration': config('STRIPE_PORTAL_CONFIGURATION'),
                'return_url': origin + '/billing',
            },
        )
        url = result.get('url')
        if not isinstance(url, str) or urlsplit(url).scheme != 'https' or urlsplit(url).hostname != 'billing.stripe.com':
            raise HTTPException(502, 'Stripe returned an invalid portal session')
        return {'url': url}

    @router.post('/webhook')
    async def webhook(request: Request):
        require_test_mode()
        secret = config('STRIPE_WEBHOOK_SECRET')
        payload = bytearray()
        async for chunk in request.stream():
            if len(payload) + len(chunk) > MAX_WEBHOOK_BYTES:
                raise HTTPException(413, 'Event too large')
            payload.extend(chunk)
        raw = bytes(payload)
        if not verify_signature(raw, request.headers.get('stripe-signature', ''), secret):
            raise HTTPException(400, 'Invalid Stripe signature')
        try:
            event = json.loads(raw)
            event_id = event['id']
            kind = event['type']
            obj = event['data']['object']
            if (
                not isinstance(event_id, str)
                or not event_id.startswith('evt_')
                or not isinstance(kind, str)
                or not isinstance(obj, dict)
            ):
                raise ValueError('Invalid event')
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(400, 'Invalid event') from exc
        if event.get('livemode') is not False or kind not in EVENT_TYPES:
            return {'received': True, 'ignored': True}
        customer = obj.get('customer')
        if not isinstance(customer, str):
            return {'received': True, 'ignored': True}
        initialize()
        with db() as connection:
            known = connection.execute(
                'SELECT 1 FROM billing_workspace WHERE id=1 AND customer=?', (customer,)
            ).fetchone()
            if not known:
                return {'received': True, 'ignored': True}
            connection.execute(
                'CREATE TABLE IF NOT EXISTS billing_events '
                '(event_id TEXT PRIMARY KEY, kind TEXT NOT NULL, received_at TEXT DEFAULT CURRENT_TIMESTAMP)'
            )
            inserted = connection.execute(
                'INSERT OR IGNORE INTO billing_events(event_id,kind) VALUES(?,?)',
                (event_id, kind),
            )
            return {'received': True, 'duplicate': inserted.rowcount == 0}

    return router
