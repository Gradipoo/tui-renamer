"""Local records of files the user has finished reviewing."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from tui_renamer import view_config
from tui_renamer.core import json_candidates
from tui_renamer.date_batch import file_revision
from tui_renamer.scan_notes import notes_path_for, takeout_sidecar


def revision_key(path: Path) -> str | None:
    revision = file_revision(path)
    if revision is None or path.is_symlink():
        return None
    sidecar = takeout_sidecar(path, json_candidates(path))
    return json.dumps(
        (
            revision,
            sidecar.name if sidecar else None,
            file_revision(sidecar) if sidecar else None,
            file_revision(notes_path_for(path)),
        )
    )


def load_completed(directory: Path) -> dict[str, str]:
    database = view_config.config_dir() / "triage.sqlite3"
    try:
        if not database.exists():
            return {}
        with closing(sqlite3.connect(database, timeout=0.5)) as connection:
            return dict(
                connection.execute(
                    "SELECT name, revision FROM completed WHERE folder = ?",
                    (str(directory.resolve()),),
                )
            )
    except (OSError, sqlite3.Error):
        return {}


def save_completed(directory: Path, changes: dict[str, str | None]) -> None:
    if not changes:
        return
    folder = view_config.config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    key = str(directory.resolve())
    with closing(sqlite3.connect(folder / "triage.sqlite3", timeout=0.5)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS completed (folder TEXT, name TEXT, revision TEXT,"
            " PRIMARY KEY (folder, name))"
        )
        connection.executemany(
            "INSERT OR REPLACE INTO completed VALUES (?, ?, ?)",
            ((key, name, revision) for name, revision in changes.items() if revision is not None),
        )
        connection.executemany(
            "DELETE FROM completed WHERE folder = ? AND name = ?",
            ((key, name) for name, revision in changes.items() if revision is None),
        )
