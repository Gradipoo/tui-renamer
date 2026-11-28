"""Rename rules, filename dates, sidecar JSON, and timezone search.

This module does not import Textual, Pillow, or subprocess. EXIF bytes live in
metadata.py. The UI renders the same step list this module uses to build a name.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from difflib import SequenceMatcher
from pathlib import Path

from tui_renamer.scan_notes import takeout_sidecar

try:
    from zoneinfo import ZoneInfo, available_timezones

    ZONEINFO_AVAILABLE = True
except ImportError:  # pragma: no cover - Python 3.9+ has zoneinfo
    ZoneInfo = None  # type: ignore[misc, assignment]
    available_timezones = None  # type: ignore[assignment]
    ZONEINFO_AVAILABLE = False

# A date, and optionally a time, in a filename.
# Groups: Y, M, D, [hh, mm, [ss]].
FILENAME_DATE_RE = re.compile(
    r"(?<!\d)((?:18|19|20)\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])"
    r"(?:(?:[-_ T.]|\s+at\s+)([01]\d|2[0-3])[-_.:]?([0-5]\d)"
    r"(?:[-_.:]?([0-5]\d)(?:[.,_-]\d{1,6})?)?)?(?!\d)",
    re.I,
)

_NATURAL_MONTH_NAMES = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}
_NATURAL_MONTH_ALT = "|".join(sorted(_NATURAL_MONTH_NAMES, key=len, reverse=True))

_NATURAL_YMD_RE = re.compile(
    rf"(?<![a-zA-Z0-9])(1[6-9]\d\d|20\d\d)[-_.\s]+({_NATURAL_MONTH_ALT})\.?[-_.\s]+"
    r"(0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?(?![a-zA-Z0-9])",
    re.I,
)
_NATURAL_MDY_RE = re.compile(
    rf"(?<![a-zA-Z0-9])({_NATURAL_MONTH_ALT})\.?[-_.\s]+(0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?"
    rf"(?:,)?[-_.\s]+(1[6-9]\d\d|20\d\d)(?![a-zA-Z0-9])",
    re.I,
)
_NATURAL_DMY_RE = re.compile(
    rf"(?<![a-zA-Z0-9])(0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?[-_.\s]+({_NATURAL_MONTH_ALT})\.?"
    rf"(?:,)?[-_.\s]+(1[6-9]\d\d|20\d\d)(?![a-zA-Z0-9])",
    re.I,
)

EXCLUDED_TZ_PREFIXES = ("Etc/", "posix/", "right/", "SystemV/")

# Capture clocks further apart than this are a disagreement.
DISAGREE_SECONDS = 120
# A shift within this many seconds of a whole hour looks like a timezone miss.
HOUR_SLOP_SECONDS = 90
HOUR_LIMIT = 14
# A file this far from both dated neighbors, and between them, is an outlier.
NEIGHBOR_GAP = timedelta(days=30)
MIN_SANE_YEAR = 1990


@dataclass
class RenameRules:
    """Toggles that build a new filename. source_tz None means the system zone."""

    use_earliest: bool = False
    add_datetime: bool = False
    add_modtime: bool = False
    add_origtime: bool = False
    use_json_data: bool = False
    add_geodata: bool = False
    use_prefix: bool = True
    strip_original_name: bool = False
    strip_to_text: bool = False
    remove_digits: bool = False
    remove_caps: bool = False
    remove_special: bool = False
    replace_spaces: bool = False
    replace_dots: bool = False
    source_tz: str | None = None
    datetime_stamp: str = ""


@dataclass(frozen=True)
class Step:
    """One active stage in the rename pipeline, drawn as a chip."""

    key: str
    label: str
    color: str


@dataclass(frozen=True)
class DateCandidate:
    """A clock the detail pane can show. text is already formatted."""

    label: str
    text: str
    instant: datetime | None = None
    precision: str = "second"
    capture: bool = False


@dataclass
class FileFacts:
    """Everything the renamer knows about one file, after winner rules."""

    source: str = "file"
    origtime: datetime | None = None
    modtime: datetime | None = None
    origtime_text: str = ""
    modtime_text: str = ""
    geodata: str | None = None
    geodata_raw: dict[str, float] | None = None
    sidecar: Path | None = None
    candidates: list[DateCandidate] = field(default_factory=list)
    # Retain a date for filename staging when a broken sidecar hides legacy candidates.
    earliest_fallback: DateCandidate | None = None
    json_error: bool = False
    winner_source: str = ""
    winner_instant: datetime | None = None
    has_exif: bool = False
    has_offset: bool = False
    has_gps: bool = False
    capture_wall: datetime | None = None
    capture_offset: tzinfo | None = None
    capture_label: str = ""


@dataclass(frozen=True)
class Disagreement:
    """One capture clock that does not match the winner."""

    code: str
    label: str
    delta_seconds: float


@dataclass
class DatePlanItem:
    path: Path
    base: float
    prec: str
    cur: float
    target: float
    nudged: bool = False


@dataclass
class DatePlan:
    todo: list[DatePlanItem]
    same: list[DatePlanItem]
    skipped: list[str]


@dataclass
class RenameOutcome:
    done: list[tuple[Path, Path]]
    conflicts: int
    errors: list[str]


def reset_name_rules(rules: RenameRules) -> None:
    """Clear name toggles. The timezone override stays."""
    rules.use_earliest = False
    rules.add_datetime = False
    rules.add_modtime = False
    rules.add_origtime = False
    rules.use_json_data = False
    rules.add_geodata = False
    rules.use_prefix = True
    rules.strip_original_name = False
    rules.strip_to_text = False
    rules.remove_digits = False
    rules.remove_caps = False
    rules.remove_special = False
    rules.replace_spaces = False
    rules.replace_dots = False


def active_steps(rules: RenameRules) -> list[Step]:
    """Ordered pipeline. Only steps that are on are included.

    Order matches how a name is decided: source, zone, stem cleanup,
    then the time stamps, then geodata. The Prefix or Suffix chip says
    where the time stamps land in the finished name.
    """
    steps: list[Step] = []
    if rules.use_json_data:
        steps.append(Step("e", "JSON", "magenta"))
    if rules.source_tz:
        steps.append(Step("T", rules.source_tz, "cyan"))
    if rules.strip_original_name:
        steps.append(Step("x", "Strip", "red"))
    elif rules.strip_to_text:
        steps.append(Step("y", "Text", "yellow"))
    if rules.remove_digits:
        steps.append(Step("#", "Remove digits", "green"))
    if rules.remove_caps:
        steps.append(Step("c", "lower", "green"))
    if rules.remove_special:
        steps.append(Step("s", "Symbols", "green"))
    if rules.replace_dots:
        steps.append(Step(".", "Dots", "green"))
    if rules.replace_spaces:
        steps.append(Step("p", "Dashes", "green"))
    times: list[Step] = []
    if rules.use_earliest:
        times.append(Step("E", "Earliest", "yellow"))
    if rules.add_datetime:
        times.append(Step("d", "Date", "yellow"))
    if rules.add_modtime:
        times.append(Step("m", "Mod", "yellow"))
    if rules.add_origtime:
        times.append(Step("o", "Orig", "yellow"))
    if times:
        label = "Prefix" if rules.use_prefix else "Suffix"
        steps.append(Step("t", label, "cyan"))
        steps.extend(times)
    if rules.add_geodata:
        steps.append(Step("b", "Geo", "blue"))
    return steps


def list_files(directory: Path, *, strict: bool = False) -> list[Path]:
    """Top-level files, skipping dotfiles and JSON sidecars. Optionally raise on I/O errors."""
    try:
        found = [
            path
            for path in directory.iterdir()
            if path.is_file() and not path.name.startswith(".") and not path.name.endswith(".json")
        ]
    except OSError:
        if strict:
            raise
        return []
    return sorted(found, key=lambda path: path.name.lower())


def filename_clock_text(moment: datetime) -> str:
    """Same YYYY-MM-DD-HHMMSS stamp orig, mod, and today use in names."""
    return moment.strftime("%Y-%m-%d-%H%M%S")


def earliest_date(facts: FileFacts) -> DateCandidate | None:
    """Earliest eligible instant, with labels breaking ties deterministically."""
    if facts.earliest_fallback is not None:
        return facts.earliest_fallback
    eligible = [
        candidate
        for candidate in facts.candidates
        if candidate.instant is not None and candidate.label not in {"Filename", "Geodata"}
    ]
    return (
        min(eligible, key=lambda c: (c.instant.astimezone(timezone.utc), c.label))
        if eligible
        else None
    )


def earliest_source(candidate: DateCandidate) -> str:
    if candidate.label == "birth":
        return "File created"
    if candidate.label == "mtime":
        return "File modified"
    if candidate.label.startswith("EXIF"):
        return "Camera capture (EXIF)"
    return candidate.label


def strip_existing_timestamps(basename: str) -> str:
    """Drop a YYYY-MM-DD-HHMMSS stamp glued to either end of the stem."""
    basename = re.sub(r"^\d{4}-\d{2}-\d{2}-\d{6}-", "", basename)
    basename = re.sub(r"-\d{4}-\d{2}-\d{2}-\d{6}$", "", basename)
    return basename


def clean_filename(basename: str, rules: RenameRules) -> str:
    name = basename
    if rules.remove_caps:
        name = name.lower()
    if rules.remove_special:
        name = re.sub(r"[^a-zA-Z0-9\-_\s.]", "", name)
    if rules.replace_dots:
        name = re.sub(r"\.", "-", name)
    if rules.replace_spaces:
        name = re.sub(r"[\s_]+", "-", name)
    return name.strip("-_")


_COLLISION_SUFFIX = re.compile(r"\A(.+)-(\d{2})\Z")


class CollisionIndex:
    """Stem counts from one pass, used to answer collision_stem."""

    def __init__(self, stems: Iterable[str]) -> None:
        counts: dict[str, int] = {}
        suffixes: dict[str, int] = {}
        for stem in stems:
            counts[stem] = counts.get(stem, 0) + 1
            match = _COLLISION_SUFFIX.fullmatch(stem)
            if match is not None:
                base = match.group(1)
                suffixes[base] = suffixes.get(base, 0) + 1
        self.counts = counts
        self.suffixes = suffixes

    def base(self, stem: str, *, skip: str | None = None) -> str:
        """Drop one trailing -NN when another counted stem shares that base.

        `skip` ignores one stored stem, so a file is not treated as its own sibling.
        """
        match = _COLLISION_SUFFIX.fullmatch(stem)
        if match is None:
            return stem
        base = match.group(1)
        exact = self.counts.get(base, 0)
        numbered = self.suffixes.get(base, 0)
        if skip is not None:
            if skip == base:
                exact -= 1
            skipped = _COLLISION_SUFFIX.fullmatch(skip)
            if skipped is not None and skipped.group(1) == base:
                numbered -= 1
        if exact > 0 or numbered > 0:
            return base
        return stem


def collision_index(stems: Iterable[str]) -> CollisionIndex:
    """Index every stem once for later collision checks."""
    return CollisionIndex(stems)


def collision_stem(stem: str, sibling_stems: Iterable[str]) -> str:
    """Drop one trailing -NN when another file shares that stem.

    Two digits count as a collision suffix only when a sibling stem is the
    same text with or without that suffix. A lone holiday-01 stays holiday-01.
    """
    return collision_index(sibling_stems).base(stem)


def preview_base(
    filename: str,
    facts: FileFacts,
    rules: RenameRules,
    *,
    stem: str | None = None,
    sibling_stems: Iterable[str] | None = None,
    reviewed_stamp: str | None = None,
) -> tuple[str, str]:
    """Stem and extension for the new name. Stem may be empty."""
    orig_base, ext = os.path.splitext(filename)
    if stem is not None:
        orig_base = stem
    if sibling_stems is not None:
        orig_base = collision_stem(orig_base, sibling_stems)
    if rules.strip_original_name:
        core = ""
    elif rules.strip_to_text:
        core = re.sub(r"[^a-zA-Z\s]", "", orig_base)
    else:
        core = orig_base
    core = strip_existing_timestamps(core)
    if rules.remove_digits:
        core = re.sub(r"\d", "", core)
    core = clean_filename(core, rules)
    time_prefix = ""
    time_suffix = ""
    if reviewed_stamp is not None:
        time_prefix = f"{reviewed_stamp}-" if rules.use_prefix else ""
        time_suffix = "" if rules.use_prefix else f"-{reviewed_stamp}"
    elif rules.use_earliest:
        candidate = earliest_date(facts)
        stamp = (
            filename_clock_text(candidate.instant.astimezone(resolve_tz(rules.source_tz)))
            if candidate is not None
            else ""
        )
        time_prefix = f"{stamp}-" if stamp and rules.use_prefix else ""
        time_suffix = f"-{stamp}" if stamp and not rules.use_prefix else ""
    else:
        stamps = [
            stamp
            for enabled, stamp in (
                (rules.add_datetime, rules.datetime_stamp),
                (rules.add_modtime, facts.modtime_text),
                (rules.add_origtime, facts.origtime_text),
            )
            if enabled and stamp
        ]
        if stamps and rules.use_prefix:
            time_prefix = "-".join(stamps) + "-"
        elif stamps:
            time_suffix = "-" + "-".join(stamps)
    geo_part = f"{facts.geodata}-" if rules.add_geodata and facts.geodata else ""
    new_base = re.sub(r"--+", "-", f"{time_prefix}{geo_part}{core}{time_suffix}").strip("-_")
    return new_base, ext


def preview_name(
    filename: str,
    facts: FileFacts,
    rules: RenameRules,
    *,
    sibling_stems: Iterable[str] | None = None,
) -> str:
    """Build the new filename. An empty result keeps the original name."""
    stem, ext = preview_base(filename, facts, rules, sibling_stems=sibling_stems)
    return (stem + ext) if stem else filename


def show_not_oldest_warning(facts: FileFacts, rules: RenameRules) -> bool:
    """True when the chosen stamp is newer than the other one."""
    if facts.modtime is None or facts.origtime is None:
        return False
    if rules.add_modtime and not rules.add_origtime and facts.modtime > facts.origtime:
        return True
    if rules.add_origtime and not rules.add_modtime and facts.origtime > facts.modtime:
        return True
    return False


def mtime_source(
    facts: FileFacts, rules: RenameRules, local_tz: tzinfo
) -> tuple[str, datetime | None]:
    """Clock used by set-mtime mode.

    Today's stamp is interpreted in the system zone, not the selected zone.
    That matches the string, which is formatted from the local clock.
    """
    if rules.add_datetime:
        try:
            parsed = datetime.strptime(rules.datetime_stamp, "%Y-%m-%d-%H%M%S")
        except ValueError:
            return "Invalid Date", None
        return rules.datetime_stamp, parsed.replace(tzinfo=local_tz)
    if rules.add_modtime and facts.modtime is not None:
        return facts.modtime_text, facts.modtime
    if rules.add_origtime and facts.origtime is not None:
        return facts.origtime_text, facts.origtime
    if facts.origtime is not None:
        return facts.origtime_text, facts.origtime
    return "N/A", None


def fit_middle(text: str, width: int) -> str:
    """Fit text to width, dropping the middle when it is too long."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width < 5:
        return text[:width]
    head = (width - 3) // 2
    tail = width - 3 - head
    return text[:head] + "..." + text[-tail:]


