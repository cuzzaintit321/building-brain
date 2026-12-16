"""Drive the web workspace alongside a second client using the phone API."""
import os
import secrets
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import sync_playwright

origin='http://127.0.0.1:8391'
password=secrets.token_hex(18)
with tempfile.TemporaryDirectory() as data, sync_playwright() as playwright:
    server=subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--port','8391'],
        env=dict(os.environ,ADMIN_PASSWORD=password,SECRET_KEY=secrets.token_hex(32),DATA_DIR=data))
    try:
        with httpx.Client(base_url=origin, trust_env=False) as phone:
            for _ in range(80):
                try:
                    phone.get('/').raise_for_status()
                    break
                except httpx.ConnectError:
                    time.sleep(.1)
            browser=playwright.chromium.launch(**({'executable_path':os.environ['CHROMIUM_PATH']} if os.getenv('CHROMIUM_PATH') else {'channel':'chrome'}),headless=True)
            page=browser.new_page()
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            page.goto(origin)
            page.fill('#password',password)
            page.click('#login-form button')
            page.wait_for_selector('#app:not(.hidden)')
            page.click('#connect-phone')
            assert origin in page.inner_text('#modal-body')
            page.click('#close-modal')
            page.click('#nav [data-tab=orders]')
            phone.post('/api/login',json={'password':password}).raise_for_status()
            pid=phone.get('/api/properties').json()[0]['id']
            order={'property_id':pid,'title':'Phone inspection'}
            oid=phone.post('/api/orders',json=order).json()['id']
            page.get_by_text(order['title'],exact=True).wait_for(timeout=16000)
            page.click(f'[data-order="{oid}"]')
            page.fill('#edit-form [name=assignee]','Taylor')
            page.click('#edit-form [type=submit]')
            page.wait_for_selector('#modal.hidden',state='attached')
            orders=phone.get(f'/api/orders?property_id={pid}').json()
            assert next(row for row in orders if row['id']==oid)['assignee']=='Taylor'
            page.set_viewport_size({'width':390,'height':844})
            page.click('#mobile-more')
            page.click('#pair-mobile')
            assert origin in page.inner_text('#modal-body')
            import pyotp
            page.goto(origin+'/static/team.html')
            page.fill('#invite [name=username]','alex')
            page.click('#invite button')
            page.wait_for_selector('#message:not(:empty)')
            token=page.inner_text('#message').split()[-1]
            guest=browser.new_page(viewport={'width':390, 'height':844})
            guest.goto(origin+'/static/team.html#join')
            guest.fill('[name=token]',token)
            guest.fill('[name=password]',password)
            seed=guest.inner_text('#seed')
            guest.fill('[name=code]',pyotp.TOTP(seed).now())
            guest.click('#activate button')
            guest.get_by_text('Account ready.',exact=False).wait_for(timeout=5000)
            guest.goto(origin)
            guest.fill('#username','alex')
            guest.fill('#password',password)
            guest.fill('#code',pyotp.TOTP(seed).now())
            guest.click('#login-form button')
            guest.wait_for_selector('#app:not(.hidden)',timeout=5000)
            assert not guest.is_visible('#team-link')
            assert not errors, errors
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
