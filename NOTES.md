# Notes

## Discovered facts

- Repo was empty. `origin` is `git@github.com:Gradipoo/tui-renamer.git`.
- Python floor is 3.12. `textual-image[textual]` is a normal dependency. `pillow-heif` is the `heif` extra and `pillow-jxl-plugin` is the `jxl` extra. Neither is installed by the Homebrew formula or the default pipx install. The View group offers a distro package-manager command when that distro ships the plugin. Video previews need `ffmpeg` on PATH. Canon CR3 preview and capture date come from the embedded PRVW JPEG, then exiftool. JPEG XL capture dates come from the Exif box, then exiftool, and do not require the plugin. Preview uses `djxl` when it is on PATH. CR3 and JPEG XL date and timezone writes use exiftool, like HEIC. GPS and description stay on JPEG and TIFF.
- This machine: `.venv` is Python 3.11 and cannot install textual-image. Tests use `.venv314` (Homebrew 3.14). `.venv*/` is gitignored.
- Do not import `textual_image.widget` at import time. It probes the terminal. `cli.main` calls `warm_image_widget()` after the tty check, and that function skips itself when `PYTEST_CURRENT_TEST` is set.
- CI tests Python 3.12 and 3.13 on Ubuntu, macOS, and Windows. Lint stays on 3.12.
- Install: `python -m pip install -e ".[dev]"` from a venv.
- Test: `python -m pytest`
- Lint: `ruff check .` and `ruff format --check .`
- Entry point: `rn` -> `tui_renamer.cli:main`
- Modelled on Gradipoo/tui-jxl-converter: src layout, textual>=3, GPL-3.0-only, pytest-asyncio auto, ruff E/F/I/UP, line length 100, CI on Ubuntu/macOS/Windows, PyInstaller on tag `v*`.
- Non-tty stdin exits 1 with `Error: rn needs a terminal.`
- Linux: every 0.5s, if `/proc/self/fd/<stdin>` ends with ` (deleted)`, exit.
- `tzdata` is a dependency so zoneinfo works on Windows.
- `exiftool` and macOS `SetFile` stay external. JPEG/TIFF use piexif.
- Offset tags: 36880 OffsetTime, 36881 OffsetTimeOriginal, 36882 OffsetTimeDigitized. Read OffsetTimeOriginal, then OffsetTime, from the Exif IFD (0x8769).
- Undo is session-only. Temp copies live under the system temp dir and are removed on exit.

## Project overrides

None.

## Known gotchas

- The Homebrew tap checkout at `$(brew --repo gradipoo/tap)` must stay on `main`. A leftover checkout of `codex/fix-rn-016-checksum` made `brew upgrade rn` keep installing 0.1.6 after main had 0.1.8. `brew info rn` reads that checkout, not GitHub, until the branch is switched back. `python packaging/release.py` checks out tap `main` and fast-forwards it before writing `Formula/rn.rb`.
- The `textual-image` Homebrew resource must be a wheel. Its sdist needs `uv_build`, and `brew upgrade rn` installs resources with `--no-binary`, so the source tarball fails.

- Resize handlers must use both dimensions from the Resize event and update layout classes even during a table rebuild. The app size can still reflect the previous terminal height. Reproduce compact layouts without optional metadata tools, whose startup message consumes extra rows.
- Column fitting waits for queued cursor highlights instead of rebuilding from an outdated app cursor. Completing a rebuild reconciles movement that arrived while highlights were suppressed. Ignore stale highlights whose row or key no longer matches the live table, and highlights from detached tables during shutdown.
- Explicit table navigation invalidates deferred scroll restoration. A late restore from before filtering or sorting can otherwise move the highlight offscreen, even when the selected file and row are correct. Each rebuild also invalidates older restores, including rebuilds at scroll zero. Changing filters or sort order resets the previous viewport before rebuilding and reveals the selected file afterward.
- Toggle existing photo-review chip buttons in place. Replacing them on every press loses focus and can drop queued presses while old widgets are being removed.

