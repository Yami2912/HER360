"""
HER360 Healthcare storage (v1): Menstrual + PCOS user data. SQLAlchemy Core, so the same code runs on
  - SQLite (default, a file on the laptop, no install):   HER360_DATABASE_URL unset  -> sqlite:///<repo>/her360_demo.db
  - PostgreSQL (team backend):  HER360_DATABASE_URL=postgresql+psycopg://user:password@host:5432/her360
Switching to PostgreSQL needs only that variable (and `pip install psycopg[binary]`); tables are created if missing.

Stored: users, period start dates, daily symptom logs, PCOS screens, ultrasound results (the result and model version,
never the image), report checks, lifestyle log entries. Flexible parts are JSON so the team can extend them.
"""
import json
import os
import pathlib
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, MetaData, String, Table,
                        UniqueConstraint, create_engine, delete, insert, select, update)

ROOT = pathlib.Path(__file__).resolve().parents[2]
URL = os.environ.get("HER360_DATABASE_URL") or f"sqlite:///{ROOT / 'her360_demo.db'}"
engine = create_engine(URL, future=True)
meta = MetaData()
now = lambda: datetime.now(timezone.utc)

users = Table("hc_users", meta,
              Column("id", String(40), primary_key=True),
              Column("name", String(100)),
              Column("age", Integer), Column("age_at_first_period", Integer),
              Column("reproductive_state", String(30), default="cycle_tracking"),
              Column("diagnosed_pcos", Boolean, default=False), Column("diagnosed_on", Date),
              Column("goal", String(30), default="health"), Column("diet_preference", String(30)),
              Column("created_at", DateTime(timezone=True), default=now))
periods = Table("hc_periods", meta,
                Column("id", Integer, primary_key=True, autoincrement=True),
                Column("user_id", String(40), ForeignKey("hc_users.id", ondelete="CASCADE"), index=True),
                Column("start_date", Date, nullable=False),
                UniqueConstraint("user_id", "start_date"))
symptom_logs = Table("hc_symptom_logs", meta,
                     Column("id", Integer, primary_key=True, autoincrement=True),
                     Column("user_id", String(40), ForeignKey("hc_users.id", ondelete="CASCADE"), index=True),
                     Column("day", Date, nullable=False), Column("data", JSON),
                     UniqueConstraint("user_id", "day"))
pcos_screens = Table("hc_pcos_screens", meta,
                     Column("id", Integer, primary_key=True, autoincrement=True),
                     Column("user_id", String(40), ForeignKey("hc_users.id", ondelete="CASCADE"), index=True),
                     Column("screened_on", Date, nullable=False), Column("answers", JSON),
                     Column("risk_band", String(20)), Column("envelope", JSON))
scans = Table("hc_scans", meta,
              Column("id", Integer, primary_key=True, autoincrement=True),
              Column("user_id", String(40), ForeignKey("hc_users.id", ondelete="CASCADE"), index=True),
              Column("taken_on", Date, nullable=False), Column("source", String(20)),     # image | report
              Column("finding", String(40)), Column("model_version", String(80)), Column("envelope", JSON))
lifestyle_logs = Table("hc_lifestyle_logs", meta,
                       Column("id", Integer, primary_key=True, autoincrement=True),
                       Column("user_id", String(40), ForeignKey("hc_users.id", ondelete="CASCADE"), index=True),
                       Column("day", Date, nullable=False), Column("data", JSON),
                       UniqueConstraint("user_id", "day"))
fertility_signs = Table("hc_fertility_signs", meta,                 # ovulation signs she logs (Fertility)
                        Column("id", Integer, primary_key=True, autoincrement=True),
                        Column("user_id", String(40), ForeignKey("hc_users.id", ondelete="CASCADE"), index=True),
                        Column("day", Date, nullable=False), Column("sign", String(30), nullable=False),
                        UniqueConstraint("user_id", "day", "sign"))
meta.create_all(engine)


def _jsonable(d):
    return json.loads(json.dumps(d, default=str))


def _row(r): return dict(r._mapping) if r is not None else None


# ---------- users ----------
def create_user(name=None, age=None, age_at_first_period=None, id=None, **extra):
    # id: the team backend's own user id (so no mapping table is needed); a new one is made if not given
    uid = id or ("u_" + uuid.uuid4().hex[:10])
    with engine.begin() as c:
        c.execute(insert(users).values(id=uid, name=name, age=age, age_at_first_period=age_at_first_period,
                                       created_at=now(), **{k: v for k, v in extra.items() if v is not None}))
    return get_user(uid)


def get_user(uid):
    with engine.begin() as c:
        return _row(c.execute(select(users).where(users.c.id == uid)).first())


