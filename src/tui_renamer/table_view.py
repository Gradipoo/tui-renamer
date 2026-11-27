"""File-table filtering and sorting, independent of table row positions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from tui_renamer.core import (
    FileFacts,
    disagreements,
    estimated_filename_date,
    parse_filename_datetime,
)

FILTERS = (
    ("missing_capture", "Missing embedded capture date"),
    ("disagreement", "Date disagreement"),
    ("warning", "Warnings"),
    ("changed", "Changed filename"),
    ("pending", "Pending metadata"),
    ("needs_review", "Needs date review (R)"),
    ("timezone_review", "Timezone needs review (R)"),
    ("hide_completed", "Hide completed"),
    ("hide_likely", "Hide likely finished"),
)
SORTS = (
    ("Filename", "name"),
    ("Capture date", "capture"),
    ("New name", "new"),
    ("Warnings first", "warning"),
)


@dataclass(frozen=True)
class TableView:
    filters: frozenset[str] = frozenset()
    extension: str = ""
    sort: str = "name"
    descending: bool = False


def embedded_capture(facts: FileFacts) -> datetime | None:
    """Embedded photo or video date, excluding filename, JSON, and file times."""
    return next(
        (
            item.instant
            for item in facts.candidates
            if item.capture
            and item.instant is not None
            and item.label != "Filename"
            and not item.label.startswith("JSON ")
        ),
        None,
    )


def likely_finished(name: str, facts: FileFacts) -> bool:
    wall, precision = parse_filename_datetime(name)
    if (
        precision != "second"
        or estimated_filename_date(name)
        or facts.capture_offset is None
        or facts.capture_wall is None
        or wall != facts.capture_wall.replace(microsecond=0)
        or facts.json_error
    ):
        return False
    captured = facts.capture_wall.replace(tzinfo=facts.capture_offset).timestamp()
    return all(
        abs(item.instant.timestamp() - captured) < 1
        for item in facts.candidates
        if item.capture and item.instant is not None and item.label != "Filename"
    )


def matches_view(
    view: TableView,
    suffix: str,
    facts: FileFacts,
    *,
    warning: bool,
    changed: bool,
    pending: bool,
    needs_review: bool = True,
    timezone_review: bool = True,
    completed: bool = False,
    likely: bool = False,
) -> bool:
    extension = view.extension.strip().lower().lstrip(".")
    if extension and suffix.lower().lstrip(".") != extension:
        return False
    flags = {
        "missing_capture": embedded_capture(facts) is None,
        "disagreement": bool(disagreements(facts)),
        "warning": warning,
        "changed": changed,
        "pending": pending,
        "needs_review": needs_review,
        "timezone_review": timezone_review,
        "hide_completed": not completed,
        "hide_likely": not likely,
    }
    return all(flags.get(key, False) for key in view.filters)
