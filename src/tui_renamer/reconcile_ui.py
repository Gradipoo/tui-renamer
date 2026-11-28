"""Review the proposed timestamp changes before approving a batch."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, OptionList, Select, Static

from tui_renamer.date_batch import DateReviewRow

ReconcileResult = tuple[list[int | None], bool, bool, bool, bool]
DescribeReconcile = Callable[
    [list[int | None], bool, bool, bool, bool], tuple[str, list[str | Text], bool]
]
SKIP = -1


def format_reconcile_detail(row: DateReviewRow) -> Text:
    detail = Text(row.detail)
    for diff in row.diffs:
        detail.stylize("red strike", *diff.before)
        detail.stylize("green", *diff.after)
    return detail


class ReconcileScreen(ModalScreen[ReconcileResult | None]):
    """Inspect rows and choose which destinations may receive a timestamp."""

    BINDINGS = [Binding("escape", "dismiss(None)", show=False)]
    DEFAULT_CSS = """
    ReconcileScreen { align: center middle; }
    ReconcileScreen #reconcile-dialog {
        width: 96%; max-width: 124; height: 96%;
        border: solid $primary; background: $surface; padding: 0 1;
    }
    ReconcileScreen #reconcile-body { height: 1fr; }
    ReconcileScreen #reconcile-rows { width: 34%; height: 1fr; }
    ReconcileScreen #reconcile-inspect { width: 1fr; height: 1fr; padding-left: 1; }
    ReconcileScreen #reconcile-detail-scroll { height: 1fr; }
    ReconcileScreen Horizontal, ReconcileScreen Select { height: auto; }
    ReconcileScreen Checkbox { height: auto; }
    """

    def __init__(
        self,
        paths: list[Path],
        choices: list[list[str]],
        describe: DescribeReconcile,
        *,
        initial: list[int | None] | None = None,
        fields: tuple[bool, bool, bool, bool] = (True, True, True, False),
        stage: bool = False,
    ) -> None:
        super().__init__()
        self.paths = paths
        self.fields = fields
        self.stage = stage
        self.choices = choices
        self.selected = (
            initial.copy()
            if initial is not None
            else [0 if options else None for options in choices]
        )
        self.describe = describe
        self.details: list[str | Text] = []
        self.row: int | None = None
        self.summary = ""

    def compose(self) -> ComposeResult:
        with Vertical(id="reconcile-dialog"):
            yield Static(
                "Edit reconciliation" if self.stage else "Reconcile timestamps", markup=False
            )
            with Horizontal(id="reconcile-body"):
                yield OptionList(
                    *(self._row_label(index) for index in range(len(self.paths))),
                    id="reconcile-rows",
                    markup=False,
                )
                with Vertical(id="reconcile-inspect"):
                    yield Select(
                        [("Skip this file", SKIP)],
                        allow_blank=False,
                        compact=True,
                        id="reconcile-source",
                        disabled=True,
                    )
                    with VerticalScroll(id="reconcile-detail-scroll"):
                        yield Static("", id="reconcile-details", markup=False)
            yield Checkbox("Rename file", self.fields[0], id="reconcile-filenames", compact=True)
            yield Checkbox(
                "Set modified and access times",
                self.fields[1],
                id="reconcile-filesystem",
                compact=True,
            )
            yield Checkbox("Set creation time", self.fields[2], id="reconcile-birth", compact=True)
            yield Checkbox(
                "Write capture metadata", self.fields[3], id="reconcile-capture", compact=True
            )
            yield Static("", id="reconcile-summary", markup=False)
            with Horizontal():
                yield Button(
                    "Stage override" if self.stage else "Apply",
                    variant="primary",
                    id="reconcile-apply",
                    disabled=True,
                )
                yield Button("Cancel", id="reconcile-cancel")

    def on_mount(self) -> None:
        self._refresh_plan()
        if self.paths:
            self.query_one("#reconcile-rows", OptionList).highlighted = 0
            self._show_row(0)
        self.query_one("#reconcile-cancel", Button).focus()

    def _row_label(self, index: int) -> str:
        name = self.paths[index].name
        return f"Skip · {name}" if self.selected[index] is None else name

    def _result(self) -> ReconcileResult:
        return (
            self.selected.copy(),
            self.query_one("#reconcile-filenames", Checkbox).value,
            self.query_one("#reconcile-filesystem", Checkbox).value,
            self.query_one("#reconcile-birth", Checkbox).value,
            self.query_one("#reconcile-capture", Checkbox).value,
        )

    def _refresh_plan(self) -> None:
        self.summary, self.details, can_apply = self.describe(*self._result())
        self.query_one("#reconcile-summary", Static).update(self.summary)
        self.query_one("#reconcile-apply", Button).disabled = not can_apply and not self.stage
        if self.row is not None:
            self.query_one("#reconcile-details", Static).update(self.details[self.row])

    def _show_row(self, index: int) -> None:
        if index == self.row:
            return
        self.row = index
        source = self.query_one("#reconcile-source", Select)
        source.disabled = not self.choices[index]
        with source.prevent(Select.Changed):
            source.set_options(
                [
                    *((label, value) for value, label in enumerate(self.choices[index])),
                    ("Skip this file", SKIP),
                ]
            )
            selected = self.selected[index]
            source.value = SKIP if selected is None else selected
        self.query_one("#reconcile-details", Static).update(self.details[index])
        self.query_one("#reconcile-detail-scroll", VerticalScroll).scroll_home(animate=False)

    @on(OptionList.OptionHighlighted, "#reconcile-rows")
    def show_highlighted_row(self, event: OptionList.OptionHighlighted) -> None:
        self._show_row(event.option_index)

    @on(OptionList.OptionSelected, "#reconcile-rows")
    def focus_source(self, event: OptionList.OptionSelected) -> None:
        self._show_row(event.option_index)
        self.query_one("#reconcile-source", Select).focus()

    @on(Select.Changed, "#reconcile-source")
    def choose_source(self, event: Select.Changed) -> None:
        if (
            self.row is None
            or event.value != event.select.value
            or not isinstance(event.value, int)
        ):
            return
        selected = None if event.value == SKIP else event.value
        if self.selected[self.row] != selected:
            self.selected[self.row] = selected
            self.query_one("#reconcile-rows", OptionList).replace_option_prompt_at_index(
                self.row, self._row_label(self.row)
            )
            self._refresh_plan()

    @on(Checkbox.Changed)
    def change_destinations(self) -> None:
        self._refresh_plan()

    @on(Button.Pressed)
    def answer(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "reconcile-cancel":
            self.dismiss(None)
        elif event.button.id == "reconcile-apply":
            previous = self.summary, self.details
            self._refresh_plan()
            if previous != (self.summary, self.details):
                self.query_one("#reconcile-summary", Static).update(
                    self.summary + "\nThe plan changed. Review it before applying."
                )
            elif not event.button.disabled:
                self.dismiss(self._result())


ChooseDateResult = tuple[int, bool] | Literal["own-source"]


class OwnDateSourceScreen(ModalScreen[str | None]):
    """Choose a date source to resolve independently for each marked file."""

    BINDINGS = [
        Binding("escape", "dismiss(None)", show=False),
        Binding("j", "next_source", show=False),
        Binding("k", "previous_source", show=False),
    ]
    DEFAULT_CSS = """
    OwnDateSourceScreen { align: center middle; }
    OwnDateSourceScreen #own-date-dialog {
        width: 76; max-width: 98%; height: auto; max-height: 90%;
        border: solid $primary; background: $surface; padding: 1 2;
    }
    OwnDateSourceScreen OptionList { height: auto; max-height: 12; }
    """

    def __init__(self, sources: dict[str, int], count: int) -> None:
        super().__init__()
        self.sources = sources
        self.count = count

    def compose(self) -> ComposeResult:
        with Vertical(id="own-date-dialog"):
            yield Static(f"Use each file's own source · {self.count} marked", markup=False)
            yield Static(
                "Choose a source to stage. Missing or ambiguous dates stay in review. "
                "Individual choices take precedence.",
                markup=False,
            )
            yield OptionList(
                *(
                    f"{label} · {count}/{self.count} have a date"
                    for label, count in self.sources.items()
                ),
                id="own-date-list",
                markup=False,
            )
            yield Button("Cancel", id="own-date-cancel")

    def on_mount(self) -> None:
        self.query_one(OptionList).focus()

    def action_next_source(self) -> None:
        self.query_one(OptionList).action_cursor_down()

    def action_previous_source(self) -> None:
        self.query_one(OptionList).action_cursor_up()

    @on(OptionList.OptionSelected)
    def selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(list(self.sources)[event.option_index])

    @on(Button.Pressed, "#own-date-cancel")
    def cancel(self) -> None:
        self.dismiss(None)


class ChooseReconcileDateScreen(ModalScreen[ChooseDateResult | None]):
    """Review a date for one photo, with an explicit action for a batch."""

    BINDINGS = [
        Binding("escape", "dismiss(None)", show=False),
        Binding("j", "next_candidate", show=False),
        Binding("k", "previous_candidate", show=False),
    ]
    DEFAULT_CSS = """
    ChooseReconcileDateScreen { align: center middle; }
    ChooseReconcileDateScreen #choose-date-dialog {
        width: 86; max-width: 98%; height: auto; max-height: 95%;
        border: solid $primary; background: $surface; padding: 1 2;
    }
    ChooseReconcileDateScreen OptionList { height: auto; max-height: 10; }
    ChooseReconcileDateScreen VerticalScroll { height: auto; max-height: 12; }
    ChooseReconcileDateScreen Horizontal { height: auto; }
    """

    def __init__(
        self,
        source: str,
        count: int,
        choices: list[str],
        describe: Callable[[int], Text],
        *,
        hint: str,
        batch_choices: set[int],
        own_sources: bool = False,
    ) -> None:
        super().__init__()
        self.source = source
        self.count = count
        self.choices = choices
        self.describe = describe
        self.hint = hint
        self.batch_choices = batch_choices
        self.own_sources = own_sources

    def compose(self) -> ComposeResult:
        with Vertical(id="choose-date-dialog"):
            yield Static(f"Choose date · {self.source}", markup=False)
            yield Static(
                f"{self.hint} · j/k or ↑/↓ to preview · Enter to stage · Esc to return",
                markup=False,
            )
            if self.choices:
                yield OptionList(*self.choices, id="choose-date-source", markup=False)
            else:
                yield Static("No usable date sources. Esc returns to Files.", markup=False)
            with VerticalScroll():
                yield Static(id="choose-date-preview", markup=False)
            with Horizontal():
                if self.choices:
                    yield Button("Stage for this file", id="choose-date-stage", variant="primary")
                if self.count > 1 and self.batch_choices:
                    yield Button(f"Assign to selection ({self.count})", id="choose-date-batch")
            with Horizontal():
                if self.own_sources:
                    yield Button("Use each file's own source", id="choose-date-own-source")
                yield Button("Cancel", id="choose-date-cancel")

    def on_mount(self) -> None:
        if self.choices:
            choices = self.query_one("#choose-date-source", OptionList)
            choices.highlighted = 0
            choices.focus()
            self.show_preview(0)

    def action_next_candidate(self) -> None:
        if self.choices:
            self.query_one("#choose-date-source", OptionList).action_cursor_down()

    def action_previous_candidate(self) -> None:
        if self.choices:
            self.query_one("#choose-date-source", OptionList).action_cursor_up()

    def show_preview(self, index: int) -> None:
        self.query_one("#choose-date-preview", Static).update(self.describe(index))
        for button in self.query("#choose-date-batch"):
            button.disabled = index not in self.batch_choices

    @on(OptionList.OptionHighlighted)
    def highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self.show_preview(event.option_index)

    @on(OptionList.OptionSelected)
    def selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss((event.option_index, False))

    @on(Button.Pressed)
    def answer(self, event: Button.Pressed) -> None:
        if event.button.id == "choose-date-cancel":
            self.dismiss(None)
            return
        if event.button.id == "choose-date-own-source":
            self.dismiss("own-source")
            return
        choice = self.query_one("#choose-date-source", OptionList).highlighted
        if choice is not None:
            self.dismiss((choice, event.button.id == "choose-date-batch"))
