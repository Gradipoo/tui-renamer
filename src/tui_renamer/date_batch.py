"""Review and execute the exact date changes chosen for a batch."""

from __future__ import annotations

import os
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, tzinfo
from pathlib import Path

from tui_renamer.core import FileFacts, format_offset
from tui_renamer.journal import Batch, Journal, RenameOp, move_to_free_path
from tui_renamer.metadata import (
    IMAGE_EXTENSIONS,
    PIEXIF_AVAILABLE,
    can_write_metadata,
    reconcile_metadata_target,
    set_birthtime,
    write_file_metadata_and_offset,
)
from tui_renamer.reconcile import (
    ReconcileCandidate,
    Reconciliation,
    fits_partial_time,
    neighbor_reconcile_candidate,
)
from tui_renamer.scan_candidates import numeric_stem
from tui_renamer.scan_notes import notes_path_for
from tui_renamer.scan_pairing import IMAGE_SUFFIXES


def file_revision(path: Path) -> tuple[int, ...] | None:
    try:
        info = path.lstat()
    except OSError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@dataclass(frozen=True)
class DateReviewFile:
    path: Path
    facts: FileFacts
    dates: Reconciliation
    revision: tuple[int, ...] | None
    sidecar_revision: tuple[int, ...] | None
    birth: float | None
    modified: float | None
    locked: bool
    embedded: dict[str, str | None]
    zone: tzinfo | None = None
    zone_note: str = ""
    timezone_issue: str = ""

    def is_current(self) -> bool:
        return (
            self.revision is not None
            and self.revision == file_revision(self.path)
            and (
                self.facts.sidecar is None
                or self.sidecar_revision == file_revision(self.facts.sidecar)
            )
        )


def photo_sequence(file: DateReviewFile) -> tuple[str, int] | None:
    if file.revision is None or file.path.suffix.lower() not in IMAGE_SUFFIXES:
        return None
    stem = file.path.stem
    if file.dates.stamp_span is not None:
        start, end = file.dates.stamp_span
        stem = stem[:start] + stem[end:]
    return numeric_stem(stem.strip("-_ ."))


def add_neighbor_suggestions(files: list[DateReviewFile], zone: tzinfo) -> list[DateReviewFile]:
    sequences: dict[tuple[str, int], list[DateReviewFile]] = {}
    for file in files:
        if (sequence := photo_sequence(file)) is not None:
            sequences.setdefault(sequence, []).append(file)

    result = []
    for file in files:
        if (
            file.dates.recommended is None
            and not file.timezone_issue
            and file.dates.reason in {"", "Missing seconds", "Missing time of day"}
        ):
            suggestion = _suggest_neighbor_date(file, sequences, file.zone or zone)
            if suggestion is not None:
                dates = replace(file.dates, candidates=(*file.dates.candidates, suggestion))
                file = replace(file, dates=dates)
        result.append(file)
    return result


def _suggest_neighbor_date(
    file: DateReviewFile, sequences: dict[tuple[str, int], list[DateReviewFile]], zone: tzinfo
) -> ReconcileCandidate | None:
    sequence = photo_sequence(file)
    if sequence is None:
        return None
    prefix, index = sequence
    neighbors = {
        number: sequences[prefix, number]
        for number in range(index - 10, index + 11)
        if (prefix, number) in sequences
    }
    lower = max((number for number in neighbors if number < index), default=None)
    upper = min((number for number in neighbors if number > index), default=None)
    if (
        lower is None
        or upper is None
        or any(len(neighbors[number]) != 1 for number in (lower, index, upper))
    ):
        return None
    anchors = []
    for number in (lower, upper):
        neighbor = neighbors[number][0]
        if neighbor.timezone_issue:
            return None
        eligible = [option for option in neighbor.dates.candidates if option.recorded_capture]
        filename = neighbor.dates.filename
        if not eligible and filename and filename.capture:
            eligible = [filename]
        if not eligible or len({option.moment.timestamp() for option in eligible}) != 1:
            return None
        anchors.append((neighbor.path.name, eligible[0]))
    suggestion = neighbor_reconcile_candidate(
        anchors[0], anchors[1], (index - lower) / (upper - lower), zone
    )
    filename = file.dates.filename
    if filename is not None and (
        filename.blocked
        or filename.precision == "second"
        or (suggestion is not None and not fits_partial_time(filename, suggestion))
    ):
        return None
    return suggestion