def name_diff_ops(old: str, new: str) -> list[tuple[str, str]]:
    """Character diff as (equal|delete|insert, text) pairs."""
    if old == new:
        return [("equal", old)] if old else []
    ops: list[tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(a=old, b=new).get_opcodes():
        if tag == "equal":
            ops.append(("equal", old[i1:i2]))
        elif tag == "delete":
            ops.append(("delete", old[i1:i2]))
        elif tag == "insert":
            ops.append(("insert", new[j1:j2]))
        else:
            if old[i1:i2]:
                ops.append(("delete", old[i1:i2]))
            if new[j1:j2]:
                ops.append(("insert", new[j1:j2]))
    return [(tag, text) for tag, text in ops if text]


def assign_unique_names(paths: Sequence[Path], desired: Sequence[str]) -> list[str]:
    """Resolved names in path order, using conflict_destination's exists() rules.

    The first free name wins: the desired name, then -01, -02, and so on.
    A later file's current name stays taken until that file is assigned, so
    two files do not swap. Callers walk folder order. conflict_destination
    still checks the disk at rename time.
    """
    if len(paths) != len(desired):
        raise ValueError("paths and desired names must have the same length")
    occupied = {path.name for path in paths}
    resolved: list[str] = []
    for path, name in zip(paths, desired, strict=True):
        if name == path.name or name not in occupied:
            chosen = name
        else:
            base, ext = os.path.splitext(name)
            suffix = 1
            chosen = f"{base}-{suffix:02d}{ext}"
            while chosen in occupied:
                suffix += 1
                chosen = f"{base}-{suffix:02d}{ext}"
        if chosen != path.name:
            occupied.discard(path.name)
            occupied.add(chosen)
        resolved.append(chosen)
    return resolved


def conflict_destination(source: Path, new_name: str) -> Path:
    """Pick a free path, adding -01, -02, ... before the extension."""
    target = source.parent / new_name
    if not target.exists():
        return target
    base, ext = os.path.splitext(new_name)
    suffix = 1
    while target.exists():
        target = source.parent / f"{base}-{suffix:02d}{ext}"
        suffix += 1
    return target


def rename_paths(pairs: list[tuple[Path, str]]) -> RenameOutcome:
    """Rename in the given order. Conflict suffixes are chosen at each step."""
    done: list[tuple[Path, Path]] = []
    conflicts = 0
    errors: list[str] = []
    for src, new_name in pairs:
        if not src.exists():
            errors.append(f"{src.name} is missing")
            continue
        if src.name == new_name:
            continue
        dst = conflict_destination(src, new_name)
        if dst.name != new_name:
            conflicts += 1
        try:
            src.rename(dst)
        except OSError as exc:
            errors.append(f"{src.name}: {exc}")
            continue
        done.append((src, dst))
    return RenameOutcome(done, conflicts, errors)


def parse_filename_datetime(name: str) -> tuple[datetime | None, str | None]:
    """Return a naive datetime and 'second', 'minute', or 'date'."""
    moment, precision, _span = filename_date_match(name)
    return moment, precision


ESTIMATED_DATE_SUFFIX = "-estimated"


def estimated_filename_date(name: str) -> bool:
    _, _, span = filename_date_match(name)
    if span is None:
        return False
    tail = Path(name).stem[span[1] :]
    return tail == ESTIMATED_DATE_SUFFIX or tail.startswith(ESTIMATED_DATE_SUFFIX + "-")


def filename_date_match(
    name: str,
) -> tuple[datetime | None, str | None, tuple[int, int] | None]:
    """Also return the span of the parsed date within the filename stem."""
    stem = Path(name).stem
    first_date_only: datetime | None = None
    first_span = None
    for match in FILENAME_DATE_RE.finditer(stem):
        year, month, day, hour, minute, second = match.groups()
        try:
            if hour is None:
                if first_date_only is None:
                    first_date_only = datetime(int(year), int(month), int(day))
                    first_span = match.span()
                continue
            precision = "second" if second else "minute"
            start, end = match.span()
            # A dash after a canonical stamp can start a numeric collision suffix.
            if (
                second
                and match.end(6) < end
                and stem[match.end(6)] == "-"
                and stem[start : match.end(6)] == f"{year}-{month}-{day}-{hour}{minute}{second}"
            ):
                end = match.end(6)
            return (
                datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0)),
                precision,
                (start, end),
            )
        except ValueError:
            continue
    if first_date_only is not None:
        return first_date_only, "date", first_span

    for match in _NATURAL_YMD_RE.finditer(stem):
        try:
            y = int(match.group(1))
            m_idx = _NATURAL_MONTH_NAMES[match.group(2).casefold()]
            d = int(match.group(3))
            return datetime(y, m_idx, d), "date", match.span()
        except ValueError:
            continue

    for match in _NATURAL_MDY_RE.finditer(stem):
        try:
            m_idx = _NATURAL_MONTH_NAMES[match.group(1).casefold()]
            d = int(match.group(2))
            y = int(match.group(3))
            return datetime(y, m_idx, d), "date", match.span()
        except ValueError:
            continue

    for match in _NATURAL_DMY_RE.finditer(stem):
        try:
            d = int(match.group(1))
            m_idx = _NATURAL_MONTH_NAMES[match.group(2).casefold()]
            y = int(match.group(3))
            return datetime(y, m_idx, d), "date", match.span()
        except ValueError:
            continue

    return None, None, None


