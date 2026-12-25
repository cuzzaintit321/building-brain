"""Opt-in, session-bound workforce location sharing for one private installation."""
import asyncio
import logging
import math
import secrets
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.access import digest

logger = logging.getLogger(__name__)

NOTICE_VERSION = 1
SHIFT_LIMIT = 12 * 3600
LEASE = 180
STALE = 75
MIN_INTERVAL = 10


class Policy(BaseModel):
    enabled: bool
    retention_days: int = Field(ge=0, le=30)


class Assignment(BaseModel):
    supervisor: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")
    technician: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")


class Start(BaseModel):
    acknowledged: Literal[True]
    notice_version: Literal[1]
    retention_days: int = Field(ge=0, le=30)


class Stop(BaseModel):
    shift_id: str = Field(min_length=20, max_length=64)


class Fix(Stop):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    accuracy: float = Field(ge=0, le=100000, allow_inf_nan=False)
    captured_at: float = Field(ge=0, allow_inf_nan=False)


def distance(lat, lon, plat, plon):
    rad = math.radians
    a = math.sin(rad(plat-lat)/2)**2 + math.cos(rad(lat))*math.cos(rad(plat))*math.sin(rad(plon-lon)/2)**2
    return 6371000 * 2 * math.asin(math.sqrt(max(0, min(1, a))))


def classify(properties, lat, lon, accuracy):
    """Never assert arrival when accuracy overlaps a boundary or multiple properties."""
    if accuracy > 250:
        return "inaccurate", None
    matches = [(p, distance(lat, lon, p["latitude"], p["longitude"])) for p in properties]
    matches = [(p, d) for p, d in matches if d <= p["geofence_radius"] + accuracy]
    if len(matches) == 1 and matches[0][1] + accuracy <= matches[0][0]["geofence_radius"]:
        return "on_site", matches[0][0]["id"]
    return ("uncertain" if matches else "outside"), None


