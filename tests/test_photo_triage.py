"""Review a mixed folder using temporary fixtures and the keyboard workflow."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import piexif
from PIL import Image
from textual.widgets import Input, OptionList, Static

from conftest import wait_for_folder_load, wait_for_reconcile_load
from tui_renamer.app import ConfirmScreen, FileTable, RenamerApp, TimezoneScreen
from tui_renamer.core import FileFacts, RenameRules, preview_name
from tui_renamer.metadata import read_exif, write_image_exif_datetime
from tui_renamer.table_view import TableView, likely_finished
from tui_renamer.triage import load_completed


def photo(path: Path, moment: datetime, *, recorded: bool = True) -> None:
    Image.new("RGB", (8, 8)).save(path)
    assert write_image_exif_datetime(path, moment)
    if not recorded:
        fields = piexif.load(str(path))
        for tag in (36880, 36881, 36882):
            fields["Exif"].pop(tag, None)
        piexif.insert(piexif.dump(fields), str(path))
    os.utime(path, (1700000000, 1700000000))


def test_remove_digits_preserves_generated_stamp_and_extension() -> None:
    rules = RenameRules(remove_digits=True, add_datetime=True, datetime_stamp="2020-01-02-030405")
    assert preview_name("Lake 01.v2.jp2", FileFacts(), rules) == "2020-01-02-030405-Lake .v.jp2"
    rules.add_datetime = False
    assert preview_name("123.jp2", FileFacts(), rules) == "123.jp2"


async def test_r_names_follow_cleanup_and_keep_the_allocated_second(tmp_path: Path) -> None:
    for filename in ("2010-01-02-030405-LAKE1.txt", "2010-01-02-030405-LAKE2.txt"):
        path = tmp_path / filename
        path.write_text("fixture")
        os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(80, 36)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("down", "space", "c", "#", "t", "R")
        await wait_for_reconcile_load(app, pilot)
        assert app._cursor == 1 and app.selected == {1}
        expected = "lake-2010-01-02-030406.txt"
        assert "new" in [key.value for key in app.query_one(FileTable).columns]
        assert app.preview_for(1) == expected
        assert expected in app._detail_text().plain
        await pilot.press("enter")
        assert isinstance(app.screen, ConfirmScreen)
        assert expected in app.screen.question
        await pilot.press("y")
        await wait_for_reconcile_load(app, pilot)
        assert (tmp_path / expected).exists()
        assert app.files[app._cursor].name == expected
        assert app.preview_for(app._cursor) == expected


async def test_mixed_zones_and_display_do_not_change_the_apply_instant(tmp_path: Path) -> None:
    central = timezone(timedelta(hours=-6))
    pacific = timezone(timedelta(hours=-8))
    files = [tmp_path / name for name in ("IMG_0100.jpg", "IMG_0101.jpg", "TRIP_0001.jpg")]
    clocks = [
        datetime(2020, 1, 2, 10, 20, 5, tzinfo=central),
        datetime(2020, 1, 2, 10, 22, 5, tzinfo=central),
        datetime(2020, 1, 2, 8, 25, 5, tzinfo=pacific),
    ]
    for index, (path, clock) in enumerate(zip(files, clocks, strict=True)):
        photo(path, clock, recorded=index != 1)
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        assert [row.offset for row in app._reconcile_rows] == ["-06:00", "+00:00", "-08:00"]
        assert app._reconcile_zone_cell(0).plain == "Recorded -06:00"
        assert app._reconcile_zone_cell(1).plain == "Unresolved · Assumed UTC"
        assert app._reconcile_rows[1].status == "Needs review"
        assert not likely_finished(files[1].name, app.facts_for(files[1]))
        await pilot.press("J")
        assert app._cursor == 1
        await pilot.press("Z")
        assert isinstance(app.screen, TimezoneScreen)
        assert app.screen.suggested_offset == "-06:00"
        app.screen.query_one(Input).value = "America/Chicago"
        await pilot.pause()
        await pilot.press("enter")
        await wait_for_reconcile_load(app, pilot)
        assert app._cursor == 1
        row = app._reconcile_rows[1]
        assert row.status == "Update" and row.offset == "-06:00"
        assert row.moment.timestamp() == clocks[1].timestamp()

        await pilot.press("ctrl+t")
        assert isinstance(app.screen, TimezoneScreen)
        app.screen.query_one(Input).value = "UTC"
        await pilot.pause()
        await pilot.press("enter")
        assert "Display only  2020-01-02 16:22:05 +00:00" in app._detail_text().plain
        assert app._reconcile_rows[1].change == row.change
        assert app._reconcile_zone_cell(1).plain == "Override America/Chicago"
        assert app._reconcile_zone_cell(2).plain == "Recorded -08:00"
        await pilot.press("space", "enter", "y")
        await wait_for_reconcile_load(app, pilot)
        updated = tmp_path / row.new_name
        assert updated.stat().st_mtime == clocks[1].timestamp()
        assert read_exif(updated).offset_text == "-06:00"
        assert files[0].exists() and files[2].exists()


async def test_c_offers_both_dst_offsets_and_enter_stages_one_photo(tmp_path: Path) -> None:
    for filename in ("2020-11-01-013000-first.txt", "2020-11-02-100000-second.txt"):
        path = tmp_path / filename
        path.write_text("fixture")
        os.utime(path, (1700000000, 1700000000))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "America/Chicago"
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("a", "R")
        await wait_for_reconcile_load(app, pilot)
        assert app._reconcile_rows[0].status == "Needs review"
        await pilot.press("C")
        options = app.screen.query_one("#choose-date-source", OptionList)
        assert options.highlighted == 0
        assert "Restore automatic choice" not in app.screen.choices
        first = next(
            index for index, label in enumerate(app.screen.choices) if "first occurrence" in label
        )
        options.highlighted = first
        await pilot.press("j", "enter")
        assert app.selected == {0, 1}
        assert set(app._reconcile_overrides) == {app.files[0]}
        assert app._reconcile_rows[0].offset == "-06:00"
        assert not app.journal.batches


async def test_review_persists_across_restart_and_external_edits(tmp_path: Path) -> None:
    before = tmp_path / "img1.txt"
    after = tmp_path / "img.txt"
    other = tmp_path / "img2.data"
    before.write_text("first")
    other.write_text("second")
    view = TableView(filters=frozenset({"hide_completed"}), extension="txt")
    app = RenamerApp(tmp_path)
    async with app.run_test(size=(100, 38)) as pilot:
        await wait_for_folder_load(app, pilot)
        app.table_view = view
        app.refresh_view()
        await pilot.press("#")
        app.action_apply_visible()
        await pilot.press("y")
        assert after.exists() and other.exists()
        assert app._visible == []
        assert set(load_completed(tmp_path)) == {after.name}

    reopened = RenamerApp(tmp_path)
    reopened.table_view = view
    async with reopened.run_test(size=(100, 38)) as pilot:
        await wait_for_folder_load(reopened, pilot)
        assert reopened._visible == []
        after.write_text("externally edited")
        await pilot.press("r")
        await wait_for_folder_load(reopened, pilot)
        assert [reopened.files[index] for index in reopened._visible] == [after]
        reopened.action_mark_reviewed()
        assert reopened._visible == []
        reopened.action_show_all_files()
        assert len(reopened._visible) == 2
        assert reopened.query_one("#view-reviewed").label == "Reopen review"
        reopened.action_mark_reviewed()
        assert load_completed(tmp_path) == {}


async def test_failed_reconcile_stays_visible_and_undo_reopens_success(tmp_path: Path) -> None:
    for filename in ("alpha.txt", "beta.txt"):
        path = tmp_path / filename
        path.write_text("fixture")
        os.utime(path, (946684800, 946684800))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    app.table_view = TableView(filters=frozenset({"hide_completed"}))
    async with app.run_test(size=(120, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        targets = [tmp_path / row.new_name for row in app._reconcile_rows]
        await pilot.press("enter")
        assert isinstance(app.screen, ConfirmScreen)
        targets[0].write_text("occupied during confirmation")
        await pilot.press("y")
        await wait_for_reconcile_load(app, pilot)
        assert (tmp_path / "alpha.txt").exists()
        assert targets[0].read_text() == "occupied during confirmation"
        assert targets[1].exists()
        assert set(load_completed(tmp_path)) == {targets[1].name}
        assert (tmp_path / "alpha.txt") in [app.files[index] for index in app._visible]
        await pilot.press("u")
        await wait_for_reconcile_load(app, pilot)
        assert load_completed(tmp_path) == {}
        assert (tmp_path / "beta.txt") in [app.files[index] for index in app._visible]


async def test_likely_finished_filter_uses_recorded_capture_clock(tmp_path: Path) -> None:
    clock = datetime(2020, 1, 2, 10, 20, 5, tzinfo=timezone(timedelta(hours=-6)))
    exact = tmp_path / "2020-01-02-102005-exact.jpg"
    similar = tmp_path / "2020-01-02-102006-similar.jpg"
    unzoned = tmp_path / "2020-01-02-102005-unzoned.jpg"
    for path in (exact, similar, unzoned):
        photo(path, clock, recorded=path != unzoned)
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    app.table_view = TableView(filters=frozenset({"hide_likely"}))
    async with app.run_test(size=(100, 38)) as pilot:
        await wait_for_folder_load(app, pilot)
        assert {app.files[index] for index in app._visible} == {similar, unzoned}
        assert load_completed(tmp_path) == {}


async def test_choose_minute_previews_green_assumed_seconds_and_keeps_capture(tmp_path: Path):
    source = tmp_path / "2020-01-02-1432-photo.jpg"
    captured = datetime(2020, 1, 2, 14, 32, 47, tzinfo=timezone.utc)
    photo(source, captured)
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    async with app.run_test(size=(100, 40)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("R")
        await wait_for_reconcile_load(app, pilot)
        await pilot.press("C")
        assert app.screen.choices[0].startswith("Filename")
        assert "14:32:00" in app.screen.choices[0] and "seconds assumed" in app.screen.choices[0]
        assert "14:32:47" in app.screen.choices[1] and "Recommended" in app.screen.choices[1]
        target = tmp_path / "2020-01-02-143200-estimated-photo.jpg"
        preview = str(app.screen.query_one("#choose-date-preview", Static).render())
        assert target.name in preview and "Capture metadata excluded" in preview
        await pilot.press("enter")
        row = app._reconcile_rows[0]
        assert row.change and row.change.target == target and not row.change.capture
        cell = app._reconcile_table_rows()[0][app._column_keys().index("new")]
        assert cell.style == "green" and "143200" in cell.plain
        assert source.exists() and not target.exists()
        await pilot.press("enter", "y")
        await wait_for_reconcile_load(app, pilot)
        assert target.exists() and read_exif(target).naive == captured.replace(tzinfo=None)


async def test_duplicate_seconds_skip_occupied_midnight_and_keep_media_clocks(tmp_path: Path):
    clock = datetime(2020, 1, 2, 23, 59, 59, tzinfo=timezone.utc)
    first, second = tmp_path / "frame-a.jpg", tmp_path / "frame-b.jpg"
    occupied = tmp_path / "2020-01-03-000000-other.jpg"
    photo(first, clock)
    photo(second, clock)
    photo(occupied, clock + timedelta(seconds=1))
    app = RenamerApp(tmp_path)
    app.rules.source_tz = "UTC"
    target = tmp_path / "2020-01-03-000001-frame-b.jpg"
    async with app.run_test(size=(128, 42)) as pilot:
        await wait_for_folder_load(app, pilot)
        await pilot.press("G", "space", "R")
        await wait_for_reconcile_load(app, pilot)
        index = app.files.index(second)
        assert app._reconcile_rows[index].new_name == target.name
        assert app._reconcile_rows[index].hint == "Name +2s"
        await pilot.press("C")
        assert target.name in str(app.screen.query_one("#choose-date-preview", Static).render())
        await pilot.press("escape", "enter")
        assert target.name in app.screen.question
        await pilot.press("y")
        await wait_for_reconcile_load(app, pilot)
        assert first.exists() and occupied.exists()
        assert target.stat().st_mtime == clock.timestamp()
        assert read_exif(target).naive == clock.replace(tzinfo=None)
        assert app.preview_for(app.files.index(target)) == target.name
        await pilot.press("u")
        await wait_for_reconcile_load(app, pilot)
        assert second.exists() and not target.exists()
