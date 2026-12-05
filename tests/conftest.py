import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ["PWNCORTEX_JOBS_SYNC"] = "1"
os.environ.pop("PWNCORTEX_OFFLINE", None)
os.environ.pop("PWNCORTEX_ADMIN_PASSWORD", None)

FIXTURES = ROOT / "tests" / "fixtures"
PASSWORD = "correct horse battery"


@pytest.fixture(scope="session")
def migrated_db(tmp_path_factory) -> Path:
    from src.data.database import make_engine
    from src.data.migrate import upgrade_database

    path = tmp_path_factory.mktemp("db") / "template.db"
    eng = make_engine(f"sqlite:///{path}")
    upgrade_database(eng)
    eng.dispose()
    return path


@pytest.fixture
def env(tmp_path, migrated_db, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from src.data import database
    from src.domain import settings

    db_path = tmp_path / "pwncortex.db"
    shutil.copy(migrated_db, db_path)
    eng = database.make_engine(f"sqlite:///{db_path}")
    monkeypatch.setattr(database, "engine", eng)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(autocommit=False, autoflush=False, bind=eng))
    monkeypatch.setenv("PWNCORTEX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PWNCORTEX_UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "_fernet", None)
    from src.domain import auth

    auth.throttle._fails.clear()
    yield tmp_path
    eng.dispose()


@pytest.fixture
def anon(env):
    from fastapi.testclient import TestClient

    from src.server.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def client(anon):
    from src.domain import auth

    anon.headers["X-PwnCortex"] = "1"
    r = anon.post("/auth/setup", json={"token": auth.current_setup_token(), "password": PASSWORD})
    assert r.status_code == 200, r.text
    return anon


@pytest.fixture
def db(env):
    from src.data import database

    s = database.SessionLocal()
    yield s
    s.close()


@pytest.fixture
def project(client):
    r = client.post("/projects", json={"name": "ACME Interno", "client_name": "ACME", "engagement_type": "internal"})
    assert r.status_code == 201, r.text
    return r.json()


def upload(client, project_id, name, data=None, **form):
    data = data if data is not None else (FIXTURES / name).read_bytes()
    return client.post(f"/projects/{project_id}/imports", files={"file": (name, data)}, data=form)