def register(app, db, access):
    with db() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS workforce_policy(
                id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL,
                retention_days INTEGER NOT NULL);
            INSERT OR IGNORE INTO workforce_policy VALUES(1,0,0);
            CREATE TABLE IF NOT EXISTS workforce_assignments(
                supervisor TEXT NOT NULL, technician TEXT NOT NULL,
                PRIMARY KEY(supervisor,technician));
            CREATE TABLE IF NOT EXISTS workforce_shifts(
                username TEXT PRIMARY KEY, shift_id TEXT NOT NULL UNIQUE, session TEXT NOT NULL,
                account_tag TEXT NOT NULL, started_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                heartbeat INTEGER NOT NULL, latitude REAL, longitude REAL, accuracy REAL,
                captured_at REAL, received_at INTEGER);
            CREATE TABLE IF NOT EXISTS workforce_history(
                id INTEGER PRIMARY KEY, username TEXT NOT NULL, account_tag TEXT NOT NULL,
                latitude REAL NOT NULL, longitude REAL NOT NULL, accuracy REAL NOT NULL,
                captured_at REAL NOT NULL, received_at INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS workforce_access_audit ON access_log(action,name,at);
            CREATE INDEX IF NOT EXISTS workforce_history_time ON workforce_history(received_at);
            CREATE INDEX IF NOT EXISTS workforce_history_user ON workforce_history(username,received_at);
        """)

    def policy(c):
        return dict(c.execute("SELECT enabled,retention_days FROM workforce_policy WHERE id=1").fetchone())

    def purge(c, now):
        c.execute("PRAGMA secure_delete=ON")
        p = policy(c)
        c.execute("""DELETE FROM workforce_shifts WHERE expires_at<=? OR heartbeat<=?
            OR NOT EXISTS (SELECT 1 FROM sessions WHERE token=workforce_shifts.session
            AND name=workforce_shifts.username AND expires>?)""", (now, now-LEASE, now))
        if not p["enabled"]:
            c.execute("DELETE FROM workforce_shifts")
        if not p["enabled"] or not p["retention_days"]:
            c.execute("DELETE FROM workforce_history")
        else:
            c.execute("DELETE FROM workforce_history WHERE received_at<=?", (now-p["retention_days"]*86400,))

    def maintain():
        with db() as c:
            purge(c, int(time.time()))

    async def cleanup_loop():
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(maintain)
            except Exception:
                logger.exception("Workforce retention cleanup failed")

    @asynccontextmanager
    async def lifespan(_app):
        await asyncio.to_thread(maintain)
        task = asyncio.create_task(cleanup_loop())
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app.router.lifespan_context = lifespan

    def require(request, roles, write=False):
        user = access.principal(request)
        if not user:
            raise HTTPException(401, "Sign in required")
        if user["role"] not in roles:
            raise HTTPException(403, "Workforce access denied")
        if write and request.headers.get("x-workspace-action") != "workforce":
            raise HTTPException(403, "Use the workforce page or app")
        return user

    def live_account(name, role, tag=None):
        account = access.account(name)
        return bool(account and account["role"] == role and
                    (tag is None or secrets.compare_digest(access.tag(name, account), tag)))

    def scope(c, user):
        if user["role"] == "admin":
            return None
        return {r[0] for r in c.execute(
            "SELECT technician FROM workforce_assignments WHERE supervisor=?", (user["username"],))}

    def active(c, request, user, shift_id=None):
        name = user["username"]
        r = c.execute("SELECT * FROM workforce_shifts WHERE username=? AND session=? AND account_tag=?",
                      (name, digest(request.session["sid"]), request.session["tag"])).fetchone()
        if r and (shift_id is None or r["shift_id"] == shift_id):
            return r
        if shift_id is not None:
            raise HTTPException(409, "Sharing has ended. Start a new on-duty session.")
        return None

    @app.get("/api/workforce/status")
    def status(request: Request):
        user = require(request, {"technician", "admin", "supervisor"})
        with db() as c:
            purge(c, int(time.time()))
            p = policy(c)
            r = active(c, request, user) if user["role"] == "technician" else None
        return {**p, "role": user["role"], "username": user["username"],
                "notice_version": NOTICE_VERSION, "shift_id": r["shift_id"] if r else None,
                "expires_at": r["expires_at"] if r else None}

    @app.put("/api/workforce/policy")
    def set_policy(request: Request, value: Policy):
        user = require(request, {"admin"}, True)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            old = policy(c)
            c.execute("UPDATE workforce_policy SET enabled=?,retention_days=? WHERE id=1",
                      (value.enabled, value.retention_days))
            if old != value.model_dump():
                c.execute("DELETE FROM workforce_shifts")
            purge(c, int(time.time()))
            access.audit(c, f"workforce policy: enabled={value.enabled}, retention={value.retention_days}d", user["username"])
        return {"ok": True}

    @app.get("/api/workforce/assignments")
    def assignments(request: Request):
        require(request, {"admin"})
        with db() as c:
            names = list(access.users) + [r[0] for r in c.execute("SELECT name FROM members WHERE hash IS NOT NULL")]
            pairs = [dict(r) for r in c.execute("SELECT * FROM workforce_assignments ORDER BY supervisor,technician")]
        return {"supervisors": sorted(n for n in names if live_account(n, "supervisor")),
                "technicians": sorted(n for n in names if live_account(n, "technician")), "assignments": pairs}

    @app.post("/api/workforce/assignments")
    def assign(request: Request, pair: Assignment):
        require(request, {"admin"}, True)
        if not live_account(pair.supervisor, "supervisor") or not live_account(pair.technician, "technician"):
            raise HTTPException(422, "Choose active named supervisor and technician accounts")
        with db() as c:
            c.execute("INSERT OR IGNORE INTO workforce_assignments VALUES(?,?)", (pair.supervisor, pair.technician))
            access.audit(c, "workforce assign "+pair.technician, pair.supervisor)
        return {"ok": True}

    @app.delete("/api/workforce/assignments/{supervisor}/{technician}")
    def unassign(request: Request, supervisor: str, technician: str):
        require(request, {"admin"}, True)
        with db() as c:
            c.execute("DELETE FROM workforce_assignments WHERE supervisor=? AND technician=?", (supervisor, technician))
            access.audit(c, "workforce unassign "+technician, supervisor)
        return {"ok": True}

    @app.post("/api/workforce/start")
    def start(request: Request, value: Start):
        user = require(request, {"technician"}, True)
        now = int(time.time())
        name = user["username"]
        shift_id = secrets.token_urlsafe(24)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            purge(c, now)
            p = policy(c)
            if not p["enabled"]:
                raise HTTPException(403, "Workforce sharing is disabled")
            if p["retention_days"] != value.retention_days:
                raise HTTPException(409, "Sharing notice changed. Refresh and acknowledge the new policy.")
            if c.execute("SELECT 1 FROM workforce_shifts WHERE username=?", (name,)).fetchone():
                raise HTTPException(409, "Already sharing from another session. Stop there or wait for expiry.")
            c.execute("""INSERT INTO workforce_shifts(username,shift_id,session,account_tag,started_at,expires_at,heartbeat)
                VALUES(?,?,?,?,?,?,?)""", (name, shift_id, digest(request.session["sid"]),
                                          request.session["tag"], now, now+SHIFT_LIMIT, now))
            access.audit(c, "workforce sharing started", name)
        return {"shift_id": shift_id, "expires_at": now+SHIFT_LIMIT}

    @app.post("/api/workforce/stop")
    def stop(request: Request, value: Stop):
        user = require(request, {"technician"}, True)
        with db() as c:
            c.execute("PRAGMA secure_delete=ON")
            result = c.execute("DELETE FROM workforce_shifts WHERE username=? AND session=? AND shift_id=?",
                               (user["username"], digest(request.session["sid"]), value.shift_id))
            if result.rowcount:
                access.audit(c, "workforce sharing stopped", user["username"])
        return {"ok": True}

    @app.post("/api/workforce/fix")
    def fix(request: Request, value: Fix):
        user = require(request, {"technician"}, True)
        now = int(time.time())
        if not now-60 <= value.captured_at <= now+15:
            raise HTTPException(422, "Location fix is stale or clock is incorrect")
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            purge(c, now)
            r = active(c, request, user, value.shift_id)
            p = policy(c)
            if not p["enabled"]:
                raise HTTPException(403, "Workforce sharing is disabled")
            if r["captured_at"] is not None and value.captured_at <= r["captured_at"]:
                raise HTTPException(422, "Location fix is not newer")
            if r["received_at"] is not None and now-r["received_at"] < MIN_INTERVAL:
                raise HTTPException(429, "Wait before sending another fix")
            values = (value.latitude, value.longitude, value.accuracy, value.captured_at, now)
            c.execute("""UPDATE workforce_shifts SET latitude=?,longitude=?,accuracy=?,captured_at=?,
                         received_at=?,heartbeat=? WHERE shift_id=?""", (*values, now, value.shift_id))
            if p["retention_days"]:
                c.execute("""INSERT INTO workforce_history(username,account_tag,latitude,longitude,accuracy,captured_at,received_at)
                             VALUES(?,?,?,?,?,?,?)""", (user["username"], request.session["tag"], *values))
        return {"ok": True}

    @app.get("/api/workforce/live")
    def live(request: Request):
        user = require(request, {"admin", "supervisor"})
        now = int(time.time())
        with db() as c:
            purge(c, now)
            p = policy(c)
            allowed = scope(c, user)
            properties = [dict(r) for r in c.execute("""SELECT id,name,latitude,longitude,geofence_radius
                      FROM properties WHERE latitude IS NOT NULL AND longitude IS NOT NULL""")]
            shifts = [dict(r) for r in c.execute("SELECT * FROM workforce_shifts")]
            orders = [dict(r) for r in c.execute("""SELECT id,title,property_id,lower(trim(assignee)) username
                FROM orders WHERE status='In Progress' AND trim(assignee)!='' ORDER BY id""")]
            if not c.execute("SELECT 1 FROM access_log WHERE action='workforce live viewed' AND name=? AND at>=? LIMIT 1",
                             (user["username"], now-60)).fetchone():
                access.audit(c, "workforce live viewed", user["username"])
            names = list(access.users) + [r[0] for r in c.execute("SELECT name FROM members WHERE hash IS NOT NULL")]
        roster = sorted(n for n in names if (allowed is None or n in allowed) and live_account(n, "technician"))
        people = []
        for shift in shifts:
            name = shift["username"]
            if (allowed is not None and name not in allowed) or not live_account(name, "technician", shift["account_tag"]):
                continue
            age = None if shift["received_at"] is None else now-shift["received_at"]
            person = {"username": name, "started_at": shift["started_at"], "received_at": shift["received_at"],
                      "status": "awaiting_fix" if age is None else "stale", "property_id": None,
                      "orders": [{"id": o["id"], "title": o["title"], "property_id": o["property_id"]}
                                 for o in orders if o["username"] == name]}
            if age is not None and age <= STALE:
                person["status"], person["property_id"] = classify(properties, shift["latitude"], shift["longitude"], shift["accuracy"])
                person.update({k: shift[k] for k in ("latitude", "longitude", "accuracy", "captured_at")})
            people.append(person)
        return {"enabled": bool(p["enabled"]), "retention_days": p["retention_days"], "workers": people,
                "properties": properties, "server_time": now, "roster": roster}

    @app.get("/api/workforce/history/{username}")
    def history(request: Request, username: str, limit: int = 200):
        user = require(request, {"admin", "supervisor"})
        if not 1 <= limit <= 1000:
            raise HTTPException(422, "Limit must be from 1 to 1000")
        with db() as c:
            purge(c, int(time.time()))
            allowed = scope(c, user)
            if allowed is not None and username not in allowed:
                raise HTTPException(403, "Technician not assigned to you")
            account = access.account(username)
            if not account or account["role"] != "technician":
                return []
            data = [dict(r) for r in c.execute("""SELECT latitude,longitude,accuracy,captured_at,received_at
                FROM workforce_history WHERE username=? AND account_tag=? ORDER BY received_at DESC LIMIT ?""",
                (username, access.tag(username, account), limit))]
            access.audit(c, "workforce history viewed", user["username"] + ":" + username)
        return data
