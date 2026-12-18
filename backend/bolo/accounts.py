"""Organisations, staff, applicants, login tokens and one-time codes (same SQLite file as calls)."""

from __future__ import annotations

import functools
import hashlib
import hmac
import secrets
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Callable, Literal

from . import sms

DEMO_ORGS = {"swiftdrop": "SwiftDrop", "nesteasy": "NestEasy", "skillup": "SkillUp", "bolo": "Bolo demo",
             "hariyali": "Hariyali Kisan Sahayata Samiti", "demoorg": "Bolo Demo Org"}
DEMO_STAFF = {"admin@swiftdrop.demo": ("swiftdrop", "staff"), "admin@nesteasy.demo": ("nesteasy", "staff"),
              "admin@skillup.demo": ("skillup", "staff"), "admin@hariyali.demo": ("hariyali", "staff"),
              "admin@demoorg.demo": ("demoorg", "staff")}
# No demo super-admin: it would hand every organisation's data to anyone who reads the sign-in page.
# The super-admin comes only from BOLO_SUPERADMIN_EMAIL and BOLO_SUPERADMIN_PASSWORD (see ensure_superadmin).
DEMO_PASSWORD = "bolo-demo"
DEMO_CODE = "123456"
DEMO_APPLICANTS = ("9000000001", "9000000002")
CODE_TTL = 300
MAX_CODE_TRIES = 3
MAX_CODES_PER_HOUR = 5
TOKEN_TTL = 7 * 86400

Purpose = Literal["login", "delete"]


def norm_phone(s: str | None) -> str:
    digits = "".join(c for c in (s or "") if c.isdigit())
    return digits[-10:] if len(digits) >= 10 else ""


@dataclass(frozen=True)
class Principal:
    kind: Literal["staff", "superadmin", "applicant"]
    org_id: str | None
    email: str | None
    phone: str | None

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "org_id": self.org_id, "email": self.email, "phone": self.phone}


ANON_SUPER = Principal("superadmin", None, "local", None)


