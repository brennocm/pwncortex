"""Migrations: fresh database and conversion of a legacy (pre-Alembic) database."""

import sqlite3
from pathlib import Path

import sqlalchemy as sa

from src.data.database import make_engine
from src.data.migrate import upgrade_database

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _legacy_db(path: Path) -> None:
    src = (
        (FIXTURES / "legacy_models.py.txt")
        .read_text()
        .replace(
            "from src.data.database import Base",
            "from sqlalchemy.orm import declarative_base\nBase = declarative_base()",
        )
    )
    ns: dict = {}
    exec(src, ns)  # noqa: S102 - trusted fixture: the schema shipped before migrations
    ns["Base"].metadata.create_all(sa.create_engine(f"sqlite:///{path}"))
    c = sqlite3.connect(path)
    c.executescript(
        """
        insert into projects values ('p1','Proj','d','Active','2026-01-01 00:00:00','# old draft',NULL);
        insert into nodes values (1,'p1','10.0.0.1','h1',NULL,'n','Critical');
        insert into nodes values (2,'gone','10.0.0.2',NULL,NULL,NULL,'Low');
        insert into ports values (1,1,445,'tcp','open',NULL,'smb',NULL,NULL,NULL,NULL,NULL);
        insert into ports values (2,1,445,'tcp','open',NULL,'microsoft-ds',NULL,NULL,NULL,NULL,NULL);
        insert into ports values (3,2,80,'tcp','open',NULL,'http',NULL,NULL,NULL,NULL,NULL);
        insert into vulnerabilities values (1,1,'CVE-2017-0144',9.3,445,'MS17-010','eternalblue','Critical');
        insert into vulnerabilities values (2,2,NULL,NULL,NULL,'orphan','x','High');
        insert into checklist_items values ('c1','p1','WSTG-INFO-01','t','Web','done','');
        insert into checklist_items values ('c2','gone','WSTG-INFO-01','t','Web','done','');
        insert into chat_messages values ('m1','p1','user','hi','2026-01-01 00:00:00');
        insert into chat_messages values ('m2','p1','report_note','rn','2026-01-01 00:00:00');
        insert into app_settings values ('llm_provider','ollama');
        insert into notes values ('n1','p1','T','body','[]','verified',2,'2026-01-01','2026-01-01');
        insert into node_explanations values (1,1,'e','2026-01-01',0);
        """
    )
    c.commit()
    c.close()


def test_fresh_database_reaches_head(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    upgrade_database(eng)
    tables = set(sa.inspect(eng).get_table_names())
    assert {"findings", "finding_candidates", "report_templates", "jobs", "admin_sessions"} <= tables
    assert "vulnerabilities" not in tables
    upgrade_database(eng)  # idempotent


def test_legacy_database_is_converted(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_db(path)
    upgrade_database(make_engine(f"sqlite:///{path}"))
    c = sqlite3.connect(path)
    q = lambda s: c.execute(s).fetchall()  # noqa: E731
    assert q("select id, status from projects") == [("p1", "active")]
    assert q("select id from nodes") == [(1,)]  # orphan node dropped
    assert q("select id, service from ports") == [(2, "microsoft-ds")]  # duplicate collapsed, newest kept
    assert q("select title, severity, cve_ids, source from findings") == [
        ("MS17-010", "critical", '["CVE-2017-0144"]', "legacy")
    ]
    assert q("select node_id, port_id from finding_assets") == [(1, 2)]
    notes = dict(q("select title, linked_node_id from notes"))
    assert notes["T"] is None  # link to orphan node cleared
    assert "Nota do relatório" in notes and "Rascunho do relatório (versão anterior)" in notes
    assert q("select count(*) from checklist_items") == [(1,)]
    assert q("select role from chat_messages") == [("user",)]
    assert q("select count(*) from reports") == [(1,)]
    assert q("select version_num from alembic_version")[0][0] != "0001"
    assert q("PRAGMA foreign_key_check") == []