def naive_to_ts(moment: datetime, source_tz: tzinfo | None) -> float:
    if source_tz is not None:
        return moment.replace(tzinfo=source_tz).timestamp()
    return moment.timestamp()


def plan_filename_dates(paths: list[Path], source_tz: tzinfo | None) -> DatePlan:
    """New timestamps for filename-date mode. Does not touch the files.

    A date with no time becomes 12:00, unless that calendar day already
    matches the file, in which case the existing clock is kept. Files that
    share a second are nudged forward by one second in stem order.
    """
    items: list[DatePlanItem] = []
    skipped: list[str] = []
    for path in paths:
        moment, precision = parse_filename_datetime(path.name)
        try:
            current = path.stat().st_mtime
        except OSError:
            current = None
        if moment is None or current is None:
            skipped.append(path.name)
            continue
        if precision == "date":
            current_day = datetime.fromtimestamp(current, tz=source_tz).date()
            if current_day == moment.date():
                base = current
                precision = "kept"
            else:
                base = naive_to_ts(moment.replace(hour=12), source_tz)
        else:
            base = naive_to_ts(moment, source_tz)
        items.append(
            DatePlanItem(
                path=path,
                base=base,
                prec=precision,
                cur=current,
                target=base,
                nudged=False,
            )
        )
    used: set[int] = set()
    ordered = sorted(
        (item for item in items if item.prec != "kept"),
        key=lambda item: (item.base, item.path.stem.lower()),
    )
    for item in ordered:
        tick = int(item.base)
        while tick in used:
            tick += 1
        used.add(tick)
        item.target = float(tick)
        item.nudged = tick != int(item.base)
    same = [item for item in items if abs(item.cur - item.target) < 1]
    same_ids = {id(item) for item in same}
    todo = [item for item in items if id(item) not in same_ids]
    return DatePlan(todo=todo, same=same, skipped=skipped)


