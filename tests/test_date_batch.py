"""Integration tests for the reviewed earliest-date batch."""

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from PIL import Image
from textual.widgets import Checkbox

from conftest import wait_for_folder_load, wait_for_reconcile_load
from tui_renamer.app import ConfirmScreen, RenamerApp
from tui_renamer.core import DateCandidate, FileFacts
from tui_renamer.date_batch import (
    DateChange,
    DateReviewFile,
    add_neighbor_suggestions,
    apply_date_changes,
)
from tui_renamer.journal import Journal
from tui_renamer.metadata import read_exif, write_image_exif_datetime
from tui_renamer.reconcile import reconcile_dates
from tui_renamer.reconcile_ui import ReconcileScreen
from tui_renamer.table_view import TableView


@pytest.mark.parametrize("partial", ["2015-12-29-10.jpg", "2015-12-29-2043-IMG10.jpg"])
async def test_partial_filename_uses_complete_capture_and_undo(tmp_path: Path, partial: str):
    original = tmp_path / partial
    suffix = original.name.rsplit("-", 1)[-1]
    target = tmp_path / f"2015-12-29-204324-{suffix}"
    capture = datetime(2015, 12, 29, 20, 43, 24, tzinfo=timezone.utc)
    modified = datetime(2014, 1, 1, tzinfo=timezone.utc).timestamp()
    Image.new("RGB", (8, 8), "red").save(original)
    assert write_image_exif_datetime(original, capture)
    os.utime(original, (modified, modified))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        assert app._reconcile_rows[0].status == "Update"
        assert app._reconcile_rows[0].change.target == target
        assert original.exists() and not target.exists()
        await pilot.press("enter", "y")
        await wait_for_reconcile_load(app, pilot)
        assert target.exists() and target.stat().st_mtime == capture.timestamp()
        app.action_undo()
        await wait_for_reconcile_load(app, pilot)
        assert original.exists() and original.stat().st_mtime == modified


