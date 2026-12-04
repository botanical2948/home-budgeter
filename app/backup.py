"""Backups of the SQLite database, taken with SQLite's online backup API (safe while in use).

Two kinds, both in `<data dir>/backups/`:
- daily:          budget-YYYY-MM-DD.db - one per day, the first copy of that day is kept.
- before upgrade: budget-before-upgrade-<from>-to-<to>-<timestamp>.db - taken only when a database
                  upgrade is about to run, and never overwritten by the daily backups.
"""

import datetime as dt
import os
import sqlite3
from pathlib import Path

from . import settings

PRE_UPGRADE_TO_KEEP = 10


def backup_dir(db_path: Path) -> Path:
    return db_path.parent / "backups"


def _copy(db_path: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")  # a half-written file must never look finished
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    os.replace(tmp, target)
    return target


def daily_backup(
    db_path: Path, keep: int = settings.BACKUPS_TO_KEEP, overwrite: bool = False
) -> Path | None:
    """Back up today's copy unless one exists already (or `overwrite`). None if nothing was done."""
    if not db_path.exists():
        return None
    target = backup_dir(db_path) / f"{db_path.stem}-{dt.date.today():%Y-%m-%d}.db"
    if target.exists() and not overwrite:
        return None
    _copy(db_path, target)
    dated = sorted(backup_dir(db_path).glob(f"{db_path.stem}-????-??-??.db"))
    for old in dated[:-keep]:
        old.unlink()
    return target


def pre_upgrade_backup(
    db_path: Path, from_rev: str, to_rev: str, keep: int = PRE_UPGRADE_TO_KEEP
) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{db_path.stem}-before-upgrade-{from_rev}-to-{to_rev}-{stamp}.db"
    target = _copy(db_path, backup_dir(db_path) / name)
    old = sorted(
        backup_dir(db_path).glob(f"{db_path.stem}-before-upgrade-*.db"),
        key=lambda p: p.stat().st_mtime,
    )
    for path in old[:-keep]:
        path.unlink()
    return target


def sqlite_path(url: str) -> Path | None:
    return Path(url.removeprefix("sqlite:///")) if url.startswith("sqlite:///") else None