def _today_offset() -> timedelta:
    offset = datetime.now().astimezone().utcoffset()
    return offset if offset is not None else timedelta(0)


class _SystemZone(tzinfo):
    """System zone. The offset is the one in effect on the given date."""

    def tzname(self, dt: datetime | None) -> str:
        return "Local"

    def dst(self, dt: datetime | None) -> timedelta:
        return timedelta(0)

    def utcoffset(self, dt: datetime | None) -> timedelta:
        if dt is None:
            return _today_offset()
        wall = dt.replace(tzinfo=None)
        try:
            stamp = wall.timestamp()
            utc = datetime.fromtimestamp(stamp, tz=timezone.utc).replace(tzinfo=None)
        except (OSError, OverflowError, ValueError):
            return _today_offset()
        return wall - utc

    def fromutc(self, dt: datetime) -> datetime:
        if dt.tzinfo is not self:
            raise ValueError("fromutc: dt.tzinfo is not self")
        try:
            stamp = dt.replace(tzinfo=timezone.utc).timestamp()
            local = datetime.fromtimestamp(stamp)
        except (OSError, OverflowError, ValueError):
            local = dt.replace(tzinfo=None) + _today_offset()
        return local.replace(tzinfo=self)


_SYSTEM_ZONE = _SystemZone()


