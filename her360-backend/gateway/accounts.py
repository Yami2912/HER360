"""One HER360 account for every module: signup, login, profile.

Table her360_users holds the login and the shared profile. Every module keys its own tables by the same user id
(Healthcare: hc_users.id; Fertility/Mental Health: user_id columns; Finance/Career: to add), so there is ONE signup.

Passwords: scrypt with a random salt (Python standard library), never stored in plain text.
Tokens: "<user id>.<expiry>.<signature>", HMAC-SHA256 with HER360_SECRET_KEY. Sent as  Authorization: Bearer <token>.
"""
import base64
import hashlib
import hmac
import os
import secrets
import time
import uuid
from datetime import date, datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Column, Date, DateTime, MetaData, String, Table, create_engine, insert, select, update

from gateway import config

engine = create_engine(config.DATABASE_URL, future=True, pool_pre_ping=True)
metadata = MetaData()
users = Table("her360_users", metadata,
              Column("id", String(40), primary_key=True),
              Column("email", String(254), unique=True, nullable=False, index=True),
              Column("password_hash", String(200), nullable=False),
              Column("name", String(100)),
              Column("date_of_birth", Date),
              Column("age_at_first_period", String(4)),
              Column("phone", String(20)),
              Column("city", String(100)),
              Column("created_at", DateTime(timezone=True), nullable=False))

# Each module that keeps its own profile registers a function here: f(user_row) -> None. Healthcare does (below);
# Finance and Career add theirs when they are integrated.
PROFILE_HOOKS = {}


def create_tables():
    metadata.create_all(engine)


# ---------------- passwords and tokens ----------------
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_password(pw: str, stored: str) -> bool:
    try:
        _, s, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(s), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:
        return False


def _sign(msg: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), msg.encode(), hashlib.sha256).hexdigest()


def make_token(uid: str) -> str:
    exp = int(time.time() + config.TOKEN_HOURS * 3600)
    return f"{uid}.{exp}.{_sign(f'{uid}.{exp}')}"


def read_token(token: str) -> Optional[str]:
    try:
        uid, exp, sig = token.rsplit(".", 2)
        if hmac.compare_digest(sig, _sign(f"{uid}.{exp}")) and int(exp) > time.time():
            return uid
    except Exception:
        pass
    return None


def user_from_header(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return read_token(authorization.split(" ", 1)[1].strip())
    return None


def current_user(authorization: Optional[str] = Header(default=None)) -> str:
    uid = user_from_header(authorization)
    if not uid:
        raise HTTPException(401, "login required")
    return uid


def age_from_dob(dob: Optional[date]) -> Optional[int]:
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


# ---------------- routes ----------------
router = APIRouter(prefix="/auth", tags=["accounts"])


class SignupIn(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    name: Optional[str] = Field(default=None, max_length=100)
    date_of_birth: Optional[date] = None
    age_at_first_period: Optional[int] = Field(default=None, ge=8, le=20)
    phone: Optional[str] = Field(default=None, max_length=20)
    city: Optional[str] = Field(default=None, max_length=100)

    @field_validator("date_of_birth")
    @classmethod
    def _age_ok(cls, v):
        a = age_from_dob(v)
        if v and not (10 <= a <= 60):
            raise ValueError("age must be between 10 and 60")
        return v


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str


def _public(row):
    d = dict(row._mapping)
    d.pop("password_hash", None)
    d["age"] = age_from_dob(d.get("date_of_birth"))
    return d


@router.post("/signup")
def signup(s: SignupIn):
    email = s.email.lower()
    with engine.begin() as c:
        if c.execute(select(users.c.id).where(users.c.email == email)).first():
            raise HTTPException(409, "an account with this email already exists")
        uid = "usr_" + uuid.uuid4().hex[:12]
        c.execute(insert(users).values(id=uid, email=email, password_hash=hash_password(s.password), name=s.name,
                                       date_of_birth=s.date_of_birth,
                                       age_at_first_period=str(s.age_at_first_period) if s.age_at_first_period else None,
                                       phone=s.phone, city=s.city, created_at=datetime.now(timezone.utc)))
        row = c.execute(select(users).where(users.c.id == uid)).first()
    for name, hook in PROFILE_HOOKS.items():            # create the same user in every module that keeps a profile
        hook(_public(row))
    return {"user": _public(row), "token": make_token(uid)}


@router.post("/login")
def login(l: LoginIn):
    with engine.begin() as c:
        row = c.execute(select(users).where(users.c.email == l.email.lower())).first()
    if not row or not check_password(l.password, row.password_hash):
        raise HTTPException(401, "wrong email or password")
    return {"user": _public(row), "token": make_token(row.id)}


@router.get("/me")
def me(uid: str = Depends(current_user)):
    with engine.begin() as c:
        row = c.execute(select(users).where(users.c.id == uid)).first()
    if not row:
        raise HTTPException(404, "account not found")
    return _public(row)
