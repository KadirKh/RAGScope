from __future__ import annotations

import sqlite3

from app.persistence.backup import backup_database


def test_backup_database_copies_a_consistent_sqlite_snapshot(tmp_path) -> None:
    source = tmp_path / "source.sqlite3"
    destination = tmp_path / "backups" / "snapshot.sqlite3"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE records (value TEXT NOT NULL)")
        connection.execute("INSERT INTO records(value) VALUES ('preserved')")
        connection.commit()

    backup_database(source, destination)

    with sqlite3.connect(destination) as connection:
        assert connection.execute("SELECT value FROM records").fetchone() == ("preserved",)
