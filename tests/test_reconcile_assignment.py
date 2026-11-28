"""Batch scope and explicit timestamp assignment in earliest-date mode."""

import os
from datetime import datetime, timezone

import pytest
from textual.widgets import OptionList, Static

from conftest import wait_for_folder_load, wait_for_reconcile_load
from tui_renamer.app import RenamerApp
from tui_renamer.reconcile_ui import ChooseReconcileDateScreen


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
            assert (tmp_path / "2000-01-02-030405-b.txt").stat().st_mtime == wanted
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
