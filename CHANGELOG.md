# Changelog

## Unreleased

## 0.1.26

- Cancel obsolete JPEG XL decodes and reuse a bounded local WebP thumbnail cache.
- Read complete MP4 content-created dates and skip unrelated boxes when locating movie metadata.

## 0.1.25

- Stage each marked file's own timestamp from a chosen date source in earliest-date review.
- Show source coverage before staging, keep individual overrides, and leave missing or ambiguous dates in review.

## 0.1.24

- Open the confirmation for marked files or a range selection on the first Enter in earliest-date review.
- List ready changes and explain which marked files still need review. Keep the selection when returning without applying.

## 0.1.23

- List date choices in chronological order and label the recommendation.
- Preview an explicit minute-only choice in green with assumed seconds and preserve capture metadata.
- Show the photo's recorded, assumed, overridden, or unresolved timezone in Files.
- Allocate the next free filename second for duplicate timestamps while preserving the chosen file and capture times.

## 0.1.22

- Fill missing filename times from matching recorded capture timestamps before considering older filesystem clocks.
- Explain what each row needs in earliest-date review and require corroboration for close matches across minute boundaries.
- Offer neighbor estimates only when the evidence fits the filename, and show their supporting photos.
- Open the date picker at the first choice, support `j` and `k`, and preview the result of restoring the automatic choice.

## 0.1.21

- Show proposed filenames and collision suffixes directly in earliest-date review. Apply the active filename cleanup rules.
- Preview dates with a keyboard-first picker. Stage a date for one photo or explicitly assign it to the selection.
- Interpret unzoned clocks per photo or group, show recorded offsets, and review daylight-saving ambiguities.
- Filter completed and likely finished photos, remember completed work across restarts, and apply to visible files.
- Remove digits from original filename text while keeping generated timestamps and suffixes.

## 0.1.20

- Suggest estimated times from nearby numbered photos in earliest-date review.
- Show every planned date change and explain selected fields that will stay unchanged.

## 0.1.19

- Use complete matching timestamps when reconciling partial filename dates.
- Keep conflicting partial dates in review and preserve filename suffixes.

## 0.1.18

- Load earliest-date previews in the background and keep previews visible for unselected files.
- Show colored diffs and add earliest-date controls to Metadata and file times.
- Use `C` to stage one exact timestamp for the selection.

## 0.1.17

- Show earliest-date reconciliation in the file table with batch confirmation on Enter.
- Edit individual date sources and fields with `I`. Leave unresolved rows out of Apply.

## 0.1.16

- Review and reconcile the earliest filename, filesystem, or capture date with `R`.
- Inspect and override the proposed date per file before applying filename, filesystem, or optional capture metadata updates.
- Keep the highlighted file, scroll position, filters, sort, and unrelated staging after Apply and Refresh.

## 0.1.15

- Preserve the requested modified timestamp by applying filesystem dates after metadata writes.
- On macOS, set creation time in the system timezone without overwriting modification time.
- Invalidate filename-date previews after metadata and file-time writes.
- Reload timezone selections in the background, preserving staged names, locks, selection, and the highlighted file. Keep the previous timezone when loading is cancelled or fails.

## 0.1.14

- Guard deferred table updates against stale cursor positions during navigation and rebuilds.
- Reuse validated rename plans during refreshes and navigation instead of repeatedly scanning the folder.
- Load folders and metadata in the background with progress, up to four readers, and Esc/Cancel support.
- Keep the current table and staged work when a refresh is cancelled or fails. Discard stale results and disable file actions until loading finishes.

## 0.1.13

- Read JPEG XL capture dates from the Exif box, then exiftool, without the optional plugin.
- Preview JPEG XL with djxl. Reconstruct a JPEG when a jbrd box is present, otherwise decode at one-eighth scale. Use the plugin only when djxl cannot produce a preview.

## 0.1.12

- Offer HEIC and JPEG XL through the distro package manager instead of shipping them with rn.
- Show the preview on a short terminal. A 31-row window leaves the detail pane about 10 rows.

## 0.1.11

- Reuse one rename plan per refresh so moving through the file list stays responsive.

## 0.1.10

- Sort the file table by the resolved new name, ascending or descending. Folder order, neighbor warnings, and collision suffixes stay put.
- Show collision suffixes in the New column. A trailing `-NN` is the same base when another file shares that stem. A lone `holiday-01` keeps its suffix.
- Replace the Src column with Fit: `ok`, `rn`, or `dup` for names, and the date or file-time equivalents. The date source stays in the detail pane.
- Preview the first GIF frame, one ffmpeg frame for MOV, MP4, and M4V, JPEG XL with the optional `jxl` extra, and the embedded JPEG in Canon CR3.
- Write CR3 and JPEG XL capture dates and timezones with exiftool, the same way as HEIC and PNG.
- Add `python packaging/release.py` to publish the version tag and update the Homebrew tap after that version is on PyPI.

## 0.1.9

- Local System filename stamps use the system zone's daylight offset for the capture date. An October UTC time no longer shifts by today's standard offset.

## 0.1.8

- Filter and sort the file table with `f`, the Filter and sort button, or the command palette. Combine filters for missing capture dates, date disagreements, warnings, changed filenames, pending metadata, and extension.
- Search, navigation, and range selection follow the visible rows. Apply still includes hidden staged work and lists those targets in the confirmation.
- Group the main controls by action and show the current Apply and undo scope.

## 0.1.7

- Add a visible Use earliest date button and `E` shortcut to stage each file's earliest eligible date in its filename.
- Show the highlighted file's earliest date and source even with the detail pane hidden, plus a hint when a manually chosen date is newer.
- Keep filename staging separate from metadata writes and preserve locks, manual edits, and Apply confirmation.

## 0.1.6

- Update release version to v0.1.6.

## 0.1.4

- Photo review (`S`) with optional local Ollama vision. Ollama and the model are a separate install. `rn` does not download models at runtime. Real handwriting accuracy is not guaranteed.
- Ordered selectable name tags follow filename options. A whole-label recognized calendar day uses the ordinary YYYY-MM-DD-HHMMSS stamp.
- Original and related previews, ranked related files, and vim `j`/`k`/`q` in the overlay.
- Windows: skip unreadable pre-1970 file times, and restore on undo when the original name is blocked.

## 0.1.3

- HEIC and HEIF capture dates are read when the heif extra is installed. MOV, MP4, and M4V use the QuickTime creation date. That source is Q.
- Preview and zoom are remembered. Ctrl+0 resets them.
- `@` jumps to the previous warning.
- Install from PyPI (`tui-renamer`) or Homebrew (`gradipoo/tap/rn`).

## 0.1.2

- Space and visual mode update the selection in place. They no longer rebuild the file list or reset the scroll.