- `datetime.fromtimestamp` on Windows raises `OSError: [Errno 22]` for some pre-1970 `st_birthtime` values after a written-day capture write. `utc_from_timestamp` returns None instead of crashing inspect/preview.
- Windows `Path.rename` refuses to replace an existing destination. Journal undo uses `os.replace`, then copy plus unlink if replace is blocked (file in use). Undo also drops the preview widget and cache first so the image file is not held open.
- `piexif.load` on a JPEG Pillow just saved still returns a tiny EXIF blob, so "no exif" is not the same as `had_exif is False`.
- Filename date planning uses `source_tz is None` for the system zone. Passing the local tzinfo is not the same call. Rename stamps through `resolve_tz(None)` use the system zone's offset on the capture date, not today's fixed offset.
- The dashed timestamp strip (`YYYY-MM-DD-HHMMSS` at either end) always runs, even when every toggle is off.
- `Widget.remove()` only schedules a prune. The id stays until that finishes. Await the removal before mounting another widget with the same id, or Textual raises `DuplicateIds`.
- A Textual `Checkbox` or `Button` is 3 lines tall because of its border. Forcing `height: 1` paints only the top border. Use `compact=True`, or a one-line label, and give the strip enough height for its border plus those lines.
- Agent shells set `NO_COLOR=1`. Textual then applies a monochrome filter, so `export_screenshot` is gray even when rsvg-convert is used. Clear `NO_COLOR` before constructing the app. Headless `AutoImage` is the unicode dot renderer. The screenshot script assigns `HalfcellImage` instead.
- Name/New widths must be computed after layout. Zoom only changes CSS, so `_fill_table` during the keypress still sees the old pane. Fit from `call_after_refresh`. Do not hook `FileTable.on_resize`: the find bar changes height and a refill there fights the cursor.
- Preview refuses the picture only when the detail pane is under 8 rows or 24 columns. A 31-row terminal leaves that pane about 10 rows. The image height is the pane height minus 4, capped at 8, so the caption and border still fit.
- Arrow keys schedule column fitting. Synchronous refresh, selection painting, and side-panel updates share one validated name plan. Never keep that scoped plan across an await or a rule/staging mutation. `_names_key` walks every file; loops must consume the resolved list instead of calling `preview_for` per file. Cache callable identity with the underlying function, not `id(self.facts_for)`: bound method objects are temporary. `_fit_table_columns` returns when the pane width, mode, and cached name plan are unchanged.
- Startup and user-requested refresh use `folder_load.load_folder` through a Textual thread worker. It reads a snapshot with four reader threads, bounded to four pending reads, and posts throttled progress plus a generation-tagged result. Pillow plugins are registered before readers start. Only the UI thread installs the full snapshot. Esc/Cancel invalidates the generation and retains current files and staging; late results never replace a newer load. Running reads may finish after cancellation. Folder enumeration uses `list_files(strict=True)` so errors cannot replace the current table with an empty snapshot. Post-write Apply/undo reconciliation still reloads synchronously.
- Deferred table callbacks must check the cursor against both live row count and `_visible` before indexing. A cursor watcher may not have clamped an old coordinate after rows change.
- Do not `clear()` the file table on selection or visual moves. `clear()` resets scroll, and the highlight it posts (often row 0) is handled after `_rebuilding` drops, so visual mode treats it as a new range and rebuilds again. Update those cells in place. A real rebuild keeps `_rebuilding` set until `call_after_refresh`, and restores scroll after the cursor watcher. Do not schedule a scroll restore of `(0, 0)`; a deferred one can wipe a later scroll on slow CI.
- QuickTime dates come from `com.apple.quicktime.creationdate` when that string has a timezone, otherwise `mvhd` (1904 epoch, UTC). Letter Q does not set `has_exif`. HEIC uses the EXIF reader only when `heif_ready()` is true. The top-level box walk must seek back to the payload. The header read is 16 bytes, and a normal box header is 8.
- Preview and zoom are stored in `view.json` under the platform config dir (`~/Library/Application Support/rn` on macOS). Tests patch `tui_renamer.view_config.config_dir`. A failed write must not block the key. The previous-warning key is `@`, which Textual normalizes to `at`.
- Scan notes live in `<image.name>.rn-notes.json` with `"format": "rn-notes"` (version 2, still loads 1). `load_facts` skips those files when looking up Google Takeout JSON. Ollama is POST `/api/generate` with `images` and a JSON schema. Local discovery is GET `/api/tags` plus POST `/api/show` for `vision` capability, loopback only. Loaded models are GET `/api/ps`. Capture EXIF is only a written calendar day (optional noon). Year, month, season, inferred, and ambiguous dates never become EXIF. Description is JPEG/TIFF ImageDescription. Recommended tags (checked on the official library, not accuracy-tested): light `qwen3.5:2b`, default `gemma3:4b`, larger `gemma4:e4b`. `gemma3:270m` and `gemma3:1b` are text-only. Tests use `MockBackend` only. Photo review auto-reads a saved local vision model on open. It never auto-uploads to a remote host. Related candidates use filename partners, close stems, numeric neighbors, and comparable clocks. Capture closeness uses `has_exif` capture candidates, not `origtime` (macOS birth fallback). mtime and birth stay labeled as file times. Size and time-only clues are never Likely. Within a tier, rank is strength then name. Existing-capture skip uses `has_exif`, not macOS birth time. Highlighting a related file updates the comparison thumbnail only. The first candidate is previewed. `r` reads the original. `R` reads the highlight. Name chips are on/off and stage `scan_suffix` immediately. Metadata is a separate toggle. Overlay Accept is gone. Notes sidecars write on Apply. Lock freezes the proposed name, including ignoring subsequent S suffix changes. A metadata-only Apply writes notes, but undo may leave a newly created sidecar. Batch notes preserve this limitation in the result and undo report. Photo review `j`/`k` move the focused list. `q` closes the overlay. Esc leaves a text field first. S name chips store raw labels in `scan_suffix`. Filename format toggles run through `format_scan_parts`/`clean_filename` at preview. Apply stores formatted `scan_accepted` and sidecar `name_suffix` for strip/remap. Session bits stay raw. Written calendar-day chips in a name use `filename_clock_text` (`YYYY-MM-DD-HHMMSS`). Date-only uses 12:00. That noon is assumed. Partial, inferred, and uncertain dates stay as chip text. Whole-label English/ISO calendar days (`parse_whole_calendar_day`) stamp tokens, typed labels, and stored suffix strings. Substring dates in a sentence do not. Filename parse does not set `use_meta`.
- File-table rows use `_visible` to map display positions to canonical `self.files` indexes. Selection, locks, manual names, date plans, and batch execution keep canonical indexes. Never reorder `self.files` to sort the table: it changes collision suffix order and neighbor warnings. Search and visual ranges follow `_visible`.

