from alembic import context
from sqlalchemy import text

from src.data import models  # noqa: F401  (registers tables on Base.metadata)
from src.data.database import Base, make_engine

config = context.config
target_metadata = Base.metadata


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection")
    if connectable is None:
        engine = make_engine(config.get_main_option("sqlalchemy.url"))
        with engine.connect() as connection:
            _run(connection)
        engine.dispose()
    else:
        _run(connectable)


def _run(connection) -> None:
    # Table rebuilds rename tables that others reference; disable FK checks
    # for the duration (must happen outside a transaction in SQLite).
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()
    connection.commit()
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    if not config.attributes.get("check_fk", True):
        return
    bad = connection.execute(text("PRAGMA foreign_key_check")).fetchall()
    if bad:
        raise RuntimeError(f"Foreign key violations after migration: {bad[:5]}")


if context.is_offline_mode():  # pragma: no cover
    raise SystemExit("Offline migrations are not supported.")
run_migrations_online()