def list_users():
    with engine.begin() as c:
        return [_row(r) for r in c.execute(select(users).order_by(users.c.created_at))]


def update_user(uid, **fields):
    fields = {k: v for k, v in fields.items() if v is not None}
    if fields:
        with engine.begin() as c:
            c.execute(update(users).where(users.c.id == uid).values(**fields))
    return get_user(uid)


def delete_user(uid):
    with engine.begin() as c:
        for t in (periods, symptom_logs, pcos_screens, scans, lifestyle_logs, fertility_signs):
            c.execute(delete(t).where(t.c.user_id == uid))
        c.execute(delete(users).where(users.c.id == uid))


# ---------- periods and symptom days ----------
def add_periods(uid, dates):
    with engine.begin() as c:
        have = {r.start_date for r in c.execute(select(periods.c.start_date).where(periods.c.user_id == uid))}
        for d in set(dates) - have:
            c.execute(insert(periods).values(user_id=uid, start_date=d))
    return get_periods(uid)


def delete_period(uid, d):
    with engine.begin() as c:
        c.execute(delete(periods).where(periods.c.user_id == uid, periods.c.start_date == d))


def get_periods(uid):
    with engine.begin() as c:
        return [r.start_date for r in c.execute(select(periods.c.start_date).where(periods.c.user_id == uid)
                                                .order_by(periods.c.start_date))]


def _upsert_day(table, uid, day, data):
    data = _jsonable({k: v for k, v in data.items() if v is not None and k != "day"})
    with engine.begin() as c:
        old = c.execute(select(table.c.id, table.c.data).where(table.c.user_id == uid, table.c.day == day)).first()
        if old: c.execute(update(table).where(table.c.id == old.id).values(data={**(old.data or {}), **data}))
        else: c.execute(insert(table).values(user_id=uid, day=day, data=data))


def _days(table, uid):
    with engine.begin() as c:
        return [dict(day=r.day, **(r.data or {})) for r in c.execute(select(table.c.day, table.c.data)
                                                                      .where(table.c.user_id == uid).order_by(table.c.day))]


def add_symptom_day(uid, day, data): _upsert_day(symptom_logs, uid, day, data)
def get_symptom_days(uid): return _days(symptom_logs, uid)
def add_lifestyle_day(uid, day, data): _upsert_day(lifestyle_logs, uid, day, data)
def get_lifestyle_days(uid): return _days(lifestyle_logs, uid)


# ---------- ovulation signs ----------
def add_sign(uid, day, sign):
    t = fertility_signs
    with engine.begin() as c:
        if not c.execute(select(t.c.id).where(t.c.user_id == uid, t.c.day == day, t.c.sign == sign)).first():
            c.execute(insert(t).values(user_id=uid, day=day, sign=sign))


def delete_sign(uid, day, sign):
    t = fertility_signs
    with engine.begin() as c:
        c.execute(delete(t).where(t.c.user_id == uid, t.c.day == day, t.c.sign == sign))


def get_signs(uid):
    t = fertility_signs
    with engine.begin() as c:
        return [dict(day=r.day, sign=r.sign) for r in c.execute(select(t.c.day, t.c.sign).where(t.c.user_id == uid)
                                                                 .order_by(t.c.day, t.c.sign))]


# ---------- PCOS screens and scans ----------
def add_screen(uid, screened_on, answers, risk_band, envelope):
    with engine.begin() as c:
        c.execute(insert(pcos_screens).values(user_id=uid, screened_on=screened_on, answers=_jsonable(answers),
                                              risk_band=risk_band, envelope=_jsonable(envelope)))


def get_screens(uid):
    with engine.begin() as c:
        return [dict(screened_on=r.screened_on, answers=r.answers or {}, risk_band=r.risk_band, envelope=r.envelope)
                for r in c.execute(select(pcos_screens).where(pcos_screens.c.user_id == uid).order_by(pcos_screens.c.screened_on, pcos_screens.c.id))]


def add_scan(uid, taken_on, source, envelope):
    r = (envelope or {}).get("result") or {}
    with engine.begin() as c:
        c.execute(insert(scans).values(user_id=uid, taken_on=taken_on, source=source,
                                       finding=r.get("ultrasound_finding") or r.get("pcom"),
                                       model_version=r.get("model_version"), envelope=_jsonable(envelope)))


def get_scans(uid):
    with engine.begin() as c:
        return [dict(taken_on=r.taken_on, source=r.source, finding=r.finding, model_version=r.model_version, envelope=r.envelope)
                for r in c.execute(select(scans).where(scans.c.user_id == uid).order_by(scans.c.taken_on, scans.c.id))]
