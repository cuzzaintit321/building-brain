"""Browser smoke test: a simulated technician shares a synthetic location with an admin."""
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import sync_playwright

origin = "http://127.0.0.1:8392"
password = secrets.token_urlsafe(20)
salt = "01"*16
credential = salt+":"+hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),600000).hex()
users = {"fieldtech":{"role":"technician","hash":credential}}
with tempfile.TemporaryDirectory() as data, sync_playwright() as p:
    server = subprocess.Popen([sys.executable,"-m","uvicorn","backend.main:app","--port","8392"],
        env=dict(os.environ,ADMIN_PASSWORD=password,SECRET_KEY=secrets.token_hex(32),
                 DATA_DIR=data,WORKSPACE_USERS=json.dumps(users),COOKIE_SECURE="false"))
    try:
        with httpx.Client(base_url=origin,trust_env=False) as probe:
            for _ in range(80):
                try:
                    probe.get("/health/ready").raise_for_status()
                    break
                except httpx.ConnectError:
                    time.sleep(.1)
        args={"executable_path":os.environ["CHROMIUM_PATH"]} if os.getenv("CHROMIUM_PATH") else {"channel":"chrome"}
        browser=p.chromium.launch(headless=True,**args)
        admin=browser.new_page(viewport={"width":1280,"height":900})
        field_browser=p.chromium.launch(headless=True,**args)
        worker=field_browser.new_page(viewport={"width":390,"height":844},geolocation={"latitude":20,"longitude":30,"accuracy":8},permissions=["geolocation"])
        errors=[]
        for page in (admin,worker):
            page.on("pageerror",lambda e:errors.append(str(e)))
        admin.goto(origin)
        admin.fill("#password",password)
        admin.click("#login-form button")
        admin.wait_for_selector("#app:not(.hidden)")
        admin.click("#workforce-link")
        admin.wait_for_selector("#settings:not([hidden])")
        admin.check("#enabled")
        admin.select_option("#retention","1")
        admin.click("#policy button")
        admin.get_by_text("Policy saved.",exact=False).wait_for()
        worker.goto(origin)
        worker.fill("#username","fieldtech")
        worker.fill("#password",password)
        worker.click("#login-form button")
        worker.wait_for_selector("#app:not(.hidden)")
        worker.click("#mobile-more")
        worker.get_by_role("link",name="Workforce tracking").click()
        worker.wait_for_selector("#worker:not([hidden])")
        worker.check("#ack")
        worker.click("#start")
        worker.wait_for_selector("#stop:not([hidden])")
        admin.locator("#workers").get_by_text("fieldtech",exact=True).wait_for(timeout=17000)
        admin.locator("#workers").get_by_text("20.00000, 30.00000",exact=False).wait_for(timeout=17000)
        assert admin.locator("#map circle").count()>0
        admin.select_option("#history-worker","fieldtech")
        admin.click("#history-load")
        admin.locator("#history td").filter(has_text="20.00000").first.wait_for()
        worker.click("#stop")
        admin.locator("#workers").get_by_text("No assigned technicians",exact=False).wait_for(timeout=17000)
        assert not errors,errors
        field_browser.close()
        browser.close()
        print("Workforce browser smoke test passed")
    finally:
        server.terminate()
        server.wait(timeout=10)