def resolve_tz(name: str | None) -> tzinfo:
    """ZoneInfo for an IANA name. None and 'Local System' use the system zone for that date."""
    if not name or name == "Local System":
        return _SYSTEM_ZONE
    if name == "UTC":
        return timezone.utc
    if not ZONEINFO_AVAILABLE or ZoneInfo is None:
        raise LookupError(name)
    return ZoneInfo(name)


def list_timezones() -> list[str]:
    if not ZONEINFO_AVAILABLE or available_timezones is None:
        return ["Local System", "UTC"]
    clean = sorted(
        name
        for name in available_timezones()
        if not name.startswith(EXCLUDED_TZ_PREFIXES) and "/" in name
    )
    return ["Local System", "UTC"] + clean


def filter_timezones(names: list[str], query: str) -> list[str]:
    """Keep zones whose name contains every whitespace-separated token."""
    tokens = query.lower().strip().split()
    if not tokens:
        return list(names)
    matches: list[str] = []
    for name in names:
        if name == "Local System":
            searchable = "local system default system local"
        elif name == "UTC":
            searchable = "utc gmt coordinated universal time"
        else:
            searchable = f"{name.lower().replace('_', ' ').replace('/', ' ')} {name.lower()}"
        if all(token in searchable for token in tokens):
            matches.append(name)
    return matches


def format_tz_display(name: str, now: datetime, *, wall_time: bool = False) -> str:
    """Timezone picker label, using the offset for the supplied date."""
    if name == "Local System":
        try:
            offset = now.astimezone().strftime("UTC%z")
            if len(offset) >= 5:
                return f"Local System ({offset[:6]}:{offset[6:]}) [Default]"
        except Exception:
            pass
        return "Local System [Default]"
    if name == "UTC":
        return "UTC (UTC+00:00)"
    try:
        zone = resolve_tz(name)
        moment = now.replace(tzinfo=zone) if wall_time else now.astimezone(zone)
        offset = moment.strftime("UTC%z")
        if len(offset) >= 5:
            return f"{name} ({offset[:6]}:{offset[6:]})"
    except Exception:
        return name
    return name


def format_offset(moment: datetime) -> str:
    """EXIF offset, such as +05:30. Falls back to +00:00."""
    raw = moment.strftime("%z")
    if len(raw) >= 5:
        return f"{raw[:3]}:{raw[3:]}"
    return "+00:00"


