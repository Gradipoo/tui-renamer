"""Batch scope and explicit timestamp assignment in earliest-date mode."""

import os
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image
from textual.widgets import OptionList, Static

from conftest import wait_for_folder_load, wait_for_reconcile_load
from tui_renamer.app import ConfirmScreen, RenamerApp
from tui_renamer.metadata import read_exif, write_image_exif_datetime
from tui_renamer.reconcile_ui import ChooseReconcileDateScreen, OwnDateSourceScreen


@pytest.mark.parametrize("selection", [{0, 1}, set()])
async def test_chosen_date_only_stages_for_targets(tmp_path, selection):
    for name in ("2000-01-02-030405-a.txt", "2001-01-02-030405-b.txt", "2002-01-02-030405-c.txt"):
        path = tmp_path / name
        path.write_text("fixture")
        os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        app.selected = selection.copy()
        app.refresh_view()
        assert all(row.status == "Update" for row in app._reconcile_rows)
        await pilot.press("C")
        assert isinstance(app.screen, ChooseReconcileDateScreen)
        assert app.screen.count == len(selection)
        assert app.screen.query_one("#choose-date-source", OptionList).highlighted == 0
        if selection:
            await pilot.click("#choose-date-batch")
        else:
            await pilot.press("enter")
        await pilot.pause()
        assert not app.journal.batches
        if selection:
            assert set(app._reconcile_assigned) == {app.files[index] for index in selection}
        else:
            assert set(app._reconcile_overrides) == {app.files[0]}
        assert app._reconcile_rows[1].date.startswith("2000" if selection else "2001")
        assert app._reconcile_rows[2].date.startswith("2002")
        if selection:
            await pilot.press("enter", "y")
            wanted = datetime(2000, 1, 2, 3, 4, 5, tzinfo=timezone.utc).timestamp()
            assert (tmp_path / "2000-01-02-030406-b.txt").stat().st_mtime == wanted
            assert (tmp_path / "2002-01-02-030405-c.txt").stat().st_mtime == 1700000000


async def test_picker_vim_navigation_and_automatic_reset_preview(tmp_path):
    path = tmp_path / "2000-01-02-030405-photo.txt"
    path.write_text("fixture")
    os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        automatic = app._reconcile_rows[0]
        await pilot.press("C")
        options = app.screen.query_one("#choose-date-source", OptionList)
        assert options.highlighted == 0
        assert "Restore automatic choice" not in app.screen.choices
        await pilot.press("j")
        assert options.highlighted == 1
        await pilot.press("k")
        assert options.highlighted == 0
        await pilot.press("j", "enter")
        assert app._reconcile_rows[0].date != automatic.date
        await pilot.press("C")
        options = app.screen.query_one("#choose-date-source", OptionList)
        options.highlighted = options.option_count - 1
        await pilot.pause()
        preview = str(app.screen.query_one("#choose-date-preview", Static).render())
        assert "Automatic result" in preview and automatic.date in preview
        await pilot.press("enter")
        assert not app._reconcile_overrides
        assert app._reconcile_rows[0] == automatic
        assert path.exists() and path.stat().st_mtime == 1700000000


async def test_use_each_files_capture_date_and_leave_missing_source_in_review(tmp_path):
    files = [tmp_path / f"2000-01-02-030405-{name}.jpg" for name in "abcd"]
    moments = [
        datetime(2020, 1, 2, 10, 11, 12, tzinfo=timezone(timedelta(hours=-6))),
        datetime(2021, 2, 3, 14, 15, 16, tzinfo=timezone(timedelta(hours=2))),
    ]
    for index, path in enumerate(files):
        Image.new("RGB", (8, 8)).save(path)
        if index < len(moments):
            assert write_image_exif_datetime(path, moments[index])
        os.utime(path, (1700000000, 1700000000))

    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        # Highlight a file without EXIF. The source list covers the full selection.
        await pilot.press("space", "j", "space", "j", "space", "C")
        await pilot.click("#choose-date-own-source")
        assert isinstance(app.screen, OwnDateSourceScreen)
        assert app.screen.sources["Camera capture (EXIF)"] == 2
        picker = app.screen.query_one("#own-date-list", OptionList)
        picker.highlighted = list(app.screen.sources).index("Camera capture (EXIF)")
        await pilot.press("enter")

        assert app.selected == {0, 1, 2}
        assert [row.moment for row in app._reconcile_rows[:2]] == moments
        assert app._reconcile_rows[2].hint == "C · Source unavailable"
        assert app._reconcile_rows[2].change is None
        assert app._reconcile_rows[3].date.startswith("2000")
        assert all(path.exists() and path.stat().st_mtime == 1700000000 for path in files)
        await pilot.press("enter")
        assert isinstance(app.screen, ConfirmScreen)
        assert "Apply earliest dates to 2 of 3 files?" in app.screen.question
        assert f"{files[2].name} · C · Source unavailable" in app.screen.question
        await pilot.press("y")
        await wait_for_reconcile_load(app, pilot)
        for name, moment in zip("ab", moments, strict=True):
            path = tmp_path / f"{moment:%Y-%m-%d-%H%M%S}-{name}.jpg"
            assert path.stat().st_mtime == moment.timestamp()
            assert read_exif(path).naive == moment.replace(tzinfo=None)
            assert app._reconcile_sources[path] == "Camera capture (EXIF)"
        assert all(path.stat().st_mtime == 1700000000 for path in files[2:])


async def test_use_own_filename_preserves_individual_override(tmp_path):
    one = tmp_path / "2001-01-02-0304-a.txt"
    two = tmp_path / "2002-02-03-040506-b.txt"
    for path in (one, two):
        path.write_text("fixture")
        os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        await pilot.press("j", "C")
        options = app.screen.query_one("#choose-date-source", OptionList)
        options.highlighted = next(
            index
            for index, label in enumerate(app.screen.choices)
            if label.startswith("File modified")
        )
        await pilot.press("enter", "a", "C")
        await pilot.click("#choose-date-own-source")
        picker = app.screen.query_one("#own-date-list", OptionList)
        picker.highlighted = list(app.screen.sources).index("Filename")
        await pilot.press("enter")
        assert app._reconcile_rows[0].new_name == "2001-01-02-030400-estimated-a.txt"
        assert app._reconcile_rows[0].change and not app._reconcile_rows[0].change.capture
        assert app._reconcile_rows[1].source == "File modified"
        assert two in app._reconcile_overrides
        assert not app.journal.batches
