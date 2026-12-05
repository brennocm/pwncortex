"""Applies Alembic migrations at startup.

Databases created before the migration system existed have the legacy
tables but no ``alembic_version``: they are stamped at the legacy baseline
(0001) and then upgraded, which converts their data to the current schema.
"""

import logging
import os

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

_log = logging.getLogger(__name__)
_HERE = os.path.dirname(os.path.abspath(__file__))


def _config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(_HERE, "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def upgrade_database(engine) -> None:
    cfg = _config(str(engine.url))
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        cfg.attributes["connection"] = conn
        if "alembic_version" not in tables and "projects" in tables:
            _log.info("Legacy database detected; stamping baseline 0001.")
            cfg.attributes["check_fk"] = False  # legacy data may hold orphans
            command.stamp(cfg, "0001")
            cfg.attributes["check_fk"] = True
        command.upgrade(cfg, "head")