def json_candidates(file_path: Path) -> list[Path]:
    """Sidecar paths, in the order the original script tried them."""
    filename = file_path.name
    stem = file_path.stem
    suffix = file_path.suffix
    raw = [
        file_path.with_suffix(suffix + ".json"),
        file_path.with_suffix(".json"),
        file_path.with_name(stem + ".json"),
        file_path.with_name(filename + ".json"),
        file_path.with_suffix(suffix.lower() + ".json"),
        file_path.with_name(stem.lower() + suffix.lower() + ".json"),
    ]
    truncated = re.sub(r"\(\d+\)$", "", stem)
    if truncated != stem:
        raw.append(file_path.with_name(truncated + suffix + ".json"))
        raw.append(file_path.with_name(truncated + suffix.lower() + ".json"))
    no_date = re.sub(r"^\d{4}-\d{2}-\d{2}-\d{6}-", "", filename)
    if no_date != filename:
        raw.append(file_path.with_name(no_date + ".json"))
    found: list[Path] = []
    # Path equality is case-insensitive on Windows. Keep each spelling so a
    # lowercase sidecar is still tried after Photo.JPG.json.
    seen: set[str] = set()
    for candidate in raw:
        key = os.fspath(candidate)
        if key not in seen:
            seen.add(key)
            found.append(candidate)
    return found


def parse_json_time_field(time_dict: object) -> datetime | None:
    """Google Takeout time object, as a UTC datetime."""
    if not isinstance(time_dict, dict):
        return None
    timestamp = time_dict.get("timestamp")
    if timestamp:
        try:
            return datetime.fromtimestamp(int(timestamp), tz=timezone.utc)
        except (ValueError, TypeError, OSError):
            pass
    formatted = time_dict.get("formatted")
    if isinstance(formatted, str):
        try:
            piece = formatted.rsplit(" ", 1)[0].replace(",", "")
            parsed = datetime.strptime(piece, "%b %d %Y %I:%M:%S %p")
            return parsed.replace(tzinfo=timezone.utc)
        except (ValueError, IndexError):
            return None
    return None


def parse_json_geodata(data: dict) -> tuple[str | None, dict[str, float] | None]:
    """Filename token and raw lat/lon. Latitude 0 falls through to geoDataExif."""
    geo_data = data.get("geoData")
    if geo_data is None or (isinstance(geo_data, dict) and geo_data.get("latitude") == 0.0):
        geo_data = data.get("geoDataExif", geo_data)
    if not isinstance(geo_data, dict):
        return None, None
    lat = geo_data.get("latitude")
    lon = geo_data.get("longitude")
    if lat is None or lon is None:
        return None, None
    try:
        lat_val = float(lat)
        lon_val = float(lon)
    except (TypeError, ValueError):
        return None, None
    if lat_val == 0.0 and lon_val == 0.0:
        return None, None
    lat_dir = "n" if lat_val >= 0 else "s"
    lon_dir = "e" if lon_val >= 0 else "w"
    label = f"geo-{abs(lat_val):.2f}{lat_dir}-{abs(lon_val):.2f}{lon_dir}"
    return label, {"latitude": lat_val, "longitude": lon_val}


def _show(moment: datetime, zone: tzinfo) -> str:
    if moment.tzinfo is None:
        return moment.strftime("%Y-%m-%d %H:%M:%S")
    shown = moment.astimezone(zone)
    return f"{shown.strftime('%Y-%m-%d %H:%M:%S')} {format_offset(shown)}"


