"""Plan reconciliation of dates from filenames and file facts."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

from tui_renamer.core import (
    ESTIMATED_DATE_SUFFIX,
    FileFacts,
    earliest_date,
    earliest_source,
    estimated_filename_date,
    filename_clock_text,
    filename_date_match,
)


@dataclass(frozen=True)
class ReconcileCandidate:
    label: str
    moment: datetime
    precision: str
    warning: str = ""
    capture: bool = False
    blocked: bool = False
    assigned: bool = False
    inferred: bool = False

    @property
    def can_name(self) -> bool:
        return not self.blocked and self.precision in {"minute", "second"}

    @property
    def recorded_capture(self) -> bool:
        return (
            self.capture
            and self.precision == "second"
            and not self.blocked
            and not self.inferred
            and self.label not in {"Filename", "JSON creationTime", "QuickTime mvhd"}
            and not self.label.endswith(" occurrence)")
        )


@dataclass(frozen=True)
class Reconciliation:
    name: str
    filename: ReconcileCandidate | None
    earliest: ReconcileCandidate | None
    recommended: ReconcileCandidate | None
    candidates: tuple[ReconcileCandidate, ...]
    stamp_span: tuple[int, int] | None
    reason: str = ""

    def from_source(self, label: str) -> ReconcileCandidate | None:
        """Resolve one unambiguous candidate from this file, independent of other files."""
        matches = [
            item
            for item in self.candidates
            if item.label == label
            and not item.blocked
            and not item.assigned
            and not item.label.endswith(" occurrence)")
        ]
        if matches and len({item.moment.timestamp() for item in matches}) == 1:
            return matches[0]
        return None

    def proposed_name(self, candidate: ReconcileCandidate, *, use_prefix: bool = True) -> str:
        if not candidate.can_name:
            return self.name
        stamp = filename_clock_text(candidate.moment)
        if (
            candidate.precision == "minute"
            or candidate.inferred
            or (self.filename and self.filename.inferred and not candidate.capture)
        ):
            stamp += ESTIMATED_DATE_SUFFIX
        if self.stamp_span is not None:
            start, end = self.stamp_span
            return f"{self.name[:start]}{stamp}{self.name[end:]}"
        stem, suffix = Path(self.name).stem, Path(self.name).suffix
        return f"{stamp}-{stem}{suffix}" if use_prefix else f"{stem}-{stamp}{suffix}"


def clock_warning(wall: datetime, zone: tzinfo) -> str:
    instants = set()
    for fold in (0, 1):
        instant = wall.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if instant.astimezone(zone).replace(tzinfo=None) == wall:
            instants.add(instant)
    if not instants:
        return "This local time does not exist in the selected timezone."
    if len(instants) > 1:
        return "This local time occurs twice in the selected timezone."
    return ""


def _candidate(
    label: str, moment: datetime, precision: str, capture: bool, *, known: bool = False
) -> ReconcileCandidate:
    warning = (
        "" if known else clock_warning(moment.replace(tzinfo=None, microsecond=0), moment.tzinfo)
    )
    blocked = bool(warning) or precision not in {"date", "minute", "second"}
    if not warning:
        warning = {
            "date": "Date only. The file time uses 12:00.",
            "minute": "Seconds assumed. The filename and file time use zero seconds.",
            "second": "",
        }.get(precision, "The date precision is uncertain.")
    return ReconcileCandidate(
        label,
        moment,
        precision,
        warning,
        capture and precision == "second" and not blocked,
        blocked,
    )


def _bounds(candidate: ReconcileCandidate) -> tuple[datetime, datetime]:
    start = candidate.moment
    if candidate.precision == "date":
        start = start.replace(hour=0)
        end = start + timedelta(days=1)
    elif candidate.precision == "minute":
        end = start + timedelta(minutes=1)
    else:
        end = start
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def _recommended(
    filename: ReconcileCandidate | None, earliest: ReconcileCandidate | None
) -> ReconcileCandidate | None:
    if filename is None or earliest is None:
        candidate = filename or earliest
        return candidate if candidate is not None and not candidate.blocked else None
    if filename.blocked or earliest.blocked:
        return None
    filename_start, filename_end = _bounds(filename)
    earliest_start, earliest_end = _bounds(earliest)
    if filename_end <= earliest_start:
        return filename
    if earliest_end < filename_start or (
        earliest_end == filename_start and earliest.precision != "second"
    ):
        return earliest
    return None


CAPTURE_AGREEMENT = timedelta(seconds=15)


def fits_partial_time(filename: ReconcileCandidate, candidate: ReconcileCandidate) -> bool:
    start, end = _bounds(filename)
    return start <= candidate.moment.astimezone(timezone.utc) < end


def _partial_recommendation(
    filename: ReconcileCandidate, options: list[ReconcileCandidate]
) -> tuple[ReconcileCandidate | None, str]:
    if filename.blocked:
        return None, "Timezone unclear"
    trusted = sorted(
        (option for option in options if option.recorded_capture),
        key=lambda option: option.moment.timestamp(),
    )
    matching = [option for option in trusted if fits_partial_time(filename, option)]
    if (
        len(trusted) > 1
        and trusted[-1].moment.astimezone(timezone.utc) - trusted[0].moment.astimezone(timezone.utc)
        > CAPTURE_AGREEMENT
    ):
        return None, "Capture conflict"
    if matching:
        return matching[0], "Capture fills missing time"
    if len({item.label for item in trusted}) > 1 and filename.precision == "minute":
        start, end = _bounds(filename)
        near = [
            option
            for option in trusted
            if start - CAPTURE_AGREEMENT
            <= option.moment.astimezone(timezone.utc)
            < end + CAPTURE_AGREEMENT
        ]
        if len(near) == len(trusted):
            return near[0], "Capture matches near minute"
    if filename.precision == "date":
        # Preserve the existing handling of an earlier recorded capture or a same-day file clock.
        earlier = (
            trusted[0]
            if trusted
            else min(
                (
                    item
                    for item in options
                    if item.precision == "second"
                    and not item.blocked
                    and fits_partial_time(filename, item)
                ),
                key=lambda item: item.moment.timestamp(),
                default=None,
            )
        )
        _, end = _bounds(filename)
        if earlier is not None and earlier.moment.astimezone(timezone.utc) < end:
            return earlier, ("Earlier recorded capture" if trusted else "File time matches day")
    return None, "Dates disagree" if trusted else (
        "Missing seconds" if filename.precision == "minute" else "Missing time of day"
    )


def reconcile_dates(
    name: str, facts: FileFacts, zone: tzinfo, *, per_file_zone: bool = False
) -> Reconciliation:
    """Resolve a filename against recorded captures and filesystem timestamps."""
    wall, precision, span = filename_date_match(name)
    filename = None
    if wall is not None and precision is not None:
        if precision == "date":
            wall = wall.replace(hour=12)
        inferred = estimated_filename_date(name)
        filename = _candidate(
            "Filename", wall.replace(tzinfo=zone), precision, capture=not inferred
        )
        if inferred:
            filename = replace(
                filename,
                inferred=True,
                warning=filename.warning or "Estimated from neighboring photos.",
            )
            span = (span[0], span[1] + len(ESTIMATED_DATE_SUFFIX))

    source = earliest_date(facts)
    alternatives = [
        fact
        for fact in facts.candidates
        if fact.instant is not None and fact.label not in {"Filename", "Geodata"}
    ]
    if source is not None and source not in alternatives:
        alternatives.append(source)
    options = {}
    folds = []
    for fact in alternatives:
        moment = fact.instant.astimezone(zone)
        known = False
        if per_file_zone:
            raw_capture = fact.label == facts.capture_label and facts.capture_wall is not None
            if raw_capture:
                moment = facts.capture_wall.replace(tzinfo=facts.capture_offset or zone)
            known = not raw_capture or facts.capture_offset is not None
        option = _candidate(
            earliest_source(fact), moment, fact.precision, fact.capture, known=known
        )
        options[fact] = option
        if per_file_zone:
            folds.extend(_fold_options(option, capture=fact.capture))
    if per_file_zone and filename is not None:
        folds.extend(_fold_options(filename, capture=not filename.inferred))
    earliest = options.get(source)
    if per_file_zone and options:
        earliest = min(options.values(), key=lambda item: item.moment.timestamp())
    if filename is not None and filename.precision != "second":
        recommended, reason = _partial_recommendation(filename, list(options.values()))
    else:
        recommended = _recommended(filename, earliest)
        reason = ""
    candidates = dict.fromkeys((recommended, filename, earliest, *options.values(), *folds))
    candidates.pop(None, None)
    return Reconciliation(name, filename, earliest, recommended, tuple(candidates), span, reason)


def _fold_options(candidate: ReconcileCandidate, *, capture: bool) -> list[ReconcileCandidate]:
    if not candidate.blocked or "occurs twice" not in candidate.warning:
        return []
    return [
        replace(
            candidate,
            label=f"{candidate.label} ({label} occurrence)",
            moment=candidate.moment.replace(fold=fold),
            warning="Ambiguous local time. Confirm this offset.",
            capture=capture and candidate.precision == "second",
            blocked=False,
        )
        for fold, label in enumerate(("first", "second"))
    ]


def assigned_reconcile_candidate(candidate: ReconcileCandidate, zone: tzinfo) -> ReconcileCandidate:
    """Keep the selected instant and recheck its clock in the current display zone."""
    label = candidate.label if candidate.assigned else f"Chosen · {candidate.label}"
    chosen = _candidate(
        label, candidate.moment.astimezone(zone), candidate.precision, candidate.capture, known=True
    )
    return replace(
        chosen,
        assigned=True,
        inferred=candidate.inferred,
        warning=chosen.warning or (candidate.warning if candidate.inferred else ""),
    )


def neighbor_reconcile_candidate(
    before: tuple[str, ReconcileCandidate],
    after: tuple[str, ReconcileCandidate],
    fraction: float,
    zone: tzinfo,
) -> ReconcileCandidate | None:
    left = before[1].moment.astimezone(timezone.utc)
    right = after[1].moment.astimezone(timezone.utc)
    gap = right - left
    if not timedelta(seconds=2) <= gap <= timedelta(minutes=30):
        return None
    instant = (left + gap * fraction).replace(microsecond=0)
    if not left < instant < right:
        return None
    candidate = _candidate("Suggested from neighbors", instant.astimezone(zone), "second", False)
    if candidate.blocked:
        return None
    evidence = "\n".join(
        f"{name}  {date.moment:%Y-%m-%d %H:%M:%S %z}  ·  {date.label}"
        for name, date in (before, after)
    )
    return replace(
        candidate,
        assigned=True,
        inferred=True,
        warning=f"Estimated from neighboring photos.\n{evidence}",
    )
