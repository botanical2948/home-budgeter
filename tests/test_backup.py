import asyncio
import datetime as dt
import sqlite3

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.backup import backup_dir, daily_backup, pre_upgrade_backup
from app.db import MIGRATIONS_DIR, make_engine
from app.main import _backup_timer, create_app


def _db(tmp_path, rows=1):
    path = tmp_path / "budget.db"
    con = sqlite3.connect(path)
    con.execute("create table t (n integer)")
    con.executemany("insert into t values (?)", [(i,) for i in range(rows)])
    con.commit()
    con.close()
    return path


def _count(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("select count(*) from t").fetchone()[0]
    finally:
        con.close()


def test_daily_backup_keeps_first_copy_of_the_day(tmp_path):
    db = _db(tmp_path, rows=1)
    first = daily_backup(db)
    assert first and first.name == f"budget-{dt.date.today():%Y-%m-%d}.db"
    sqlite3.connect(db).execute("insert into t values (99)").connection.commit()
    assert daily_backup(db) is None  # already have today's: not overwritten
    assert _count(first) == 1
    assert daily_backup(db, overwrite=True) == first and _count(first) == 2  # manual run
    assert not list(backup_dir(db).glob("*.tmp"))


def test_daily_backup_prunes_only_dated_files(tmp_path):
    db = _db(tmp_path)
    folder = backup_dir(db)
    folder.mkdir()
    for day in range(1, 6):
        (folder / f"budget-2020-01-0{day}.db").write_bytes(b"x")
    keeper = pre_upgrade_backup(db, "0001", "0002")
    daily_backup(db, keep=2)
    names = sorted(p.name for p in folder.iterdir())
    assert keeper.name in names  # pruning the daily files never touches upgrade copies
    dated = [n for n in names if n.startswith("budget-2")]
    assert dated == ["budget-2020-01-05.db", f"budget-{dt.date.today():%Y-%m-%d}.db"]


def test_pre_upgrade_backups_are_never_overwritten_and_pruned_separately(tmp_path):
    db = _db(tmp_path)
    a = pre_upgrade_backup(db, "0001", "0002", keep=2)
    b = pre_upgrade_backup(db, "0002", "0003", keep=2)
    assert a != b and a.exists() and b.exists()
    c = pre_upgrade_backup(db, "0003", "0004", keep=2)
    assert c.exists() and len(list(backup_dir(db).glob("budget-before-upgrade-*.db"))) == 2


def test_timer_creates_the_days_backup(tmp_path):
    db = _db(tmp_path)

    async def run():
        task = asyncio.create_task(_backup_timer(db, 0.01))
        await asyncio.sleep(0.2)
        task.cancel()

    asyncio.run(run())
    assert (backup_dir(db) / f"budget-{dt.date.today():%Y-%m-%d}.db").exists()


def test_upgrade_takes_a_pre_upgrade_copy(tmp_path):
    db = tmp_path / "budget.db"
    engine = make_engine(f"sqlite:///{db}")
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    with engine.begin() as conn:  # an older database, one upgrade behind
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0002")
    engine.dispose()

    with TestClient(create_app(f"sqlite:///{db}", backup=True)):
        pass
    copies = list(backup_dir(db).glob("budget-before-upgrade-0002-to-*.db"))
    assert len(copies) == 1
    con = sqlite3.connect(copies[0])
    assert con.execute("select version_num from alembic_version").fetchone() == ("0002",)
    cols = [r[1] for r in con.execute("pragma table_info(goals)")]
    assert "priority" not in cols  # the copy really is from before the upgrade
    con.close()
    live = sqlite3.connect(db)
    assert live.execute("select version_num from alembic_version").fetchone() != ("0002",)
    live.close()

    # Starting again with nothing to upgrade makes no further upgrade copy.
    with TestClient(create_app(f"sqlite:///{db}", backup=True)):
        pass
    assert len(list(backup_dir(db).glob("budget-before-upgrade-*.db"))) == 1


def test_fresh_install_has_nothing_to_back_up(tmp_path):
    db = tmp_path / "budget.db"
    with TestClient(create_app(f"sqlite:///{db}", backup=True)):
        pass
    assert not backup_dir(db).exists()