@dataclass(frozen=True)
class DateChange:
    path: Path
    target: Path
    moment: datetime | None = None
    modified: bool = False
    birth: bool = False
    capture: bool = False
    notes: bool = False

    @property
    def rename(self) -> bool:
        return self.target != self.path


def _clock(stamp: float | None, zone: tzinfo) -> str:
    if stamp is None:
        return "unavailable"
    return _display(datetime.fromtimestamp(stamp, zone))


def _display(moment: datetime) -> str:
    return f"{moment:%Y-%m-%d %H:%M:%S} {format_offset(moment)}"


def _exists(path: Path) -> bool:
    return os.path.lexists(path)


def _metadata_available(path: Path, exiftool: str | None) -> bool:
    if path.suffix.lower() in IMAGE_EXTENSIONS:
        return PIEXIF_AVAILABLE
    return bool(exiftool) and can_write_metadata(path)


@dataclass(frozen=True)
class DateValueDiff:
    before: tuple[int, int]
    after: tuple[int, int]


@dataclass(frozen=True)
class DateReviewRow:
    detail: str
    date: str = ""
    source: str = ""
    status: str = "Needs review"
    change: DateChange | None = None
    diffs: tuple[DateValueDiff, ...] = ()
    new_name: str = ""
    offset: str = ""
    moment: datetime | None = None
    hint: str = ""

    @property
    def fields(self) -> str:
        change = self.change
        if change is None:
            return "—"
        return " ".join(
            label
            for enabled, label in (
                (change.rename, "Name"),
                (change.modified, "Mtime"),
                (change.birth, "Birth"),
                (change.capture, "Capture"),
            )
            if enabled
        )


def _free_review_name(path: Path, name: str, reserved: set[str]) -> str:
    stem, suffix = os.path.splitext(name)
    moves_notes = _exists(notes_path_for(path))
    number = 0
    while True:
        if name == path.name:
            return name
        target = path.with_name(name)
        if (
            name.casefold() not in reserved
            and not _exists(target)
            and not (moves_notes and _exists(notes_path_for(target)))
        ):
            reserved.add(name.casefold())
            return name
        number += 1
        name = f"{stem}-{number:02d}{suffix}"