@functools.lru_cache(maxsize=64)
def _hash_pw(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _default_deliver(to: str, body: str, ref: str | None) -> dict:
    from . import notify

    return notify.deliver(to, body, ref)


class Accounts:
    def __init__(self, db: sqlite3.Connection, clock: Callable[[], float] = time.time,
                 deliver: Callable[[str, str, str | None], dict] | None = None) -> None:
        self.db, self.clock = db, clock
        self.deliver = deliver or _default_deliver
        self.demo = True  # demo numbers and the fixed code work; BOLO_DEMO_ACCOUNTS=0 turns this off
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """CREATE TABLE IF NOT EXISTS orgs (id TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, org_id TEXT NOT NULL, role TEXT NOT NULL,
                salt TEXT NOT NULL, pw_hash TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS applicants (phone TEXT PRIMARY KEY, created_at REAL);
            CREATE TABLE IF NOT EXISTS tokens (hash TEXT PRIMARY KEY, kind TEXT, org_id TEXT, email TEXT,
                phone TEXT, expires_at REAL);
            CREATE TABLE IF NOT EXISTS codes (phone TEXT, purpose TEXT, code_hash TEXT, expires_at REAL,
                tries INTEGER DEFAULT 0, created_at REAL);"""
        )
        self.db.commit()

    # ---- organisations and staff ----
    def seed_demo(self, staff: bool = True) -> None:
        for oid, name in DEMO_ORGS.items():
            self.db.execute("INSERT OR IGNORE INTO orgs VALUES (?,?)", (oid, name))
        if not staff:
            self.db.execute("DELETE FROM users WHERE demo=1")
            self.db.commit()
            return
        # Demo accounts that are no longer demo accounts (the old public super-admin) go, even from a
        # database restored from a backup.
        for r in self.db.execute("SELECT email FROM users WHERE demo=1").fetchall():
            if r["email"] not in DEMO_STAFF:
                self.db.execute("DELETE FROM users WHERE email=?", (r["email"],))
                self.db.execute("DELETE FROM tokens WHERE email=?", (r["email"],))
        for email, (oid, role) in DEMO_STAFF.items():
            if not self.db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                self.add_user(email, DEMO_PASSWORD, oid, role, demo=True)
        self.db.commit()

    def ensure_superadmin(self, email: str | None, password: str | None) -> bool:
        """The one super-admin, from server settings. Its password is stored only as a salted hash and
        is updated when the setting changes. No setting: no super-admin exists."""
        email = (email or "").strip().lower()
        if not email or not password:
            for r in self.db.execute("SELECT email FROM users WHERE role='superadmin'").fetchall():
                self.db.execute("DELETE FROM tokens WHERE email=?", (r["email"],))
            self.db.execute("DELETE FROM users WHERE role='superadmin'")
            self.db.commit()
            return False
        if len(password) < 12:
            raise ValueError("BOLO_SUPERADMIN_PASSWORD must be at least 12 characters")
        for r in self.db.execute("SELECT email FROM users WHERE role='superadmin' AND email<>?", (email,)).fetchall():
            self.db.execute("DELETE FROM tokens WHERE email=?", (r["email"],))
            self.db.execute("DELETE FROM users WHERE email=?", (r["email"],))
        self.db.execute("INSERT OR IGNORE INTO orgs VALUES ('bolo', 'Bolo')")
        r = self.db.execute("SELECT salt, pw_hash FROM users WHERE email=?", (email,)).fetchone()
        if not (r and hmac.compare_digest(_hash_pw(password, bytes.fromhex(r["salt"])), r["pw_hash"])):
            self.db.execute("DELETE FROM tokens WHERE email=?", (email,))  # new password: sign everyone out
            self.add_user(email, password, "bolo", "superadmin")
        self.db.commit()
        return True

    def add_user(self, email: str, password: str, org_id: str, role: str, demo: bool = False) -> None:
        # demo accounts: salt derived from the email, so the (public) demo hash is computed once per process
        salt = hashlib.sha256(f"bolo-demo:{email.lower()}".encode()).digest()[:16] if demo else secrets.token_bytes(16)
        self.db.execute("INSERT OR REPLACE INTO users VALUES (?,?,?,?,?,?)",
                        (email.lower(), org_id, role, salt.hex(), _hash_pw(password, salt), int(demo)))
        self.db.commit()

    def org(self, org_id: str | None) -> dict | None:
        r = self.db.execute("SELECT id, name FROM orgs WHERE id=?", (org_id,)).fetchone()
        return {"org_id": r["id"], "name": r["name"]} if r else None

    def orgs(self) -> list[dict]:
        return [{"org_id": r["id"], "name": r["name"]}
                for r in self.db.execute("SELECT id, name FROM orgs ORDER BY name")]

    def _issue(self, kind: str, org_id: str | None, email: str | None, phone: str | None) -> str:
        tok = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO tokens VALUES (?,?,?,?,?,?)",
                        (_sha(tok), kind, org_id, email, phone, self.clock() + TOKEN_TTL))
        self.db.commit()
        return tok

    def login_staff(self, email: str, password: str) -> str | None:
        r = self.db.execute("SELECT * FROM users WHERE email=?", ((email or "").strip().lower(),)).fetchone()
        if not r:
            return None
        if not hmac.compare_digest(_hash_pw(password or "", bytes.fromhex(r["salt"])), r["pw_hash"]):
            return None
        return self._issue(r["role"], r["org_id"], r["email"], None)

    def principal(self, token: str | None) -> Principal | None:
        if not token:
            return None
        r = self.db.execute("SELECT * FROM tokens WHERE hash=?", (_sha(token),)).fetchone()
        if not r or r["expires_at"] < self.clock():
            return None
        return Principal(r["kind"], r["org_id"], r["email"], r["phone"])

    def logout(self, token: str | None) -> None:
        if token:
            self.db.execute("DELETE FROM tokens WHERE hash=?", (_sha(token),))
            self.db.commit()

    # ---- applicants: one-time codes ----
    def send_code(self, phone: str, purpose: Purpose, lang: str | None = None) -> dict:
        p = norm_phone(phone)
        if not p:
            return {"sent": False, "demo": False, "error": "bad_phone"}
        if self.demo and p in DEMO_APPLICANTS:
            return {"sent": True, "demo": True}  # fixed code, never a real SMS
        now = self.clock()
        recent = self.db.execute("SELECT COUNT(*) FROM codes WHERE phone=? AND created_at>?",
                                 (p, now - 3600)).fetchone()[0]
        if recent >= MAX_CODES_PER_HOUR:
            return {"sent": False, "demo": False, "error": "too_many"}
        code = f"{secrets.randbelow(10**6):06d}"
        self.db.execute("UPDATE codes SET expires_at=0 WHERE phone=? AND purpose=?", (p, purpose))
        self.db.execute("INSERT INTO codes VALUES (?,?,?,?,0,?)", (p, purpose, _sha(f"{p}:{code}"), now + CODE_TTL, now))
        self.db.commit()
        out = self.deliver(p, sms.code_text(lang, code), None)
        if not out.get("sent", True):  # no SMS channel worked: the code is only in the server log
            return {"sent": False, "demo": False, "error": "not_sent"}
        return {"sent": True, "demo": False}

    def verify_code(self, phone: str, code: str, purpose: Purpose) -> bool:
        p = norm_phone(phone)
        if not p:
            return False
        if self.demo and p in DEMO_APPLICANTS:
            return (code or "").strip() == DEMO_CODE
        r = self.db.execute("SELECT rowid, * FROM codes WHERE phone=? AND purpose=? AND expires_at>? "
                            "ORDER BY created_at DESC LIMIT 1", (p, purpose, self.clock())).fetchone()
        if not r or r["tries"] >= MAX_CODE_TRIES:
            return False
        if hmac.compare_digest(_sha(f"{p}:{(code or '').strip()}"), r["code_hash"]):
            self.db.execute("UPDATE codes SET expires_at=0 WHERE rowid=?", (r["rowid"],))
            self.db.commit()
            return True
        self.db.execute("UPDATE codes SET tries=tries+1 WHERE rowid=?", (r["rowid"],))
        self.db.commit()
        return False

    def login_applicant(self, phone: str, code: str) -> str | None:
        p = norm_phone(phone)
        if not self.verify_code(p, code, "login"):
            return None
        self.db.execute("INSERT OR IGNORE INTO applicants VALUES (?,?)", (p, self.clock()))
        self.db.commit()
        return self._issue("applicant", None, None, p)

    def delete_applicant(self, phone: str) -> None:
        p = norm_phone(phone)
        for sql in ("DELETE FROM applicants WHERE phone=?", "DELETE FROM tokens WHERE phone=?",
                    "DELETE FROM codes WHERE phone=?"):
            self.db.execute(sql, (p,))
        self.db.commit()