@pytest.mark.parametrize("filename_wins", [False, True])
async def test_review_apply_and_undo_dates(tmp_path: Path, filename_wins: bool):
    original = tmp_path / "2020-01-02-030405-photo.jpg"
    target = original if filename_wins else tmp_path / "2010-01-02-030405-photo.jpg"
    moment = datetime(2020 if filename_wins else 2010, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    capture = datetime(2022 if filename_wins else 2010, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    modified = datetime(2024, 1, 2, tzinfo=timezone.utc).timestamp()
    Image.new("RGB", (8, 8), "red").save(original)
    assert write_image_exif_datetime(original, capture)
    os.utime(original, (modified, modified))

    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        assert app.reconcile_mode and not isinstance(app.screen, ReconcileScreen)
        assert ("Filename" if filename_wins else "EXIF") in app._detail_text().plain
        assert original.exists()
        assert original.stat().st_mtime == modified

        await pilot.press("enter", "y")
        await wait_for_reconcile_load(app, pilot)
        assert app.reconcile_mode
        assert app._reconcile_rows[app._cursor].status == "Match"
        assert app.files[app._cursor] == target
        assert target.stat().st_mtime == moment.timestamp()
        assert read_exif(target).naive == moment.replace(tzinfo=None)
        app.action_undo()
        await wait_for_reconcile_load(app, pilot)
        assert original.stat().st_mtime == modified
        assert read_exif(original).naive == capture.replace(tzinfo=None)


def test_date_batch_never_overwrites_occupied_names(tmp_path: Path):
    path = tmp_path / "original.txt"
    target = tmp_path / "renamed.txt"
    path.write_text("original")
    target.write_text("occupied")
    journal = Journal(tmp_path / "undo")
    change = DateChange(path, target)
    batch, moved, _, errors = apply_date_changes(
        [change], journal, zone=timezone.utc, exiftool=None, setfile=None
    )
    assert errors and not moved and not batch.ops
    assert path.read_text() == "original"
    assert target.read_text() == "occupied"

    target.unlink()
    batch, moved, _, errors = apply_date_changes(
        [change], journal, zone=timezone.utc, exiftool=None, setfile=None
    )
    assert not errors and moved == {path: target}
    journal.push(batch)
    path.write_text("new file")
    undo = journal.undo()
    assert undo.restored == 0
    assert path.read_text() == "new file"
    assert target.read_text() == "original"


async def test_date_review_rejects_modified_source(tmp_path: Path):
    photo = tmp_path / "2000-01-01-120000-photo.jpg"
    Image.new("RGB", (8, 8), "red").save(photo)
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        await pilot.press("enter")
        new_mtime = datetime(2025, 1, 2, tzinfo=timezone.utc).timestamp()
        os.utime(photo, (new_mtime, new_mtime))
        await pilot.press("y")
        await pilot.pause()
        assert photo.stat().st_mtime == new_mtime
        assert not app.journal.batches
        assert "changed during review" in app._message


async def test_filesystem_winner_can_be_resolved_in_single_file_editor(tmp_path: Path):
    photo = tmp_path / "scan.jpg"
    Image.new("RGB", (8, 8), "red").save(photo)
    moment = datetime(2000, 1, 2, tzinfo=timezone.utc)
    os.utime(photo, (moment.timestamp(), moment.timestamp()))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        assert app._reconcile_rows[0].status == "Needs review"
        await pilot.press("I")
        assert isinstance(app.screen, ReconcileScreen)
        assert app.screen.query_one("#reconcile-capture", Checkbox).value
        await pilot.click("#reconcile-capture")
        await pilot.click("#reconcile-apply")
        await pilot.pause()
        assert app._reconcile_rows[0].status == "Update"
        assert photo.exists()
        await pilot.press("enter", "y")
        await wait_for_reconcile_load(app, pilot)
        renamed = tmp_path / "2000-01-02-000000-scan.jpg"
        assert renamed.exists()
        assert read_exif(renamed).naive is None
        assert app._reconcile_rows[app._cursor].status == "Match"


async def test_batch_applies_hidden_files_and_leaves_unresolved_rows(tmp_path: Path):
    files = [
        tmp_path / "2001-02-03-040506-visible.jpg",
        tmp_path / "2001-02-03-040506-hidden.png",
        tmp_path / "1999-02-03-partial.jpg",
    ]
    for path in files:
        Image.new("RGB", (8, 8), "red").save(path)
        os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    app.table_view = TableView(extension="jpg")
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        assert sorted(row.status for row in app._reconcile_rows) == [
            "Needs review",
            "Update",
            "Update",
        ]
        await pilot.press("enter")
        assert "1 need review" in app.screen.question
        assert files[1].name in app.screen.question
        await pilot.press("y")
        wanted = datetime(2001, 2, 3, 4, 5, 6, tzinfo=timezone.utc).timestamp()
        renamed_visible = tmp_path / "2001-02-03-040507-visible.jpg"
        assert not files[0].exists() and renamed_visible.stat().st_mtime == wanted
        assert files[1].stat().st_mtime == wanted
        assert files[2].stat().st_mtime == 1700000000
        assert app.reconcile_mode
        assert app.table_view.extension == "jpg"


async def test_neighbor_estimate_stages_filename_and_mtime_without_capture(tmp_path: Path):
    from textual.widgets import Select

    left = tmp_path / "2015-07-01-100000-IMG_1041.jpg"
    photo = tmp_path / "2015-07-01-IMG_1042.jpg"
    right = tmp_path / "2015-07-01-100030-IMG_1044.jpg"
    for path in (left, photo, right):
        Image.new("RGB", (8, 8), "red").save(path)
        os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        index = app.files.index(photo)
        app.selected = {index}
        app.refresh_view()
        app._move_to(index)
        assert app._reconcile_rows[index].hint == "C · Estimate available"
        await pilot.press("C")
        assert app.screen.choices[0].startswith("Suggested from neighbors")
        await pilot.press("escape", "I")
        assert isinstance(app.screen, ReconcileScreen)
        options = app.screen.choices[0]
        suggestion = next(
            i for i, label in enumerate(options) if "Suggested from neighbors" in label
        )
        app.screen.query_one("#reconcile-source", Select).value = suggestion
        await pilot.pause()
        assert left.name in str(app.screen.details[0])
        assert right.name in str(app.screen.details[0])
        assert "Modified time" in str(app.screen.details[0])
        assert "Capture metadata excluded" in str(app.screen.details[0])
        await pilot.click("#reconcile-apply")
        assert photo.exists()
        assert "Name Mtime" in app._reconcile_rows[index].fields
        await pilot.press("enter")
        assert "1 names" in app.screen.question
        assert "1 modified and access times" in app.screen.question
        assert "0 embedded dates" in app.screen.question
        await pilot.press("y")
        renamed = tmp_path / "2015-07-01-100010-estimated-IMG_1042.jpg"
        wanted = datetime(2015, 7, 1, 10, 0, 10, tzinfo=timezone.utc)
        assert renamed.stat().st_mtime == wanted.timestamp()
        assert read_exif(renamed).naive is None
        await wait_for_reconcile_load(app, pilot)
        app.action_undo()
        await wait_for_reconcile_load(app, pilot)
        assert photo.stat().st_mtime == 1700000000


@pytest.mark.parametrize(
    ("has_capture", "minute", "expected"),
    [(False, "1001", False), (True, "1000", False), (True, "1001", True)],
)
def test_neighbor_estimate_requires_capture_anchors_and_fits_filename(
    tmp_path,
    has_capture,
    minute,
    expected,
):
    zone = timezone.utc
    left = datetime(2024, 2, 1, 10, 0, 45, tzinfo=zone)
    right = datetime(2024, 2, 1, 10, 1, 15, tzinfo=zone)
    files = []
    for name, moment in (
        ("IMG_1041.jpg", left),
        (f"2024-02-01-{minute}-IMG_1042.jpg", None),
        ("IMG_1043.jpg", right),
    ):
        facts = FileFacts()
        if moment is not None:
            label = "EXIF" if has_capture else "mtime"
            facts.candidates.append(DateCandidate(label, "", moment, capture=has_capture))
        dates = reconcile_dates(name, facts, zone)
        files.append(
            DateReviewFile(tmp_path / name, facts, dates, (1,), None, None, None, False, {})
        )
    [_, reviewed, _] = add_neighbor_suggestions(files, zone)
    assert reviewed.dates.recommended is None
    assert any(item.inferred for item in reviewed.dates.candidates) is expected


@pytest.mark.parametrize("range_select", [False, True])
async def test_enter_reviews_selected_reconcile_files_before_writing(tmp_path, range_select):
    ready = tmp_path / "2019-02-03-040506-ready.txt"
    blocked = tmp_path / "2020-02-03-0405-partial.txt"
    for path in (ready, blocked):
        path.write_text("fixture")
        os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        if range_select:
            await pilot.press("v", "j")
        else:
            await pilot.press("space", "j", "space")
        await pilot.press("enter")
        assert isinstance(app.screen, ConfirmScreen)
        assert app.screen.can_apply
        assert "Apply earliest dates to 1 of 2 files?" in app.screen.question
        assert f"{ready.name} · Mtime" in app.screen.question
        assert f"{blocked.name} · C · Missing seconds" in app.screen.question
        assert ready.stat().st_mtime == 1700000000
        assert blocked.stat().st_mtime == 1700000000

        await pilot.press("n")
        assert app.selected == {0, 1}
        assert ready.stat().st_mtime == 1700000000
        assert not app.journal.batches
        await pilot.press("enter", "y")
        await wait_for_reconcile_load(app, pilot)
        assert (
            ready.stat().st_mtime == datetime(2019, 2, 3, 4, 5, 6, tzinfo=timezone.utc).timestamp()
        )
        assert blocked.stat().st_mtime == 1700000000
        assert app.selected == {0, 1}


async def test_enter_explains_why_space_selection_is_not_ready(tmp_path):
    path = tmp_path / "2020-02-03-0405-partial.txt"
    path.write_text("fixture")
    os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        await pilot.press("space", "enter")
        assert isinstance(app.screen, ConfirmScreen)
        assert not app.screen.can_apply
        assert f"{path.name} · C · Missing seconds" in app.screen.question
        await pilot.press("y")
        assert isinstance(app.screen, ConfirmScreen)
        assert not app.journal.batches
        await pilot.press("escape")
        assert app.selected == {0}
        assert path.stat().st_mtime == 1700000000
