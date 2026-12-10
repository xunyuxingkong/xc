"""Protect existing SQLite data before additive schema migrations."""
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def backup_before_schema_change(connection, database, required_tables, *, existed=True):
    existing = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not existed or set(required_tables) <= existing:
        return None
    directory = Path(database).parent / 'upgrade-backups'
    directory.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, suffix='.sqlite3', delete=False) as stream:
            temp = Path(stream.name)
        with closing(sqlite3.connect(temp)) as target:
            connection.backup(target)
            if target.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('升级前备份未通过数据库完整性检查。')
        now = datetime.now(timezone.utc)
        destination = directory / f'user-before-upgrade-{now:%Y%m%dT%H%M%S%fZ}-{uuid4().hex[:8]}.sqlite3'
        os.replace(temp, destination)
        return destination
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
