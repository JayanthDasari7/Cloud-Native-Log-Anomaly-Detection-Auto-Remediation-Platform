"""A single atomic counter makes the demonstration workload durable and bounded."""

from sqlalchemy import Column, Integer, MetaData, Table, create_engine, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool

schema = MetaData()
counter = Table(
    "work_counter",
    schema,
    Column("id", Integer, primary_key=True),
    Column("completed", Integer, nullable=False),
)


def connect(url: str):
    parsed = make_url(url)
    options = {}
    if parsed.get_backend_name() == "sqlite":
        options["connect_args"] = {"check_same_thread": False, "timeout": 3}
        if parsed.database in ("", None, ":memory:"):
            options["poolclass"] = StaticPool
    elif parsed.drivername in ("postgresql", "postgresql+psycopg"):
        parsed = parsed.set(drivername="postgresql+psycopg")
        options["connect_args"] = {"connect_timeout": 3}
    else:
        raise ValueError("Use SQLite or PostgreSQL for DATABASE_URL")
    engine = create_engine(parsed, pool_pre_ping=True, **options)
    schema.create_all(engine)
    with engine.begin() as db:
        if db.scalar(select(counter.c.id).where(counter.c.id == 1)) is None:
            db.execute(counter.insert().values(id=1, completed=0))
    return engine


def read_count(engine) -> int:
    with engine.connect() as db:
        return db.execute(
            select(counter.c.completed).where(counter.c.id == 1)
        ).scalar_one()


def do_work(engine) -> int:
    with engine.begin() as db:
        statement = (
            update(counter)
            .where(counter.c.id == 1)
            .values(completed=counter.c.completed + 1)
            .returning(counter.c.completed)
        )
        return db.execute(statement).scalar_one()