def review_date_changes(
    files: list[DateReviewFile],
    options: list[tuple[int | None, bool, bool, bool, bool]],
    *,
    zone: tzinfo,
    prefix: bool,
    exiftool: str | None,
    birth_available: bool,
    confirmed_zones: set[Path] | None = None,
    build_name: Callable[[DateReviewFile, ReconcileCandidate], str] | None = None,
    reserved_names: Iterable[str] = (),
) -> list[DateReviewRow]:
    proposed = []
    reserved = {file.path.name.casefold() for file in files}
    reserved.update(name.casefold() for name in reserved_names)
    invalid = set()
    for file, (choice, filenames, _, _, _) in zip(files, options, strict=True):
        name = file.path.name
        if filenames and not file.locked and choice is not None:
            candidate = file.dates.candidates[choice]
            if build_name is None:
                name = file.dates.proposed_name(candidate, use_prefix=prefix)
            elif not candidate.blocked and candidate.precision == "second":
                name = build_name(file, candidate)
                if Path(name).name != name or name in {"", ".", ".."} or "\0" in name:
                    invalid.add(file.path)
                    name = file.path.name
                elif name != file.path.name:
                    name = _free_review_name(file.path, name, reserved)
        proposed.append(file.path.with_name(name))
    claimed = Counter(
        target.name.casefold()
        for file, target in zip(files, proposed, strict=True)
        if target != file.path
    )
    rows = []
    for file, target, (choice, filenames, filesystem, creation, capture) in zip(
        files, proposed, options, strict=True
    ):
        lines = [file.path.name]
        if file.zone_note:
            lines.append(file.zone_note)
        if file.timezone_issue:
            lines.append(file.timezone_issue)
        diffs: list[DateValueDiff] = []

        def add_diff(label: str, old: str, new: str) -> None:
            header = f"{label}  "
            separator = "  →  " if old else "→  "
            before = sum(len(line) + 1 for line in lines) + len(header)
            after = before + len(old) + len(separator)
            diffs.append(DateValueDiff((before, before + len(old)), (after, after + len(new))))
            lines.append(f"{header}{old}{separator}{new}")

        if file.revision is None:
            rows.append(
                DateReviewRow("File unavailable or symbolic link.", hint="File unavailable")
            )
            continue
        if choice is None:
            recommended = file.dates.recommended
            reason = file.dates.reason or (
                "Timezone unclear"
                if any(item.blocked for item in file.dates.candidates)
                else "No reliable date"
            )
            lines.append(reason + ".")
            if file.dates.filename is not None:
                filename = file.dates.filename
                lines.append(
                    f"Filename  {_display(filename.moment)} ({filename.precision} precision)"
                )
            recorded = [item for item in file.dates.candidates if item.recorded_capture]
            lines.extend(f"{item.label}  {_display(item.moment)}" for item in recorded)
            if recommended is not None and recommended.warning:
                lines.append(recommended.warning)
            estimate = any(item.inferred and item.assigned for item in file.dates.candidates)
            hint = (
                "Z · Timezone unclear"
                if file.timezone_issue
                else "C · Estimate available"
                if estimate
                else f"C · {reason}"
            )
            lines.append("Press C to review date sources.")
            if recommended is None:
                rows.append(DateReviewRow("\n".join(lines), hint=hint))
            else:
                rows.append(
                    DateReviewRow(
                        "\n".join(lines),
                        _display(recommended.moment),
                        recommended.label,
                        offset=format_offset(recommended.moment),
                        moment=recommended.moment,
                        hint=hint,
                    )
                )
            continue
        candidate = file.dates.candidates[choice]
        moment = candidate.moment.replace(microsecond=0)
        clock = _display(moment)
        lines.append(f"Chosen date  {clock}  ·  {candidate.label}")
        if file.dates.reason and candidate == file.dates.recommended:
            lines.append(file.dates.reason + ".")
        if candidate.warning:
            lines.append(candidate.warning)
        if candidate.blocked:
            lines.append("Choose an unambiguous source with I.")
            rows.append(
                DateReviewRow("\n".join(lines), clock, candidate.label, hint="C · Ambiguous clock")
            )
            continue
        stamp = moment.timestamp()
        modified = filesystem and (file.modified is None or abs(stamp - file.modified) >= 0.001)
        birth = (
            creation and birth_available and (file.birth is None or abs(stamp - file.birth) >= 1)
        )
        embedded_changes = [
            (tag, value, desired)
            for tag, value in file.embedded.items()
            if value != (desired := reconcile_metadata_target(file.path, tag, moment))
        ]
        metadata = capture and candidate.capture and bool(embedded_changes)
        if target != file.path:
            add_diff("Filename", file.path.name, target.name)
        elif file.path in invalid:
            lines.append("Proposed filename is invalid. Edit the name before applying.")
        elif filenames and file.locked:
            lines.append("Filename has a staged or locked name")
        elif filenames:
            lines.append(
                "Filename already matches"
                if candidate.precision == "second"
                else "Filename needs a complete timestamp"
            )
        if modified:
            add_diff("Modified time", _clock(file.modified, file.zone or zone), clock)
            add_diff("Access time", "", clock)
        elif filesystem:
            lines.append("Modified time already matches")
        if birth:
            add_diff("Creation time", _clock(file.birth, file.zone or zone), clock)
        if creation and not birth_available:
            lines.append("Creation time write unavailable")
        elif creation and not birth:
            lines.append("Creation time already matches")
        if capture and candidate.inferred:
            lines.append("Capture metadata excluded for this estimated date")
        elif capture and not _metadata_available(file.path, exiftool):
            lines.append("Capture write unavailable for this file type")
        if metadata:
            for tag, value, new in embedded_changes:
                add_diff(tag, value or "missing", new)
        elif capture and candidate.capture and file.embedded and not embedded_changes:
            lines.append("Capture metadata already matches")
        renamed = target != file.path
        notes = renamed and _exists(notes_path_for(file.path))
        collision = renamed and (
            claimed[target.name.casefold()] > 1
            or _exists(target)
            or (notes and _exists(notes_path_for(target)))
        )
        status = "Needs review"
        change = None
        hint = ""
        if file.path in invalid:
            hint = "i · Invalid filename"
        elif file.timezone_issue and (confirmed_zones is None or file.path not in confirmed_zones):
            hint = "Z · Timezone unclear"
            lines.append("Confirm the date with C or choose a timezone with Z.")
        elif collision:
            hint = "I · Name occupied"
            lines.append(
                "Destination occupied. Choose a different source or exclude Filename with I."
            )
        elif capture and not candidate.capture and not candidate.inferred and embedded_changes:
            hint = "I · Capture unavailable"
            lines.append(
                "This source cannot set capture dates. "
                "Choose another source or exclude Capture with I."
            )
        elif renamed or modified or birth or metadata:
            if notes:
                add_diff(
                    "Review notes", notes_path_for(file.path).name, notes_path_for(target).name
                )
            change = DateChange(file.path, target, moment, modified, birth, metadata, notes)
            status = "Update"
            if candidate == file.dates.recommended and file.dates.reason.startswith("Capture "):
                hint = "Update · Time filled"
        else:
            lines.append("No changes with these options")
            status = "Match"
        rows.append(
            DateReviewRow(
                "\n".join(lines),
                clock,
                candidate.label,
                status,
                change,
                tuple(diffs),
                target.name,
                format_offset(moment),
                moment,
                hint,
            )
        )
    return rows


