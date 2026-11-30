"""Textual UI for rn."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from threading import Event, Lock
from time import monotonic

from rich.style import Style
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.events import Click
from textual.geometry import Size
from textual.layouts.grid import GridLayout
from textual.message import Message
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import (
    Button,
    Checkbox,
    Collapsible,
    DataTable,
    Footer,
    Header,
    Input,
    OptionList,
    Select,
    Static,
)
from textual.widgets.option_list import Option

from tui_renamer import preview as file_preview
from tui_renamer.commands import (
    COMMAND_SPECS,
    CommandContext,
    CommandSpec,
    matching_commands,
)
from tui_renamer.core import (
    ESTIMATED_DATE_SUFFIX,
    ZONEINFO_AVAILABLE,
    CollisionIndex,
    DatePlan,
    DatePlanItem,
    FileFacts,
    RenameRules,
    assign_unique_names,
    collision_index,
    datetime_for_write,
    delta_text,
    earliest_date,
    earliest_source,
    estimated_filename_date,
    filename_clock_text,
    filter_timezones,
    fit_middle,
    flag_letter,
    format_offset,
    format_tz_display,
    is_warning,
    json_candidates,
    list_timezones,
    looks_like_timezone,
    missing_marks,
    mtime_source,
    name_diff_ops,
    neighbor_flags,
    parse_filename_datetime,
    plan_filename_dates,
    preview_base,
    preview_name,
    rename_paths,
    reset_name_rules,
    resolve_tz,
    show_not_oldest_warning,
    timeline_bins,
    utc_from_timestamp,
)
from tui_renamer.date_batch import (
    DateChange,
    DateReviewFile,
    DateReviewRow,
    add_neighbor_suggestions,
    apply_date_changes,
    birth_supported,
    file_revision,
    photo_sequence,
    review_date_changes,
)
from tui_renamer.extras import InstallOffer, distro_family, install_offers
from tui_renamer.folder_load import FolderSnapshot, load_folder
from tui_renamer.journal import Batch, Journal, MetaOp, RenameOp
from tui_renamer.metadata import (
    IMAGE_EXTENSIONS,
    PIEXIF_AVAILABLE,
    WriteCounts,
    can_write_metadata,
    find_exiftool,
    find_setfile,
    inspect_file,
    reconcile_metadata_fields,
    set_birthtime,
    set_filesystem_times,
    tally_write,
    timezone_write_message,
    write_file_metadata_and_offset,
    write_geodata,
    write_image_description,
)
from tui_renamer.reconcile import (
    ReconcileCandidate,
    assigned_reconcile_candidate,
    reconcile_dates,
)
from tui_renamer.reconcile_ui import (
    ChooseDateResult,
    ChooseReconcileDateScreen,
    OwnDateSourceScreen,
    ReconcileResult,
    ReconcileScreen,
    format_reconcile_detail,
)
from tui_renamer.scan_backend import OllamaBackend, ScanBackend
from tui_renamer.scan_bits import (
    PendingScan,
    ScanSession,
    StageResult,
    apply_scan_suffix,
    format_scan_parts,
    format_scan_selected,
    strip_accepted_suffix,
)
from tui_renamer.scan_config import load_scan_settings
from tui_renamer.scan_notes import (
    ScanNotes,
    notes_path_for,
    notes_renames,
    rewrite_pairing_names,
    save_notes,
    takeout_sidecar,
)
from tui_renamer.scan_ui import ReviewScreen
from tui_renamer.search import (
    find_label,
    highlighted_name,
    kept_span,
    match_span,
    query_hits,
)
from tui_renamer.table_view import (
    FILTERS,
    SORTS,
    TableView,
    embedded_capture,
    likely_finished,
    matches_view,
)
from tui_renamer.triage import load_completed, revision_key, save_completed
from tui_renamer.view_config import ViewState, clear_view, load_view, save_view

TOGGLE_FIELDS = {
    "E": "use_earliest",
    "d": "add_datetime",
    "m": "add_modtime",
    "o": "add_origtime",
    "e": "use_json_data",
    "b": "add_geodata",
    "t": "use_prefix",
    "x": "strip_original_name",
    "y": "strip_to_text",
    "#": "remove_digits",
    "c": "remove_caps",
    "s": "remove_special",
    "p": "replace_spaces",
    ".": "replace_dots",
}

TOGGLE_TIPS = {
    "use_earliest": "Stage the earliest available date for each filename",
    "add_datetime": "Add today's date and time",
    "add_modtime": "Add the modified time",
    "add_origtime": "Add the original time",
    "use_json_data": "Read a sidecar JSON file",
    "add_geodata": "Add JSON location to the name",
    "use_prefix": "Times at the start when on",
    "strip_original_name": "Drop the original name",
    "strip_to_text": "Keep letters and spaces",
    "remove_caps": "Lowercase the name",
    "remove_special": "Remove symbols",
    "replace_spaces": "Spaces become dashes",
    "replace_dots": "Dots to dashes",
    "date_mode": "Set dates from filenames",
    "remove_digits": "Remove digits from the original filename text",
    "reconcile_mode": "Preview earliest dates across filenames, file times, and metadata",
    "mtime_mode": "Set mtime mode",
    "preview": "Show or hide the preview",
}

BUTTON_TIPS = {
    "act-apply": "Apply the current mode",
    "act-undo": "Undo the last batch",
    "act-zone": "Choose a timezone",
    "act-write-zone": "Write date and timezone offset",
    "act-gps": "Write JSON location into EXIF",
    "act-reconcile-next": "Jump to the next visible file that needs review",
    "act-photo-zone": "Interpret unzoned timestamps for this photo or selected photos",
    "act-display-zone": "Display known timestamps in another zone without changing the plan",
    "act-reconcile-date": "Choose a date for this file or explicitly assign it to the selection",
    "act-edit-reconcile": "Edit date and fields for the highlighted file",
    "act-refresh": "Reload the folder",
    "act-reset": "Reset name options",
    "act-scan": "Review this photo",
}


OPTION_FIELDS = (
    ("d", "add_datetime", "Date"),
    ("m", "add_modtime", "Modified time"),
    ("o", "add_origtime", "Original date"),
    ("e", "use_json_data", "JSON"),
    ("b", "add_geodata", "Geo"),
    ("t", "use_prefix", "Prefix"),
    ("x", "strip_original_name", "Strip"),
    ("y", "strip_to_text", "Text"),
    ("#", "remove_digits", "Remove digits"),
    ("c", "remove_caps", "lower"),
    ("s", "remove_special", "Remove symbols"),
    ("p", "replace_spaces", "Spaces → dashes"),
    (".", "replace_dots", "Dots → dashes"),
)


def linux_stdin_deleted() -> bool:
    """True when Linux reports that the terminal device for stdin is gone."""
    if sys.platform != "linux":
        return False
    try:
        fd = sys.__stdin__.fileno()
        if not os.isatty(fd):
            return False
        target = os.readlink(f"/proc/self/fd/{fd}")
    except (OSError, ValueError):
        return False
    return target.endswith(" (deleted)")


def split_stem(filename: str) -> tuple[str, str]:
    """Split a name into the editable stem and the extension."""
    dot = filename.rfind(".")
    if 0 < dot < len(filename) - 1:
        return filename[:dot], filename[dot:]
    return filename, ""


def _invoke(app: RenamerApp, spec: CommandSpec) -> None:
    run = spec.run
    if run.startswith("toggle:"):
        app.action_toggle(run.split(":", 1)[1])
    else:
        getattr(app, f"action_{run}")()


class DebugLog:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        if path is None:
            return
        try:
            path.write_text(
                f"--- rn debug ---\nSession started: {datetime.now().isoformat()}\n\n",
                encoding="utf-8",
            )
        except OSError:
            self.path = None

    def write(self, message: str) -> None:
        if self.path is None:
            return
        try:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(message + "\n")
        except OSError:
            pass


class FolderLoadProgress(Message):
    def __init__(self, generation: int, done: int, total: int) -> None:
        super().__init__()
        self.generation = generation
        self.done = done
        self.total = total


class FolderLoadFinished(Message):
    def __init__(self, generation: int, snapshot: FolderSnapshot | None, error: str = "") -> None:
        super().__init__()
        self.generation = generation
        self.snapshot = snapshot
        self.error = error


class ReconcileLoadProgress(Message):
    def __init__(self, generation: int, done: int, total: int) -> None:
        super().__init__()
        self.generation = generation
        self.done = done
        self.total = total


class ReconcileLoadFinished(Message):
    def __init__(
        self, generation: int, files: list[DateReviewFile] | None, error: str = ""
    ) -> None:
        super().__init__()
        self.generation = generation
        self.files = files
        self.error = error


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [
        Binding("y", "answer(True)", show=False),
        Binding("n,escape", "answer(False)", show=False),
    ]

    def __init__(self, question: str, *, can_apply: bool = True) -> None:
        super().__init__()
        self.question = question
        self.can_apply = can_apply

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            with VerticalScroll(id="confirm-details"):
                yield Static(self.question, id="confirm-question", markup=False)
            if self.can_apply:
                yield Button("Yes", id="yes")
            yield Button("No" if self.can_apply else "Back", id="no")

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()

    def action_answer(self, yes: bool) -> None:
        if not yes or self.can_apply:
            self.dismiss(yes)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "yes":
            self.action_answer(True)
        elif event.button.id == "no":
            self.action_answer(False)


class ResultScreen(ModalScreen[None]):
    """Read-only details for the most recent batch operation."""

    BINDINGS = [Binding("escape,q", "dismiss(None)", show=False)]

    def __init__(self, report: str) -> None:
        super().__init__()
        self.report = report

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static("Last batch result", markup=False)
            with VerticalScroll(id="result-scroll"):
                yield Static(self.report, id="result-details", markup=False)
            yield Button("Back", id="result-close")

    def on_mount(self) -> None:
        self.query_one("#result-close", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "result-close":
            self.dismiss(None)


class FilterSortScreen(ModalScreen[TableView | None]):
    BINDINGS = [Binding("escape", "dismiss(None)", show=False)]
    DEFAULT_CSS = """
    FilterSortScreen { align: center middle; }
    FilterSortScreen #view-dialog {
        width: 64; max-width: 98%; height: auto; max-height: 95%;
        border: solid $primary; background: $surface; padding: 1 2;
    }
    FilterSortScreen Checkbox { height: auto; }
    FilterSortScreen #view-actions { height: auto; }
    """

    def __init__(self, view: TableView) -> None:
        super().__init__()
        self.view = view

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="view-dialog"):
            yield Static("Filter and sort", markup=False)
            yield Static("All checked filters must match. Staged work is preserved.")
            for key, label in FILTERS:
                yield Checkbox(label, key in self.view.filters, id=f"filter-{key}", compact=True)
            yield Input(
                self.view.extension,
                placeholder="Extension, e.g. jpg (blank = all)",
                id="view-extension",
            )
            yield Select(SORTS, value=self.view.sort, allow_blank=False, id="view-sort")
            yield Checkbox(
                "Descending",
                self.view.descending,
                id="view-descending",
                compact=True,
            )
            with Horizontal(id="view-actions"):
                yield Button("Show", id="view-show", variant="primary")
                yield Button("Reset", id="view-reset")
                yield Button("Cancel", id="view-cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "view-reset":
            self.dismiss(TableView())
        elif event.button.id == "view-cancel":
            self.dismiss(None)
        elif event.button.id == "view-show":
            self.dismiss(
                TableView(
                    filters=frozenset(
                        key
                        for key, _label in FILTERS
                        if self.query_one(f"#filter-{key}", Checkbox).value
                    ),
                    extension=self.query_one("#view-extension", Input).value.strip(),
                    sort=str(self.query_one("#view-sort", Select).value),
                    descending=self.query_one("#view-descending", Checkbox).value,
                )
            )


class CommandFilter(Input):
    """Filter box that leaves ? for the screen binding."""

    def check_consume_key(self, key: str, character: str | None) -> bool:
        if key == "question_mark":
            return False
        return super().check_consume_key(key, character)


class CommandScreen(ModalScreen[str | None]):
    """One list for help and for running a command. ? closes from the filter."""

    BINDINGS = [
        Binding("escape", "close", show=False),
        Binding("question_mark", "close", show=False, priority=True),
        Binding("up", "prev", show=False, priority=True),
        Binding("down", "next", show=False, priority=True),
        Binding("enter", "pick", show=False, priority=True),
    ]

    def __init__(self, ctx: CommandContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.shown: list[tuple[CommandSpec, str]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static("Commands", markup=False)
            yield CommandFilter(placeholder="Filter", id="cmd-filter")
            yield OptionList(id="cmd-list")
            yield Static("? or Esc closes. Enter runs the highlighted command.", id="cmd-hint")

    def on_mount(self) -> None:
        self._refill("")
        self.query_one("#cmd-filter", CommandFilter).focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "cmd-filter":
            self._refill(event.value)

    def _refill(self, query: str) -> None:
        self.shown = matching_commands(query, self.ctx)
        options = self.query_one("#cmd-list", OptionList)
        options.clear_options()
        for spec, reason in self.shown:
            label = f"{spec.key}  {spec.label}  {spec.description}"
            if reason:
                prompt = Text.assemble(label, "  ", (reason, "dim"))
            else:
                prompt = Text(label)
            options.add_option(Option(prompt, disabled=bool(reason)))
        options.highlighted = None
        if any(not reason for _spec, reason in self.shown):
            options.action_cursor_down()

    def action_prev(self) -> None:
        self.query_one("#cmd-list", OptionList).action_cursor_up()

    def action_next(self) -> None:
        self.query_one("#cmd-list", OptionList).action_cursor_down()

    def action_close(self) -> None:
        self.dismiss(None)

    def action_pick(self) -> None:
        options = self.query_one("#cmd-list", OptionList)
        if options.highlighted is None:
            return
        spec, reason = self.shown[options.highlighted]
        if reason:
            return
        self.dismiss(spec.run)


class InsertScreen(ModalScreen[tuple[str, str]]):
    """Stage a name without writing to disk."""

    BINDINGS = [Binding("escape", "dismiss(None)", show=False)]

    def __init__(self, stem: str, extension: str) -> None:
        super().__init__()
        self.stem = stem
        self.extension = extension

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static("Edit name", markup=False)
            yield Input(value=self.stem, id="stem", select_on_focus=True)
            yield Static(self.extension or "(no extension)", id="extension", markup=False)
            yield Static(
                "Enter stages this name. Apply on the main screen writes changes.", markup=False
            )
            with Horizontal(classes="edit-actions"):
                yield Button("Stage name", id="edit-stage", variant="primary")
                yield Button("Cancel", id="edit-cancel")

    def on_mount(self) -> None:
        self.query_one("#stem", Input).focus()

    def _full(self) -> str:
        return self.query_one("#stem", Input).value + self.extension

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(("save", event.value + self.extension))

    @on(Button.Pressed, "#edit-stage")
    def stage_name(self) -> None:
        self.dismiss(("save", self._full()))

    @on(Button.Pressed, "#edit-cancel")
    def cancel_name(self) -> None:
        self.dismiss(None)


class TimezoneScreen(ModalScreen[str | None]):
    BINDINGS = [
        Binding("escape", "cancel", show=False),
        Binding("up", "prev", show=False),
        Binding("down", "next", show=False),
        Binding("ctrl+u", "clear_query", show=False),
    ]

    def __init__(
        self,
        current: str | None,
        *,
        title: str = "Select timezone",
        date: datetime | None = None,
        suggested_offset: str = "",
        reset: str = "",
    ) -> None:
        super().__init__()
        self.title = title
        self.date = date
        self.suggested_offset = suggested_offset
        self.reset = reset
        self.names = ([reset] if reset else []) + list_timezones()
        if suggested_offset:
            self.names.insert(bool(reset), suggested_offset)
        if current and current not in self.names:
            self.names.insert(bool(reset), current)
        self.current = current or "Local System"
        self.matches = list(self.names)
        self.index = self.names.index(self.current) if self.current in self.names else 0

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static(self.title, markup=False)
            yield Input(placeholder="Search", id="query")
            yield OptionList(id="zones", markup=False)
            yield Static("", id="tz-hint", markup=False)

    def on_mount(self) -> None:
        self._refill()
        self.query_one("#query", Input).focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        self.matches = filter_timezones(self.names, event.value)
        self.index = 0
        self._refill()

    def _refill(self) -> None:
        options = self.query_one("#zones", OptionList)
        options.clear_options()
        date = self.date or datetime.now()
        for name in self.matches:
            label = format_tz_display(
                name, date, wall_time=self.date is not None and date.tzinfo is None
            )
            if name == self.suggested_offset:
                label = f"{name} (nearby files in the same sequence)"
            options.add_option(label)
        hint = f"{len(self.matches)} matches"
        if self.matches:
            self.index = min(self.index, len(self.matches) - 1)
            options.highlighted = self.index
        else:
            hint = "No matching timezones"
        self.query_one("#tz-hint", Static).update(hint)

    def action_prev(self) -> None:
        if not self.matches:
            return
        self.index = max(0, self.index - 1)
        self.query_one("#zones", OptionList).highlighted = self.index

    def action_next(self) -> None:
        if not self.matches:
            return
        self.index = min(len(self.matches) - 1, self.index + 1)
        self.query_one("#zones", OptionList).highlighted = self.index

    def action_pick(self) -> None:
        if self.matches:
            self.dismiss(self.matches[self.index])

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_clear_query(self) -> None:
        self.query_one("#query", Input).value = ""

    def on_input_submitted(self, event: Input.Submitted) -> None:
        del event
        self.action_pick()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.index = event.option_index
        self.action_pick()


class FileTable(DataTable):
    BINDINGS = [
        Binding("enter", "app.apply", show=False),
        Binding("space", "app.toggle_select", show=False),
        Binding("j", "app.cursor_down", show=False),
        Binding("k", "app.cursor_up", show=False),
        Binding("up", "app.cursor_up", show=False),
        Binding("down", "app.cursor_down", show=False),
        Binding("pageup", "app.page_up", show=False),
        Binding("pagedown", "app.page_down", show=False),
        Binding("g", "app.leader_g", show=False),
        Binding("G", "app.goto_end", show=False),
        Binding("S", "app.scan_review", show=False),
    ]

    def __init__(self, **kwargs: object) -> None:
        super().__init__(cursor_type="row", zebra_stripes=True, **kwargs)  # type: ignore[arg-type]


class PreviewSlot(Vertical):
    can_focus = True


class DetailPane(Vertical):
    can_focus = True

    def compose(self) -> ComposeResult:
        with PreviewSlot(id="preview-slot"):
            yield Static("", id="preview-caption")
            yield Static("", id="preview-fallback")
        with VerticalScroll(id="detail-scroll"):
            yield Static("", id="detail-body")


class OptionToggle(Static):
    """One-line chip, such as ` d Date `. A click assigns the other state."""

    can_focus = True
    BINDINGS = [Binding("enter,space", "toggle", show=False)]

    class Changed(Message):
        def __init__(self, toggle: OptionToggle, value: bool) -> None:
            super().__init__()
            self.toggle = toggle
            self.value = value

    def __init__(
        self,
        key: str,
        caption: str,
        value: bool = False,
        *,
        tooltip: str = "",
        id: str | None = None,
    ) -> None:
        self.key_name = key
        self.caption = caption
        self._value = value
        super().__init__(self._chip(), id=id, markup=False)
        if value:
            self.add_class("-on")
        if tooltip:
            self.tooltip = tooltip

    @property
    def value(self) -> bool:
        return self._value

    def _chip(self) -> Text:
        # Gap space uses its own style so it stays a separate segment. A plain
        # space merges into the label run, and SVG textLength then squeezes it.
        text = Text()
        text.append(" ")
        text.append(self.key_name, style="bold underline")
        text.append(" ", style=Style(bold=False))
        text.append(f"{self.caption} {'ON' if self._value else 'off'} ")
        return text

    def set_value(self, value: bool) -> None:
        """Show `value` without posting Changed, so a refresh cannot toggle twice."""
        self._value = value
        self.set_class(value, "-on")
        self.update(self._chip())

    def get_content_width(self, container: Size, viewport: Size) -> int:
        del container, viewport
        return 1 + len(self.key_name) + 1 + len(self.caption) + 5

    def get_content_height(self, container: Size, viewport: Size, width: int) -> int:
        del container, viewport, width
        return 1

    def on_click(self, event: Click) -> None:
        event.stop()
        self.action_toggle()

    def action_toggle(self) -> None:
        self.set_value(not self._value)
        self.post_message(self.Changed(self, self._value))


class WrappingRow(Widget):
    """Grid row. Children stay one line tall and wrap instead of being clipped."""

    def pre_layout(self, layout: object) -> None:
        if not isinstance(layout, GridLayout) or not self.children:
            return
        viewport = self.app.size
        widest = 1
        for child in self.children:
            widest = max(widest, child.get_content_width(self.size, viewport))
        layout.min_column_width = widest


class OptionsPane(Vertical):
    """One-line toggles and buttons for the rules that used to be chips."""

    can_focus = True

    def on_mount(self) -> None:
        for button in self.query(Button):
            button.styles.line_pad = 0

    def compose(self) -> ComposeResult:
        yield Static("Filename preview · no disk writes", classes="option-heading")
        with WrappingRow(id="opt-toggles"):
            yield Button(
                "E Use earliest date",
                id="opt-use_earliest",
                compact=True,
                tooltip=TOGGLE_TIPS["use_earliest"],
            )
            for key, field, label in OPTION_FIELDS[:6]:
                yield OptionToggle(key, label, tooltip=TOGGLE_TIPS[field], id=f"opt-{field}")
            yield Button("T Timezone", id="act-zone", compact=True, tooltip=BUTTON_TIPS["act-zone"])
            yield Button(
                "0 Reset naming rules",
                id="act-reset",
                compact=True,
                tooltip="Reset filename rules. Keeps manual names, locks and photo-review staging.",
            )
        with Collapsible(title="Filename cleanup", id="group-cleanup"):
            with WrappingRow(classes="option-row", id="opt-cleanup"):
                for key, field, label in OPTION_FIELDS[6:]:
                    yield OptionToggle(key, label, tooltip=TOGGLE_TIPS[field], id=f"opt-{field}")
        with Collapsible(title="Staged edits and selection", id="group-staging"):
            yield Static(
                "Stage changes here; main-screen Apply writes them.", classes="option-note"
            )
            with WrappingRow(classes="option-row"):
                for ident, label, tip in (
                    ("act-edit", "i Edit name", "Stage a manual name for this file"),
                    ("act-scan", "S Photo review", BUTTON_TIPS["act-scan"]),
                    ("act-lock", "l Lock name", "Freeze or unfreeze this proposed name"),
                    ("act-lock-selected", "L Lock selected", "Freeze selected proposed names"),
                    ("act-unlock", "U Unlock all", "Release all frozen names"),
                    ("act-select-all", "a Select visible", "Keep hidden selections too"),
                    (
                        "act-clear-selection",
                        "A Clear selection",
                        "Clear visible and hidden selections; keep staged edits",
                    ),
                    (
                        "act-discard-name",
                        "Discard manual name",
                        "Ask before discarding only this file's manual name",
                    ),
                ):
                    yield Button(label, id=ident, compact=True, tooltip=tip)
        with Collapsible(title="Metadata and file times", id="group-metadata"):
            yield Static("Choose Apply mode", classes="option-note")
            with WrappingRow(id="opt-modes"):
                yield OptionToggle(
                    "D",
                    "Dates from filenames",
                    tooltip=TOGGLE_TIPS["date_mode"],
                    id="opt-date_mode",
                )
                yield OptionToggle(
                    "M", "Set file times", tooltip=TOGGLE_TIPS["mtime_mode"], id="opt-mtime_mode"
                )
                yield OptionToggle(
                    "R",
                    "Earliest dates",
                    tooltip=TOGGLE_TIPS["reconcile_mode"],
                    id="opt-reconcile_mode",
                )
            with WrappingRow(id="reconcile-options", classes="option-row"):
                for ident, label in (
                    ("act-reconcile-date", "C Choose date"),
                    ("act-reconcile-next", "J Next needs review"),
                    ("act-edit-reconcile", "I Edit highlighted file"),
                    ("act-photo-zone", "Z Photo timezone"),
                    ("act-display-zone", "Ctrl+T Display timezone"),
                ):
                    yield Button(label, id=ident, compact=True, tooltip=BUTTON_TIPS[ident])
            yield Static("Write actions · each asks for confirmation", classes="option-note")
            with WrappingRow(classes="option-row"):
                for ident, label in (
                    ("act-write-zone", "W Write timezone"),
                    ("act-gps", "B Write GPS"),
                ):
                    yield Button(label, id=ident, compact=True, tooltip=BUTTON_TIPS[ident])
        with Collapsible(title="View and session", id="group-view"):
            with WrappingRow(id="opt-view"):
                yield OptionToggle(
                    "P", "Preview", value=True, tooltip=TOGGLE_TIPS["preview"], id="opt-preview"
                )
                yield Button(
                    "Ctrl+0 Reset preview / zoom",
                    id="act-reset-view",
                    compact=True,
                    tooltip="Reset preview and zoom. Keep filters, naming rules and staged work.",
                )
                yield Button(
                    "r Refresh folder",
                    id="act-refresh",
                    compact=True,
                    tooltip=BUTTON_TIPS["act-refresh"],
                )
                yield Button(
                    "Install HEIC",
                    id="act-install-heif",
                    compact=True,
                    tooltip="Install HEIC support with this system's package manager",
                )
                yield Button(
                    "Install JPEG XL",
                    id="act-install-jxl",
                    compact=True,
                    tooltip="Install JPEG XL support with this system's package manager",
                )
            yield Static("", id="optional-note", classes="option-note", markup=False)


FLAG_STYLE = {
    "H": "bold yellow",
    "Y": "red",
    "G": "yellow",
    "!": "bold red",
}
STATUS_LABEL = {
    "UNCHANGED": "Unchanged",
    "MODIFIED": "Preview",
    "SELECTED": "Selected",
    "MANUAL": "Manual name",
    "LOCKED": "Locked name",
    "JSON ERR": "Sidecar err",
    "NO DATE": "No date",
    "UPDATE": "Update",
    "ERR": "Error",
}
BATCH_LABEL = {
    "rename": "rename",
    "apply": "names and metadata",
    "mtime": "file times",
    "dates": "filename dates",
    "reconcile": "reconciled dates",
    "timezone": "timezone write",
    "geodata": "GPS write",
}

SOURCE_NAME = {
    "E": "EXIF",
    "J": "JSON sidecar",
    "B": "birth or ctime",
    "M": "mtime",
    "F": "filename",
    "Q": "QuickTime",
}
MISSING_NAME = {
    "e": "no EXIF date",
    "z": "no timezone offset",
    "g": "no GPS",
    "j": "no sidecar",
    "J": "sidecar could not be read",
}
FLAG_NAME = {
    "H": "looks like a timezone offset",
    "Y": "year outside 1990 through next year",
    "G": "far from the files on either side",
    "!": "chosen time is not the oldest",
}


class RenamerApp(App[None]):
    """Batch renamer. Keys match the original curses script."""

    TITLE = "rn"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #folder-load-bar { height: 3; }
    #folder-progress { width: 1fr; padding: 1 1; }
    #folder-cancel { width: auto; }
    Screen { layout: vertical; }
    #body { height: 1fr; }
    .-compact #options { max-height: 25%; }
    .-compact #detail { display: none; }
    .-zoom-detail #detail, .-zoom-preview #detail { display: block; }
    #files { width: 1fr; height: 100%; }
    #detail { width: 1fr; height: 100%; }
    #triage-actions { height: 1; }
    #triage-actions Button { height: 1; min-height: 1; border: none; }
    #view-open { width: 1fr; content-align: left middle; }
    #view-all, #view-reviewed { width: auto; }
    #earliest-hint { height: auto; padding: 0 1; }
    #options { height: auto; max-height: 40%; overflow-y: auto; padding: 0 1; }
    #options Collapsible { padding: 0; border: none; }
    #options Collapsible > Contents { padding: 0 0 0 1; }
    .option-note { height: auto; color: $text-muted; }
    #batch-bar { height: auto; padding: 0 1; }
    #pending-summary { height: auto; max-height: 3; }
    .option-heading { height: 1; color: $text; text-style: bold; }
    .edit-actions { height: auto; }
    #opt-toggles, #opt-modes, #opt-actions, #opt-view, .option-row {
        layout: grid;
        height: auto;
        width: 100%;
        grid-gutter: 0 1;
    }
    #options OptionToggle, #options Button, #batch-bar Button {
        height: 1;
        min-height: 1;
        max-height: 1;
        width: auto;
        min-width: 0;
        margin: 0;
        padding: 0;
        border: none;
        background: $surface;
        color: $text-muted;
        content-align: left middle;
        pointer: pointer;
    }
    #options OptionToggle.-on {
        background: $accent;
        color: $text;
        text-style: bold;
    }
    #options OptionToggle:hover, #options Button:hover, #batch-bar Button:hover {
        background: $primary;
        color: $text;
        height: 1;
        border: none;
    }
    #options OptionToggle.-on:hover {
        background: $accent-lighten-1;
        color: $text;
        text-style: bold;
    }
    #options OptionToggle:focus, #options Button:focus, #batch-bar Button:focus {
        background: $primary-darken-1;
        color: $text;
        text-style: bold;
        height: 1;
        border: none;
    }
    #timeline { height: 1; padding: 0 1; }
    #status { height: auto; max-height: 3; padding: 0 1; }
    #find { display: none; height: 1; margin: 0 1; }
    #find.-open { display: block; }
    #detail { layout: vertical; }
    #preview-slot { height: auto; max-height: 12; overflow: hidden; }
    #preview-slot.-off { display: none; }
    #preview-caption { height: auto; max-height: 2; }
    #preview-fallback { height: auto; max-height: 8; }
    #preview-image { height: 8; width: 100%; }
    #detail-scroll { height: 1fr; }
    #files, #detail, #options, #preview-slot { border: solid $primary; }
    .-zoom-files #detail { display: none; }
    .-zoom-detail #files { display: none; }
    .-zoom-options #body { display: none; }
    .-zoom-options #options { height: 1fr; max-height: 100%; }
    .-zoom-preview #files { display: none; }
    .-zoom-preview #options { display: none; }
    .-zoom-preview #detail-scroll { display: none; }
    .-zoom-preview #preview-slot { height: 1fr; max-height: 100%; }
    .-zoom-preview #preview-image { height: 1fr; }
    ConfirmScreen, CommandScreen, TimezoneScreen, InsertScreen,
        ReviewScreen, ResultScreen { align: center middle; }
    ReviewScreen #scan-dialog {
        width: 96;
        max-width: 98%;
        height: 90%;
        max-height: 90%;
        background: $panel;
        border: thick $primary;
        padding: 1 2;
    }
    ReviewScreen #scan-body { height: 1fr; }
    ReviewScreen #scan-left, ReviewScreen #scan-right { width: 1fr; height: 1fr; }
    ReviewScreen.-narrow #scan-body { layout: vertical; }
    ReviewScreen #scan-previews { height: 10; }
    ReviewScreen #scan-orig-slot, ReviewScreen #scan-rel-slot { width: 1fr; height: 10; }
    ReviewScreen.-narrow #scan-previews { layout: vertical; height: auto; }
    ReviewScreen.-narrow #scan-orig-slot, ReviewScreen.-narrow #scan-rel-slot { height: 8; }
    ReviewScreen #scan-name-preview { height: auto; color: $text-muted; }
    ReviewScreen #scan-chips { layout: vertical; height: auto; }
    ReviewScreen .scan-chip-row { height: auto; }
    ReviewScreen .scan-chip { width: 1fr; color: $text-muted; }
    ReviewScreen .scan-meta { width: auto; color: $text-muted; }
    ReviewScreen .scan-chip.-on, ReviewScreen .scan-meta.-on {
        background: $accent;
        color: $text;
        text-style: bold;
    }
    ReviewScreen .scan-chip:focus, ReviewScreen .scan-meta:focus {
        text-style: underline;
    }
    ReviewScreen .scan-chip.-on:focus, ReviewScreen .scan-meta.-on:focus {
        text-style: bold underline;
    }
    ReviewScreen OptionList:focus { border: tall $accent; }
    ReviewScreen #scan-actions { layout: grid; grid-size: 2; height: auto; dock: bottom; }
    ReviewScreen #scan-actions Button {
        width: 1fr; min-width: 0; height: 1; min-height: 1; border: none;
    }
    ReviewScreen .scan-heading { height: 1; text-style: bold; }
    ReviewScreen #scan-name-preview, ReviewScreen #scan-save-hint { height: auto; }
    ReviewScreen #scan-left { width: 2fr; }
    ReviewScreen #scan-model-pick { height: auto; max-height: 8; }
    ReviewScreen #scan-related-list { height: 1fr; min-height: 6; }
    ReviewScreen #scan-help { height: auto; max-height: 10; }
    ReviewScreen #scan-cmd { height: auto; }
    #dialog {
        width: 72;
        max-width: 90%;
        height: auto;
        max-height: 80%;
        background: $panel;
        border: thick $primary;
        padding: 1 2;
    }
    #confirm-details { height: auto; max-height: 12; }
    #confirm-question { height: auto; }
    CommandScreen #dialog { width: 84; height: 24; }
    #cmd-list { height: 1fr; }
    #zones { height: 12; }
    ResultScreen #dialog { height: 80%; }
    #result-scroll { height: 1fr; }
    """
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("?", "help", "Commands"),
        Binding("h", "help", show=False),
        Binding("f1", "help", show=False),
        Binding("ctrl+p", "help", show=False),
        Binding(":", "help", "Commands"),
        Binding("f", "filter_sort", "Filter/sort"),
        Binding("ctrl+shift+f", "show_all_files", show=False),
        Binding("ctrl+r", "mark_reviewed", show=False),
        Binding("space", "toggle_select", "Select"),
        Binding("enter", "apply", "Apply"),
        Binding("escape", "escape", show=False),
        Binding("1", "focus_files", show=False),
        Binding("2", "focus_detail", show=False),
        Binding("3", "focus_rules", show=False),
        Binding("4", "focus_preview", show=False),
        Binding("j", "cursor_down", show=False),
        Binding("k", "cursor_up", show=False),
        Binding("up", "cursor_up", show=False),
        Binding("down", "cursor_down", show=False),
        Binding("pageup", "page_up", show=False),
        Binding("pagedown", "page_down", show=False),
        Binding("g", "leader_g", show=False),
        Binding("G", "goto_end", show=False),
        Binding("slash", "find", show=False),
        Binding("n", "next_change", show=False),
        Binding("N", "prev_change", show=False),
        Binding("right_square_bracket", "next_changed", show=False),
        Binding("left_square_bracket", "prev_changed", show=False),
        Binding("ctrl+g", "search_again", show=False),
        Binding("!", "next_warning", show=False),
        Binding("@", "prev_warning", show=False),
        Binding("ctrl+0", "reset_view", show=False),
        Binding("P", "preview", show=False),
        Binding("v", "visual", show=False),
        Binding("a", "select_all", show=False),
        Binding("A", "select_none", show=False),
        Binding("E", "toggle('use_earliest')", show=False),
        Binding("d", "toggle('add_datetime')", show=False),
        Binding("m", "toggle('add_modtime')", show=False),
        Binding("o", "toggle('add_origtime')", show=False),
        Binding("e", "toggle('use_json_data')", show=False),
        Binding("b", "toggle('add_geodata')", show=False),
        Binding("t", "toggle('use_prefix')", show=False),
        Binding("x", "toggle('strip_original_name')", show=False),
        Binding("y", "toggle('strip_to_text')", show=False),
        Binding("#", "toggle('remove_digits')", show=False),
        Binding("c", "toggle('remove_caps')", show=False),
        Binding("s", "toggle('remove_special')", show=False),
        Binding("p", "toggle('replace_spaces')", show=False),
        Binding(".", "toggle('replace_dots')", show=False),
        Binding("0", "reset_rules", show=False),
        Binding("i", "insert", show=False),
        Binding("l", "lock", show=False),
        Binding("L", "lock_selected", show=False),
        Binding("U", "unlock_all", show=False),
        Binding("D", "date_mode", show=False),
        Binding("R", "reconcile_dates", show=False),
        Binding("I", "edit_reconcile", show=False),
        Binding("C", "choose_reconcile_date", show=False),
        Binding("J", "next_reconcile_issue", show=False),
        Binding("W", "write_timezone", show=False),
        Binding("M", "mtime_mode", show=False),
        Binding("B", "write_geodata", show=False),
        Binding("T", "timezone", show=False),
        Binding("Z", "photo_timezone", show=False),
        Binding("ctrl+t", "display_timezone", show=False),
        Binding("u", "undo", show=False),
        Binding("r", "reload_files", show=False),
        Binding("S", "scan_review", show=False),
    ]

    def __init__(self, directory: Path, debug: bool = False) -> None:
        super().__init__()
        self.directory = directory
        self.rules = RenameRules()
        self.files: list[Path] = []
        self.table_view = TableView()
        self._completed = load_completed(directory)
        self._visible: list[int] = []
        self.selected: set[int] = set()
        self.locked: dict[int, str] = {}
        self.manual: dict[int, str] = {}
        self._facts: dict[tuple[str, str | None, bool], FileFacts] = {}
        self._cursor = 0
        self._loading = False
        self._folder_generation = 0
        self._folder_cancel = Event()
        self._folder_preserve_state = False
        self._folder_success_message: str | None = None
        self._folder_rules: RenameRules | None = None
        self.visual = False
        self.anchor: int | None = None
        self.reconcile_mode = False
        self._reconcile_loading = False
        self._reconcile_generation = 0
        self._reconcile_cancel = Event()
        self._reconcile_key: tuple[tuple[Path, ...], str | None, bool, str | None] | None = None
        self._reconcile_cached_rules: tuple[object, ...] | None = None
        self._photo_zones: dict[Path, str] = {}
        self._display_zone: str | None = None
        self._suggested_offsets: dict[Path, str] = {}
        self._reconcile_previous_facts: dict[Path, FileFacts] = {}
        self._reconcile_progress = ""
        self._reconcile_previous_modes: tuple[bool, bool] | None = None
        self._reconcile_files: list[DateReviewFile] = []
        self._reconcile_rows: list[DateReviewRow] = []
        self._reconcile_overrides: dict[
            Path, tuple[ReconcileCandidate | None, bool, bool, bool, bool]
        ] = {}
        self._reconcile_scope: set[int] = set()
        self._reconcile_assigned: dict[Path, ReconcileCandidate] = {}
        self._reconcile_sources: dict[Path, str] = {}
        self.date_mode = False
        self.mtime_mode = False
        self._leader = False
        self._message = ""
        self._last_result = ""
        self._rebuilding = False
        self._rebuild_depth = 0
        self._scroll_restore_gen = 0
        self._changing: set[int] = set()
        self._neighbors: list[str] = []
        self.exiftool = find_exiftool()
        self.setfile = find_setfile()
        self.journal = Journal(Path(tempfile.mkdtemp(prefix="rn-undo-")))
        log_path = directory / "renamer_debug.log" if debug else None
        self.debug_log = DebugLog(log_path)
        self.preview_on = True
        self._thumbs = file_preview.ThumbCache(jxl_dir=file_preview.jxl_cache_dir())
        self._preview_read_lock = Lock()
        self._preview_gen = 0
        self._preview_timer = None
        self._find_open = False
        self._find_origin = 0
        self._draft = ""
        self._search_query = ""
        self._search_active = False
        self._search_nav = False
        self._name_width = 8
        self._new_width = 8
        self._zoom: str | None = None
        self._syncing = False
        self.scan_backend: ScanBackend | None = None
        self.scan_pending: dict[str, PendingScan] = {}
        self.scan_suffix: dict[str, list[str]] = {}
        self.scan_accepted: dict[str, list[str]] = {}
        self.scan_sessions: dict[str, ScanSession] = {}
        self._date_plan: DatePlan | None = None
        self._date_plan_key: tuple[tuple[Path, ...], tzinfo | None] | None = None
        self._name_plan_cache: tuple[object, list[str], list[str]] | None = None
        self._render_names: tuple[list[str], list[str]] | None = None
        self._fitted_columns: tuple[object, ...] | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="folder-load-bar"):
            yield Static("", id="folder-progress", markup=False)
            yield Button("Esc Cancel loading", id="folder-cancel", compact=True)
        yield Static("", id="timeline")
        with Horizontal(id="body"):
            yield FileTable(id="files")
            yield DetailPane(id="detail")
        with Horizontal(id="triage-actions"):
            yield Button("Filter and sort", id="view-open", compact=True)
            yield Button("Show all", id="view-all", compact=True)
            yield Button("Mark reviewed", id="view-reviewed", compact=True)
        yield Static("", id="earliest-hint", markup=False)
        yield OptionsPane(id="options")
        with Vertical(id="batch-bar"):
            yield Static("", id="pending-summary", markup=False)
            with WrappingRow(id="opt-actions"):
                yield Button(
                    "Enter Apply", id="act-apply", compact=True, tooltip=BUTTON_TIPS["act-apply"]
                )
                yield Button("Apply to visible files", id="act-apply-visible", compact=True)
                yield Button("u Undo", id="act-undo", compact=True, tooltip="Session undo only")
                yield Button(
                    "Last result",
                    id="act-result",
                    compact=True,
                    tooltip="Inspect successes, failures and undo coverage",
                )
        yield Input(placeholder="find", id="find", select_on_focus=True)
        yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#files").border_title = "1 Files"
        self.query_one("#detail").border_title = "2 Detail"
        self.query_one("#options").border_title = "3 Options"
        self.query_one("#preview-slot").border_title = "4 Preview"
        saved = load_view()
        self.preview_on = saved.preview
        self.query_one("#preview-slot").set_class(not saved.preview, "-off")
        self._set_zoom(saved.zoom, persist=False)
        self.rules.datetime_stamp = filename_clock_text(datetime.now())
        self.query_one("#folder-load-bar").display = False
        if not self.exiftool:
            self.set_status(
                "exiftool is not on PATH. Video, HEIC, PNG, CR3, and JPEG XL writes are off."
            )
        self.refresh_view()
        self._apply_layout(self.size.width)
        self.call_after_refresh(self._fit_table_columns)
        self.set_interval(0.5, self._tick)
        self.query_one(FileTable).focus()
        self._start_folder_load()

    def on_unmount(self) -> None:
        self._preview_gen += 1
        self._invalidate_reconcile_load()
        self._folder_cancel.set()
        self._folder_generation += 1
        if self._preview_timer is not None:
            self._preview_timer.stop()
        self.journal.cleanup()

    def on_resize(self, event: object) -> None:
        size = getattr(event, "size", self.size)
        if self.is_mounted:
            self._apply_layout(size.width, size.height)
            if not self._rebuilding:
                self.refresh_view()
            self.call_after_refresh(self._fit_table_columns)

    def _apply_layout(self, width: int, height: int | None = None) -> None:
        body = self.query_one("#body")
        files = self.query_one("#files")
        detail = self.query_one("#detail")
        narrow = width < 100
        compact = narrow and (self.size.height if height is None else height) < 32
        self.screen.set_class(compact, "-compact")
        files.border_subtitle = "2 Detail · 4 Preview" if compact else ""
        body.set_class(narrow, "-narrow")
        if narrow:
            body.styles.layout = "vertical"
            files.styles.width = "100%"
            detail.styles.width = "100%"
            files.styles.height = "2fr"
            detail.styles.height = "1fr"
        else:
            body.styles.layout = "horizontal"
            files.styles.width = "2fr"
            detail.styles.width = "1fr"
            files.styles.height = "100%"
            detail.styles.height = "100%"

    def _tick(self) -> None:
        if not self.is_running:
            return
        if linux_stdin_deleted():
            self.exit()
            return
        if self._loading or not self.rules.add_datetime or len(self.screen_stack) > 1:
            return
        stamp = filename_clock_text(datetime.now())
        if stamp != self.rules.datetime_stamp:
            self.rules.datetime_stamp = stamp
            self.refresh_view()

    def debug(self, message: str) -> None:
        self.debug_log.write(message)

    def set_status(self, message: str) -> None:
        self._message = message

    def _begin(self) -> None:
        self._leader = False
        self._message = ""
        self._search_nav = False

    def reload_files(
        self,
        *,
        path_map: dict[Path, Path] | None = None,
        applied_names: Iterable[Path] = (),
    ) -> None:
        """Synchronous reload for post-write reconciliation and non-UI callers."""
        snapshot = load_folder(
            self.directory,
            replace(self.rules),
            Event(),
            lambda _done, _total: None,
            reader=inspect_file,
            strict=False,
        )
        if snapshot is not None:
            self._install_folder(
                snapshot,
                preserve_state=True,
                path_map=path_map,
                applied_names=applied_names,
            )

    def _install_folder(
        self,
        snapshot: FolderSnapshot,
        *,
        preserve_state: bool = False,
        path_map: dict[Path, Path] | None = None,
        applied_names: Iterable[Path] = (),
    ) -> None:
        self._invalidate_reconcile_load(discard_cached=True)
        self._completed = load_completed(self.directory)
        old_files = self.files
        selected = self.selected.copy()
        locked = self.locked.copy()
        manual = self.manual.copy()
        cursor, anchor, visual = self._cursor, self.anchor, self.visual
        self.files = snapshot.files
        self._visible = list(range(len(self.files)))
        self.selected.clear()
        self.locked.clear()
        self.manual.clear()
        self._facts = {
            (str(path), self.rules.source_tz, self.rules.use_json_data): facts
            for path, facts in snapshot.facts.items()
        }
        self._name_plan_cache = None
        self._fitted_columns = None
        self._date_plan = None
        self._date_plan_key = None
        self._cursor = 0
        self.visual = False
        self.anchor = None
        moved = path_map or {}
        if self._reconcile_assigned:
            alive_paths = set(self.files)
            self._reconcile_assigned = {
                dest: candidate
                for path, candidate in self._reconcile_assigned.items()
                if (dest := moved.get(path, path)) in alive_paths
            }
        if self._reconcile_sources:
            alive_paths = set(self.files)
            self._reconcile_sources = {
                dest: source
                for path, source in self._reconcile_sources.items()
                if (dest := moved.get(path, path)) in alive_paths
            }
        if moved:
            self._photo_zones = {
                moved.get(path, path): zone for path, zone in self._photo_zones.items()
            }
            self._reconcile_overrides = {
                moved.get(path, path): override
                for path, override in self._reconcile_overrides.items()
            }
            self.scan_suffix = self._remap_scan_map(self.scan_suffix, moved)
            self.scan_accepted = self._remap_scan_map(self.scan_accepted, moved)
            self.scan_sessions = self._remap_sessions(moved)
        pending = {}
        for item in self.scan_pending.values():
            path = moved.get(item.path, item.path)
            if path.resolve() in snapshot.resolved_paths:
                pending[str(path)] = item if path == item.path else replace(item, path=path)
        self.scan_pending = pending
        names = {str(path) for path in self.files}
        self.scan_suffix = {key: parts for key, parts in self.scan_suffix.items() if key in names}
        self.scan_accepted = {
            key: parts for key, parts in self.scan_accepted.items() if key in names
        }
        self.scan_sessions = {key: item for key, item in self.scan_sessions.items() if key in names}
        if preserve_state:
            positions = {path: index for index, path in enumerate(self.files)}
            applied = set(applied_names)

            def remap(index: int | None) -> int | None:
                if index is None or not 0 <= index < len(old_files):
                    return None
                path = old_files[index]
                return positions.get(moved.get(path, path))

            self.selected = {target for index in selected if (target := remap(index)) is not None}
            self.locked = {
                target: name
                for index, name in locked.items()
                if (target := remap(index)) is not None and old_files[index] not in applied
            }
            self.manual = {
                target: name
                for index, name in manual.items()
                if (target := remap(index)) is not None and old_files[index] not in applied
            }
            mapped_cursor = remap(cursor)
            self._cursor = mapped_cursor if mapped_cursor is not None else -1
            self.anchor = remap(anchor)
            self.visual = visual and self.anchor is not None and mapped_cursor is not None

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if self._loading:
            return action in {"quit", "escape", "cancel_folder_load"}
        return super().check_action(action, parameters)

    def _set_folder_loading(self, loading: bool) -> None:
        self._loading = loading
        self.query_one("#folder-load-bar").display = loading
        for selector in ("#body", "#options", "#batch-bar", "#triage-actions", "#find"):
            self.query_one(selector).disabled = loading
        self.refresh_bindings()

    def _start_folder_load(
        self,
        *,
        preserve_state: bool = False,
        rules: RenameRules | None = None,
        success_message: str | None = None,
    ) -> None:
        self._folder_cancel.set()
        self._folder_cancel = Event()
        self._folder_generation += 1
        self._folder_preserve_state = preserve_state
        self._folder_success_message = success_message
        self._folder_rules = replace(self.rules if rules is None else rules)
        self._preview_gen += 1
        self._set_folder_loading(True)
        self.query_one("#folder-progress", Static).update("Loading folder…")
        self.query_one("#folder-cancel", Button).focus()
        self._read_folder(self._folder_generation, self._folder_rules, self._folder_cancel)

    @work(thread=True, group="folder-load", exit_on_error=False)
    def _read_folder(self, generation: int, rules: RenameRules, cancel: Event) -> None:
        def progress(done: int, total: int) -> None:
            if not cancel.is_set():
                self.post_message(FolderLoadProgress(generation, done, total))

        try:
            snapshot = load_folder(self.directory, rules, cancel, progress, reader=inspect_file)
        except Exception as error:
            if not cancel.is_set():
                self.post_message(FolderLoadFinished(generation, None, str(error)))
            return
        if not cancel.is_set():
            self.post_message(FolderLoadFinished(generation, snapshot))

    def _folder_load_current(self, generation: int) -> bool:
        return (
            self.is_running
            and self._loading
            and generation == self._folder_generation
            and bool(self.query("#folder-load-bar"))
        )

    def on_folder_load_progress(self, event: FolderLoadProgress) -> None:
        if self._folder_load_current(event.generation):
            self.query_one("#folder-progress", Static).update(
                f"Loading folder: {event.done}/{event.total} files"
            )

    def on_folder_load_finished(self, event: FolderLoadFinished) -> None:
        if not self._folder_load_current(event.generation):
            return
        self._set_folder_loading(False)
        if event.snapshot is None:
            self.set_status(f"Folder load failed: {event.error or 'no results'}. Press r to retry.")
        else:
            if self._folder_rules is not None:
                self.rules.source_tz = self._folder_rules.source_tz
            self._install_folder(event.snapshot, preserve_state=self._folder_preserve_state)
            if self._folder_success_message is not None:
                self.set_status(self._folder_success_message)
            elif self.exiftool:
                self.set_status("File list refreshed")
            else:
                self.set_status(
                    "File list refreshed. exiftool is not on PATH. "
                    "Video, HEIC, PNG, CR3, and JPEG XL writes are off."
                )
        self.refresh_view(keep_position=self._folder_preserve_state)
        self.query_one(FileTable).focus()

    def action_cancel_folder_load(self) -> None:
        if not self._loading:
            return
        self._folder_cancel.set()
        self._folder_generation += 1
        self._set_folder_loading(False)
        self.set_status("Folder loading cancelled. Current work kept. Press r to retry.")
        self._update_status()
        self.query_one(FileTable).focus()

    def _invalidate_metadata(self) -> None:
        self._invalidate_reconcile_load(discard_cached=True)
        self._facts.clear()
        self._date_plan = None
        self._date_plan_key = None
        self._name_plan_cache = None

    def target_zone(self) -> tzinfo:
        return resolve_tz(self.rules.source_tz)

    def plan_zone(self) -> tzinfo | None:
        if self.rules.source_tz:
            return resolve_tz(self.rules.source_tz)
        return None

    def cached_date_plan(self) -> DatePlan:
        key = (tuple(self.files), self.plan_zone())
        if self._date_plan is None or self._date_plan_key != key:
            self._date_plan = plan_filename_dates(self.files, self.plan_zone())
            self._date_plan_key = key
        return self._date_plan

    def facts_for(self, path: Path) -> FileFacts:
        key = (str(path), self.rules.source_tz, self.rules.use_json_data)
        cached = self._facts.get(key)
        if cached is None:
            if self._reconcile_loading:
                # The worker re-reads facts after a timezone or sidecar setting changes.
                return self._reconcile_previous_facts.get(path) or FileFacts()
            cached = inspect_file(path, self.rules, self.target_zone())
            self._facts[key] = cached
        return cached

    def preview_for(self, index: int) -> str:
        if self.reconcile_mode and not self._reconcile_loading and self._reconcile_rows:
            return self._reconcile_rows[index].new_name or self.files[index].name
        _proposed, resolved = self._name_plan()
        return resolved[index]

    def _collision_index(self) -> CollisionIndex:
        return collision_index(os.path.splitext(path.name)[0] for path in self.files)

    def _with_collision_base(self, filename: str, own: str, stems: CollisionIndex) -> str:
        stem, ext = os.path.splitext(filename)
        base = stems.base(stem, skip=own)
        if base == stem:
            return filename
        return f"{base}{ext}" if base else filename

    def _names_key(self) -> tuple[object, ...]:
        rules = self.rules
        fact_tokens = []
        for path in self.files:
            facts = self.facts_for(path)
            candidate = earliest_date(facts)
            instant = candidate.instant.isoformat() if candidate and candidate.instant else ""
            fact_tokens.append((facts.modtime_text, facts.origtime_text, facts.geodata, instant))
        return (
            tuple(self.files),
            tuple(self.locked.items()),
            tuple(self.manual.items()),
            tuple((key, tuple(value)) for key, value in self.scan_suffix.items()),
            tuple((key, tuple(value)) for key, value in self.scan_accepted.items()),
            getattr(self.facts_for, "__func__", self.facts_for),
            tuple(fact_tokens),
            rules.use_earliest,
            rules.add_datetime,
            rules.add_modtime,
            rules.add_origtime,
            rules.use_json_data,
            rules.add_geodata,
            rules.use_prefix,
            rules.strip_original_name,
            rules.strip_to_text,
            rules.remove_digits,
            rules.remove_caps,
            rules.remove_special,
            rules.replace_spaces,
            rules.replace_dots,
            rules.source_tz,
            rules.datetime_stamp,
        )

    def _proposed_name(
        self,
        index: int,
        stems: CollisionIndex,
        *,
        reviewed_stamp: str | None = None,
        original_stem: str | None = None,
    ) -> str:
        path = self.files[index]
        own = os.path.splitext(path.name)[0]
        if index in self.locked:
            if reviewed_stamp is not None:
                return self.locked[index]
            return self._with_collision_base(self.locked[index], own, stems)
        key = str(path)
        accepted = self.scan_accepted.get(key, [])
        parts = self._formatted_scan_parts(path)
        if index in self.manual:
            return apply_scan_suffix(
                self._with_collision_base(self.manual[index], own, stems),
                parts,
                accepted=accepted,
            )
        bare = strip_accepted_suffix(original_stem if original_stem is not None else own, accepted)
        stem, _ext = preview_base(
            path.name,
            self.facts_for(path),
            self.rules,
            stem=stems.base(bare, skip=own),
            reviewed_stamp=reviewed_stamp,
        )
        return apply_scan_suffix(
            path.name,
            parts,
            accepted=[],
            stem=stem if stem else "",
        )

    @contextmanager
    def _name_plan_scope(self) -> Iterator[None]:
        """Reuse one validated plan within a synchronous UI update."""
        previous = self._render_names
        self._render_names = self._name_plan()
        try:
            yield
        finally:
            self._render_names = previous

    def _name_plan(self) -> tuple[list[str], list[str]]:
        if self._render_names is not None:
            return self._render_names
        key = self._names_key()
        cached = self._name_plan_cache
        if cached is not None and cached[0] == key:
            return cached[1], cached[2]
        stems = self._collision_index()
        proposed = [self._proposed_name(index, stems) for index in range(len(self.files))]
        resolved = assign_unique_names(self.files, proposed)
        self._name_plan_cache = (key, proposed, resolved)
        return proposed, resolved

    def refresh_view(self, *, keep_position: bool = False) -> None:
        row = self.query_one(FileTable).cursor_row if keep_position else 0
        self._ensure_reconcile_preview()
        with self._name_plan_scope():
            self._recompute_changing()
            self._recompute_neighbors()
            self._recompute_visible(fallback_row=row)
            self._fill_table()
            self._sync_options()
            self._update_detail()
            self._update_timeline()
            self._update_status()
            self._update_subtitle()

    def action_filter_sort(self) -> None:
        if self._find_open:
            return

        def done(view: TableView | None) -> None:
            if view is None:
                return
            self.table_view = view
            self.visual = False
            self.anchor = None
            self._search_nav = False
            self._preview_gen += 1
            # The old viewport belongs to a different display order.
            self.query_one(FileTable).scroll_to(y=0, animate=False)
            self.refresh_view()
            self.call_after_refresh(self._move_to, self._cursor)

        self.push_screen(FilterSortScreen(self.table_view), done)

    def _needs_photo_timezone(self, index: int) -> bool:
        file = self._reconcile_files[index]
        return bool(
            file.timezone_issue
            and self._reconcile_rows[index].status == "Needs review"
            and file.path not in self._reconcile_overrides
            and file.path not in self._reconcile_assigned
        )

    def action_show_all_files(self) -> None:
        self.table_view = replace(self.table_view, filters=frozenset(), extension="")
        self.refresh_view(keep_position=True)

    def _remember_completed(
        self,
        paths: Iterable[Path],
        *,
        forget: Iterable[Path] = (),
    ) -> bool:
        changes = {path.name: None for path in forget}
        changes.update({path.name: revision_key(path) for path in paths})
        try:
            save_completed(self.directory, changes)
        except (OSError, sqlite3.Error) as error:
            self.notify(f"Could not save review status: {error}", severity="warning")
            return False
        for name, revision in changes.items():
            if revision is None:
                self._completed.pop(name, None)
            else:
                self._completed[name] = revision
        return True

    def _is_completed(self, path: Path) -> bool:
        return path.name in self._completed and self._completed[path.name] == revision_key(path)

    def action_mark_reviewed(self) -> None:
        if self._loading or self._find_open or not self._visible:
            return
        path = self.files[self._cursor]
        if path.is_symlink() or file_revision(path) is None:
            self.set_status(f"Cannot record review for {path.name}.")
            self._update_status()
            return
        reviewed = self._is_completed(path)
        if self._remember_completed([] if reviewed else [path], forget=[path] if reviewed else []):
            self.set_status(f"{'Reopened' if reviewed else 'Marked reviewed'} · {path.name}")
        self.refresh_view(keep_position=True)

    def _recompute_visible(self, *, fallback_row: int = 0) -> None:
        view = self.table_view
        _proposed, resolved = self._name_plan()
        if self.reconcile_mode and not self._reconcile_loading:
            resolved = [
                row.new_name or path.name
                for path, row in zip(self.files, self._reconcile_rows, strict=True)
            ]
        visible = []
        captures = {}
        warnings = {}
        review_ready = self.reconcile_mode and not self._reconcile_loading
        for index, path in enumerate(self.files):
            facts = self.facts_for(path)
            warning = is_warning(facts, self._neighbor_at(index))
            pending = self.scan_pending.get(str(path))
            needs_review = not review_ready or self._reconcile_rows[index].status == "Needs review"
            timezone_review = not review_ready or self._needs_photo_timezone(index)
            has_staging = (
                index in self.locked
                or index in self.manual
                or pending is not None
                or (
                    str(path) in self.scan_suffix
                    and self._formatted_scan_parts(path) != self.scan_accepted.get(str(path), [])
                )
            )
            completed = (
                not (review_ready and view.filters & {"needs_review", "timezone_review"})
                and "hide_completed" in view.filters
                and not has_staging
                and self._is_completed(path)
            )
            if not matches_view(
                view,
                path.suffix,
                facts,
                warning=warning,
                changed=(self._reconcile_loading or resolved[index] != path.name),
                pending=pending is not None
                and (pending.moment is not None or bool(pending.description)),
                needs_review=needs_review,
                timezone_review=timezone_review,
                completed=completed,
                likely=(
                    "hide_likely" in view.filters
                    and not has_staging
                    and not self._neighbor_at(index)
                    and (not review_ready or not needs_review)
                    and likely_finished(path.name, facts)
                ),
            ):
                continue
            visible.append(index)
            captures[index] = embedded_capture(facts)
            warnings[index] = warning
        # Stable name ties in either direction, with absent capture dates always last.
        # New-name ties use the current filename. self.files stays in folder order.
        if view.sort == "new":
            visible.sort(
                key=lambda index: (
                    resolved[index].lower(),
                    self.files[index].name.lower(),
                ),
                reverse=view.descending,
            )
        else:
            visible.sort(
                key=lambda index: self.files[index].name.lower(),
                reverse=view.descending,
            )
        if view.sort == "capture":
            dated = [index for index in visible if captures[index] is not None]
            dated.sort(key=lambda index: captures[index], reverse=view.descending)
            visible = dated + [index for index in visible if captures[index] is None]
        elif view.sort == "warning":
            visible.sort(key=lambda index: not warnings[index], reverse=view.descending)
        self._visible = visible
        if self.visual and (self.anchor not in visible or self._cursor not in visible):
            self.visual = False
            self.anchor = None
        if self._cursor not in visible:
            self._cursor = visible[min(fallback_row, len(visible) - 1)] if visible else 0

    def _recompute_changing(self) -> None:
        """Indexes whose apply preview differs from the file as it is now."""
        self._changing = set()
        if self.reconcile_mode:
            if self._reconcile_loading or len(self._reconcile_files) != len(self.files):
                self._reconcile_scope = set()
                self._reconcile_rows = [
                    DateReviewRow("Reading earliest-date metadata…", status="Loading")
                    for _ in self.files
                ]
                return
            self._plan_reconcile_rows()
            self._changing = {
                index for index, row in enumerate(self._reconcile_rows) if row.change is not None
            }
            return
        if not self.files:
            return
        if self.date_mode:
            plan = self.cached_date_plan()
            todo = {item.path for item in plan.todo}
            for index, path in enumerate(self.files):
                if path not in todo:
                    continue
                if self.selected and index not in self.selected:
                    continue
                self._changing.add(index)
            return
        if self.mtime_mode:
            local = _local_zone()
            for index, path in enumerate(self.files):
                if index not in self.selected:
                    continue
                _label, moment = mtime_source(self.facts_for(path), self.rules, local)
                if moment is not None:
                    self._changing.add(index)
            return
        _proposed, resolved = self._name_plan()
        for index, path in enumerate(self.files):
            if resolved[index] != path.name:
                self._changing.add(index)

    def _recompute_neighbors(self) -> None:
        instants = [self.facts_for(path).winner_instant for path in self.files]
        self._neighbors = neighbor_flags(instants, datetime.now(self.target_zone()))

    def _neighbor_at(self, index: int) -> str:
        if 0 <= index < len(self._neighbors):
            return self._neighbors[index]
        return ""

    def _fit_code(
        self,
        index: int,
        path: Path,
        names: tuple[list[str], list[str]] | None = None,
    ) -> str:
        if self.date_mode:
            plan = self.cached_date_plan()
            todo = {item.path for item in plan.todo}
            same = {item.path for item in plan.same}
            if path in todo:
                return "upd"
            if path in same:
                return "ok"
            return "err"
        if self.mtime_mode:
            _label, moment = mtime_source(self.facts_for(path), self.rules, _local_zone())
            if moment is None:
                return "ok"
            try:
                current = path.stat().st_mtime
            except OSError:
                return "upd"
            if abs(current - moment.timestamp()) < 1:
                return "ok"
            return "upd"
        if names is None:
            names = self._name_plan()
        proposed, resolved = names
        if resolved[index] != proposed[index]:
            return "dup"
        if resolved[index] == path.name:
            return "ok"
        return "rn"

    def _mark_cells(
        self,
        index: int,
        path: Path,
        names: tuple[list[str], list[str]] | None = None,
    ) -> tuple[Text, Text, Text]:
        facts = self.facts_for(path)
        source = Text(self._fit_code(index, path, names))
        flag = flag_letter(facts, self._neighbor_at(index))
        flag_text = Text(flag, style=FLAG_STYLE.get(flag, ""))
        marks = missing_marks(
            is_image=path.suffix.lower() in IMAGE_EXTENSIONS,
            has_exif=facts.has_exif,
            has_offset=facts.has_offset,
            has_gps=facts.has_gps,
            has_sidecar_geo=bool(facts.geodata_raw),
            json_mode=self.rules.use_json_data,
            sidecar_found=facts.sidecar is not None,
            json_error=facts.json_error,
        )
        missing = Text()
        for char in marks:
            missing.append(char, style="red" if char == "J" else "dim")
        if len(marks) < 4:
            missing.append(" " * (4 - len(marks)))
        return source, flag_text, missing

    def _short_status(self, status: str) -> str:
        return STATUS_LABEL.get(status, status)

    def _status_code(self, index: int) -> str:
        path = self.files[index]
        if self.date_mode:
            plan = self.cached_date_plan()
            by_path = {item.path: item for item in plan.todo + plan.same}
            item = by_path.get(path)
            if item is None:
                parsed, _precision = parse_filename_datetime(path.name)
                status = "NO DATE" if parsed is None else "ERR"
            else:
                status = "UPDATE" if item in plan.todo else "UNCHANGED"
            if index in self.selected:
                status = "SELECTED"
            return status
        if self.mtime_mode:
            return "SELECTED" if index in self.selected else "UNCHANGED"
        return self._rename_status(index, self.preview_for(index))

    def _mark_sentence(self) -> str:
        path = self.files[self._cursor]
        facts = self.facts_for(path)
        source = SOURCE_NAME.get(facts.winner_source, "none")
        flag = flag_letter(facts, self._neighbor_at(self._cursor))
        flag_name = FLAG_NAME.get(flag, "none")
        marks = missing_marks(
            is_image=path.suffix.lower() in IMAGE_EXTENSIONS,
            has_exif=facts.has_exif,
            has_offset=facts.has_offset,
            has_gps=facts.has_gps,
            has_sidecar_geo=bool(facts.geodata_raw),
            json_mode=self.rules.use_json_data,
            sidecar_found=facts.sidecar is not None,
            json_error=facts.json_error,
        )
        if marks:
            missing = ", ".join(MISSING_NAME.get(char, char) for char in marks)
        else:
            missing = "none"
        stat = self._short_status(self._status_code(self._cursor))
        return f"Date source: {source}. Warning: {flag_name}. Missing: {missing}. State: {stat}."

    def _update_timeline(self) -> None:
        widget = self.query_one("#timeline", Static)
        width = widget.size.width or self.size.width
        if width <= 0:
            width = 80
        instants = [self.facts_for(path).winner_instant for path in self.files]
        highlight = self._cursor if self._visible else None
        line = timeline_bins(instants, width, highlight)
        if not line:
            widget.update(Text("no dates", style="dim"))
        else:
            widget.update(line)

    def _table_viewport(self, table: FileTable | None = None) -> int:
        if table is None:
            table = self.query_one(FileTable)
        viewport = table.scrollable_content_region.width
        if viewport <= 0:
            return max(table.size.width - 2, 64)
        return viewport

    def _column_fit_key(self, table: FileTable) -> tuple[object, ...]:
        plan = self._name_plan_cache
        plan_key = None if plan is None else plan[0]
        return (
            self._table_viewport(table),
            self.date_mode,
            self.mtime_mode,
            self.reconcile_mode,
            plan_key,
        )

    def _remember_column_fit(self) -> None:
        try:
            table = self.query_one(FileTable)
        except NoMatches:
            return
        self._fitted_columns = self._column_fit_key(table)

    def _flex_budget(self, fixed_content: int, column_count: int) -> int:
        """Cells left for flexible columns after the short ones and padding."""
        table = self.query_one(FileTable)
        pad = 2 * table.cell_padding * column_count
        return self._table_viewport(table) - fixed_content - pad

    def _flex_width(self, fixed_content: int, column_count: int, flex_count: int) -> int:
        """Content width for each flexible column so the row fits the pane."""
        remaining = self._flex_budget(fixed_content, column_count)
        if flex_count <= 0:
            return 8
        return max(8, remaining // flex_count)

    def _name_new_widths(self) -> tuple[int, int]:
        """Split leftover width across Name and New. Show full names when they fit."""
        remaining = max(16, self._flex_budget(25, 7))
        name_need = max((len(path.name) for path in self.files), default=8)
        _proposed, resolved = self._name_plan()
        new_need = max((len(name) for name in resolved), default=8)
        name_need = max(8, name_need)
        new_need = max(8, new_need)
        name_w = min(name_need, remaining // 2)
        new_w = min(new_need, remaining - name_w)
        leftover = remaining - name_w - new_w
        name_gap = name_need - name_w
        new_gap = new_need - new_w
        if leftover and (name_gap or new_gap):
            if name_gap and new_gap:
                extra = leftover * name_gap // (name_gap + new_gap)
                name_w += extra
                new_w += leftover - extra
            elif name_gap:
                name_w += leftover
            else:
                new_w += leftover
        elif leftover:
            extra = leftover // 2
            name_w += extra
            new_w += leftover - extra
        return max(8, name_w), max(8, new_w)

    def _desired_flex(self) -> tuple[int, int]:
        if self.reconcile_mode:
            if self._table_viewport() >= 128:
                width = self._flex_width(113, 8, 2)
            else:
                width = self._flex_width(31, 4, 2)
            return width, width
        if self.date_mode:
            return self._flex_width(63, 8, 1), 19
        if self.mtime_mode:
            return self._flex_width(44, 7, 1), 19
        return self._name_new_widths()

    def _fit_table_columns(self) -> None:
        """Rebuild name columns from the pane's current width after layout."""
        if not self.is_mounted or self._rebuilding or self._syncing:
            return
        try:
            table = self.query_one(FileTable)
        except NoMatches:
            return
        if table.row_count and (
            not 0 <= table.cursor_row < min(len(self._visible), table.row_count)
            or self._visible[table.cursor_row] != self._cursor
        ):
            # Let the queued highlight update selection before rebuilding columns.
            return
        if self._column_fit_key(table) == self._fitted_columns:
            return
        name_w, new_w = self._desired_flex()
        self._fitted_columns = self._column_fit_key(table)
        if name_w == self._name_width and new_w == self._new_width:
            return
        self._fill_table()

    def _styled(
        self,
        value: str,
        width: int,
        style: str,
        span: tuple[int, int] | None = None,
    ) -> Text:
        shown = fit_middle(value, width)
        text = Text(shown, style=style)
        if span is not None:
            mapped = kept_span(value, width, span[0], span[1])
            if mapped is not None:
                text.stylize("reverse", mapped[0], mapped[1])
        return text

    def _match_query(self) -> str:
        if self._find_open:
            return self._draft
        if self._search_active:
            return self._search_query
        return ""

    def _name_spans(
        self, current: str, new: str
    ) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
        query = self._match_query()
        if not query:
            return None, None
        return match_span(current, query), match_span(new, query)

    def _hit_indexes(self, query: str | None = None) -> list[int]:
        needle = self._search_query if query is None else query
        resolved = (
            [row.new_name or path.name for path, row in zip(self.files, self._reconcile_rows)]
            if self.reconcile_mode and not self._reconcile_loading
            else self._name_plan()[1]
        )
        names = [(self.files[index].name, resolved[index]) for index in self._visible]
        return [self._visible[row] for row in query_hits(names, needle)]

    def _column_keys(self) -> tuple[str, ...]:
        if self.reconcile_mode:
            return ("mark", "name", "new", "zone", "status", "date", "source", "fields")
        if self.date_mode:
            return ("mark", "fit", "flag", "miss", "file", "cur", "new", "status")
        if self.mtime_mode:
            return ("mark", "fit", "flag", "miss", "name", "mtime", "status")
        return ("mark", "fit", "flag", "miss", "name", "new", "status")

    def _current_rows(self) -> list[tuple[object, ...]]:
        if self.reconcile_mode:
            return self._reconcile_table_rows()
        if self.date_mode:
            return self._date_rows()
        if self.mtime_mode:
            return self._mtime_rows()
        return self._rename_rows()

    def _begin_rebuild(self) -> None:
        """Ignore table highlights until the rebuild's cursor events have run."""
        self._rebuild_depth += 1
        self._rebuilding = True

    def _end_rebuild(self) -> None:
        self._rebuild_depth -= 1
        if self._rebuild_depth <= 0:
            self._rebuild_depth = 0
            self._rebuilding = False
            try:
                table = self.query_one(FileTable)
            except NoMatches:
                return
            if (
                0 <= table.cursor_row < min(len(self._visible), table.row_count)
                and self._visible[table.cursor_row] != self._cursor
            ):
                key = table.ordered_rows[table.cursor_row].key
                self.on_data_table_row_highlighted(
                    DataTable.RowHighlighted(table, table.cursor_row, key)
                )

    def _restore_table_scroll(self, x: float, y: float, gen: int, cursor_moved: bool) -> None:
        if gen != self._scroll_restore_gen:
            return
        try:
            table = self.query_one(FileTable)
        except NoMatches:
            return
        table.scroll_to(x, y, animate=False, immediate=True)
        if cursor_moved and table.row_count:
            table.move_cursor()

    def _fill_table(self) -> None:
        table = self.query_one(FileTable)
        scroll_x = table.scroll_x
        scroll_y = table.scroll_y
        previous_row = table.cursor_row
        self._scroll_restore_gen += 1
        gen = self._scroll_restore_gen
        self._begin_rebuild()
        table.clear(columns=True)
        if self.reconcile_mode:
            self._add_reconcile_columns(table)
        elif self.date_mode:
            self._add_date_columns(table)
        elif self.mtime_mode:
            self._add_mtime_columns(table)
        else:
            self._add_rename_columns(table)
        rows = self._current_rows()
        for index in self._visible:
            table.add_row(*rows[index], key=str(index))
        if table.row_count:
            table.move_cursor(row=self._visible.index(self._cursor), scroll=False)
        else:
            self._cursor = 0
        # Skip a no-op restore of (0, 0). A deferred one can wipe a later scroll.
        if scroll_x or scroll_y:
            table.scroll_to(scroll_x, scroll_y, animate=False)
            # After the cursor watcher scrolls the row into view.
            table.call_after_refresh(
                self._restore_table_scroll,
                scroll_x,
                scroll_y,
                gen,
                table.cursor_row != previous_row,
            )
        self.call_after_refresh(self._end_rebuild)

    def _paint_rows(self, indexes: Iterable[int]) -> None:
        """Update selection or lock cells without clearing the table."""
        if not self.is_mounted:
            return
        with self._name_plan_scope():
            previous_visible = self._visible[:]
            self._recompute_changing()
            self._recompute_visible()
            if self._visible != previous_visible:
                self.visual = False
                self.anchor = None
                self.refresh_view()
                return
            wanted = (
                self._visible
                if self.reconcile_mode
                else sorted({index for index in indexes if 0 <= index < len(self.files)})
            )
            try:
                table = self.query_one(FileTable)
            except NoMatches:
                return
            if wanted and table.row_count == len(self._visible):
                rows = self._current_rows()
                columns = self._column_keys()
                for index in wanted:
                    if index not in self._visible:
                        continue
                    for column, value in zip(columns, rows[index], strict=True):
                        table.update_cell(str(index), column, value, update_width=False)
            elif wanted:
                self.refresh_view()
                return
            self._refresh_side_panels()

    def _add_rename_columns(self, table: FileTable) -> None:
        name_w, new_w = self._name_new_widths()
        table.add_column("Sel", key="mark", width=3)
        table.add_column("Fit", key="fit", width=3)
        table.add_column("Flag", key="flag", width=4)
        table.add_column("Miss", key="miss", width=4)
        table.add_column("Name", key="name", width=name_w)
        table.add_column("New", key="new", width=new_w)
        table.add_column("State", key="status", width=11)
        self._name_width = name_w
        self._new_width = new_w
        self._remember_column_fit()

    def _add_date_columns(self, table: FileTable) -> None:
        width = self._flex_width(fixed_content=63, column_count=8, flex_count=1)
        table.add_column("Sel", key="mark", width=3)
        table.add_column("Fit", key="fit", width=3)
        table.add_column("Flag", key="flag", width=4)
        table.add_column("Miss", key="miss", width=4)
        table.add_column("File", key="file", width=width)
        table.add_column("Current", key="cur", width=19)
        table.add_column("New", key="new", width=19)
        table.add_column("State", key="status", width=11)
        self._name_width = width
        self._new_width = 19
        self._remember_column_fit()

    def _add_mtime_columns(self, table: FileTable) -> None:
        width = self._flex_width(fixed_content=44, column_count=7, flex_count=1)
        table.add_column("Sel", key="mark", width=3)
        table.add_column("Fit", key="fit", width=3)
        table.add_column("Flag", key="flag", width=4)
        table.add_column("Miss", key="miss", width=4)
        table.add_column("Name", key="name", width=width)
        table.add_column("New mtime", key="mtime", width=19)
        table.add_column("State", key="status", width=11)
        self._name_width = width
        self._new_width = 19
        self._remember_column_fit()

    def _mark(self, index: int) -> str:
        return "*" if index in self.selected else ""

    def _rename_rows(self) -> list[tuple[str, Text, Text, Text, Text, Text, str]]:
        rows: list[tuple[str, Text, Text, Text, Text, Text, str]] = []
        name_w = self._name_width
        new_w = self._new_width
        names = self._name_plan()
        resolved = names[1]
        for index, path in enumerate(self.files):
            new_name = resolved[index]
            name_span, new_span = self._name_spans(path.name, new_name)
            changing = index in self._changing
            if index in self.locked:
                new_style = "bold green"
            elif index in self.manual:
                new_style = "bold yellow"
            elif changing:
                new_style = "yellow"
            else:
                new_style = "dim"
            name_style = "" if changing else "dim"
            source, flag, missing = self._mark_cells(index, path, names)
            rows.append(
                (
                    self._mark(index),
                    source,
                    flag,
                    missing,
                    self._styled(path.name, name_w, name_style, name_span),
                    self._styled(new_name, new_w, new_style, new_span),
                    self._short_status(self._rename_status(index, new_name)),
                )
            )
        return rows

    def _rename_status(self, index: int, new_name: str) -> str:
        facts = self.facts_for(self.files[index])
        if index in self.locked:
            return "LOCKED"
        if index in self.manual:
            return "MANUAL"
        if index in self.selected:
            return "SELECTED"
        if facts.json_error:
            return "JSON ERR"
        if new_name != self.files[index].name:
            return "MODIFIED"
        return "UNCHANGED"

    def _date_rows(self) -> list[tuple[str, Text, Text, Text, Text, str, Text, str]]:
        plan = self.cached_date_plan()
        by_path = {item.path: item for item in plan.todo + plan.same}
        zone = self.plan_zone()
        rows: list[tuple[str, Text, Text, Text, Text, str, Text, str]] = []
        resolved = self._name_plan()[1]
        for index, path in enumerate(self.files):
            item = by_path.get(path)
            current = self._clock(path, zone)
            if item is None:
                parsed, _precision = parse_filename_datetime(path.name)
                new_str = "---" if parsed is None else "Error"
                status = "NO DATE" if parsed is None else "ERR"
                new_cell = self._styled(new_str, self._new_width, "dim")
            else:
                # `changing` flag is passed as a keyword argument to keep the
                # line under the 100‑char limit and improve readability.
                new_cell = _format_date_diff(
                    item.cur, item.target, zone, changing=item in plan.todo
                )
                status = "UPDATE" if item in plan.todo else "UNCHANGED"
            if index in self.selected:
                status = "SELECTED"
            file_style = "" if index in self._changing else "dim"
            name_span, _new_span = self._name_spans(path.name, resolved[index])
            source, flag, missing = self._mark_cells(index, path)
            rows.append(
                (
                    self._mark(index),
                    source,
                    flag,
                    missing,
                    self._styled(path.name, self._name_width, file_style, name_span),
                    current,
                    new_cell,
                    self._short_status(status),
                )
            )
        return rows

    def _mtime_rows(self) -> list[tuple[str, Text, Text, Text, Text, str, str]]:
        local = _local_zone()
        rows: list[tuple[str, Text, Text, Text, Text, str, str]] = []
        resolved = self._name_plan()[1]
        for index, path in enumerate(self.files):
            label, _moment = mtime_source(self.facts_for(path), self.rules, local)
            status = "SELECTED" if index in self.selected else "UNCHANGED"
            name_style = "" if index in self._changing else "dim"
            name_span, _new_span = self._name_spans(path.name, resolved[index])
            source, flag, missing = self._mark_cells(index, path)
            rows.append(
                (
                    self._mark(index),
                    source,
                    flag,
                    missing,
                    self._styled(path.name, self._name_width, name_style, name_span),
                    label,
                    self._short_status(status),
                )
            )
        return rows

    def _clock(self, path: Path, zone: tzinfo | None) -> str:
        try:
            stamp = path.stat().st_mtime
        except OSError:
            return "Error"
        return _format_stamp(stamp, zone)

    def _update_detail(self) -> None:
        if not self.is_mounted:
            return
        hint = (
            "C Choose date · I Edit highlighted file · Enter Review batch"
            if self.reconcile_mode and not self._reconcile_loading
            else ""
            if self.reconcile_mode
            else self._earliest_hint()
        )
        self.query_one("#earliest-hint", Static).update(hint)
        reviewed_button = self.query_one("#view-reviewed", Button)
        reviewed_button.disabled = not self._visible
        path = self.files[self._cursor] if self._visible else None
        reviewed_button.label = (
            "Reopen review" if path and self._is_completed(path) else "Mark reviewed"
        )
        try:
            self.query_one("#detail-body", Static).update(self._detail_text())
        except NoMatches:
            return
        self._schedule_preview()

    def _earliest_hint(self) -> str:
        if not self._visible:
            return "No date available"
        facts = self.facts_for(self.files[self._cursor])
        candidate = earliest_date(facts)
        if candidate is None:
            return "Earliest for this file · No date available"
        moment = candidate.instant.astimezone(self.target_zone())
        source = earliest_source(candidate)
        hint = f"Earliest for this file · {moment:%Y-%m-%d %H:%M} · {source}"
        chosen = []
        if self.rules.add_origtime and facts.origtime:
            chosen.append(facts.origtime)
        if self.rules.add_modtime and facts.modtime:
            chosen.append(facts.modtime)
        if self.rules.add_datetime:
            _label, today = mtime_source(
                facts,
                RenameRules(add_datetime=True, datetime_stamp=self.rules.datetime_stamp),
                _local_zone(),
            )
            if today is not None:
                chosen.append(today)
        if any(date > candidate.instant for date in chosen):
            hint += f". {source} is earlier. Choose ‘Use earliest date’."
        return hint

    def _detail_text(self) -> Text:
        text = Text()
        if not self._visible:
            if self.files:
                return Text(
                    "No files match these filters. Reset Filter and sort to show all files.\n"
                )
            text.append("No files in this folder.\n")
            text.append("Press r after you add some.\n", style="dim")
            return text
        path = self.files[self._cursor]
        if self.reconcile_mode:
            row = self._reconcile_rows[self._cursor]
            status_style = "yellow" if row.status == "Needs review" else "bold"
            result = Text.assemble((row.status, status_style), "\n")
            if row.hint:
                result.append(row.hint + "\n", style=status_style)
            result.append_text(format_reconcile_detail(row))
            if row.moment and self._display_zone:
                displayed = row.moment.astimezone(resolve_tz(self._display_zone))
                result.append(
                    f"\nDisplay only  {displayed:%Y-%m-%d %H:%M:%S} {format_offset(displayed)}"
                )
            if not self._reconcile_loading:
                result.append("\n\nC Choose date · Z Photo timezone · J Next review", style="dim")
            return result
        facts = self.facts_for(path)
        new_name = self.preview_for(self._cursor)
        text.append(path.name + "\n", style="bold")
        text.append(f"Before: {path.name}\n")
        text.append(f"After:  {new_name}\n", style="bold")
        if self._cursor in self.locked:
            text.append("locked\n", style="green")
        elif self._cursor in self.manual:
            text.append("manual edit\n", style="yellow")
        for tag, piece in name_diff_ops(path.name, new_name):
            style = {"equal": "", "delete": "red strike", "insert": "green"}[tag]
            text.append(piece, style=style)
        text.append("\n\n")
        text.append(self._mark_sentence() + "\n")
        if facts.json_error:
            text.append("JSON sidecar could not be read.\n", style="red")
        if facts.sidecar is not None:
            text.append(f"sidecar  {facts.sidecar.name}\n")
        text.append("Date sources · file times are not confirmed capture dates\n", style="bold")
        if facts.candidates:
            for candidate in facts.candidates:
                text.append(f"  {candidate.label}\n    {candidate.text}\n")
        else:
            text.append("  none\n", style="dim")
        if self.date_mode:
            plan = self.cached_date_plan()
            by_path = {item.path: item for item in plan.todo + plan.same}
            item = by_path.get(path)
            if item is not None:
                text.append("\nFilename Date Target\n", style="bold")
                zone = self.plan_zone()
                target_str = _format_stamp(item.target, zone)
                text.append(f"  target  {target_str}\n")
                summary = _format_diff_summary(item.cur, item.target, item.prec, item.nudged)
                text.append(f"  diff    {summary}\n")
        text.append("\nWinner\n", style="bold")
        source_name = SOURCE_NAME.get(facts.winner_source, "none")
        text.append(f"  original  {facts.origtime_text or 'none'}\n")
        text.append(f"  modified  {facts.modtime_text or 'none'}\n")
        text.append(f"  source  {source_name}\n")
        self._append_deltas(text, facts, path)
        neighbor = self._neighbor_at(self._cursor)
        if neighbor == "Y":
            text.append("This year is outside 1990 through next year.\n", style="red")
        elif neighbor == "G":
            text.append("This date sits far from the files on either side.\n", style="yellow")
        if looks_like_timezone(facts):
            text.append("Looks like a timezone offset.\n", style="bold yellow")
        zone_name = self.rules.source_tz or "Local"
        offset = format_offset(datetime.now(self.target_zone()))
        text.append(f"\nZone  {zone_name} ({offset})\n")
        if facts.geodata:
            text.append(f"Geodata  {facts.geodata}\n")
            if facts.geodata_raw:
                text.append(
                    f"  {facts.geodata_raw['latitude']}, {facts.geodata_raw['longitude']}\n"
                )
        else:
            text.append("Geodata  none\n", style="dim")
        if show_not_oldest_warning(facts, self.rules):
            text.append("\n! Chosen time is not the oldest\n", style="bold yellow")
        text.append(
            "\nTable codes: Fit = ok, rn, or dup for names; ok, upd, or err for filename dates; "
            "ok or upd for file times. Flag = warning. Miss = missing metadata.\n",
            style="dim",
        )
        return text

    def _append_deltas(self, text: Text, facts: FileFacts, path: Path) -> None:
        text.append("\nDeltas\n", style="bold")
        wrote = False
        for candidate in facts.candidates:
            if candidate.label == "Geodata":
                continue
            delta = delta_text(facts.winner_instant, candidate)
            suffix = f"  {delta}" if delta else ""
            text.append(f"  {candidate.label}\n    {candidate.text}{suffix}\n")
            wrote = True
        if not wrote:
            text.append("  none\n", style="dim")
        marks = missing_marks(
            is_image=path.suffix.lower() in IMAGE_EXTENSIONS,
            has_exif=facts.has_exif,
            has_offset=facts.has_offset,
            has_gps=facts.has_gps,
            has_sidecar_geo=bool(facts.geodata_raw),
            json_mode=self.rules.use_json_data,
            sidecar_found=facts.sidecar is not None,
            json_error=facts.json_error,
        )
        if marks:
            words = [MISSING_NAME[char] for char in marks if char in MISSING_NAME]
            text.append("Missing  " + ", ".join(words) + "\n")

    def _update_status(self) -> None:
        widget = self.query_one("#status", Static)
        if self._reconcile_loading and not self._loading:
            widget.update(Text(f"{self._reconcile_progress} · Esc Cancel"))
            return
        if self._message:
            widget.update(Text(self._message))
            return
        if self._leader:
            widget.update("g then g: first file")
            return
        if not self._visible:
            widget.update("")
            return
        path = self.files[self._cursor]
        new_name = self.preview_for(self._cursor)
        query = self._match_query()
        if query:
            matched = highlighted_name(path.name, new_name, query)
            if matched is not None:
                widget.update(matched)
                return
        if new_name == path.name:
            widget.update(Text.assemble(path.name, (" (unchanged)", "dim")))
            return
        text = Text()
        for tag, piece in name_diff_ops(path.name, new_name):
            style = {"equal": "", "delete": "red strike", "insert": "bold green"}[tag]
            text.append(piece, style=style)
        widget.update(text)

    def _update_batch_bar(self) -> None:
        visible = {self.files[index] for index in self._visible}
        hint = "Previews alone do not queue renames."
        if self.reconcile_mode:
            targets = {self.files[index] for index in self._changing & self._reconcile_scope}
            summary = f"Apply earliest dates: {len(targets)} files"
            hint = f"{self._reconcile_issue_count()} need review · Space marks · Enter reviews"
        elif self.date_mode:
            paths = (
                [self.files[index] for index in sorted(self.selected) if index < len(self.files)]
                if self.selected
                else list(self.files)
            )
            plan = plan_filename_dates(paths, self.plan_zone())
            targets = {item.path for item in plan.todo}
            summary = f"Apply filename dates: {len(targets)} files"
            if self.scan_pending or self.scan_suffix or self.manual or self.locked:
                hint = "Name/photo-review work waits for rename mode."
        elif self.mtime_mode:
            targets = {
                self.files[index]
                for index in self.selected
                if index < len(self.files)
                and mtime_source(self.facts_for(self.files[index]), self.rules, _local_zone())[1]
                is not None
            }
            summary = f"Apply file times: {len(targets)} files"
            if self.scan_pending or self.scan_suffix or self.manual or self.locked:
                hint = "Name/photo-review work waits for rename mode."
        else:
            pairs = [(src, name) for src, name in self._rename_pairs() if src.name != name]
            pending = list(self.scan_pending.values())
            targets = {src for src, _name in pairs} | {item.path for item in pending}
            metadata = sum(
                1
                for item in pending
                if (
                    item.moment is not None
                    and (item.overwrite or not self.facts_for(item.path).has_exif)
                )
                or (item.description and item.path.suffix.lower() in IMAGE_EXTENSIONS)
            )
            notes = sum(1 for path in targets if str(path) in self.scan_sessions)
            summary = f"Apply: {len(pairs)} renames · {metadata} metadata · {notes} notes"
        hidden = len(targets - visible)
        selected_hidden = len(self.selected.difference(self._visible))
        summary += (
            f"\nHidden targets: {hidden} · Selection: {len(self.selected)} "
            f"({selected_hidden} hidden)"
            f"\n{hint}"
        )
        self.query_one("#pending-summary", Static).update(summary)
        label = (
            "Apply earliest dates"
            if self.reconcile_mode
            else "Apply filename dates"
            if self.date_mode
            else "Apply file times"
            if self.mtime_mode
            else "Apply names / notes"
        )
        self.query_one("#act-apply-visible", Button).disabled = (
            not self._visible or self._loading or self._reconcile_loading
        )
        apply = self.query_one("#act-apply", Button)
        apply.label = f"Enter {label}"
        apply.disabled = self._reconcile_loading
        undo = self.query_one("#act-undo", Button)
        last = self.journal.batches[-1] if self.journal.batches else None
        undo.label = f"u Undo {BATCH_LABEL.get(last.kind, last.kind)}" if last else "u Undo"
        undo.disabled = last is None
        undo.tooltip = self._undo_coverage(last)
        self.query_one("#act-result", Button).disabled = not self._last_result

    def _undo_coverage(self, batch: Batch | None) -> str:
        if batch is None or not batch.ops:
            return "No undo entry was created for this action."
        lines = [f"Session undo: {BATCH_LABEL.get(batch.kind, batch.kind)}. Available until quit."]
        lines.extend(batch.notes)
        for op in batch.ops:
            if isinstance(op, MetaOp) and op.copy_failed:
                lines.append(
                    f"{op.path.name}: metadata backup failed; only file times can be restored."
                )
        lines.append(
            "Undo restores recorded rename steps, file times and available metadata backups."
        )
        return "\n".join(lines)

    def _record_result(self, message: str, details: list[str], batch: Batch | None = None) -> None:
        self._last_result = message + "\n\n" + "\n".join(details)
        self._last_result += "\n\n" + self._undo_coverage(batch)
        if batch is not None and not batch.ops:
            self._last_result += "\n" + "\n".join(batch.notes)
        self.set_status(message + " Open Last result for details and undo coverage.")

    def action_last_result(self) -> None:
        if self._last_result:
            self.push_screen(ResultScreen(self._last_result))
        else:
            self.set_status("No batch result in this session yet.")
            self._update_status()

    def _update_subtitle(self) -> None:
        if self.visual:
            mode = "RANGE SELECT"
        elif self.reconcile_mode:
            mode = "EARLIEST DATE"
        elif self.date_mode:
            mode = "FILENAME DATE"
        elif self.mtime_mode:
            mode = "SET MTIME"
        else:
            mode = "RENAME"
        if self._find_open:
            mode = "FIND · Enter keeps match · Esc returns"
        total = len(self.files)
        pos = self._visible.index(self._cursor) + 1 if self._visible else 0
        place = "Prefix" if self.rules.use_prefix else "Suffix"
        zone = self.rules.source_tz or "Local"
        extra = []
        if self.selected:
            extra.append(f"Sel:{len(self.selected)}")
        if self.locked:
            extra.append(f"Lock:{len(self.locked)}")
        if self.manual:
            extra.append(f"Man:{len(self.manual)}")
        hidden_selected = len(self.selected.difference(self._visible))
        if hidden_selected:
            extra.append(f"Hidden selected:{hidden_selected}")
        tail = ("  " + " ".join(extra)) if extra else ""
        changing = len(self._changing)
        count = f"{changing} of {total} previews differ"
        warnings = sum(
            1
            for index, file_path in enumerate(self.files)
            if is_warning(self.facts_for(file_path), self._neighbor_at(index))
        )
        warning = f"  W:{warnings}" if warnings else ""
        found = ""
        if self._find_open or self._search_active:
            needle = self._draft if self._find_open else self._search_query
            hits = self._hit_indexes(needle)
            found = "  " + find_label(
                self._visible.index(self._cursor) if self._visible else -1,
                [self._visible.index(index) for index in hits],
            )
        self.sub_title = (
            f"{mode}  {pos}/{len(self._visible)} shown/{total} total  {place}  {zone}  "
            f"{count}{warning}{found}{tail}"
        )
        view = self.table_view
        filters = [label for key, label in FILTERS if key in view.filters]
        if view.extension:
            filters.append(view.extension)
        label = ", ".join(filters) if filters else "All files"
        order = next(label for label, key in SORTS if key == view.sort)
        direction = "descending" if view.descending else "ascending"
        hidden = f"; {hidden_selected} hidden selected" if hidden_selected else ""
        hidden_count = total - len(self._visible)
        summary = f"{len(self._visible)}/{total} shown · {hidden_count} hidden{hidden}"
        summary += f" | {label} | {order}, {direction}"
        self.query_one("#view-all", Button).disabled = not (view.filters or view.extension)
        button = self.query_one("#view-open", Button)
        button.label = f"Filter and sort: {summary}"
        button.tooltip = summary
        self._update_batch_bar()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if self._rebuilding or not self.is_mounted or not event.data_table.is_attached:
            return
        if not 0 <= event.cursor_row < min(len(self._visible), event.data_table.row_count):
            return
        table = event.data_table
        if event.cursor_row != table.cursor_row:
            return
        if event.row_key != table.ordered_rows[table.cursor_row].key:
            return
        row = self._visible[event.cursor_row]
        if self._search_nav:
            if row != self._cursor:
                try:
                    table = self.query_one(FileTable)
                except NoMatches:
                    return
                if table.row_count:
                    table.move_cursor(row=self._visible.index(self._cursor))
                return
            self._search_nav = False
            self._refresh_side_panels()
            return
        if self.visual and self.anchor is not None and row != self._cursor:
            old = self._cursor
            anchor = self._visible.index(self.anchor)
            old_pos = self._visible.index(old)
            new_pos = self._visible.index(row)
            old_block = set(self._visible[min(anchor, old_pos) : max(anchor, old_pos) + 1])
            new_block = set(self._visible[min(anchor, new_pos) : max(anchor, new_pos) + 1])
            self.selected.update(new_block - old_block)
            self.selected.difference_update(old_block - new_block)
            self._cursor = row
            self._paint_rows(old_block.symmetric_difference(new_block))
            return
        self._cursor = row
        self._refresh_side_panels()

    def _refresh_side_panels(self) -> None:
        if not self.is_mounted:
            return
        with self._name_plan_scope():
            self._sync_options()
            self._update_detail()
            self._update_timeline()
            self._update_status()
            self._update_subtitle()
            self.call_after_refresh(self._fit_table_columns)

    def _move_to(self, row: int) -> None:
        if row not in self._visible:
            return
        table = self.query_one(FileTable)
        self._cursor = row
        # An explicit navigation supersedes deferred scrolls from a table rebuild.
        self._scroll_restore_gen += 1
        if table.row_count:
            table.move_cursor(row=self._visible.index(row))

    def _targets(self) -> list[int]:
        if self.selected:
            return sorted(index for index in self.selected if index < len(self.files))
        if self._visible and self._cursor < len(self.files):
            return [self._cursor]
        return []

    def _hidden_scope(self, paths: Iterable[Path]) -> str:
        visible = {self.files[index] for index in self._visible}
        hidden = sorted({path.name for path in paths if path not in visible})
        if not hidden:
            return ""
        return "\nIncludes hidden files (" + str(len(hidden)) + "): " + ", ".join(hidden) + "\n"

    def _ask(self, question: str, on_yes: Callable[[], None]) -> None:
        def done(yes: bool | None) -> None:
            if yes:
                on_yes()
            else:
                self.set_status("Cancelled.")
                self._update_status()

        self.push_screen(ConfirmScreen(question), done)

    def _cancel_modes_on_escape(self) -> bool:
        if self.visual:
            self.visual = False
            self.anchor = None
            self.set_status("Visual select off")
            return True
        if self.reconcile_mode:
            self.reconcile_mode = False
            self.set_status("Earliest date mode off")
            return True
        if self.date_mode:
            self.date_mode = False
            self.set_status("Filename date mode off")
            return True
        if self.mtime_mode:
            self.mtime_mode = False
            self.set_status("Set mtime mode off")
            return True
        return False

    def action_escape(self) -> None:
        if self._loading:
            self.action_cancel_folder_load()
            return
        if self._reconcile_loading:
            self._leave_reconcile_load("Earliest-date preview cancelled.")
            return
        if self._find_open:
            self._close_find(restore=True)
            return
        if self._zoom:
            self._set_zoom(None)
            self.query_one(FileTable).focus()
            return
        if self.visual:
            self.visual = False
            self.anchor = None
            self.set_status("Visual select off")
            self._paint_rows([])
            return
        if self._cancel_modes_on_escape():
            self.refresh_view()

    def _set_zoom(self, which: str | None, *, persist: bool = True) -> None:
        self._zoom = which
        for name in ("files", "detail", "options", "preview"):
            self.screen.set_class(which == name, f"-zoom-{name}")
        if persist:
            self._save_view()
        self.call_after_refresh(self._fit_table_columns)

    def _save_view(self) -> None:
        save_view(ViewState(preview=self.preview_on, zoom=self._zoom))

    def _zoom_to(self, which: str, target_id: str) -> None:
        self._begin()
        self._set_zoom(None if self._zoom == which else which)
        if self._zoom is None:
            self.query_one(FileTable).focus()
        else:
            self.query_one(f"#{target_id}").focus()

    def action_focus_files(self) -> None:
        self._zoom_to("files", "files")

    def action_focus_detail(self) -> None:
        self._zoom_to("detail", "detail")

    def action_focus_rules(self) -> None:
        self._zoom_to("options", "options")

    def action_focus_preview(self) -> None:
        self._zoom_to("preview", "preview-slot")

    def action_help(self) -> None:
        self._begin()

        def done(run: str | None) -> None:
            if not run:
                return
            spec = next(item for item in COMMAND_SPECS if item.run == run)
            _invoke(self, spec)

        self.push_screen(CommandScreen(self._command_context()), done)

    def _command_context(self) -> CommandContext:
        return CommandContext(
            file_count=len(self.files),
            selected=len(self.selected),
            locked=len(self.locked),
            undo_count=len(self.journal.batches),
            date_mode=self.date_mode,
            mtime_mode=self.mtime_mode,
            reconcile_mode=self.reconcile_mode,
            reconcile_loading=self._reconcile_loading,
        )

    def action_cursor_down(self) -> None:
        self._begin()
        table = self.query_one(FileTable)
        if table.row_count:
            table.action_cursor_down()

    def action_cursor_up(self) -> None:
        self._begin()
        table = self.query_one(FileTable)
        if table.row_count:
            table.action_cursor_up()

    def action_page_down(self) -> None:
        self._begin()
        table = self.query_one(FileTable)
        if table.row_count:
            table.action_page_down()

    def action_page_up(self) -> None:
        self._begin()
        table = self.query_one(FileTable)
        if table.row_count:
            table.action_page_up()

    def action_leader_g(self) -> None:
        if self._leader:
            self._leader = False
            if self._visible:
                self._move_to(self._visible[0])
            self.set_status("")
            self._update_status()
        else:
            self._leader = True
            self.set_status("g then g: first file")
            self._update_status()

    def action_goto_top(self) -> None:
        self._begin()
        if self._visible:
            self._move_to(self._visible[0])

    def action_goto_end(self) -> None:
        self._begin()
        if self._visible:
            self._move_to(self._visible[-1])

    def action_next_change(self) -> None:
        if self._search_active:
            self._jump_hits(
                self._hit_indexes(),
                1,
                "No matches.",
                "No other match.",
                from_search=True,
            )
            return
        hits = [index for index in range(len(self.files)) if index in self._changing]
        self._jump_hits(hits, 1, "No files will change.", "No other file will change.")

    def action_prev_change(self) -> None:
        if self._search_active:
            self._jump_hits(
                self._hit_indexes(),
                -1,
                "No matches.",
                "No other match.",
                from_search=True,
            )
            return
        hits = [index for index in range(len(self.files)) if index in self._changing]
        self._jump_hits(hits, -1, "No files will change.", "No other file will change.")

    def action_next_changed(self) -> None:
        hits = [index for index in range(len(self.files)) if index in self._changing]
        self._jump_hits(hits, 1, "No files will change.", "No other file will change.")

    def action_prev_changed(self) -> None:
        hits = [index for index in range(len(self.files)) if index in self._changing]
        self._jump_hits(hits, -1, "No files will change.", "No other file will change.")

    def action_search_again(self) -> None:
        if not self._search_active:
            self.set_status("No search.")
            self._update_status()
            return
        self.action_next_change()

    def action_find(self) -> None:
        if self._find_open or len(self.screen_stack) > 1:
            return
        self._open_find()

    def action_preview(self) -> None:
        self._begin()
        self._set_preview(not self.preview_on)

    def _set_preview(self, value: bool) -> None:
        self.preview_on = value
        self.query_one("#preview-slot").set_class(not self.preview_on, "-off")
        self._preview_gen += 1
        if self.preview_on:
            self._schedule_preview()
            self.set_status("Preview on")
        else:
            self.set_status("Preview off")
        self._sync_options()
        self._update_status()
        self._save_view()

    def action_reset_view(self) -> None:
        self._begin()
        clear_view()
        self.preview_on = True
        self.query_one("#preview-slot").set_class(False, "-off")
        self._set_zoom(None, persist=False)
        self._preview_gen += 1
        self._schedule_preview()
        self.set_status("Preview and zoom reset. Filters and staged work kept.")
        self._sync_options()
        self._update_status()
        self.query_one(FileTable).focus()

    def _open_find(self) -> None:
        self._begin()
        self._find_open = True
        self._find_origin = self._cursor
        box = self.query_one("#find", Input)
        prefill = self._search_query if self._search_active else ""
        box.add_class("-open")
        box.value = prefill
        self._apply_query(prefill)
        box.focus()

    def _close_find(self, *, restore: bool) -> None:
        self._find_open = False
        self._leader = False
        self._message = ""
        self.query_one("#find", Input).remove_class("-open")
        if restore and self.files:
            self._search_nav = True
            self._cursor = max(0, min(self._find_origin, len(self.files) - 1))
        self.refresh_view()
        table = self.query_one(FileTable)
        if table.row_count:
            table.focus()

    def _apply_query(self, query: str) -> None:
        self._draft = query
        if not self._visible:
            self._update_subtitle()
            self._update_status()
            return
        hits = self._hit_indexes(query)
        if query and hits:
            positions = {index: row for row, index in enumerate(self._visible)}
            origin = positions.get(self._find_origin, 0)
            target = next((index for index in hits if positions[index] >= origin), hits[0])
        else:
            target = self._find_origin
        self._search_nav = True
        self._cursor = max(0, min(target, len(self.files) - 1))
        self.refresh_view()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "find" or not self._find_open:
            return
        self._apply_query(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "find" or not self._find_open:
            return
        query = event.value
        if query == "":
            self._search_active = False
            self._search_query = ""
            self._close_find(restore=False)
            return
        if not self._hit_indexes(query):
            self._close_find(restore=True)
            return
        self._search_query = query
        self._search_active = True
        self._draft = query
        self._close_find(restore=False)

    def _schedule_preview(self) -> None:
        if self._loading or not self.is_running:
            return
        timer = self._preview_timer
        if timer is not None:
            timer.stop()
        self._preview_gen += 1
        if not self._visible:
            self.query("#preview-image").remove()
            self.query_one("#preview-caption", Static).update("No file selected")
            self.query_one("#preview-fallback", Static).update("")
            return
        self._preview_timer = self.set_timer(file_preview.DEBOUNCE_SECONDS, self._kick_preview)

    def _kick_preview(self) -> None:
        self._preview_timer = None
        if self._loading or not self.is_running or not self.preview_on or not self._visible:
            return
        try:
            detail = self.query_one("#detail")
        except NoMatches:
            return
        if file_preview.pane_too_small(detail.size.width, detail.size.height):
            self._preview_gen += 1
            self._show_preview_caption("pane too small", "")
            return
        self._preview_gen += 1
        self._load_preview(str(self.files[self._cursor]), self._preview_gen)

    @work(thread=True, exclusive=True, group="preview", exit_on_error=False)
    def _load_preview(self, path_str: str, generation: int) -> None:
        path = Path(path_str)
        with self._preview_read_lock:
            if generation != self._preview_gen:
                return
            try:
                if path.suffix.lower() in file_preview.JXL_SUFFIXES:
                    result = file_preview.build_preview(
                        path, self._thumbs, cancelled=lambda: generation != self._preview_gen
                    )
                else:
                    result = file_preview.build_preview(path, self._thumbs)
            except Exception:
                result = file_preview.plain_preview(path)
        self.call_from_thread(self._apply_preview, path_str, generation, result)

    def _settle_preview_reads(self) -> None:
        """Close current preview reads and prevent stale reads from starting before writes."""
        self._preview_gen += 1
        if self._preview_timer is not None:
            self._preview_timer.stop()
            self._preview_timer = None
        # JPEG XL subprocesses observe the new generation and stop.
        # Wait for any remaining reads before a file write.
        with self._preview_read_lock:
            pass

    def _apply_preview(self, path_str: str, generation: int, result: file_preview.Preview) -> None:
        if not self._preview_current(generation, path_str):
            return
        self.run_worker(
            self._show_preview(result, generation, path_str),
            group="preview-show",
            exclusive=True,
            exit_on_error=False,
        )

    def _preview_current(self, generation: int, path_str: str) -> bool:
        if self._loading or generation != self._preview_gen or not self.preview_on:
            return False
        return bool(self._visible) and str(self.files[self._cursor]) == path_str

    def _show_preview_caption(self, caption: str, body: str) -> None:
        self.run_worker(
            self._show_preview_caption_now(caption, body),
            group="preview-show",
            exclusive=True,
            exit_on_error=False,
        )

    async def _show_preview_caption_now(self, caption: str, body: str) -> None:
        await self.query("#preview-image").remove()
        self.query_one("#preview-caption", Static).update(caption)
        fallback = self.query_one("#preview-fallback", Static)
        fallback.update(body)
        fallback.display = bool(body)

    async def _show_preview(
        self,
        result: file_preview.Preview,
        generation: int,
        path_str: str,
    ) -> None:
        if not self._preview_current(generation, path_str):
            return
        # remove() only schedules a prune. The id stays until that finishes.
        # Mounting preview-image again in the same call raises DuplicateIds,
        # which the handler was showing as "Picture unavailable" on every
        # second file.
        await self.query("#preview-image").remove()
        if not self._preview_current(generation, path_str):
            return
        self.query_one("#preview-caption", Static).update(result.caption)
        fallback = self.query_one("#preview-fallback", Static)
        if result.show_image and result.image is not None:
            widget_cls = file_preview.load_image_widget()
            if widget_cls is None:
                fallback.update(result.caption)
                fallback.display = True
                return
            try:
                image = widget_cls(
                    result.image,
                    id="preview-image",
                    on_error=self._preview_error,
                )
                # A 10-row detail pane cannot also fit a fixed 8-row image,
                # its caption, and the slot border.
                image.styles.height = min(8, max(4, self.query_one("#detail").size.height - 4))
                await self.query_one("#preview-slot").mount(image)
            except Exception:
                await self.query("#preview-image").remove()
                if self._preview_current(generation, path_str):
                    fallback.update("Picture unavailable")
                    fallback.display = True
                return
            if not self._preview_current(generation, path_str):
                await self.query("#preview-image").remove()
                return
            fallback.update("")
            fallback.display = False
            return
        fallback.update(result.body)
        fallback.display = bool(result.body)

    def _preview_error(self, error: Exception) -> Static:
        del error
        return Static("Picture unavailable")

    def action_next_warning(self) -> None:
        hits = [
            index
            for index, path in enumerate(self.files)
            if is_warning(self.facts_for(path), self._neighbor_at(index))
        ]
        self._jump_hits(hits, 1, "No warnings.", "No other warning.")

    def action_prev_warning(self) -> None:
        hits = [
            index
            for index, path in enumerate(self.files)
            if is_warning(self.facts_for(path), self._neighbor_at(index))
        ]
        self._jump_hits(hits, -1, "No warnings.", "No other warning.")

    def _jump_hits(
        self,
        hits: list[int],
        step: int,
        none_msg: str,
        only_msg: str,
        from_search: bool = False,
    ) -> None:
        self._begin()
        if not hits:
            self.set_status(none_msg)
            self._update_status()
            return
        positions = {index: row for row, index in enumerate(self._visible)}
        hit_set = set(hits)
        hits = [index for index in self._visible if index in hit_set]
        if not hits:
            self.set_status(none_msg)
            self._update_status()
            return
        current = positions.get(self._cursor, -1)
        if step > 0:
            later = [index for index in hits if positions[index] > current]
            target = later[0] if later else hits[0]
        else:
            earlier = [index for index in hits if positions[index] < current]
            target = earlier[-1] if earlier else hits[-1]
        if target == self._cursor:
            self.set_status(only_msg)
            self._update_status()
            return
        if from_search:
            self._search_nav = True
        self._move_to(target)

    def action_toggle_select(self) -> None:
        self._begin()
        if self.visual:
            self.visual = False
            self.anchor = None
            self.set_status("Visual select off")
            self._paint_rows([self._cursor])
            return
        if not self._visible:
            return
        if self._cursor in self.selected:
            self.selected.remove(self._cursor)
        else:
            self.selected.add(self._cursor)
        self._paint_rows([self._cursor])

    def action_visual(self) -> None:
        self._begin()
        self.visual = not self.visual
        if self.visual and self._visible:
            self.anchor = self._cursor
            self.selected.add(self._cursor)
            self.set_status("Visual select on")
            self._paint_rows([self._cursor])
            return
        self.anchor = None
        self.visual = False
        self.set_status("Visual select off")
        self._paint_rows([])

    def action_select_all(self) -> None:
        self._begin()
        self.selected.update(self._visible)
        self.set_status(f"Selected all {len(self._visible)} visible files")
        self._paint_rows(self.selected)

    def action_select_none(self) -> None:
        self._begin()
        previous = set(self.selected)
        self.selected.clear()
        self.visual = False
        self.anchor = None
        self.set_status("Selection cleared, including hidden files. Staged edits kept.")
        self._paint_rows(previous)

    def action_toggle(self, field: str) -> None:
        self._begin()
        self._set_rule(field, not getattr(self.rules, field))

    def _set_rule(self, field: str, value: bool) -> None:
        if value and field == "use_earliest":
            for manual in ("add_datetime", "add_modtime", "add_origtime"):
                setattr(self.rules, manual, False)
        elif value and field in {"add_datetime", "add_modtime", "add_origtime"}:
            self.rules.use_earliest = False
        setattr(self.rules, field, value)
        if field == "use_json_data":
            if not self.reconcile_mode:
                self._facts.clear()
            state = "on" if self.rules.use_json_data else "off"
            self.set_status(f"JSON data is {state}")
        if field == "add_datetime" and self.rules.add_datetime:
            self.rules.datetime_stamp = filename_clock_text(datetime.now())
        self.refresh_view()

    def _sync_options(self) -> None:
        self._syncing = True
        try:
            for _key, field, _label in OPTION_FIELDS:
                self.query_one(f"#opt-{field}", OptionToggle).set_value(
                    bool(getattr(self.rules, field))
                )
            self.query_one("#opt-date_mode", OptionToggle).set_value(self.date_mode)
            self.query_one("#opt-mtime_mode", OptionToggle).set_value(self.mtime_mode)
            self.query_one("#opt-reconcile_mode", OptionToggle).set_value(self.reconcile_mode)
            reconcile_controls = self.query_one("#reconcile-options", WrappingRow)
            reconcile_controls.display = self.reconcile_mode
            reconcile_controls.disabled = self._reconcile_loading or not self._visible
            self.query_one("#opt-preview", OptionToggle).set_value(self.preview_on)
            self.query_one("#opt-use_earliest", Button).label = (
                "E Use earliest date · ON" if self.rules.use_earliest else "E Use earliest date"
            )
            zone = self.rules.source_tz or "Local"
            self.query_one("#act-zone", Button).label = f"T {zone}"
            cleanup = [
                label for _key, field, label in OPTION_FIELDS[6:] if getattr(self.rules, field)
            ]
            self.query_one("#group-cleanup", Collapsible).title = "Filename cleanup · " + (
                ", ".join(cleanup) if cleanup else "off"
            )
            mode = (
                "earliest dates ON"
                if self.reconcile_mode
                else "dates from filenames ON"
                if self.date_mode
                else "file times ON"
                if self.mtime_mode
                else "no write mode"
            )
            self.query_one(
                "#group-metadata", Collapsible
            ).title = f"Metadata and file times · {mode}"
            self.query_one(
                "#group-staging", Collapsible
            ).title = (
                f"Staged edits and selection · {len(self.manual)} manual, {len(self.locked)} locked"
            )
            self.query_one(
                "#group-view", Collapsible
            ).title = f"View and session · preview {'ON' if self.preview_on else 'off'}"
            self._sync_optional_installs()
        except NoMatches:
            return
        finally:
            self._syncing = False

    @on(OptionToggle.Changed)
    def _option_toggled(self, event: OptionToggle.Changed) -> None:
        if self._loading or self._syncing:
            return
        box_id = event.toggle.id or ""
        if box_id == "opt-date_mode":
            if event.value == self.date_mode:
                return
            self._begin()
            self._assign_date_mode(event.value)
            return
        if box_id == "opt-reconcile_mode":
            if event.value != self.reconcile_mode:
                self.action_reconcile_dates()
                event.toggle.set_value(self.reconcile_mode)
            return
        if box_id == "opt-mtime_mode":
            if event.value == self.mtime_mode:
                return
            self._begin()
            self._assign_mtime_mode(event.value)
            return
        if box_id == "opt-preview":
            self._begin()
            if event.value != self.preview_on:
                self._set_preview(event.value)
            return
        field = box_id.removeprefix("opt-")
        if field not in TOGGLE_FIELDS.values():
            return
        if getattr(self.rules, field) == event.value:
            return
        self._begin()
        self._set_rule(field, event.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "folder-cancel":
            self.action_cancel_folder_load()
            return
        if self._loading:
            return
        if event.button.id == "opt-use_earliest":
            self.action_toggle("use_earliest")
            return
        if event.button.id in {"act-install-heif", "act-install-jxl"}:
            self.action_install_optional(event.button.id.removeprefix("act-install-"))
            return
        run = {
            "act-apply": "apply",
            "act-apply-visible": "apply_visible",
            "view-all": "show_all_files",
            "view-reviewed": "mark_reviewed",
            "act-undo": "undo",
            "act-zone": "timezone",
            "act-write-zone": "write_timezone",
            "view-open": "filter_sort",
            "act-gps": "write_geodata",
            "act-reconcile-date": "choose_reconcile_date",
            "act-reconcile-next": "next_reconcile_issue",
            "act-photo-zone": "photo_timezone",
            "act-display-zone": "display_timezone",
            "act-edit-reconcile": "edit_reconcile",
            "act-refresh": "reload_files",
            "act-reset": "reset_rules",
            "act-scan": "scan_review",
            "act-edit": "insert",
            "act-lock": "lock",
            "act-lock-selected": "lock_selected",
            "act-unlock": "unlock_all",
            "act-select-all": "select_all",
            "act-clear-selection": "select_none",
            "act-discard-name": "discard_manual_name",
            "act-reset-view": "reset_view",
            "act-result": "last_result",
        }.get(event.button.id or "")
        if run:
            getattr(self, f"action_{run}")()

    def _sync_optional_installs(self) -> None:
        """Show a package-manager button only when this distro ships the plugin."""
        offers = {item.extra: item for item in install_offers(distro_family())}
        notes: list[str] = []
        for extra, label, ready in (
            ("heif", "HEIC", file_preview.heif_ready()),
            ("jxl", "JPEG XL", file_preview.jxl_ready()),
        ):
            button = self.query_one(f"#act-install-{extra}", Button)
            offer = offers.get(extra)
            button.display = offer is not None and not ready
            if offer is not None:
                button.label = f"Install {label} with {offer.manager}"
            elif not ready:
                notes.append(f"{label} is not in this system's package manager.")
        note = self.query_one("#optional-note", Static)
        note.update(" ".join(notes))
        note.display = bool(notes)

    def action_install_optional(self, extra: str) -> None:
        self._begin()
        offer = next(
            (item for item in install_offers(distro_family()) if item.extra == extra),
            None,
        )
        if offer is None:
            return
        self._ask(
            f"Install {offer.title} with {offer.manager}?\n\n{offer.display}\n\n"
            "rn does not include this package. Restart if the preview does not update.",
            lambda: self._run_optional_install(offer),
        )

    def _run_optional_install(self, offer: InstallOffer) -> None:
        try:
            with self.suspend():
                completed = subprocess.run(offer.argv)
        except Exception as exc:
            self.set_status(f"Could not run {offer.manager}: {exc}")
            self._update_status()
            return
        file_preview.forget_optional_readers()
        self._invalidate_metadata()
        self.refresh_view()
        if completed.returncode == 0:
            self.set_status(f"{offer.title} install finished.")
        else:
            self.set_status(f"{offer.manager} exited {completed.returncode}.")
        self._update_status()

    def action_scan_review(self) -> None:
        self._begin()
        if self._find_open or not self._visible:
            return
        start = self.files[self._cursor]
        settings = load_scan_settings()
        backend = self.scan_backend or OllamaBackend(host=settings.host)
        facts = self.facts_for(start)

        def done(result: StageResult | None) -> None:
            if result is None:
                return
            self.stage_scan_review(result, refresh=True, closing=True)

        stem, ext = self._ordinary_stem_ext(self._cursor)
        key = str(start)
        self.push_screen(
            ReviewScreen(
                self.files,
                start=start,
                backend=backend,
                settings=settings,
                zone=self.target_zone(),
                has_capture=facts.has_exif,
                base_stem=stem,
                base_ext=ext,
                locked=self._cursor in self.locked,
                accepted_suffix=list(self.scan_accepted.get(key, [])),
                session=self.scan_sessions.get(key),
            ),
            done,
        )

    def stage_scan_review(
        self,
        result: StageResult,
        *,
        refresh: bool = True,
        closing: bool = False,
    ) -> None:
        key = str(result.subject)
        self.scan_suffix[key] = list(result.suffix_parts)
        if result.session is not None:
            self.scan_sessions[key] = result.session
        if closing:
            if result.pending is not None:
                self.scan_pending[key] = result.pending
            else:
                self.scan_pending.pop(key, None)
        if closing and refresh:
            self.set_status(result.message)
            self.refresh_view()

    def action_discard_manual_name(self) -> None:
        self._begin()
        if not self._visible or self._cursor not in self.manual:
            self.set_status("This file has no staged manual name to discard.")
            self._update_status()
            return
        index = self._cursor
        path = self.files[index]

        def discard() -> None:
            self.manual.pop(index, None)
            self.set_status(
                "Manual name discarded. Naming rules, locks and photo-review tags kept."
            )
            self.refresh_view()

        self._ask(
            f"Discard the staged manual name for {path.name}? "
            "Keeps naming rules, locks, selection and photo-review tags. No disk writes. y or n",
            discard,
        )

    def action_reset_rules(self) -> None:
        self._begin()
        reset_name_rules(self.rules)
        if not self.reconcile_mode:
            self._facts.clear()
        self.set_status("Naming rules reset. Manual names, locks and photo-review staging kept.")
        self.refresh_view()

    def action_lock(self) -> None:
        self._begin()
        if self.date_mode or self.mtime_mode or self._reconcile_loading:
            self.set_status("Names are not available in this view yet.")
            self._update_status()
            return
        if not self._visible:
            return
        index = self._cursor
        if index in self.locked:
            del self.locked[index]
            self.set_status("Unlocked this file")
        else:
            path = self.files[index]
            new_name = (
                self.preview_for(index)
                if self.reconcile_mode
                else self.manual.get(index)
                or preview_name(path.name, self.facts_for(path), self.rules)
            )
            if new_name != path.name:
                self.locked[index] = new_name
                self.set_status("Locked this file")
            else:
                self.set_status("No changes to lock")
        self._recompute_changing()
        self._paint_rows([index])

    def action_lock_selected(self) -> None:
        self._begin()
        if self.date_mode or self.mtime_mode or self._reconcile_loading:
            self.set_status("Names are not available in this view yet.")
            self._update_status()
            return
        if not self.selected:
            self.set_status("No files selected to lock")
            self._update_status()
            return
        locked = 0
        for index in self.selected:
            if index >= len(self.files) or index in self.locked:
                continue
            path = self.files[index]
            new_name = (
                self.preview_for(index)
                if self.reconcile_mode
                else self.manual.get(index)
                or preview_name(path.name, self.facts_for(path), self.rules)
            )
            if new_name != path.name:
                self.locked[index] = new_name
                locked += 1
        if locked:
            self.set_status(f"Locked {locked} files.")
        else:
            self.set_status("Selected files have no changes to lock.")
        self._recompute_changing()
        self._paint_rows(self.selected)

    def action_unlock_all(self) -> None:
        self._begin()
        if not self.locked:
            self.set_status("No files are locked")
            self._update_status()
            return
        count = len(self.locked)
        indexes = list(self.locked)
        self.locked.clear()
        self.set_status(f"Unlocked all {count} locked files.")
        self._recompute_changing()
        self._paint_rows(indexes)

    def action_date_mode(self) -> None:
        self._begin()
        self._assign_date_mode(not self.date_mode)

    def _assign_date_mode(self, value: bool) -> None:
        self.date_mode = value
        if self.date_mode:
            self.mtime_mode = False
            self.reconcile_mode = False
        state = "on" if self.date_mode else "off"
        self.set_status(f"Filename date mode {state}")
        self.refresh_view()

    def action_mtime_mode(self) -> None:
        self._begin()
        self._assign_mtime_mode(not self.mtime_mode)

    def _assign_mtime_mode(self, value: bool) -> None:
        self.mtime_mode = value
        if self.mtime_mode:
            self.date_mode = False
            self.reconcile_mode = False
        state = "on" if self.mtime_mode else "off"
        self.set_status(f"Set mtime mode {state}")
        self.refresh_view()

    def action_reload_files(self) -> None:
        if self._loading:
            return
        self._begin()
        self._start_folder_load(preserve_state=True)

    def action_insert(self) -> None:
        self._begin()
        if self.visual or self.date_mode or self.mtime_mode or self._reconcile_loading:
            self.set_status("Cannot edit the name in this view.")
            self._update_status()
            return
        if not self._visible:
            return
        stem, extension = split_stem(self._ordinary_name(self._cursor))

        def done(result: tuple[str, str] | None) -> None:
            if not result:
                return
            _kind, name = result
            self._save_manual(name)
            self.refresh_view()

        self.push_screen(InsertScreen(stem, extension), done)

    def _save_manual(self, name: str) -> None:
        cleaned = name.strip()
        if cleaned:
            self.manual[self._cursor] = cleaned
            self.set_status("Name staged. Use Apply to write changes.")
        elif self._cursor in self.manual:
            del self.manual[self._cursor]
            self.set_status("Manual edit cleared.")

    def action_timezone(self) -> None:
        self._begin()
        if not ZONEINFO_AVAILABLE:
            self.set_status("Timezone selection needs zoneinfo.")
            self._update_status()
            return

        def done(selected: str | None) -> None:
            if not selected:
                self.set_status("Timezone selection cancelled.")
                self._update_status()
                return
            if selected == "Local System":
                source_tz = None
                message = "Timezone override cleared (using system time)."
            else:
                try:
                    zone = resolve_tz(selected)
                except Exception:
                    self.set_status(f"Timezone '{selected}' was not found.")
                    self._update_status()
                    return
                source_tz = selected
                offset = format_offset(datetime.now(zone))
                message = f"Timezone set to {selected} ({offset})."
            self._start_folder_load(
                preserve_state=True,
                rules=replace(self.rules, source_tz=source_tz),
                success_message=message,
            )

        self.push_screen(TimezoneScreen(self.rules.source_tz), done)

    def _formatted_scan_parts(self, path: Path) -> list[str]:
        key = str(path)
        session = self.scan_sessions.get(key)
        if session is not None:
            return format_scan_selected(session.bits, self.rules)
        return format_scan_parts(self.scan_suffix.get(key, []), self.rules)

    def _remap_scan_map(
        self, store: dict[str, list[str]], path_map: dict[Path, Path]
    ) -> dict[str, list[str]]:
        moved: dict[str, list[str]] = {}
        for key, parts in store.items():
            dest = path_map.get(Path(key), Path(key))
            moved[str(dest)] = parts
        return moved

    def _remap_sessions(self, path_map: dict[Path, Path]) -> dict[str, ScanSession]:
        moved: dict[str, ScanSession] = {}
        for key, session in self.scan_sessions.items():
            dest = path_map.get(Path(key), Path(key))
            moved[str(dest)] = session
        return moved

    def _write_scan_notes(self, targets: set[Path], failed: set[Path]) -> list[str]:
        errors: list[str] = []
        for path in targets:
            session = self.scan_sessions.get(str(path))
            if session is None:
                continue
            payload = ScanNotes(
                front=path.name,
                back=session.related_name,
                pairing_reason=session.related_reason or "none",
                pairing_confirmed=session.related_name is not None,
                engine=session.engine or "manual",
                model=session.model if session.engine else "",
                raw_transcription=session.raw,
                notes="",
                dates=[item.date for item in session.bits if item.date is not None],
                bits=session.bits,
                related_reason=session.related_reason,
                name_suffix=list(
                    self.scan_accepted.get(
                        str(path), format_scan_selected(session.bits, self.rules)
                    )
                ),
            )
            try:
                save_notes(notes_path_for(path), payload)
            except OSError as exc:
                failed.add(path)
                errors.append(f"{path.name}: {exc}")
        return errors

    def _ordinary_name(self, index: int) -> str:
        path = self.files[index]
        if index in self.locked:
            return self.locked[index]
        if index in self.manual:
            return self.manual[index]
        own = os.path.splitext(path.name)[0]
        stem, ext = preview_base(
            path.name,
            self.facts_for(path),
            self.rules,
            stem=self._collision_index().base(own, skip=own),
        )
        return (stem + ext) if stem else path.name

    def _ordinary_stem_ext(self, index: int) -> tuple[str, str]:
        path = self.files[index]
        if index in self.locked:
            return os.path.splitext(self.locked[index])
        if index in self.manual:
            return os.path.splitext(self.manual[index])
        accepted = self.scan_accepted.get(str(path), [])
        own = os.path.splitext(path.name)[0]
        bare = strip_accepted_suffix(own, accepted)
        return preview_base(
            path.name,
            self.facts_for(path),
            self.rules,
            stem=self._collision_index().base(bare, skip=own),
        )

    def _rename_pairs(self) -> list[tuple[Path, str]]:
        resolved = self._name_plan()[1]
        names: dict[int, str] = {
            index: resolved[index] for index in self.locked if index < len(self.files)
        }
        for index, path in enumerate(self.files):
            if index in names:
                continue
            if (
                index not in self.selected
                and index not in self.manual
                and str(path) not in self.scan_suffix
            ):
                continue
            new_name = resolved[index]
            if new_name != path.name:
                names[index] = new_name
        pairs: list[tuple[Path, str]] = []
        for index, name in sorted(names.items()):
            if index < len(self.files):
                pairs.append((self.files[index], name))
        return pairs

    def action_apply_visible(self) -> None:
        if self._visible:
            self.action_apply(visible_only=True)

    def action_apply(self, *, visible_only: bool = False) -> None:
        if self._loading:
            return
        if self._find_open:
            return
        self._begin()
        if self.visual:
            self.visual = False
            self.anchor = None
            self.set_status("Visual select off")
            self.refresh_view(keep_position=True)
            if not self.reconcile_mode:
                return
        visible = set(self._visible) if visible_only else None
        if self.reconcile_mode:
            self._ask_reconcile_dates(visible)
            return
        if self.date_mode:
            self._ask_dates(visible)
            return
        if self.mtime_mode:
            self._ask_mtime(visible)
            return
        pairs = [(src, name) for src, name in self._rename_pairs() if src.name != name]
        pending = list(self.scan_pending.values())
        if visible is not None:
            names = self._name_plan()[1]
            pairs = [
                (self.files[index], names[index])
                for index in sorted(visible)
                if self.files[index].name != names[index]
            ]
            visible_paths = {self.files[index] for index in visible}
            pending = [item for item in pending if item.path in visible_paths]
        if not pairs and not pending:
            self.set_status("No changes to apply.")
            self._update_status()
            return
        parts = []
        if pairs:
            parts.append(f"Rename {len(pairs)} files")
        date_n = sum(1 for item in pending if item.moment is not None)
        desc_n = sum(1 for item in pending if item.description)
        skip_n = sum(
            1
            for item in pending
            if item.moment is not None and not item.overwrite and self.facts_for(item.path).has_exif
        )
        if date_n:
            extra = f", skip {skip_n} existing capture dates" if skip_n else ""
            parts.append(f"write {date_n} written calendar-day capture date(s) at noon{extra}")
        if desc_n:
            parts.append(f"write {desc_n} description(s) on JPEG/TIFF")
        question = "; ".join(parts) + "? Session undo only. y or n"
        question += self._hidden_scope([src for src, _ in pairs] + [item.path for item in pending])
        self._ask(question, lambda: self._do_apply(pairs, pending))

    def _do_rename(self, pairs: list[tuple[Path, str]]) -> None:
        self._do_apply(pairs, [])

    def _do_apply(
        self,
        pairs: list[tuple[Path, str]],
        pending: list[PendingScan],
    ) -> None:
        self._settle_preview_reads()
        ops: list[RenameOp | MetaOp] = []
        path_map: dict[Path, Path] = {}
        renamed = 0
        conflicts = 0
        errors: list[str] = []
        note_targets = {src for src, _name in pairs}
        note_targets.update(item.path for item in pending)
        for path in note_targets:
            key = str(path)
            if key in self.scan_suffix:
                self.scan_accepted[key] = self._formatted_scan_parts(path)
        note_paths = [path for path in sorted(note_targets) if str(path) in self.scan_sessions]
        notes_changed = bool(note_paths)
        failed: set[Path] = set()
        completed: set[Path] = set()
        note_errors = self._write_scan_notes(note_targets, failed)
        errors.extend(note_errors)
        details = [f"Notes write requested: {path.name}" for path in note_paths]
        if pairs:
            outcome = rename_paths(pairs)
            ops.extend(RenameOp(src, dst) for src, dst in outcome.done)
            extra = notes_renames(outcome.done)
            completed.update(src for src, _dst in outcome.done)
            failed.update(src for src, _name in pairs if src not in completed)
            if extra:
                notes_changed = True
                sidecar_out = rename_paths(extra)
                errors.extend(sidecar_out.errors)
                notes_sources = {notes_path_for(src): src for src, _dst in outcome.done}
                expected = {src: name for src, name in extra}
                moved_notes = dict(sidecar_out.done)
                failed.update(
                    notes_sources[src]
                    for src, name in expected.items()
                    if src not in moved_notes or moved_notes[src].name != name
                )
                details.extend(
                    f"Notes renamed: {src.name} → {dst.name}" for src, dst in sidecar_out.done
                )
                ops.extend(RenameOp(src, dst) for src, dst in sidecar_out.done)
                name_map = {src.name: dst.name for src, dst in outcome.done}
                for src, dst in sidecar_out.done:
                    try:
                        rewrite_pairing_names(dst, name_map)
                    except OSError as exc:
                        failed.add(notes_sources[src])
                        errors.append(f"{dst.name}: updating notes references failed: {exc}")
            path_map = {src: dst for src, dst in outcome.done}
            renamed = len(outcome.done)
            conflicts = outcome.conflicts
            errors.extend(outcome.errors)
            details.extend(f"Renamed: {src.name} → {dst.name}" for src, dst in outcome.done)
            if conflicts:
                details.append(f"{conflicts} destination collisions used numbered suffixes.")
        skipped = 0
        dates = 0
        descs = 0
        for item in pending:
            before_errors = len(errors)
            path = path_map.get(item.path, item.path)
            if not path.exists():
                failed.add(item.path)
                errors.append(f"{path.name}: missing; metadata was not written")
                continue
            facts = self.facts_for(path)
            write_date = item.moment is not None
            if write_date and not item.overwrite and facts.has_exif:
                write_date = False
                skipped += 1
                details.append(
                    f"Skipped capture date: {path.name} already has embedded capture metadata"
                )
            write_desc = bool(item.description) and path.suffix.lower() in IMAGE_EXTENSIONS
            if item.description and not write_desc:
                failed.add(item.path)
            if not write_date and not write_desc:
                continue
            try:
                op = self.journal.snapshot(path)
            except OSError as exc:
                failed.add(item.path)
                errors.append(f"{path.name}: {exc}")
                continue
            if write_date and item.moment is not None:
                if write_file_metadata_and_offset(path, item.moment, exiftool=self.exiftool):
                    dates += 1
                    details.append(f"Capture date written: {path.name}")
                else:
                    errors.append(f"{path.name}: capture metadata write failed")
            if write_desc:
                if write_image_description(path, item.description):
                    descs += 1
                    details.append(f"Description written: {path.name}")
                else:
                    errors.append(f"{path.name}: description write failed")
            if write_date and item.moment is not None:
                if not set_filesystem_times(path, item.moment, setfile=self.setfile):
                    errors.append(f"{path.name}: some filesystem times could not be written")
            ops.append(op)
            if len(errors) == before_errors:
                completed.add(item.path)
            else:
                failed.add(item.path)
        kind = "apply" if pending else "rename"
        batch = Batch(kind, ops)
        if notes_changed:
            batch.notes.append(
                "Photo-review notes contents are not restored by undo; "
                "newly created notes may remain."
            )
        self.journal.push(batch)
        for item in pending:
            self.scan_pending.pop(str(item.path), None)
        self._remember_completed(
            (path_map.get(path, path) for path in completed - failed),
            forget=note_targets | set(path_map.values()),
        )
        self.reload_files(path_map=path_map, applied_names=path_map)
        parts: list[str] = []
        if pairs:
            parts.append(f"Renamed {renamed} files.")
            if conflicts:
                parts.append(f"{conflicts} conflicts.")
        if dates:
            parts.append(f"Wrote {dates} capture date(s).")
        if skipped:
            parts.append(f"Skipped {skipped} existing capture date(s).")
        if descs:
            parts.append(f"Wrote {descs} description(s).")
        if errors:
            parts.append(f"{len(errors)} errors.")
            self.debug("; ".join(errors))
        details.extend(f"Failed: {error}" for error in errors)
        self._record_result(" ".join(parts) if parts else "Applied notes.", details, batch)
        self.refresh_view(keep_position=True)

    def _ask_mtime(self, visible: set[int] | None = None) -> None:
        scope = self.selected if visible is None else visible
        if not scope:
            self.set_status("No files selected. Press space to select.")
            self._update_status()
            return
        indexes = [index for index in sorted(scope) if index < len(self.files)]
        self._ask(
            f"Set mtime for {len(indexes)} files?"
            + self._hidden_scope(self.files[index] for index in indexes),
            lambda: self._do_mtime(indexes),
        )

    def _do_mtime(self, indexes: list[int]) -> None:
        self._settle_preview_reads()
        local = _local_zone()
        batch = Batch("mtime")
        updated = 0
        errors = 0
        details: list[str] = []
        for index in indexes:
            path = self.files[index]
            _label, moment = mtime_source(self.facts_for(path), self.rules, local)
            if moment is None:
                errors += 1
                details.append(f"Skipped: {path.name}; no eligible date source")
                continue
            try:
                op = self.journal.snapshot(path, mode="times")
            except OSError as exc:
                errors += 1
                details.append(f"Failed: {path.name}; snapshot: {exc}")
                continue
            try:
                stamp = moment.timestamp()
                os.utime(path, (stamp, stamp))
            except OSError as exc:
                errors += 1
                self.debug(f"Error setting mtime: {exc}")
                details.append(f"Failed: {path.name}; {exc}")
                continue
            batch.ops.append(op)
            updated += 1
            details.append(f"File times updated: {path.name}")
        self.journal.push(batch)
        self._invalidate_metadata()
        message = f"Updated mtime for {updated} files."
        if errors:
            message += f" {errors} failed."
        self._record_result(message, details, batch)
        self.refresh_view(keep_position=True)

    def action_reconcile_dates(self) -> None:
        if self._loading or self._find_open:
            return
        self._begin()
        self.reconcile_mode = not self.reconcile_mode
        if self.reconcile_mode:
            self._reconcile_previous_modes = self.date_mode, self.mtime_mode
            self.date_mode = self.mtime_mode = False
        state = "on" if self.reconcile_mode else "off"
        self.set_status(f"Earliest date mode {state}")
        self.refresh_view(keep_position=True)

    def _invalidate_reconcile_load(self, *, discard_cached: bool = False) -> None:
        self._reconcile_cancel.set()
        self._reconcile_generation += 1
        self._reconcile_loading = False
        self._reconcile_key = None
        self._reconcile_previous_facts.clear()
        if discard_cached:
            self._reconcile_files = []
            self._reconcile_cached_rules = None

    def _ensure_reconcile_preview(self) -> None:
        if not self.reconcile_mode:
            if self._reconcile_key is not None:
                self._invalidate_reconcile_load()
            self._reconcile_previous_modes = None
            return
        read_rules = self._reconcile_read_rules()
        key = (tuple(self.files), *read_rules)
        if self._reconcile_key == key:
            return
        self._invalidate_reconcile_load()
        self._reconcile_key = key
        self._reconcile_loading = True
        self._reconcile_progress = f"Loading earliest-date preview: 0/{len(self.files)} files"
        self._reconcile_cancel = Event()
        self._reconcile_previous_facts = {
            Path(path): facts for (path, _, _), facts in self._facts.items()
        }
        previous = (
            {file.path: file for file in self._reconcile_files}
            if self._reconcile_cached_rules == read_rules[:3]
            else {}
        )
        self._read_reconcile_preview(
            self._reconcile_generation,
            key[0],
            replace(self.rules),
            self.exiftool,
            previous,
            self._reconcile_cancel,
            self._photo_zones.copy(),
        )

    def _reconcile_read_rules(self) -> tuple[object, ...]:
        return (
            self.rules.source_tz,
            self.rules.use_json_data,
            self.exiftool,
            tuple(sorted(self._photo_zones.items())),
        )

    def _leave_reconcile_load(self, message: str) -> None:
        self._invalidate_reconcile_load()
        self.reconcile_mode = False
        if self._reconcile_previous_modes is not None:
            self.date_mode, self.mtime_mode = self._reconcile_previous_modes
        self.set_status(message)
        self.refresh_view(keep_position=True)

    @work(thread=True, group="reconcile-load", exit_on_error=False)
    def _read_reconcile_preview(
        self,
        generation: int,
        paths: tuple[Path, ...],
        rules: RenameRules,
        exiftool: str | None,
        previous: dict[Path, DateReviewFile],
        cancel: Event,
        overrides: dict[Path, str],
    ) -> None:
        try:
            zone = resolve_tz(rules.source_tz)
            files = []
            last_update = monotonic()
            for path in paths:
                if cancel.is_set():
                    return
                file = self._read_reconcile_file(path, rules, zone, exiftool, previous.get(path))
                files.append(self._with_photo_zone(file, rules.source_tz, overrides.get(path)))
                if cancel.is_set():
                    return
                now = monotonic()
                if len(files) == len(paths) or now - last_update >= 0.05:
                    self.post_message(ReconcileLoadProgress(generation, len(files), len(paths)))
                    last_update = now
        except Exception as error:
            if not cancel.is_set():
                self.post_message(ReconcileLoadFinished(generation, None, str(error)))
            return
        if not cancel.is_set():
            self.post_message(ReconcileLoadFinished(generation, files))

    def _reconcile_load_current(self, generation: int) -> bool:
        return (
            self.is_running
            and self.reconcile_mode
            and self._reconcile_loading
            and self._reconcile_generation == generation
        )

    def on_reconcile_load_progress(self, event: ReconcileLoadProgress) -> None:
        if self._reconcile_load_current(event.generation):
            self._reconcile_progress = (
                f"Loading earliest-date preview: {event.done}/{event.total} files"
            )
            self._update_status()

    def on_reconcile_load_finished(self, event: ReconcileLoadFinished) -> None:
        if not self._reconcile_load_current(event.generation):
            return
        if event.files is None:
            self._leave_reconcile_load(f"Earliest-date preview failed: {event.error}")
            return
        self._reconcile_loading = False
        self._reconcile_previous_modes = None
        self._suggested_offsets = self._nearby_offsets(event.files)
        self._reconcile_files = add_neighbor_suggestions(
            [self._flag_offset_disagreement(file) for file in event.files], self.target_zone()
        )
        self._reconcile_cached_rules = self._reconcile_read_rules()[:3]
        self._reconcile_previous_facts.clear()
        for file in event.files:
            self._facts[(str(file.path), self.rules.source_tz, self.rules.use_json_data)] = (
                file.facts
            )
        if not self._message or self._message == "Earliest date mode on":
            self.set_status("Earliest-date preview ready.")
        self.refresh_view(keep_position=True)

    @staticmethod
    def _read_reconcile_file(
        path: Path,
        rules: RenameRules,
        zone: tzinfo,
        exiftool: str | None,
        cached: DateReviewFile | None,
    ) -> DateReviewFile:
        revision = file_revision(path)
        info = None
        if revision is not None and not path.is_symlink():
            try:
                info = path.stat()
            except OSError:
                pass
        birth = None
        modified = None
        embedded = {}
        sidecar_revision = None
        facts = FileFacts()
        if info is not None:
            sidecar = takeout_sidecar(path, json_candidates(path)) if rules.use_json_data else None
            sidecar_revision = file_revision(sidecar) if sidecar is not None else None
            if (
                cached is not None
                and revision == cached.revision
                and sidecar == cached.facts.sidecar
                and sidecar_revision == cached.sidecar_revision
            ):
                return cached
            facts = inspect_file(path, rules, zone)
            birth = getattr(info, "st_birthtime", info.st_ctime if os.name == "nt" else None)
            modified = info.st_mtime
            embedded = (
                cached.embedded
                if cached is not None and cached.revision == revision
                else reconcile_metadata_fields(path, exiftool)
            )
        return DateReviewFile(
            path,
            facts,
            reconcile_dates(path.name, facts, zone),
            revision if info is not None else None,
            sidecar_revision,
            birth,
            modified,
            False,
            embedded,
        )

    @staticmethod
    def _with_photo_zone(
        file: DateReviewFile,
        default: str | None,
        override: str | None,
    ) -> DateReviewFile:
        facts = file.facts
        recorded = facts.capture_offset
        if override and override.startswith(("+", "-")):
            hours, minutes = map(int, override[1:].split(":"))
            zone = timezone(
                timedelta(minutes=(hours * 60 + minutes) * (-1 if override[0] == "-" else 1))
            )
        else:
            zone = resolve_tz(override) if override else recorded or resolve_tz(default)
        name = override or default or "Local System"
        if override:
            zone_label = f"Override {name}"
            note = f"Unzoned clocks use {name} (photo override)."
            if recorded is not None:
                note += f" Recorded capture source: {facts.capture_label}."
        elif recorded is not None:
            zone_label = f"Recorded {format_offset(facts.capture_wall.replace(tzinfo=recorded))}"
            note = f"Recorded timezone · {facts.capture_label}"
        else:
            zone_label = f"Assumed {name}"
            note = f"Unzoned clocks use {name} (folder default)."
        date_facts = facts
        if file.birth is None:
            date_facts = replace(
                facts,
                candidates=[item for item in facts.candidates if item.label != "birth"],
                earliest_fallback=(
                    None
                    if facts.earliest_fallback and facts.earliest_fallback.label == "birth"
                    else facts.earliest_fallback
                ),
            )
        dates = reconcile_dates(file.path.name, date_facts, zone, per_file_zone=True)
        issue = ""
        if any(candidate.blocked for candidate in dates.candidates):
            issue = "A local clock is ambiguous or does not exist in this timezone."
        elif not override and not default and facts.capture_wall is not None and recorded is None:
            issue = "Capture timezone is missing. Confirm the folder assumption or choose a zone."
        elif (
            not override
            and recorded is not None
            and dates.filename
            and dates.filename.precision == "second"
        ):
            delta = abs(
                (dates.filename.moment.replace(tzinfo=None) - facts.capture_wall).total_seconds()
            )
            if 900 <= delta <= 14 * 3600 and delta % 900 == 0:
                issue = "Filename and capture clocks differ by a possible timezone offset."
        return replace(
            file,
            dates=dates,
            zone=zone,
            zone_note=note,
            timezone_issue=issue,
            zone_label=zone_label,
        )

    @staticmethod
    def _nearby_offsets(files: list[DateReviewFile]) -> dict[Path, str]:
        sequences = {file.path: photo_sequence(file) for file in files}
        peers: dict[tuple[str, int], list[tuple[datetime, str]]] = {}
        for file in files:
            sequence = sequences[file.path]
            wall, offset = file.facts.capture_wall, file.facts.capture_offset
            if sequence and wall is not None and offset is not None:
                peers.setdefault(sequence, []).append(
                    (wall, format_offset(wall.replace(tzinfo=offset)))
                )
        suggestions = {}
        for file in files:
            sequence = sequences[file.path]
            wall = file.facts.capture_wall
            if not sequence or wall is None or file.facts.capture_offset is not None:
                continue
            prefix, number = sequence
            offsets = {
                offset
                for step in range(-10, 11)
                if step
                for date, offset in peers.get((prefix, number + step), ())
                if abs(date - wall) <= timedelta(hours=12)
            }
            if len(offsets) == 1:
                suggestions[file.path] = offsets.pop()
        return suggestions

    def _flag_offset_disagreement(self, file: DateReviewFile) -> DateReviewFile:
        suggested = self._suggested_offsets.get(file.path)
        if (
            suggested
            and file.zone
            and file.facts.capture_wall
            and file.path not in self._photo_zones
        ):
            assumed = format_offset(file.facts.capture_wall.replace(tzinfo=file.zone))
            if suggested != assumed and not file.timezone_issue:
                return replace(
                    file,
                    timezone_issue=(
                        f"Nearby photos use {suggested}; folder default gives {assumed}."
                    ),
                )
        return file

    def action_photo_timezone(self) -> None:
        if (
            not self.reconcile_mode
            or self._reconcile_loading
            or not self._visible
            or self._find_open
        ):
            return
        file = self._reconcile_files[self._cursor]
        indexes = sorted(self.selected) if self._cursor in self.selected else [self._cursor]
        targets = [self.files[index] for index in indexes]
        reset = "Use recorded offset or folder default"

        def stage(name: str | None) -> None:
            if name is None:
                return
            for path in targets:
                if name == reset:
                    self._photo_zones.pop(path, None)
                else:
                    self._photo_zones[path] = name
                self._reconcile_assigned.pop(path, None)
                override = self._reconcile_overrides.get(path)
                if override is not None and override[0] is not None:
                    self._reconcile_overrides.pop(path)
            self.set_status(f"Updated timezone interpretation for {len(targets)} files.")
            self.refresh_view(keep_position=True)

        title = (
            f"Interpret unzoned clocks · {len(targets)} selected files"
            if len(targets) > 1
            else (f"Interpret unzoned clocks · {file.path.name}")
        )
        self.push_screen(
            TimezoneScreen(
                self._photo_zones.get(file.path) or reset,
                title=title,
                reset=reset,
                date=file.facts.capture_wall
                or (file.dates.filename.moment if file.dates.filename else None),
                suggested_offset=self._suggested_offsets.get(file.path, ""),
            ),
            stage,
        )

    def action_display_timezone(self) -> None:
        if (
            not self.reconcile_mode
            or self._reconcile_loading
            or not self._visible
            or self._find_open
        ):
            return
        reset = "Show each photo’s timezone"

        def display(name: str | None) -> None:
            if name is None:
                return
            self._display_zone = None if name == reset else name
            self.set_status(f"Date display: {name}. Apply targets are unchanged.")
            self.refresh_view(keep_position=True)

        self.push_screen(
            TimezoneScreen(
                self._display_zone or reset,
                title="Display dates in timezone",
                reset=reset,
                date=self._reconcile_rows[self._cursor].moment,
            ),
            display,
        )

    def _with_assigned_date(self, file: DateReviewFile) -> DateReviewFile:
        candidate = self._reconcile_assigned.get(file.path)
        override = self._reconcile_overrides.get(file.path)
        individual = override[0] if override is not None else None
        zone = file.zone or self.target_zone()
        chosen = assigned_reconcile_candidate(candidate, zone) if candidate is not None else None
        options = file.dates.candidates
        if individual is not None and individual.assigned:
            options = (assigned_reconcile_candidate(individual, zone), *options)
        if chosen is not None and chosen not in options:
            options = (chosen, *options)
        if options == file.dates.candidates:
            return file
        dates = replace(
            file.dates, recommended=chosen or file.dates.recommended, candidates=options
        )
        return replace(file, dates=dates)

    def _reconcile_options(
        self, file: DateReviewFile, *, automatic: bool = False
    ) -> tuple[int | None, bool, bool, bool, bool]:
        override = None if automatic else self._reconcile_overrides.get(file.path)
        source = None if automatic else self._reconcile_sources.get(file.path)
        if override is not None:
            candidate = override[0]
        elif source is not None:
            candidate = file.dates.from_source(source)
        else:
            candidate = file.dates.recommended
        if candidate is not None and candidate.assigned:
            candidate = assigned_reconcile_candidate(candidate, file.zone or self.target_zone())
        if (
            override is None
            and source is None
            and candidate is not None
            and candidate.precision != "second"
        ):
            candidate = None
        choice = None
        if candidate is not None:
            target = candidate.moment.replace(microsecond=0).timestamp()
            choice = next(
                (
                    index
                    for index, item in enumerate(file.dates.candidates)
                    if item.label == candidate.label
                    and item.precision == candidate.precision
                    and item.moment.replace(microsecond=0).timestamp() == target
                ),
                None,
            )
        fields = override[1:] if override is not None else (True, True, True, True)
        return (choice, *fields)

    def _review_reconcile(
        self,
        files: list[DateReviewFile],
        options: list[tuple[int | None, bool, bool, bool, bool]],
        *,
        preview_index: int | None = None,
        automatic: Path | None = None,
    ) -> list[DateReviewRow]:
        indexes = {path: index for index, path in enumerate(self.files)}
        stems = self._collision_index()

        def build_name(file: DateReviewFile, candidate: ReconcileCandidate) -> str:
            stamp = filename_clock_text(candidate.moment)
            if (
                candidate.precision == "minute"
                or candidate.inferred
                or (file.dates.filename and file.dates.filename.inferred and not candidate.capture)
            ):
                stamp += ESTIMATED_DATE_SUFFIX
            stem = file.path.stem
            if file.dates.stamp_span is not None:
                start, end = file.dates.stamp_span
                stem = (stem[:start] + stem[end:]).strip("-_. ")
            return self._proposed_name(
                indexes[file.path], stems, reviewed_stamp=stamp, original_stem=stem
            )

        confirmed_zones = set(self._reconcile_overrides) | set(self._reconcile_assigned)
        if automatic is not None:
            confirmed_zones.discard(automatic)
        return review_date_changes(
            files,
            options,
            zone=self.target_zone(),
            prefix=self.rules.use_prefix,
            exiftool=self.exiftool,
            birth_available=birth_supported(self.setfile),
            build_name=build_name,
            confirmed_zones=confirmed_zones,
            fixed_names={
                self.files[index]
                for index in self.locked.keys() | self.manual.keys()
                if index < len(self.files)
            },
            preview_index=preview_index,
        )

    def _plan_reconcile_rows(self) -> None:
        all_indexes = set(range(len(self.files)))
        self._reconcile_scope = self.selected & all_indexes if self.selected else all_indexes
        files = [self._with_assigned_date(file) for file in self._reconcile_files]
        options = [self._reconcile_options(file) for file in files]
        self._reconcile_rows = self._review_reconcile(files, options)
        for index, file in enumerate(files):
            override = self._reconcile_overrides.get(file.path)
            if override and override[0] is None:
                self._reconcile_rows[index] = DateReviewRow(
                    "File skipped by override.", status="Skipped"
                )
            elif override is None and options[index][0] is None:
                source = self._reconcile_sources.get(file.path)
                if source is not None and file.revision is not None:
                    self._reconcile_rows[index] = DateReviewRow(
                        f"{file.path.name}\nNo unambiguous date from {source}. "
                        "Choose a date or restore the automatic choice with C.",
                        hint="C · Source unavailable",
                    )

    def _reconcile_issue_count(self) -> int:
        return sum(
            self._reconcile_rows[index].status == "Needs review" for index in self._reconcile_scope
        )

    def _add_reconcile_columns(self, table: FileTable) -> None:
        self._name_width, self._new_width = self._desired_flex()
        for label, key, width in (
            ("Sel", "mark", 3),
            ("File", "name", self._name_width),
            ("New", "new", self._new_width),
            ("Photo zone", "zone", 28),
            ("State / action", "status", 24),
            ("Target date", "date", 19),
            ("Source", "source", 15),
            ("Changes", "fields", 24),
        ):
            table.add_column(label, key=key, width=width)

    def _reconcile_table_rows(self) -> list[tuple[object, ...]]:
        return [
            (
                "✓" if index in self.selected else "",
                fit_middle(path.name, self._name_width),
                self._reconcile_new_cell(path, row),
                self._reconcile_zone_cell(index),
                Text(
                    row.hint or row.status, style="yellow" if row.status == "Needs review" else ""
                ),
                row.moment.astimezone(resolve_tz(self._display_zone)).strftime("%Y-%m-%d %H:%M:%S")
                if row.moment and self._display_zone
                else row.date[:19],
                fit_middle(row.source, 15),
                Text(row.fields, style="green" if row.change is not None else "dim"),
            )
            for index, (path, row) in enumerate(zip(self.files, self._reconcile_rows, strict=True))
        ]

    def _reconcile_new_cell(self, path: Path, row: DateReviewRow) -> Text:
        name = row.new_name or path.name
        width = self._new_width
        style = "green" if name != path.name else "dim"
        if name != path.name and len(name) > width and row.filename_stamp:
            start = name.find(row.filename_stamp)
            if start >= 0:
                end = start + len(row.filename_stamp)
                if end >= width:
                    return Text("…" + name[end - width + 2 : end] + "…", style=style)
                return Text(name[: width - 1] + "…", style=style)
        return self._styled(name, width, style)

    def _reconcile_zone_cell(self, index: int) -> Text:
        if self._reconcile_loading or index >= len(self._reconcile_files):
            return Text("—", style="dim")
        file = self._reconcile_files[index]
        if self._needs_photo_timezone(index):
            return Text("Unresolved · " + file.zone_label, style="yellow", overflow="ellipsis")
        return Text(file.zone_label, overflow="ellipsis")

    def action_choose_reconcile_date(self) -> None:
        if (
            not self.reconcile_mode
            or self._loading
            or self._reconcile_loading
            or self._find_open
            or not self._visible
            or not self._reconcile_files
        ):
            return
        source = self._reconcile_date_options()
        original = self._reconcile_files[self._cursor]
        selection = [self.files[index] for index in sorted(self.selected)]
        candidates = sorted(
            (item for item in source.dates.candidates if not item.blocked),
            key=lambda item: item.moment.timestamp(),
        )
        has_override = (
            source.path in self._reconcile_overrides
            or source.path in self._reconcile_assigned
            or source.path in self._reconcile_sources
        )
        choices = [
            f"{item.label} · {item.moment:%Y-%m-%d %H:%M:%S} {format_offset(item.moment)}"
            + (" · seconds assumed" if item.precision == "minute" else "")
            + (" · Recommended" if item == source.dates.recommended else "")
            for item in candidates
        ]
        if has_override:
            choices.append("Restore automatic choice")
        _, *fields = self._reconcile_options(source)
        row = self._reconcile_rows[self._cursor]
        hint = row.hint or source.dates.reason
        if not hint:
            hint = "Earliest to latest."

        def describe(index: int) -> Text:
            if index == len(candidates):
                preview = self._preview_reconcile_choice(
                    original, self._reconcile_options(original, automatic=True), automatic=True
                )
                return Text.assemble(
                    "Automatic result · ",
                    preview.hint or preview.status,
                    "\n",
                    format_reconcile_detail(preview),
                )
            file = replace(
                source, dates=replace(source.dates, candidates=tuple(candidates)), timezone_issue=""
            )
            return format_reconcile_detail(self._preview_reconcile_choice(file, (index, *fields)))

        def stage(result: ChooseDateResult | None) -> None:
            if result is None:
                return
            if result == "own-source":
                self._choose_reconcile_sources(selection)
                return
            index, batch = result
            targets = selection if batch else [source.path]
            if not source.is_current() or (
                self.rules.use_json_data
                and takeout_sidecar(source.path, json_candidates(source.path))
                != source.facts.sidecar
            ):
                self._invalidate_reconcile_load()
                self.set_status("The date source changed. Check the refreshed preview.")
            elif index == len(candidates):
                self._reconcile_assigned.pop(source.path, None)
                self._reconcile_sources.pop(source.path, None)
                self._reconcile_overrides.pop(source.path, None)
                self.refresh_view(keep_position=True)
                automatic = self._reconcile_rows[self.files.index(source.path)]
                self.set_status(
                    f"Automatic choice · {automatic.hint or automatic.date or automatic.status}"
                )
                self._update_status()
                return
            elif batch and (candidates[index].precision != "second" or candidates[index].inferred):
                self.set_status("Choose a complete recorded date to assign it to the selection.")
            else:
                if batch:
                    for path in targets:
                        self._reconcile_sources.pop(path, None)
                        self._reconcile_assigned[path] = candidates[index]
                else:
                    self._reconcile_overrides[source.path] = (candidates[index], *fields)
                self.set_status(f"Staged the chosen timestamp for {len(targets)} files.")
            self.refresh_view(keep_position=True)

        self.push_screen(
            ChooseReconcileDateScreen(
                source.path.name,
                len(selection),
                choices,
                describe,
                hint=hint,
                batch_choices={
                    index
                    for index, item in enumerate(candidates)
                    if item.precision == "second" and not item.inferred
                },
                own_sources=len(selection) > 1,
            ),
            stage,
        )

    def _choose_reconcile_sources(self, paths: list[Path]) -> None:
        selected = set(paths)
        files = [file for file in self._reconcile_files if file.path in selected]
        labels: dict[str, int] = {}
        for file in files:
            for label in {item.label for item in file.dates.candidates}:
                if file.dates.from_source(label) is not None:
                    labels[label] = labels.get(label, 0) + 1
        if not labels:
            self.set_status("The marked files have no usable date sources.")
            self._update_status()
            return

        def stage(source: str | None) -> None:
            if source is None:
                return
            for file in files:
                self._reconcile_assigned.pop(file.path, None)
                self._reconcile_sources[file.path] = source
            missing = len(files) - labels[source]
            self.set_status(
                f"Staged each file's {source} for {len(files)} marked files. "
                f"{missing} missing or ambiguous. Individual choices kept."
            )
            self.refresh_view(keep_position=True)

        choices = dict(sorted(labels.items(), key=lambda pair: (-pair[1], pair[0].casefold())))
        self.push_screen(OwnDateSourceScreen(choices, len(files)), stage)

    def _preview_reconcile_choice(
        self,
        file: DateReviewFile,
        choice: tuple[int | None, bool, bool, bool, bool],
        *,
        automatic: bool = False,
    ) -> DateReviewRow:
        files = [self._with_assigned_date(item) for item in self._reconcile_files]
        options = [self._reconcile_options(item) for item in files]
        files[self._cursor] = file
        options[self._cursor] = choice
        (row,) = self._review_reconcile(
            files, options, preview_index=self._cursor, automatic=file.path if automatic else None
        )
        return row

    def _reconcile_date_options(self) -> DateReviewFile:
        return self._with_assigned_date(self._reconcile_files[self._cursor])

    def action_next_reconcile_issue(self) -> None:
        if not self.reconcile_mode or self._reconcile_loading or not self._visible:
            return
        position = self._visible.index(self._cursor)
        for index in self._visible[position + 1 :] + self._visible[: position + 1]:
            if self._reconcile_rows[index].status == "Needs review":
                self.query_one(FileTable).move_cursor(row=self._visible.index(index))
                return
        self.set_status("No visible files need date review.")
        self._update_status()

    def action_edit_reconcile(self) -> None:
        if (
            not self.reconcile_mode
            or not self._visible
            or self._loading
            or self._find_open
            or self._reconcile_loading
            or not self._reconcile_files
        ):
            return
        file = self._reconcile_date_options()
        initial, filenames, filesystem, birth, capture = self._reconcile_options(file)
        choices = [
            f"{item.label} · {item.moment:%Y-%m-%d %H:%M:%S} {format_offset(item.moment)}"
            for item in file.dates.candidates
        ]

        def describe(
            selected: list[int | None], name: bool, times: bool, creation: bool, metadata: bool
        ) -> tuple[str, list[str | Text], bool]:
            chosen = replace(file, timezone_issue="") if selected[0] is not None else file
            row = self._preview_reconcile_choice(
                chosen, (selected[0], name, times, creation, metadata)
            )
            summary = f"{row.status} · {row.fields}" if row.change is not None else row.status
            return summary, [format_reconcile_detail(row)], row.change is not None

        def stage(result: ReconcileResult | None) -> None:
            if result is None:
                return
            selected, name, times, creation, metadata = result
            choice = selected[0]
            source = file.dates.candidates[choice] if choice is not None else None
            self._reconcile_overrides[file.path] = (source, name, times, creation, metadata)
            self.set_status(f"Staged reconciliation override for {file.path.name}.")
            self.refresh_view(keep_position=True)

        self.push_screen(
            ReconcileScreen(
                [file.path],
                [choices],
                describe,
                initial=[initial],
                fields=(filenames, filesystem, birth, capture),
                stage=True,
            ),
            stage,
        )

    def _ask_reconcile_dates(self, visible: set[int] | None = None) -> None:
        if self._reconcile_loading:
            return
        scope = self._reconcile_scope if visible is None else visible
        rows = [(self.files[index], self._reconcile_rows[index]) for index in sorted(scope)]
        changes = [row.change for _, row in rows if row.change is not None]
        blocked = [
            f"{path.name} · {row.hint or row.status}"
            for path, row in rows
            if row.status == "Needs review"
        ]
        issues = len(blocked)
        if not changes and visible is None and not self.selected:
            self.set_status(f"No ready changes. {issues} need review.")
            self._update_status()
            return
        if not changes:
            reasons = [f"{path.name} · {row.hint or row.status}" for path, row in rows]
            question = (
                f"No changes ready for {len(rows)} marked files.\n"
                "Your selection is kept. Return to Files to review these rows."
            )
            if visible is not None:
                question = f"No changes ready for {len(rows)} visible files."
            question += "\n\n" + "\n".join(reasons)
            self.push_screen(ConfirmScreen(question, can_apply=False))
            return
        files = {file.path: file for file in self._reconcile_files}
        zone = self.target_zone()
        question = (
            f"Apply earliest dates to {len(changes)} of {len(scope)} files?\n"
            f"{sum(item.rename for item in changes)} names · "
            f"{sum(item.modified for item in changes)} modified and access times · "
            f"{sum(item.birth for item in changes)} creation times · "
            f"{sum(item.capture for item in changes)} embedded dates and offsets\n"
            f"{issues} need review. Session undo available until quit."
            + self._hidden_scope(item.path for item in changes)
        )
        proposals = []
        for _, row in rows:
            change = row.change
            if change is not None:
                names = (
                    f"{change.path.name} → {change.target.name}"
                    if change.rename
                    else change.path.name
                )
                proposals.append(f"{names} · {row.fields} · {row.date}")
        question += "\n\nReady changes\n" + "\n".join(proposals)
        if blocked:
            question += "\n\nNeeds review · excluded from Apply\n" + "\n".join(blocked)

        def confirm() -> None:
            if any(
                not files[item.path].is_current()
                or (
                    self.rules.use_json_data
                    and takeout_sidecar(item.path, json_candidates(item.path))
                    != files[item.path].facts.sidecar
                )
                for item in changes
            ):
                self._invalidate_reconcile_load()
                self.refresh_view(keep_position=True)
                self.set_status(
                    "Files changed during review. Check the refreshed plan and apply again."
                )
                self._update_status()
                return
            self._do_reconcile_dates(changes, zone)

        self._ask(question, confirm)

    def _do_reconcile_dates(self, changes: list[DateChange], zone: tzinfo) -> None:
        self._settle_preview_reads()
        completed: set[Path] = set()
        batch, moved, details, errors = apply_date_changes(
            changes,
            self.journal,
            zone=zone,
            exiftool=self.exiftool,
            setfile=self.setfile,
            completed=completed,
        )
        locked_paths = {self.files[index] for index in self.locked if index < len(self.files)}
        for path in (completed & moved.keys()) - locked_paths:
            if str(path) in self.scan_suffix:
                self.scan_accepted[str(path)] = self._formatted_scan_parts(path)
        self._remember_completed(
            (moved.get(path, path) for path in completed),
            forget=[path for item in changes for path in (item.path, item.target)],
        )
        self.journal.push(batch)
        self.reload_files(path_map=moved, applied_names=moved)
        message = f"Reconciled dates and names. {len(details)} changes, {len(errors)} failures."
        details.extend(f"Failed: {error}" for error in errors)
        self._record_result(message, details, batch)
        self.refresh_view(keep_position=True)

    def _ask_dates(self, visible: set[int] | None = None) -> None:
        scope = self.selected if visible is None else visible
        if scope:
            paths = [self.files[index] for index in sorted(scope) if index < len(self.files)]
        else:
            paths = list(self.files)
        plan = plan_filename_dates(paths, self.plan_zone())
        if not plan.todo:
            if plan.same:
                self.set_status(
                    f"Nothing to do: {len(plan.same)} file(s) already match their filename."
                )
            else:
                self.set_status(
                    "No date found in the filename(s). Expected e.g. 2024-01-31-142500 or 20240131."
                )
            self._update_status()
            return
        zone = self.target_zone()
        offset = format_offset(datetime.now(zone))
        name = self.rules.source_tz or "Local System"
        n_time = sum(1 for item in plan.todo if item.prec in ("second", "minute"))
        n_noon = sum(1 for item in plan.todo if item.prec == "date")
        n_nudge = sum(1 for item in plan.todo if item.nudged)
        parts = [
            part
            for part in (
                f"{n_time} with time" if n_time else "",
                f"{n_noon} date-only set to 12:00" if n_noon else "",
                f"{n_nudge} nudged by 1 second" if n_nudge else "",
            )
            if part
        ]
        estimated = sum(estimated_filename_date(item.path.name) for item in plan.todo)
        if estimated:
            parts.append(f"{estimated} estimated filenames update filesystem times only")
        question = (
            f"Set dates and EXIF offsets ({offset}) for {len(plan.todo)} file(s)?\n"
            f"Timezone: {name}. Sets mtime, birth time, and EXIF offset tags.\n"
        )
        if parts:
            question += ", ".join(parts) + "\n"
        question += "y or n"
        todo = list(plan.todo)
        question += self._hidden_scope(item.path for item in todo)
        self._ask(question, lambda: self._do_dates(todo))

    def _do_dates(self, todo: list[DatePlanItem]) -> None:
        self._settle_preview_reads()
        zone = self.target_zone()
        batch = Batch("dates")
        ok = 0
        errors = 0
        meta_ok = 0
        notes: list[str] = []
        details: list[str] = []
        for item in todo:
            try:
                moment = datetime.fromtimestamp(item.target, tz=zone)
            except (OSError, OverflowError, ValueError) as exc:
                errors += 1
                self.debug(f"Error setting date for {item.path.name}: {exc}")
                details.append(f"Failed: {item.path.name}; {exc}")
                continue
            try:
                estimated = estimated_filename_date(item.path.name)
                op = self.journal.snapshot(item.path, mode="times" if estimated else None)
            except OSError as exc:
                errors += 1
                self.debug(f"Snapshot failed for {item.path.name}: {exc}")
                details.append(f"Failed: {item.path.name}; snapshot: {exc}")
                continue
            batch.ops.append(op)
            if op.copy_failed:
                notes.append(f"{item.path.name}: metadata cannot be undone")
            metadata_ok = not estimated and write_file_metadata_and_offset(
                item.path, moment, exiftool=self.exiftool
            )
            if metadata_ok:
                meta_ok += 1
            # EXIF writes change mtime, so apply the requested filesystem clock last.
            if not set_filesystem_times(item.path, moment, setfile=self.setfile):
                errors += 1
                meta_state = "written" if metadata_ok else "not written"
                details.append(
                    f"Partial write: {item.path.name}; some filesystem times failed; "
                    f"capture metadata {meta_state}; recorded for undo"
                )
                continue
            ok += 1
            if metadata_ok:
                details.append(f"Dates and capture metadata written: {item.path.name}")
            elif estimated:
                details.append(f"File times updated from estimate: {item.path.name}")
            else:
                details.append(
                    f"Partial write: {item.path.name}; file times updated, "
                    "capture metadata not written"
                )
        self.journal.push(batch)
        self._invalidate_metadata()
        note = f" ({meta_ok} EXIF or video tags written)" if meta_ok else ""
        message = f"Set dates on {ok} file(s){note}."
        if errors:
            message += f" {errors} failed."
        if notes:
            message += " " + " ".join(notes)
        self._record_result(message, details, batch)
        self.refresh_view(keep_position=True)

    def action_write_timezone(self) -> None:
        if self._loading:
            return
        self._begin()
        indexes = self._targets()
        if not indexes:
            self.set_status("No files selected.")
            self._update_status()
            return
        zone = self.target_zone()
        offset = format_offset(datetime.now(zone))
        name = self.rules.source_tz or "Local System"
        question = (
            f"Write EXIF date and timezone offset ({offset}) to {len(indexes)} file(s)?\n"
            f"Timezone: {name}\n"
            "Sets DateTimeOriginal, OffsetTimeOriginal, and filesystem dates.\n"
            "y or n"
        )
        question += self._hidden_scope(self.files[index] for index in indexes)
        self._ask(question, lambda: self._do_timezone(indexes))

    def _do_timezone(self, indexes: list[int]) -> None:
        self._settle_preview_reads()
        zone = self.target_zone()
        batch = Batch("timezone")
        counts = WriteCounts()
        notes: list[str] = []
        details: list[str] = []
        for index in indexes:
            path = self.files[index]
            if estimated_filename_date(path.name):
                counts.skipped += 1
                details.append(f"Skipped {path.name}: estimated filename date")
                continue
            moment = datetime_for_write(path, self.facts_for(path), zone)
            if moment is None:
                counts.skipped += 1
                details.append(f"Skipped: {path.name}; no date available")
                continue
            try:
                op = self.journal.snapshot(path)
            except OSError as exc:
                counts.skipped += 1
                self.debug(f"Snapshot failed for {path.name}: {exc}")
                details.append(f"Failed: {path.name}; snapshot: {exc}")
                continue
            if op.copy_failed:
                notes.append(f"{path.name}: metadata cannot be undone")
            if can_write_metadata(path):
                metadata_ok: bool | None = write_file_metadata_and_offset(
                    path, moment, exiftool=self.exiftool
                )
            else:
                metadata_ok = None
            filesystem_ok = set_filesystem_times(path, moment, setfile=self.setfile)
            tally_write(counts, filesystem_ok=filesystem_ok, metadata_ok=metadata_ok)
            batch.ops.append(op)
            meta_state = (
                "not supported" if metadata_ok is None else "written" if metadata_ok else "failed"
            )
            details.append(
                f"{path.name}: file times {'written' if filesystem_ok else 'failed'}; "
                f"metadata {meta_state}"
            )
            if metadata_ok is False:
                self.debug(f"Metadata write failed for {path.name}")
        self.journal.push(batch)
        self._invalidate_metadata()
        message = timezone_write_message(counts)
        if notes:
            message += " " + " ".join(notes)
        self._record_result(message, details, batch)
        self.refresh_view()

    def action_write_geodata(self) -> None:
        if self._loading:
            return
        self._begin()
        if not PIEXIF_AVAILABLE:
            self.set_status("Cannot write EXIF. piexif is not installed.")
            self._update_status()
            return
        indexes = [
            index
            for index in self._targets()
            if self.files[index].suffix.lower() in IMAGE_EXTENSIONS
        ]
        if not indexes:
            self.set_status("No compatible image files selected (.jpg, .tif).")
            self._update_status()
            return
        self._ask(
            f"Write geodata to {len(indexes)} files?"
            + self._hidden_scope(self.files[index] for index in indexes),
            lambda: self._do_geodata(indexes),
        )

    def _do_geodata(self, indexes: list[int]) -> None:
        self._settle_preview_reads()
        batch = Batch("geodata")
        updated = 0
        errors = 0
        details: list[str] = []
        for index in indexes:
            path = self.files[index]
            raw = self.facts_for(path).geodata_raw
            if not raw:
                errors += 1
                details.append(f"Skipped: {path.name}; no JSON GPS coordinates")
                continue
            try:
                op = self.journal.snapshot(path)
            except OSError as exc:
                errors += 1
                self.debug(f"Snapshot failed for {path.name}: {exc}")
                details.append(f"Failed: {path.name}; snapshot: {exc}")
                continue
            if write_geodata(path, raw["latitude"], raw["longitude"]):
                updated += 1
                details.append(f"GPS written: {path.name}")
            else:
                errors += 1
                self.debug(f"Failed to write geodata to {path.name}")
                details.append(f"Failed: {path.name}; GPS write failed")
            batch.ops.append(op)
        self.journal.push(batch)
        self._invalidate_metadata()
        message = f"Wrote geodata to {updated} files."
        if errors:
            message += f" {errors} failed."
        self._record_result(message, details, batch)
        self.refresh_view()

    def action_undo(self) -> None:
        if self._loading:
            return
        self._begin()
        self._settle_preview_reads()
        self.workers.cancel_group(self, "preview")
        self.workers.cancel_group(self, "preview-show")
        self._thumbs = file_preview.ThumbCache(jxl_dir=file_preview.jxl_cache_dir())
        self._facts.clear()
        self.query("#preview-image").remove()

        def restore_birth(path: Path, birth: float) -> None:
            moment = utc_from_timestamp(birth)
            if moment is None or not birth_supported(self.setfile):
                return
            if not set_birthtime(path, moment.astimezone(), setfile=self.setfile):
                raise OSError("creation time could not be restored")

        last = self.journal.batches[-1] if self.journal.batches else None
        result = self.journal.undo(restore_birth=restore_birth)
        if result is None:
            self.set_status("Nothing to undo.")
            self._update_status()
            return
        if last is not None:
            self._remember_completed(
                (),
                forget=(
                    path
                    for op in last.ops
                    for path in ((op.src, op.dst) if isinstance(op, RenameOp) else (op.path,))
                ),
            )
        self.reload_files(path_map=result.renamed)
        message = (
            f"Undid {BATCH_LABEL.get(result.kind, result.kind)} ({result.restored} steps restored)."
        )
        if result.notes:
            message += " " + " ".join(result.notes)
        details = list(result.notes)
        if last is not None:
            details.extend(
                f"Restore attempted: {op.dst.name} → {op.src.name}"
                if isinstance(op, RenameOp)
                else f"Restore attempted: {op.path.name} (metadata / file times)"
                for op in reversed(last.ops)
            )
        self._record_result(message, details)
        self.refresh_view(keep_position=True)


def _local_zone() -> tzinfo:
    zone = datetime.now().astimezone().tzinfo
    assert zone is not None
    return zone


def _format_stamp(stamp: float, zone: tzinfo | None) -> str:
    try:
        return datetime.fromtimestamp(stamp, tz=zone).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return "Error"


def _format_date_diff(
    cur_stamp: float | None,
    target_stamp: float,
    zone: tzinfo | None,
    *,
    changing: bool = False,
) -> Text:
    """Return a Rich :class:`~rich.text.Text` object representing the date
    difference between *cur_stamp* and *target_stamp*.

    When *changing* is ``True`` the whole string is styled as ``"dark_orange"``
    to match the normal mode's "will change" styling.  The per‑segment
    ``yellow``/``dim`` logic from the original implementation is omitted because
    the cell already conveys the change state via the outer style.
    """

    target_str = _format_stamp(target_stamp, zone)
    if cur_stamp is None or target_str == "Error":
        # No current stamp or formatting error – just show the target as plain
        # text.  ``changing`` is irrelevant because the cell will not be
        # highlighted in this scenario.
        return Text(target_str)

    cur_str = _format_stamp(cur_stamp, zone)
    if cur_str == "Error" or cur_str == target_str:
        # Identical or error – dim the output so it mirrors the existing
        # behaviour for unchanged dates.
        return Text(target_str, style="dim")

    # ``changing`` indicates that the file is scheduled to be renamed.  In that
    # case we override any per‑segment styling and paint the whole cell in a
    # single orange tone.
    if changing:
        return Text(target_str, style="dark_orange")

    # If we get here ``changing`` is ``False`` and we want the original
    # segment‑based highlighting.
    try:
        cur_dt = datetime.fromtimestamp(cur_stamp, tz=zone)
        target_dt = datetime.fromtimestamp(target_stamp, tz=zone)
        date_changed = cur_dt.date() != target_dt.date()
        time_changed = cur_dt.time() != target_dt.time()
    except (OSError, OverflowError, ValueError):
        return Text(target_str)

    date_style = "yellow" if date_changed else "dim"
    time_style = "yellow" if time_changed else "dim"

    res = Text()
    res.append(target_str[:10], style=date_style)
    res.append(" ")
    res.append(target_str[11:], style=time_style)
    return res


def _format_diff_summary(
    cur_stamp: float | None, target_stamp: float, prec: str, nudged: bool
) -> str:
    parts: list[str] = []
    if prec == "kept":
        parts.append("date-only; kept existing clock")
    elif prec == "date":
        parts.append("date-only; set to 12:00")
    elif prec in ("second", "minute"):
        parts.append("exact timestamp from filename")
    if nudged:
        parts.append("nudged +1s (collision)")

    if cur_stamp is not None:
        delta = target_stamp - cur_stamp
        if abs(delta) < 1:
            diff_str = "no change"
        else:
            sign = "+" if delta > 0 else "-"
            secs = abs(int(delta))
            days, rem = divmod(secs, 86400)
            hrs, rem = divmod(rem, 3600)
            mins, _ = divmod(rem, 60)
            d_parts: list[str] = []
            if days:
                d_parts.append(f"{days}d")
            if hrs:
                d_parts.append(f"{hrs}h")
            if mins and not days:
                d_parts.append(f"{mins}m")
            if not d_parts:
                d_parts.append(f"{secs}s")
            diff_str = sign + " ".join(d_parts)
    else:
        diff_str = "unknown"
    return diff_str + " (" + ", ".join(parts) + ")"