- Headless tests that expect a populated table must explicitly await `wait_for_folder_load` from `tests/conftest.py`. `pilot.pause()` only waits for UI idle, which can precede worker completion on Windows/Python 3.12. Background-loading tests deliberately control their reader events instead.

- Set filesystem times after all metadata writes. Both piexif and exiftool can change mtime when writing tags. Invalidate cached filename-date plans after time or metadata writes so reopening date mode does not show the old current timestamps.
- macOS SetFile accepts local wall time. The birth-time helper uses only `-d` with `moment.astimezone()`; `-m` would overwrite the precise mtime already set by `os.utime` and shift it when the selected zone differs from the system zone.
- Timezone selection reloads with a pending rules copy. Commit the zone only after a successful background read. Timezone selection, Refresh, and post-write reloads remap canonical selection, manual names, locks, and the cursor by file path. Post-write reloads can follow successful renames and clear only the name staging they applied. Filename-date and file-time Apply keep their modes active for review.

- Earliest-date reconciliation uses one reviewed instant per file. The review
  rechecks the source revision and sidecar before writing. Date-only and
  minute-only choices can set file times after an explicit choice, but keep the
  original filename and cannot become capture metadata. Reconcile renames and
  their undo use an exclusive hard link followed by unlink to avoid replacing an
  occupied destination. An unsupported filesystem fails that rename before
  writing timestamps for the file.
  For a partial filename, compare all recorded capture candidates before using
  file times. A matching capture can supply missing seconds. A near-minute match
  requires two corroborating capture sources. Conflicting capture times stay in
  review, and neighbor estimates must fit the filename's known day or minute.

- The earliest-date preview has its own cancellable metadata worker. Wait for
  `wait_for_reconcile_load` in headless tests before reading planned changes.
  Table previews include all files. Apply uses only the current batch scope, and
  `C` stages one date by path. Its explicit batch action is the only shared
  assignment. Neither changes selection.

- Earliest dates use recorded capture offsets per file. `Z` interprets unzoned
  clocks, and Ctrl+T affects the display only. Exact instants can be rendered
  during a fall-back hour. Unzoned clocks require an explicit offset choice
  when they land in a fold. Compare known instants by timestamp throughout
  recommendation and staging.
- Triage completion is stored in `triage.sqlite3` under the platform config
  directory, keyed by folder and filename. Matching file and sidecar revisions
  are required to hide a row. Failed operations and undo clear affected records.
  The likely-finished heuristic is independent of completion records.


- `R` reserves filename seconds for the whole folder before choosing duplicate
  stamp adjustments. The allocator groups the filename's local wall times and
  keeps the chosen instant for file times and metadata. Reuse existing allocated
  seconds within the group after a partial Apply. The date picker uses the same
  plan, including occupied seconds outside the current selection.
- An explicitly selected filename minute can produce a stamp with `:00` and
  `-estimated`. Keep the marker when renaming without reliable capture evidence
  so a later filename-date write cannot turn the assumed clock into capture EXIF.

- In earliest-date review, a bulk source choice resolves per file from the
  current snapshot each time the plan is rebuilt. Keep missing and ambiguous
  sources out of Apply. An individual override takes precedence, and rename
  reloads remap the source choice to the new path.
