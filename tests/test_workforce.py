"""Integration tests for the opt-in location API. All coordinates are synthetic."""
import hashlib
import importlib.util
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.workforce import classify


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    salt = "01" * 16
    credential = salt + ":" + hashlib.pbkdf2_hmac("sha256", b"sample-worker-password", bytes.fromhex(salt), 600000).hex()
    users = {name: {"role": role, "hash": credential} for name, role in [
        ("worker", "technician"), ("other", "technician"), ("lead", "supervisor"),
        ("unassigned", "supervisor"), ("viewer", "viewer")]}
    monkeypatch.setenv("WORKSPACE_USERS", json.dumps(users))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_PASSWORD", "sample-admin")
    monkeypatch.setenv("SECRET_KEY", "sample-key")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.delenv("ADMIN_TOTP_SECRET", raising=False)
    spec = importlib.util.spec_from_file_location("workforce_test", Path(__file__).resolve().parents[1]/"backend/main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def login(module, username):
    c = TestClient(module.app, base_url="https://testserver", headers={"X-Workspace-Action":"workforce"})
    assert c.post("/api/login", json={"username":username,
                 "password":"sample-admin" if username=="admin" else "sample-worker-password"}).is_success
    return c


def start(c, retention=0):
    return c.post("/api/workforce/start", json={"acknowledged":True,"notice_version":1,"retention_days":retention})


def fix(c, shift, **overrides):
    return c.post("/api/workforce/fix", json={"shift_id":shift,"latitude":20.0,"longitude":30.0,
                  "accuracy":10,"captured_at":time.time(),**overrides})


def enable(c, retention=0):
    assert c.put("/api/workforce/policy",json={"enabled":True,"retention_days":retention}).is_success


def test_duty_sharing_and_scope(workspace):
    m=workspace
    admin, worker, other, lead, unassigned, viewer = [login(m, n) for n in
        ("admin","worker","other","lead","unassigned","viewer")]
    anonymous=TestClient(m.app)
    assert anonymous.get("/api/workforce/live").status_code==401
    assert viewer.get("/api/workforce/live").status_code==403
    assert worker.get("/api/workforce/live").status_code==403
    assert start(worker).status_code==403
    assert start(admin).status_code==403
    assert start(lead).status_code==403
    assert lead.put("/api/workforce/policy",json={"enabled":True,"retention_days":0}).status_code==403
    enable(admin)
    assert worker.post("/api/workforce/start",json={"acknowledged":False,"notice_version":1,"retention_days":0}).status_code==422
    assert worker.post("/api/workforce/start",json={"acknowledged":True,"notice_version":1,"retention_days":0},headers={"X-Workspace-Action":"wrong"}).status_code==403
    assert start(worker,1).status_code==409
    assert admin.put("/api/properties/1/location", json={"latitude":20,"longitude":30,"geofence_radius":100}).is_success
    assert admin.put("/api/orders/1",json={"property_id":1,"title":"Synthetic order","assignee":"worker","status":"In Progress"}).is_success
    shift=start(worker).json()["shift_id"]
    other_shift=start(other).json()["shift_id"]
    assert fix(worker, shift, latitude=91).status_code==422
    assert fix(worker, shift, captured_at=time.time()-90).status_code==422
    assert fix(other, shift).status_code==409
    assert fix(worker, shift, username="other").status_code==422
    assert fix(worker, shift).is_success
    assert fix(worker, shift, captured_at=time.time()+1).status_code==429
    assert fix(other, other_shift).is_success
    assert lead.get("/api/workforce/live").json()["workers"]==[]
    pair={"supervisor":"lead","technician":"worker"}
    assert lead.post("/api/workforce/assignments",json=pair).status_code==403
    assert admin.post("/api/workforce/assignments",json=pair).is_success
    data=lead.get("/api/workforce/live")
    assert data.headers["cache-control"]=="no-store"
    assert data.json()["roster"]==["worker"]
    workers=data.json()["workers"]
    assert len(workers)==1 and workers[0]["username"]=="worker"
    assert workers[0]["status"]=="on_site" and workers[0]["property_id"]==1
    assert workers[0]["orders"]==[{"id":1,"title":"Synthetic order","property_id":1}]
    assert "shift_id" not in workers[0] and "session" not in workers[0]
    assert unassigned.get("/api/workforce/history/worker").status_code==403
    assert worker.get("/api/workforce/history/worker").status_code==403
    assert lead.get("/api/workforce/history/worker").json()==[]
    assert len(admin.get("/api/workforce/live").json()["workers"])==2
    assert admin.delete("/api/workforce/assignments/lead/worker").is_success
    assert lead.get("/api/workforce/live").json()["workers"]==[]
    assert worker.post("/api/workforce/stop",json={"shift_id":shift}).is_success
    assert fix(worker, shift).status_code==409
    assert worker.get("/api/workforce/status").json()["shift_id"] is None
    assert other.post("/api/logout").is_success
    assert admin.get("/api/workforce/live").json()["workers"]==[]


def test_stale_history_expiry_and_session_binding(workspace):
    m=workspace
    admin, worker, second, lead = [login(m,n) for n in ("admin","worker","worker","lead")]
    enable(admin,1)
    shift=start(worker,1).json()["shift_id"]
    assert start(second,1).status_code==409
    assert fix(second,shift).status_code==409
    assert fix(worker,shift).is_success
    assert admin.post("/api/workforce/assignments",json={"supervisor":"lead","technician":"worker"}).is_success
    assert len(lead.get("/api/workforce/history/worker").json())==1
    with m.db() as c:
        c.execute("UPDATE workforce_shifts SET received_at=?,heartbeat=?", (int(time.time())-90,int(time.time())-90))
    row=lead.get("/api/workforce/live").json()["workers"][0]
    assert row["status"]=="stale" and "latitude" not in row
    with m.db() as c:
        c.execute("UPDATE workforce_shifts SET heartbeat=?", (int(time.time())-181,))
        c.execute("UPDATE workforce_history SET received_at=?", (int(time.time())-86401,))
    assert admin.get("/api/workforce/live").json()["workers"]==[]
    assert lead.get("/api/workforce/history/worker").json()==[]
    assert fix(worker,shift).status_code==409
    shift=start(second,1).json()["shift_id"]
    assert fix(second,shift).is_success
    with m.db() as c:
        c.execute("UPDATE workforce_shifts SET expires_at=0")
    assert fix(second,shift).status_code==409
    assert len(lead.get("/api/workforce/history/worker").json())==1
    shift=start(second,1).json()["shift_id"]
    assert fix(second,shift).is_success
    enable(admin,7)
    assert fix(second,shift).status_code==409
    assert admin.put("/api/workforce/policy",json={"enabled":False,"retention_days":7}).is_success
    assert lead.get("/api/workforce/history/worker").json()==[]
    with m.db() as c:
        assert c.execute("SELECT COUNT(*) FROM workforce_history").fetchone()[0]==0
        assert c.execute("SELECT COUNT(*) FROM workforce_shifts").fetchone()[0]==0


def test_geofence_uncertainty():
    site={"id":1,"latitude":0,"longitude":0,"geofence_radius":100}
    assert classify([site],0,0,5)==("on_site",1)
    assert classify([site],0,.0008,30)==("uncertain",None)
    assert classify([site],0,1,10)==("outside",None)
    assert classify([site],0,0,251)==("inaccurate",None)
    assert classify([site,{**site,"id":2}],0,0,5)==("uncertain",None)
