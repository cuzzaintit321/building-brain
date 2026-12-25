"""Per-installation identities. Invitation and session tokens are stored as digests."""
import hashlib
import hmac
import re
import secrets
import time
from typing import Literal

import pyotp
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field


class Invitation(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")
    role: Literal["viewer", "technician", "supervisor"]


class Enrollment(BaseModel):
    token: str = Field(min_length=40, max_length=64)
    password: str = Field(min_length=14, max_length=256)
    seed: str = Field(pattern=r"^[A-Z2-7]{32}$")
    code: str = Field(pattern=r"^[0-9]{6}$")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600000).hex()


def verify_code(seed, code, step):
    return hmac.compare_digest(pyotp.TOTP(seed).at(step * 30).encode(), code.encode())


class Access:
    def __init__(self, db, users, password, admin_seed):
        self.db, self.users = db, users
        self.password, self.admin_seed = password, admin_seed
        if admin_seed and not re.fullmatch("[A-Z2-7]{32}", admin_seed):
            raise RuntimeError("ADMIN_TOTP_SECRET must contain 32 uppercase base32 characters")
        with db() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS members(
                    name TEXT PRIMARY KEY, role TEXT NOT NULL, hash TEXT, seed TEXT,
                    invitation TEXT UNIQUE, expires INTEGER);
                CREATE TABLE IF NOT EXISTS sessions(
                    token TEXT PRIMARY KEY, name TEXT NOT NULL, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS used_codes(
                    identity TEXT PRIMARY KEY, step INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS enroll_attempts(
                    ts INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS access_log(
                    at INTEGER NOT NULL, action TEXT NOT NULL, name TEXT NOT NULL);
            """)
            if any(r[0] in users for r in c.execute("SELECT name FROM members")):
                raise RuntimeError("Duplicate account in WORKSPACE_USERS and members")

    def account(self, name):
        if name == "admin":
            return {"role": "admin", "hash": self.password, "seed": self.admin_seed}
        if name in self.users:
            return self.users[name]
        with self.db() as c:
            r = c.execute("SELECT * FROM members WHERE name=? AND hash IS NOT NULL", (name,)).fetchone()
            return dict(r) if r else None

    def audit(self, c, action, name):
        c.execute("INSERT INTO access_log VALUES(?,?,?)", (int(time.time()), action, name))

    def require_admin(self, request):
        if (self.principal(request) or {}).get("role") != "admin":
            raise HTTPException(403, "Administrator access required")
        if request.method != "GET" and request.headers.get("x-workspace-action") != "team":
            raise HTTPException(403, "Use the workspace team page")

    def principal(self, request):
        token = request.session.get("sid")
        if not token:
            return None
        with self.db() as c:
            r = c.execute("SELECT name FROM sessions WHERE token=? AND expires>?",
                          (digest(token), int(time.time()))).fetchone()
        if r:
            account = self.account(r[0])
            if account and hmac.compare_digest(request.session.get("tag", ""), self.tag(r[0], account)):
                return {"username": r[0], "role": account["role"]}
        return None

    def tag(self, name, account):
        return hmac.new(self.key, (name + ":" + account["hash"] + ":" +
                        (account.get("seed") or "")).encode(), "sha256").hexdigest()

    def logout(self, request):
        with self.db() as c:
            token = digest(request.session.get("sid", ""))
            c.execute("DELETE FROM workforce_shifts WHERE session=?", (token,))
            c.execute("DELETE FROM sessions WHERE token=?", (token,))
        request.session.clear()
        return {"ok": True}

    def login(self, request, name, password, code):
        account = self.account(name)
        if name == "admin":
            valid = hmac.compare_digest(password.encode(), self.password.encode())
        else:
            salt, expected = (account["hash"] if account else "00"*16 + ":" + "00"*32).split(":")
            valid = hmac.compare_digest(password_hash(password, salt), expected) and bool(account)
        now = int(time.time())
        step = now // 30
        denied = HTTPException(401, "Check your credentials and authenticator code")
        if not valid:
            raise denied
        seed = account.get("seed")
        token = secrets.token_urlsafe(32)
        with self.db() as c:
            if seed:
                if not verify_code(seed, code, step):
                    raise denied
                result = c.execute("""INSERT INTO used_codes VALUES(?,?)
                    ON CONFLICT(identity) DO UPDATE SET step=excluded.step
                    WHERE used_codes.step < excluded.step""", (digest(seed), step))
                if not result.rowcount:
                    raise denied
                c.execute("DELETE FROM used_codes WHERE step<?", (step - 10,))
            c.execute("DELETE FROM sessions WHERE expires<=? OR token=?",
                      (now, digest(request.session.get("sid", ""))))
            c.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), name, now+86400))
        request.session.clear()
        request.session.update(sid=token, tag=self.tag(name, account))
        return {"ok": True}

    def register(self, app, secret):
        self.key = secret.encode()

        @app.get("/api/team")
        def team(request: Request):
            self.require_admin(request)
            with self.db() as c:
                members = [dict(r) for r in c.execute("""SELECT name,role,
                    CASE WHEN hash IS NOT NULL THEN 'active' WHEN expires>? THEN 'pending'
                    ELSE 'expired' END AS status FROM members ORDER BY name""", (int(time.time()),))]
                events = [dict(r) for r in c.execute("SELECT * FROM access_log ORDER BY rowid DESC LIMIT 30")]
            return {"members": members, "events": events, "admin_mfa": bool(self.admin_seed)}

        @app.post("/api/team/invite")
        def invite(request: Request, payload: Invitation):
            self.require_admin(request)
            name = payload.username
            if name in ("admin", ".", "..") or name in self.users:
                raise HTTPException(409, "This name is managed by the server")
            token = secrets.token_urlsafe(32)
            with self.db() as c:
                result = c.execute("INSERT OR IGNORE INTO members(name,role,invitation,expires) VALUES(?,?,?,?)",
                                   (name, payload.role, digest(token), int(time.time())+1800))
                if not result.rowcount:
                    raise HTTPException(409, "Name already in use")
                self.audit(c, "invite " + payload.role, name)
            return {"token": token}

        @app.post("/api/team/{name}/{action}")
        def manage(request: Request, name: str, action: Literal["reset", "remove"]):
            self.require_admin(request)
            token = secrets.token_urlsafe(32)
            with self.db() as c:
                if action == "remove":
                    result = c.execute("DELETE FROM members WHERE name=?", (name,))
                else:
                    result = c.execute("""UPDATE members SET hash=NULL,seed=NULL,invitation=?,expires=?
                                           WHERE name=?""", (digest(token), int(time.time())+1800, name))
                if not result.rowcount:
                    raise HTTPException(404, "Unknown member")
                c.execute("DELETE FROM sessions WHERE name=?", (name,))
                c.execute("DELETE FROM workforce_shifts WHERE username=?", (name,))
                c.execute("DELETE FROM workforce_history WHERE username=?", (name,))
                c.execute("DELETE FROM workforce_assignments WHERE technician=? OR supervisor=?", (name, name))
                self.audit(c, action, name)
            return {"token": token} if action == "reset" else {"ok": True}

        @app.post("/api/enroll")
        def enroll(payload: Enrollment):
            now = int(time.time())
            with self.db() as c:
                c.execute("BEGIN IMMEDIATE")
                c.execute("DELETE FROM enroll_attempts WHERE ts<=?", (now - 60,))
                if c.execute("SELECT COUNT(*) FROM enroll_attempts").fetchone()[0] >= 20:
                    raise HTTPException(429, "Too many enrollment attempts", headers={"Retry-After": "60"})
                c.execute("INSERT INTO enroll_attempts VALUES (?)", (now,))
            token = digest(payload.token)
            denied = HTTPException(400, "Invalid or expired invitation")
            with self.db() as c:
                r = c.execute("SELECT name FROM members WHERE invitation=? AND expires>?",
                              (token, int(time.time()))).fetchone()
            if not r:
                raise denied
            if not verify_code(payload.seed, payload.code, int(time.time()) // 30):
                raise HTTPException(400, "Check your authenticator code and clock")
            salt = secrets.token_hex(16)
            credential = salt + ":" + password_hash(payload.password, salt)
            with self.db() as c:
                result = c.execute("""UPDATE members SET hash=?,seed=?,invitation=NULL,expires=NULL
                    WHERE invitation=? AND expires>?""",
                    (credential, payload.seed, token, int(time.time())))
                if not result.rowcount:
                    raise denied
                self.audit(c, "enroll", r[0])
            return {"username": r[0]}