def apply_date_changes(
    changes: list[DateChange],
    journal: Journal,
    *,
    zone: tzinfo,
    exiftool: str | None,
    setfile: str | None,
    completed: set[Path] | None = None,
) -> tuple[Batch, dict[Path, Path], list[str], list[str]]:
    batch = Batch("reconcile")
    moved: dict[Path, Path] = {}
    details: list[str] = []
    errors: list[str] = []
    for change in changes:
        before_errors = len(errors)
        path = change.path
        if change.rename:
            try:
                move_to_free_path(path, change.target)
            except OSError as exc:
                errors.append(f"{path.name}: rename failed ({exc})")
                continue
            batch.ops.append(RenameOp(path, change.target, require_free=True))
            moved[path] = change.target
            details.append(f"Renamed {path.name} → {change.target.name}")
            if change.notes:
                old_notes = notes_path_for(path)
                new_notes = notes_path_for(change.target)
                try:
                    move_to_free_path(old_notes, new_notes)
                except OSError as exc:
                    errors.append(f"{old_notes.name}: notes rename failed ({exc})")
                else:
                    batch.ops.append(RenameOp(old_notes, new_notes, require_free=True))
            path = change.target
        if not (change.modified or change.birth or change.capture) or change.moment is None:
            if completed is not None and len(errors) == before_errors and change.rename:
                completed.add(path)
            continue
        try:
            op = journal.snapshot(path, mode=None if change.capture else "times")
        except OSError as exc:
            errors.append(f"{path.name}: undo snapshot failed ({exc})")
            continue
        if op.copy_failed:
            errors.append(f"{path.name}: date writes skipped because backup failed")
            continue
        batch.ops.append(op)
        if change.capture:
            if write_file_metadata_and_offset(path, change.moment, exiftool=exiftool):
                details.append(f"Embedded dates written for {path.name}")
            else:
                errors.append(f"{path.name}: embedded write failed")
        # Embedded writes can change mtime. Restore both times if filesystem writes are off.
        if change.modified or change.capture:
            stamp = change.moment.timestamp()
            times = (stamp, stamp) if change.modified else (op.atime, op.mtime)
            try:
                os.utime(path, times)
            except OSError as exc:
                errors.append(f"{path.name}: filesystem times could not be set ({exc})")
            else:
                if change.modified:
                    details.append(f"Modified and access times set for {path.name}")
        if change.birth or (change.capture and op.birth is not None and birth_supported(setfile)):
            moment = change.moment if change.birth else datetime.fromtimestamp(op.birth, zone)
            if set_birthtime(path, moment, setfile=setfile):
                if change.birth:
                    details.append(f"Creation time set for {path.name}")
            else:
                errors.append(f"{path.name}: creation time could not be set")
        if completed is not None and len(errors) == before_errors:
            completed.add(path)
    return batch, moved, details, errors


def birth_supported(setfile: str | None) -> bool:
    return os.name == "nt" or (sys.platform == "darwin" and bool(setfile))
