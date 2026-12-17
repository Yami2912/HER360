"""Which record in each module belongs to which HER360 account.

Finance and Career were built without accounts: Finance numbers its profiles 1, 2, 3 ... and Career uses a whole-number
user_id. This table remembers, for every account, its Finance profile, its Finance documents and its Career number, so
the gateway can always fill in the logged-in user's own ids and refuse anyone else's.

her360_links            one row per (account, module record)
her360_module_outputs   the latest result of a module that is not stored anywhere else (Career recommendations,
                        Career/Finance Coordinator results), so other modules can use it
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, Integer, String, Table, UniqueConstraint, and_, insert, select, update

from gateway.accounts import engine, metadata

links = Table("her360_links", metadata,
              Column("id", Integer, primary_key=True, autoincrement=True),      # also the Career user number
              Column("user_id", String(40), nullable=False, index=True),
              Column("module", String(30), nullable=False),                    # career | finance_profile | finance_document
              Column("external_id", String(40), nullable=False),
              Column("created_at", DateTime(timezone=True), nullable=False),
              UniqueConstraint("module", "external_id", name="uq_her360_links_module_external"))

outputs = Table("her360_module_outputs", metadata,
                Column("user_id", String(40), primary_key=True),
                Column("module", String(30), primary_key=True),
                Column("payload", JSON, nullable=False),
                Column("updated_at", DateTime(timezone=True), nullable=False))


def _now():
    return datetime.now(timezone.utc)


def latest(uid, module):
    with engine.begin() as c:
        r = c.execute(select(links.c.external_id).where(and_(links.c.user_id == uid, links.c.module == module))
                      .order_by(links.c.id.desc())).first()
    return r[0] if r else None


def add(uid, module, external_id):
    with engine.begin() as c:
        c.execute(insert(links).values(user_id=uid, module=module, external_id=str(external_id), created_at=_now()))


def owns(uid, module, external_id):
    with engine.begin() as c:
        return c.execute(select(links.c.id).where(and_(links.c.user_id == uid, links.c.module == module,
                                                       links.c.external_id == str(external_id)))).first() is not None


def career_number(uid) -> int:
    """The whole number Career uses as user_id for this account (made once, then always the same)."""
    with engine.begin() as c:
        r = c.execute(select(links.c.id).where(and_(links.c.user_id == uid, links.c.module == "career"))).first()
        if r:
            return int(r[0])
        new_id = c.execute(insert(links).values(user_id=uid, module="career", external_id="pending",
                                                created_at=_now())).inserted_primary_key[0]
        c.execute(update(links).where(links.c.id == new_id).values(external_id=str(new_id)))
        return int(new_id)


def save_output(uid, module, payload):
    with engine.begin() as c:
        if c.execute(select(outputs.c.user_id).where(and_(outputs.c.user_id == uid, outputs.c.module == module))).first():
            c.execute(update(outputs).where(and_(outputs.c.user_id == uid, outputs.c.module == module))
                      .values(payload=payload, updated_at=_now()))
        else:
            c.execute(insert(outputs).values(user_id=uid, module=module, payload=payload, updated_at=_now()))


def get_output(uid, module):
    with engine.begin() as c:
        r = c.execute(select(outputs.c.payload).where(and_(outputs.c.user_id == uid, outputs.c.module == module))).first()
    return r[0] if r else None