def utc_from_timestamp(stamp: float) -> datetime | None:
    """UTC datetime for a POSIX timestamp. None when the platform cannot convert it.

    Windows rejects some pre-1970 values that NTFS can still store.
    """
    try:
        return datetime.fromtimestamp(stamp, tz=timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None


def _fs_times(path: Path) -> tuple[datetime | None, datetime | None]:
    try:
        stat = path.stat()
    except OSError:
        return None, None
    modified = utc_from_timestamp(stat.st_mtime)
    birth_ts = getattr(stat, "st_birthtime", None)
    if birth_ts is None:
        birth_ts = stat.st_ctime
    birth = utc_from_timestamp(birth_ts)
    return modified, birth


def _add_filename_candidate(
    facts: FileFacts,
    filename_dt: datetime | None,
    filename_prec: str | None,
    zone: tzinfo,
) -> datetime | None:
    if filename_dt is None:
        return None
    instant = filename_dt.replace(tzinfo=zone)
    note = filename_prec or "date"
    facts.candidates.append(
        DateCandidate(
            "Filename",
            f"{filename_dt.strftime('%Y-%m-%d %H:%M:%S')} ({note})",
            instant=instant,
            precision=filename_prec or "date",
            capture=True,
        )
    )
    return instant


def _mark_json_error(facts: FileFacts, filename_instant: datetime | None) -> None:
    facts.source = "json_err"
    facts.json_error = True
    if filename_instant is not None:
        facts.winner_source = "F"
        facts.winner_instant = filename_instant


def _set_winner(
    facts: FileFacts,
    json_orig: datetime | None,
    exif_utc: datetime | None,
    fs_birth: datetime | None,
    final_mod: datetime | None,
    filename_instant: datetime | None,
    capture_letter: str = "E",
) -> None:
    """Letter for the clock datetime_for_write would use."""
    if json_orig is not None:
        facts.winner_source = "J"
        facts.winner_instant = json_orig
    elif exif_utc is not None:
        facts.winner_source = capture_letter
        facts.winner_instant = exif_utc
    elif fs_birth is not None:
        facts.winner_source = "B"
        facts.winner_instant = fs_birth
    elif final_mod is not None:
        facts.winner_source = "M"
        facts.winner_instant = final_mod
    elif filename_instant is not None:
        facts.winner_source = "F"
        facts.winner_instant = filename_instant


def load_facts(
    path: Path,
    rules: RenameRules,
    zone: tzinfo,
    exif_naive: datetime | None = None,
    exif_offset: tzinfo | None = None,
    exif_label: str = "EXIF DateTimeOriginal",
    exif_offset_text: str = "",
    has_gps: bool = False,
    capture_letter: str = "E",
) -> FileFacts:
    """Pick original and modified times the way the curses script did.

    JSON wins only while JSON mode is on. A JSON parse error hides the legacy
    original/modified winners, but retains candidates for earliest filename staging.
    A missing offset uses the selected zone.
    """
    facts = FileFacts(has_gps=has_gps)
    filename_dt, filename_prec = parse_filename_datetime(path.name)
    filename_instant = _add_filename_candidate(facts, filename_dt, filename_prec, zone)

    json_orig: datetime | None = None
    json_mod: datetime | None = None
    json_photo: datetime | None = None
    json_created: datetime | None = None
    if rules.use_json_data:
        sidecar = takeout_sidecar(path, json_candidates(path))
        facts.sidecar = sidecar
        if sidecar is not None:
            try:
                data = json.loads(sidecar.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError, UnicodeError):
                _mark_json_error(facts, filename_instant)
                data = {}
            if not isinstance(data, dict):
                _mark_json_error(facts, filename_instant)
                data = {}
            json_photo = parse_json_time_field(data.get("photoTakenTime"))
            json_created = parse_json_time_field(data.get("creationTime"))
            json_orig = json_photo or json_created
            json_mod = parse_json_time_field(data.get("modificationTime"))
            facts.geodata, facts.geodata_raw = parse_json_geodata(data)
            if json_photo is not None:
                facts.candidates.append(
                    DateCandidate(
                        "JSON photoTakenTime",
                        _show(json_photo, zone),
                        instant=json_photo,
                        capture=True,
                    )
                )
            if json_created is not None:
                facts.candidates.append(
                    DateCandidate(
                        "JSON creationTime",
                        _show(json_created, zone),
                        instant=json_created,
                        capture=True,
                    )
                )
            if json_mod is not None:
                facts.candidates.append(
                    DateCandidate("JSON modificationTime", _show(json_mod, zone), instant=json_mod)
                )
            if facts.geodata:
                facts.candidates.append(DateCandidate("Geodata", facts.geodata))

    exif_utc: datetime | None = None
    if exif_naive is not None:
        exif_zone = exif_offset or zone
        exif_utc = exif_naive.replace(tzinfo=exif_zone).astimezone(timezone.utc)
        label = exif_label
        if exif_offset_text:
            label = f"{exif_label} {exif_offset_text}"
        if capture_letter == "E":
            facts.has_exif = True
            facts.has_offset = bool(exif_offset_text)
        facts.capture_wall = exif_naive
        facts.capture_offset = exif_offset
        facts.capture_label = label
        facts.candidates.append(
            DateCandidate(label, _show(exif_utc, zone), instant=exif_utc, capture=True)
        )

    fs_mod, fs_birth = _fs_times(path)
    if fs_mod is not None:
        facts.candidates.append(DateCandidate("mtime", _show(fs_mod, zone), instant=fs_mod))
    if fs_birth is not None:
        facts.candidates.append(DateCandidate("birth", _show(fs_birth, zone), instant=fs_birth))

    if facts.json_error:
        facts.earliest_fallback = earliest_date(facts)
        facts.candidates = [c for c in facts.candidates if c.label == "Filename"]
        facts.has_exif = False
        facts.has_offset = False
        return facts

    if rules.use_json_data and (json_orig or json_mod or facts.geodata):
        facts.source = "json"
    final_orig = (rules.use_json_data and json_orig) or exif_utc or fs_birth
    final_mod = (rules.use_json_data and json_mod) or fs_mod
    if final_orig:
        aware = final_orig.astimezone(zone)
        facts.origtime = aware
        facts.origtime_text = filename_clock_text(aware)
    if final_mod:
        aware = final_mod.astimezone(zone)
        facts.modtime = aware
        facts.modtime_text = filename_clock_text(aware)
    _set_winner(
        facts,
        json_orig if rules.use_json_data else None,
        exif_utc,
        fs_birth,
        final_mod,
        filename_instant,
        capture_letter,
    )
    return facts


def datetime_for_write(path: Path, facts: FileFacts, zone: tzinfo) -> datetime | None:
    """Clock written by the timezone action.

    Original time, then modified time, then a date in the filename, then mtime.
    """
    if facts.origtime is not None:
        return facts.origtime.astimezone(zone)
    if facts.modtime is not None:
        return facts.modtime.astimezone(zone)
    filename_dt, _precision = parse_filename_datetime(path.name)
    if filename_dt is not None:
        return filename_dt.replace(tzinfo=zone)
    try:
        current = path.stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(current, tz=zone)


def date_source(facts: FileFacts) -> str:
    """Letter for the clock a write would use. Blank when there is no clock."""
    return facts.winner_source


def _whole_hours(delta_seconds: float) -> int | None:
    if abs(delta_seconds) < 3600 - HOUR_SLOP_SECONDS:
        return None
    hours = round(delta_seconds / 3600)
    if hours == 0 or abs(hours) > HOUR_LIMIT:
        return None
    if abs(delta_seconds - hours * 3600) <= HOUR_SLOP_SECONDS:
        return hours
    return None


def _same_calendar_day(left: datetime, right: datetime) -> bool:
    if left.tzinfo is not None and right.tzinfo is not None:
        return left.astimezone(right.tzinfo).date() == right.date()
    return left.date() == right.date()


def disagreements(facts: FileFacts) -> list[Disagreement]:
    """Capture clocks that do not match the winner.

    mtime and birth are not capture clocks. A filesystem winner is compared
    to a filename only by calendar day. Date-only filenames do the same.
    """
    winner = facts.winner_instant
    if winner is None:
        return []
    filesystem_winner = facts.winner_source in {"M", "B"}
    found: list[Disagreement] = []
    for candidate in facts.candidates:
        if not candidate.capture or candidate.instant is None:
            continue
        if filesystem_winner and candidate.label != "Filename":
            continue
        if candidate.precision == "date" or filesystem_winner:
            if not _same_calendar_day(candidate.instant, winner):
                delta = (candidate.instant - winner).total_seconds()
                found.append(Disagreement("!", candidate.label, delta))
            continue
        delta = (candidate.instant - winner).total_seconds()
        if _whole_hours(delta) is not None:
            found.append(Disagreement("H", candidate.label, delta))
        elif abs(delta) > DISAGREE_SECONDS:
            found.append(Disagreement("!", candidate.label, delta))
    return found


def looks_like_timezone(facts: FileFacts) -> bool:
    return any(item.code == "H" for item in disagreements(facts))


def delta_text(winner: datetime | None, candidate: DateCandidate) -> str:
    """Short gap between a candidate and the winner."""
    if winner is None or candidate.instant is None:
        return ""
    if candidate.precision == "date":
        if _same_calendar_day(candidate.instant, winner):
            return "same day"
        return "day differs"
    delta = (candidate.instant - winner).total_seconds()
    if abs(delta) <= 60:
        return "same"
    sign = "+" if delta > 0 else "-"
    hours = _whole_hours(delta)
    if hours is not None:
        return f"{sign}{abs(hours)}h"
    seconds = abs(int(delta))
    days, rem = divmod(seconds, 86400)
    hour_part, rem = divmod(rem, 3600)
    minutes, _rest = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hour_part:
        parts.append(f"{hour_part}h")
    if minutes and not days:
        parts.append(f"{minutes}m")
    if not parts:
        parts.append(f"{seconds}s")
    return sign + " ".join(parts)


def neighbor_flags(instants: list[datetime | None], now: datetime) -> list[str]:
    """Y for an impossible year, G for a spike between two closer neighbors."""
    flags = [""] * len(instants)
    dated = [(index, moment) for index, moment in enumerate(instants) if moment is not None]
    for pos, (index, moment) in enumerate(dated):
        if moment.year < MIN_SANE_YEAR or moment.year > now.year + 1:
            flags[index] = "Y"
            continue
        if pos == 0 or pos == len(dated) - 1:
            continue
        prev_moment = dated[pos - 1][1]
        next_moment = dated[pos + 1][1]
        gap_prev = abs(moment - prev_moment)
        gap_next = abs(moment - next_moment)
        closer = min(gap_prev, gap_next)
        between = abs(prev_moment - next_moment)
        if closer > NEIGHBOR_GAP and between < gap_prev and between < gap_next:
            flags[index] = "G"
    return flags


def missing_marks(
    *,
    is_image: bool,
    has_exif: bool,
    has_offset: bool,
    has_gps: bool,
    has_sidecar_geo: bool,
    json_mode: bool,
    sidecar_found: bool,
    json_error: bool,
) -> str:
    """Dim ASCII marks for data that is absent. J means the sidecar is broken."""
    if json_error:
        return "J"
    marks: list[str] = []
    if is_image and not has_exif:
        marks.append("e")
    elif is_image and has_exif and not has_offset:
        marks.append("z")
    if is_image and not has_gps and not has_sidecar_geo:
        marks.append("g")
    if json_mode and not sidecar_found:
        marks.append("j")
    return "".join(marks)


def flag_letter(facts: FileFacts, neighbor: str) -> str:
    """One mark. Priority is H, then Y, then G, then !."""
    codes = {item.code for item in disagreements(facts)}
    if "H" in codes:
        return "H"
    if neighbor == "Y":
        return "Y"
    if neighbor == "G":
        return "G"
    if "!" in codes:
        return "!"
    return ""


def is_warning(facts: FileFacts, neighbor: str) -> bool:
    return bool(flag_letter(facts, neighbor)) or facts.json_error


def timeline_bins(
    instants: list[datetime | None],
    width: int,
    highlight: int | None,
) -> str:
    """One ASCII row. Space is empty, dot is one, colon is a few, bar is many.

    The highlighted file's bin is #. Files with no clock are left out.
    """
    if width <= 0:
        return ""
    present = [(index, moment) for index, moment in enumerate(instants) if moment is not None]
    if not present:
        return ""
    earliest = min(moment for _index, moment in present)
    latest = max(moment for _index, moment in present)
    span = (latest - earliest).total_seconds()
    counts = [0] * width
    mark: int | None = None
    for index, moment in present:
        if span <= 0:
            bin_index = width // 2
        else:
            pos = (moment - earliest).total_seconds() / span
            bin_index = int(pos * (width - 1))
            bin_index = max(0, min(width - 1, bin_index))
        counts[bin_index] += 1
        if highlight is not None and index == highlight:
            mark = bin_index
    chars: list[str] = []
    for index, count in enumerate(counts):
        if index == mark:
            chars.append("#")
        elif count <= 0:
            chars.append(" ")
        elif count == 1:
            chars.append(".")
        elif count <= 3:
            chars.append(":")
        else:
            chars.append("|")
    return "".join(chars)
