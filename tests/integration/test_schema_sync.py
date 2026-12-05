"""Models and migrations must describe the same schema."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from src.data.database import Base, make_engine
from src.data.migrate import upgrade_database


def test_models_match_migrations(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 's.db'}")
    upgrade_database(eng)
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], diff
