# rn

![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)
![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)
![Made with Textual](https://img.shields.io/badge/made%20with-Textual-green.svg)

A fast, keyboard-driven terminal UI for batch renaming photos and files by EXIF date, timezone, and geodata, with live preview and undo.

![rn showing the file table, flags, options strip, and a color picture preview](docs/screenshot.png)

Run it inside the folder you want to rename, or pass a path. `rn` works on macOS, Linux, and Windows.

## Install

`rn` needs Python 3.12 or newer. Pictures use [textual-image](https://pypi.org/project/textual-image/), which is installed with the app. HEIC and JPEG XL are not part of the app. When your system packages them, View and session offers an install button.

Check the version you already have:

```bash
python3 --version
```

On Windows, if `python3` is missing, use the launcher:

```powershell
py -3.12 --version
```

### PyPI and Homebrew

```bash
pipx install tui-renamer
brew install gradipoo/tap/rn
```

Neither install includes HEIC or JPEG XL. The command name stays `rn`.

### Download a release

Prebuilt programs are attached to [GitHub Releases](https://github.com/Gradipoo/tui-renamer/releases) when a version tag such as `v0.1.15` is pushed.

| File | System |
| --- | --- |
| `rn-linux-x86_64` | Linux, 64-bit |
| `rn-windows-x64.exe` | Windows, 64-bit |
| `rn-macos-arm64` | macOS, Apple Silicon |

The Linux file is built on GitHub's current Ubuntu runner, so it needs a similarly recent glibc. Older distributions should use pipx or uv instead.

The macOS build is not signed or notarized. The first open is blocked until you allow it:

1. In Finder, right-click `rn-macos-arm64` and choose Open, then Open again.
2. Or, in Terminal: `xattr -d com.apple.quarantine rn-macos-arm64`

Windows SmartScreen may warn on the first launch because the file is not signed. Choose More info, then Run anyway.

Intel Macs are not in the release build. Use pipx or uv on those machines.

Make the Linux and macOS files executable (`chmod +x`) if the download did not keep that bit.

### macOS

Install Python 3.12 or newer with Homebrew if `python3 --version` is older, then install pipx:

```bash
brew install python@3.12
brew install pipx
pipx ensurepath
python3 --version
pipx install "git+https://github.com/Gradipoo/tui-renamer.git"
```

Or with uv:

```bash
uv tool install "git+https://github.com/Gradipoo/tui-renamer.git"
```

### Linux

On Arch:

```bash
sudo pacman -S python python-pipx
python3 --version
pipx install "git+https://github.com/Gradipoo/tui-renamer.git"
```

Arch's `python` package is a current 3.x. Stop if `python3 --version` is older than 3.12.

On other distributions, install Python 3.12 or newer and pipx from the package manager, then run the same `pipx install` command.

uv works the same as on macOS:

```bash
uv tool install "git+https://github.com/Gradipoo/tui-renamer.git"
```

### Windows

Install Python 3.12 or newer with the `py` launcher or winget, then pipx:

```powershell
py -3.12 --version
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
py -3.12 -m pip install --user pipx
py -3.12 -m pipx ensurepath
py -3.12 -m pipx install "git+https://github.com/Gradipoo/tui-renamer.git"
```

Or with uv:

```powershell
uv tool install "git+https://github.com/Gradipoo/tui-renamer.git"
```

Open a new terminal after `ensurepath` so `rn` is on `PATH`.

### Upgrade

Reinstall from git with `--force`:

```bash
pipx install --force "git+https://github.com/Gradipoo/tui-renamer.git"
uv tool install --force "git+https://github.com/Gradipoo/tui-renamer.git"
```

On Windows:

```powershell
py -3.12 -m pipx install --force "git+https://github.com/Gradipoo/tui-renamer.git"
uv tool install --force "git+https://github.com/Gradipoo/tui-renamer.git"
```

### HEIC

JPEG, PNG, GIF, WebP, BMP, and TIFF preview without an extra. GIF shows the first frame. HEIC and JPEG XL plugins are not installed with `rn`. Arch, Alpine, Fedora, openSUSE, and Void package one or both plugins, and the View and session group shows that package manager's install button. macOS Homebrew, Debian, and Ubuntu do not package them, so those systems have no button. A source checkout can still add them with `pip install -e ".[heif]"` or `pip install -e ".[jxl]"`. With the HEIC plugin, capture dates are read the same way as JPEG. Without it, those files keep their file times. JPEG XL capture dates come from the Exif box, then exiftool, and do not require the plugin. JPEG XL preview uses `djxl` when it is on `PATH`, and the optional plugin when `djxl` cannot produce a preview. Date and timezone writes use `exiftool`.

```bash
# Examples the app runs after you confirm. Your distro picks the command.
sudo pacman -S --needed python-pillow-heif
sudo dnf install python-pillow-jxl-plugin
```

MOV, MP4, and M4V show one frame when `ffmpeg` is on `PATH`. Without it, the caption says so. Canon CR3 previews the embedded JPEG and reads that JPEG's capture date, then `exiftool` if the preview has no date. A CR3 preview that is not a JPEG stays caption-only. Date and timezone writes use `exiftool`, the same as HEIC. Other camera RAW (CR2, NEF, ARW, DNG) is not previewed.

### From source

```bash
git clone https://github.com/Gradipoo/tui-renamer.git
cd tui-renamer
python -m venv .venv
source .venv/bin/activate
pip install -e .
rn
```

On Windows, activate with `.venv\Scripts\activate`. Use Python 3.12 or newer for that venv. Optional plugins stay out of that install unless you add `.[heif]` or `.[jxl]` yourself.

### Download a release

Prebuilt programs are attached to [GitHub Releases](https://github.com/Gradipoo/tui-renamer/releases) when a version tag such as `v0.1.15` is pushed.

| File | System |
| --- | --- |
| `rn-linux-x86_64` | Linux, 64-bit |
| `rn-windows-x64.exe` | Windows, 64-bit |
| `rn-macos-arm64` | macOS, Apple Silicon |

The Linux file is built on GitHub's current Ubuntu runner, so it needs a similarly recent glibc. Older distributions should use pipx or uv instead.

The macOS build is not signed or notarized. The first open is blocked until you allow it:

1. In Finder, right-click `rn-macos-arm64` and choose Open, then Open again.
2. Or, in Terminal: `xattr -d com.apple.quarantine rn-macos-arm64`

Windows SmartScreen may warn on the first launch because the file is not signed. Choose More info, then Run anyway.

Intel Macs are not in the release build. Use pipx or uv on those machines.

Make the Linux and macOS files executable (`chmod +x`) if the download did not keep that bit.

Pillow, piexif, and the IANA timezone data are included. `exiftool` and macOS `SetFile` are not.

## exiftool and birth time

JPEG and TIFF date and GPS tags are written with piexif. Video (`.mov`, `.mp4`, `.m4v`), HEIC, PNG, CR3, and JPEG XL need `exiftool` on `PATH` for date and timezone writes. GPS and description writes stay on JPEG and TIFF.

| System | Package | Command |
| --- | --- | --- |
| macOS | Homebrew | `brew install exiftool` |
| Arch | pacman | `sudo pacman -S perl-image-exiftool` |
| Debian, Ubuntu | apt | `sudo apt-get install -y libimage-exiftool-perl` |
| Fedora | dnf | `sudo dnf install -y perl-Image-ExifTool` |

On Windows, install [ExifTool](https://exiftool.org/) and put `exiftool` on `PATH`.

Birth time (the creation time photos apps show) is set on macOS with `SetFile` from the Xcode command line tools (`xcode-select --install`), and on Windows with the system file-time call. Linux updates mtime and metadata only. If `SetFile` is missing, macOS still updates mtime and EXIF.

## Usage

```bash
rn
rn ~/Pictures/trip
rn -d
```

`-d` appends a log to `renamer_debug.log` in the folder you opened.

`rn` reads the terminal. If stdin is not a terminal, it exits. On Linux it also exits if the terminal device goes away, so closing the window does not leave the process running.

Hidden files and `.json` sidecars are not listed. Sidecars are read when JSON mode is on. Sidecar lookup matches Google Takeout names, including `name.jpg.json`. Notes from scan review use `name.jpg.rn-notes.json` and are never used as Takeout dates.

## Photo review

`S` opens an optional review for the highlighted photo. Regular renaming is unchanged. Review does not start on its own. A related file is never required.

You can type chips by hand, or send the chosen image to a local [Ollama](https://ollama.com) vision model that you already installed and started. `rn` does not identify people from appearance, and it does not infer sensitive attributes. Manual names are fine. Related-file candidates are listed with labels (Likely, Possible, Unlikely). Size alone is never Likely. Lack of evidence is not disproven. You choose a related file if you want one. The folder is not analyzed in bulk.

Name chips stage an ordered suffix on the main New column as soon as you turn them on. Esc keeps that staging. The suffix is appended to the ordinary rename result. It is not a replacement for insert or the date and geo options. An empty ordinary stem plus tags becomes `tag1-tag2.ext` with no leading hyphen. Chip labels stay as typed. Lowercase, drop symbols, spaces to dashes, and dots to dashes apply to those tags in the New name, the same way they apply to the ordinary stem. Metadata is a separate control on a chip, off by default, and can be on without a filename tag. Images stay unchanged until you Apply on the main screen. Apply writes the notes sidecar, the rename, and any queued metadata. Opening, reading, toggling, or Esc does not write next to the photo. Existing capture dates are skipped unless you turn on overwrite in the overlay. Session undo records the renames and metadata snapshots from that Apply batch. It does not restore the contents of photo-review notes, and newly created notes may remain. It does not recover files after you quit. Locked files keep their locked name. S tags do not rename a locked row.

A year stays a year. Only a complete written calendar day can become capture metadata, using noon if you opt in. The same complete calendar day, as a whole chip label such as `Oct 20, 1994`, uses the ordinary `YYYY-MM-DD-HHMMSS` stamp in the filename. Date-only text uses 12:00. That noon is assumed, not a captured clock. A time already present in the written date is kept. A sentence that merely contains a date stays as text. Year, month, season, inferred, and unresolved ambiguous dates never become EXIF or a full timestamp. Filename recognition does not turn metadata on. Partial dates can still go in the sidecar and in a name you approve. Description writes JPEG/TIFF ImageDescription. Other types keep the text in the sidecar.

Reading is optional. On a local host, a saved vision model is read when you open `S`. First use shows installed vision models instead of a typing field. `rn` does not install Ollama, pull a model, start the server, or upload images on its own. Host defaults to `http://127.0.0.1:11434`. A host that is not loopback is never auto-uploaded. The first Read must be confirmed, because the image is sent to that host.

These tags were checked against the official library. They are not a handwriting-accuracy ranking, and we have not evaluated them on real scans.

| Pick | Command | Download (not runtime RAM) | License | Source |
| --- | --- | --- | --- | --- |
| Light | `ollama pull qwen3.5:2b` | about 2.7 to 3.1 GB | Apache License 2.0 | [qwen3.5:2b](https://ollama.com/library/qwen3.5:2b) |
| Default | `ollama pull gemma3:4b` | about 3.4 GB | Gemma Terms of Use | [gemma3:4b](https://ollama.com/library/gemma3:4b) |
| Larger | `ollama pull gemma4:e4b` | about 6.6 to 9.5 GB | Gemma Terms of Use | [gemma4](https://ollama.com/library/gemma4) |

`gemma3:270m` and `gemma3:1b` are text-only on the library page. Do not use those for a photo back. Official vision docs use `/api/generate` with an `images` array and a JSON `format` schema: [Vision](https://docs.ollama.com/capabilities/vision), [Generate](https://docs.ollama.com/api/generate). Installed models are listed with [GET /api/tags](https://docs.ollama.com/api/tags) and checked for vision with [POST /api/show](https://docs.ollama.com/api-reference/show-model-details) (`capabilities` includes `vision`). Discovery runs only against loopback. GPU notes: [Hardware](https://docs.ollama.com/gpu).

```bash
# your machine, not rn
# https://ollama.com/download
ollama serve
ollama pull gemma3:4b
```

In photo review, pick an installed vision model, or type an override and press Enter. `i` shows local installed vision models (a loaded mark when Ollama reports one). `j`/`k` move the focused chip row, related list, or model list without toggling or reading. `r` and the Original button always read the current photo. The first related candidate is previewed automatically. Highlighting another file only changes that comparison. `R` and the Related Read button read the highlighted file. Both sets of chips stay, with source on each chip. `x` cancels. `b` focuses related-file suggestions. `?` shows setup help. `q` or Esc keeps the staged name and returns to the file table. Esc first leaves a text field and keeps what you typed. In a text field, `j`, `k`, and `q` are ordinary characters. The live New name is shown in the overlay. The model name is stored in `scan.json` next to the view settings. Total system RAM, when readable, is a conservative hint only. It is not free RAM or GPU VRAM.

This path is not an accuracy claim. Mock tests check chips, sidecar rules, date precision, and the UI. They do not measure real handwriting recognition.

An empty folder still opens. Press `r` after you add files.

## Filters and sorting

Press `f`, click **Filter and sort**, or use the command palette. Combine filters
for missing embedded capture dates, date disagreements, warnings, changed
filenames, and pending metadata. All checked filters must match. An optional
extension filter accepts values such as `jpg` or `.JPG`.

Sort by filename, new name, embedded capture date, or warnings first. Descending
reverses the order. For warnings first, descending puts warnings last. New name
is the resolved name, including a collision suffix. Capture sorting always puts
files without an embedded capture date last. Filename dates, JSON dates, and
filesystem times do not count as embedded capture dates. Date disagreements and
warnings use the existing date inspection rules. Sorting does not change folder
order, neighbor warnings, or which file receives a collision suffix.

When two files would share a name, the New column shows the name Apply will use:
the first free name, then `-01`, `-02`, in folder order. A file already named
with a trailing `-NN` is the same base when another file in the folder has that
stem with or without the suffix. A lone `holiday-01.jpg` keeps `holiday-01`.
Selecting only the later file can still write `photo-01.jpg` while `photo.jpg`
stays unused, because the earlier file reserved the plain name. Apply checks the
disk again before renaming.

Search, next/previous navigation, and range selection follow the visible order.
`a` selects all visible files and preserves existing hidden selections. `A` clears
all selections. Filters preserve locks, manual names, and staged photo-review
work. Apply keeps its existing scope, including hidden staged work; confirmation
lists hidden targets. The view shows visible/total counts and hidden selections.
Reset in the panel restores all files and filename order. View filters and sorting
last for the current session only.

## Photo triage

In **Filter and sort**, turn on **Hide completed** to hide files with a saved successful
rename or reconciliation, and files you explicitly marked reviewed. Use **Mark reviewed**
on the highlighted row to record a decision without changing the photo. **Show all**
clears filters so you can find a completed file and **Reopen review**. Completion is
remembered across sessions. Undo and changes to the file or its sidecars put the affected
file back in the queue.

**Hide likely finished** is optional. It hides older photos whose complete filename date
agrees with their recorded capture clock, including a known offset, when no warnings or
staged edits need attention. Use **Needs date review (R)** or **Timezone needs review (R)**
to find unresolved rows regardless of completion history. The filter bar reports how many
files are hidden.

**Apply to visible files** reviews a batch limited to the displayed rows. Regular **Apply**
continues to use the mode’s normal selection and staging rules. Its confirmation lists
hidden targets if there are any.

## Pictures

`P` shows or hides the preview. That choice is remembered, and so is a zoom from `1` through `4`. Preview starts on, and there is no zoom, until you change them. Ctrl+0 resets both. Only the highlighted file is drawn. JPEG XL decoding runs in the background. Moving off a file stops an active `djxl` decode, and a bounded local WebP cache reuses completed thumbnails across launches. GIF, video, JPEG XL, and Canon CR3 follow the format rules in the install section. Video needs `ffmpeg` for a single frame. JPEG XL preview uses `djxl` when it is on `PATH`.

| Terminal | What you see |
| --- | --- |
| Kitty, iTerm2, WezTerm, and Sixel terminals | The picture |
| macOS Terminal, plain tmux, and terminals without those protocols | Half blocks |

If the picture cannot be drawn, the detail pane stays up and shows the file name, size, and dates. A detail pane under 24 columns or 12 rows hides the picture and says the pane is too small.

## Keys

| Key | Action |
| --- | --- |
| `1` / `2` / `3` / `4` | Zoom files, detail, options, or preview. The same key, or Esc, restores the split |
| Up/Down, `j`/`k` | Move |
| `f` | Filter files and choose table sorting |
| `/` | Find in the current name and the new name. Smart case: lowercase ignores case |
| Enter / Esc | Keep the match, or restore the row you started from |
| `n` / `N` | Next or previous match after a search. Otherwise the next or previous file that will change |
| `]` / `[` | Next or previous file that will change |
| Ctrl+G | Next match. Before a search is accepted, the status line says there is no search |
| `g` then `g` / `G` | First file / last file |
| PageUp / PageDown | Page |
| Space | Select or clear this file |
| `v` | Select a range with up and down |
| `a` / `A` | Select all visible / clear all selections |
| `d` `m` `o` | Add today's time, modified time, original (EXIF) time |
| `e` | Read times and location from a `.json` sidecar |
| `b` | Add the JSON location to the name |
| `t` | Timestamps at the start, or the end |
| `x` / `y` | Drop the original name / keep letters and spaces |
| `#` | Remove digits from the original filename text |
| `c` `s` `p` `.` | Lowercase, drop symbols, spaces to dashes, dots to dashes |
| `0` | Reset name options |
| Ctrl+0 | Reset preview and zoom |
| `!` / `@` | Next or previous warning |
| `i` | Edit this name. Enter stages. Esc cancels |
| `l` / `L` / `U` | Lock this file / lock selected / unlock all |
| Enter | Apply the current mode. Asks first |
| `D` | Filename date mode. Enter sets dates and EXIF |
| `R` | Earliest date mode. Enter reviews the batch |
| `I` | Edit the highlighted file in earliest date mode |
| `C` | Preview and stage a date for the highlighted file |
| `J` | Jump to the next visible file that needs date review |
| `Z` | Interpret unzoned clocks for the photo or its selection |
| Ctrl+T | Display reviewed timestamps in another zone |
| Ctrl+R | Mark the highlighted file reviewed or reopen it |
| Ctrl+Shift+F | Show all files |
| `M` | Set mtime mode. Enter sets times |
| `W` | Write the local time and timezone offset |
| `B` | Write JSON location into EXIF GPS |
| `T` | Choose a timezone |
| `P` | Show or hide the preview |
| `S` | Photo review for the highlighted image |
| `u` | Undo the last batch (this session only) |
| `r` | Reload the folder |
| `?`, `:`, Ctrl+P, `h`, F1 | Commands. Type to filter. `?` closes it, including from the filter |
| `q` | Quit |

While `g` is waiting, the status line shows `g then g: first file`.

Startup and Refresh folder read metadata in the background and show a completed
file count. Press Esc or click **Cancel loading** to stop, or `q` to quit. File
actions, including Apply, are unavailable while loading. A refresh keeps the
current table and staged work until the new folder is ready. Cancelling or a
failed read keeps that work. Press `r` to retry. A completed refresh keeps the
highlighted file, view settings, selections, locks, manual names, and photo-review
staging for files still present. Reads already in progress may finish after Cancel
and their results are discarded. Loading does not rename files or write metadata.

Timezone selection uses the same background loader while keeping selections,
manual names, locks, and the highlighted file. The new timezone takes effect only
after loading succeeds. Cancelling or a failed load keeps the previous timezone.

Press `E` or click **Use earliest date** in the rename options to stage one date
per file. The line below the file list shows the highlighted file's earliest
available date and source before you choose it, even with the detail pane hidden.
The button says **ON** while active. Each file uses its own earliest embedded
capture, enabled JSON sidecar, file creation, or file modification date. Filename
dates and today are excluded. Ties use a stable source label. With no eligible
date, the hint says “No date available” and no stamp is added.

Earliest turns off Date (today), Mod, and Orig. Turning any of those on turns
Earliest off; their existing combinations still work. Prefix/Suffix placement,
locks, manual edits, and batch scope work as usual. This only stages filenames.
Apply still asks for confirmation, and metadata and file-time write modes remain
separate.

Press `R` or choose **Earliest dates** in **Metadata and file times**. The
Files table keeps **File** and **New** together and adds the target date, zone,
source, changes, and review state. On a narrow pane, use `1` to give the table
more room or `2` for the full breakdown. The preview loads in the background.
You can move and select files while it reads metadata. Esc cancels the load.

**New** shows the filename Apply will use. When generated timestamps share a
second, `R` allocates the next free filename seconds in folder order. It reserves
existing stamps and the start of each other group, even for files outside the
selection. **Name +1s** shows an adjustment. File times and capture metadata
use the chosen timestamp. Cleanup, location, name tags, prefix or suffix placement,
and staged or locked
names carry over from Files. An enabled date stamp in `R` uses the reviewed
timestamp once. **Remove digits** affects the original filename text and leaves
generated date stamps, collision suffixes, and the extension intact. An empty
name keeps the original unless another rule supplies a usable stem.

When a filename contains only a date or minute, a matching recorded capture time
can supply the missing precision, even if a filesystem timestamp is earlier.
Capture clocks that differ by more than 15 seconds require review. An exact time
outside the filename's minute can be staged automatically when two recorded
sources agree within 15 seconds and both fall within 15 seconds of that minute.
An explicit minute-only choice uses `:00` for the filename and file times.
The green preview shows the change, and `-estimated` marks the assumed time in the
filename. Capture metadata is kept. Day-only choices can set file times.

The **State / action** column shows why a row needs review and which key to use.
`C` lists dates from earliest to latest by absolute time and labels the recommended
candidate. Use `j`/`k` or the arrow keys to preview a choice. Enter stages it for the
highlighted file. **Restore automatic choice** appears when an override exists
and previews what clearing the override will do.
Use **Assign to selection** to stage one exact timestamp across several photos.
With multiple files marked, **Use each file's own source** stages each
file's own timestamp from the chosen source. The picker shows how many marked
files have a usable date for each source. Missing or ambiguous dates stay in
review. Individual overrides take precedence. Use `I` to choose which fields change or
skip the file. **Needs review** rows stay out of Apply. Press `J` to move to the
next one.

**Photo zone** reports the recorded offset, folder assumption, photo override, or
unresolved timezone. `T` sets the folder default. `R` uses recorded EXIF and
QuickTime offsets when available. Use `Z` to interpret unzoned clocks
for the highlighted file or, when it is selected, its selection. Matching nearby
photo sequences can suggest an offset. If a daylight-saving clock occurs twice,
`C` offers both offsets. If a local clock never occurred, choose another source
or a different interpretation. Ctrl+T changes the display zone only. Its
conversion leaves pending filenames, file times, and metadata writes as staged.
Photo timezone overrides and the display zone last for the session.

**Suggested from neighbors** can appear in `C` or `I`. It uses the nearest
earlier and later images with the same numbered filename pattern, within ten
numbers on either side and thirty minutes apart. Estimates can set file times
and appear in filenames with `-estimated`. Capture metadata requires a reliable
source.

Space marks files for the batch. Enter opens the review for the selected files
or the whole folder if nothing is selected. The confirmation lists proposed
filenames, change counts by field, hidden targets, and files that still need
review. Press Yes to write. If the marked files have no ready changes, the
review explains why and keeps the selection.
Reconcile renames require filesystem hard-link support.

Apply and Refresh preserve the current mode, list position, filters, sort,
selection, and unrelated staging. The highlight follows a renamed file when
it remains visible. **Last result** lists completed changes and failures.

Controls are grouped by what they do:

| Group | Effect |
| --- | --- |
| Filename preview | Date stamps, sidecar names and locations, placement, timezone, and reset naming rules. These controls do not write files. |
| Filename cleanup | Optional text transformations. Collapsed initially; the title lists active transformations. |
| Staged edits and selection | Manual names, photo review, locks, selection, and discard manual name. Apply writes staged changes. |
| Metadata and file times | Choose filename-date, earliest-date, or file-time Apply mode. Write timezone and Write GPS each have their own confirmation. |
| View and session | Picture visibility, reset preview/zoom, and Refresh folder. |
| Batch bar | Pending Apply scope, Apply, the named Undo action, and Last result. Always outside the scrolling options. |

Less-used groups start collapsed. Click a group title, or focus it with Tab and
press Enter or Space. Existing shortcuts work while a group is collapsed. Active
cleanup settings and write modes remain visible in group titles. Toggles show ON
or off; Enter or Space toggles a focused option.

The batch bar counts actual pending renames, metadata files, notes files, hidden
targets, and selections. Filename previews alone do not queue a rename. Manual
names, frozen names, and photo-review staging can contribute targets without a
selection. Filters do not exclude hidden staged work from Apply. In filename-date
mode, no selection means all files; file-time mode requires a selection. Other
staged name and photo-review work waits until you leave those write modes.

Reset naming rules keeps manual names, locks, selection, and photo-review work.
Clear selection clears visible and hidden selections while keeping staged edits.
Discard manual name asks before clearing only the highlighted file's manual name;
it keeps locks and photo-review tags. Reset preview/zoom keeps filters and staged
work. Reset in Filter and sort only resets filters and sorting.

Wide terminals give the file table more space than the inspector. Narrow terminals
stack them; short narrow terminals show the table, with `2` for Detail and `4` for
Preview. Photo review keeps the proposed name and staging reminder above scrolling
content. Reading setup can collapse once a model is saved; Models opens it without
reading an image. Model selection, reading, and remote-host confirmation keep their
existing behavior.

The table uses readable states such as Preview, Selected, Manual name, Locked name, and Unchanged. Preview means the proposed name differs, not that Apply will rename it. Fit replaces the old date-source column. In rename mode, `ok` means the current name matches the resolved name, `rn` means it differs, and `dup` means a collision suffix was added. Filename dates use `ok`, `upd`, or `err`. File times use `ok` or `upd`. The detail pane still names the date source, and it spells out Fit, the warning, and the missing-metadata codes. It shows before/after names, date candidates, the winning source, timezone, geodata, and a character diff. Insertions are green. Deletions are red.

Esc closes find first, then leaves a zoomed pane, then leaves visual, filename date, or mtime mode.

`!` on a row means the timestamp you chose is not the oldest of modified and original. The `!` key jumps to the next warning, and `@` jumps to the previous one.

MOV, MP4, and M4V can use a QuickTime creation date, an MP4 content-created date, or a movie header timestamp. These embedded sources are labeled Q. A date without an offset uses the selected timezone and is marked as assumed. A video with no capture date is not marked as missing EXIF. `exiftool` is only a fallback for reading those files, and it is still required to write video, HEIC, PNG, CR3, and JPEG XL dates. JPEG XL dates are read from the Exif box, then exiftool, without the plugin. Preview uses `djxl` when it is on `PATH`.

Locked names stay put when you change toggles. A manual edit is used until you lock that file. Refresh retains selection, locks, manual names, and photo-review staging for files still present.

Filename dates understand `2024-01-31-142500`, `IMG_20240131_142500`, `2024-01-31 14.25.00`, `2024-01-31_1425`, `20240131`, `20240101T123456`, subsecond timestamps, app conventions (such as `IMG-YYYYMMDD-WA0001` or macOS/Android screenshots), and natural written days (such as `October 20, 1994` or `1994-Oct-20`). A date with no time becomes 12:00, unless the file's calendar day already matches, in which case the clock is left alone. If two files land on the same second, the later one is nudged by one second.

Undo remembers recorded rename steps and metadata snapshots until you quit. Its
button names the most recent recorded batch. JPEG and TIFF EXIF is restored from
the previous segment. Files written with `exiftool` are copied to a temp folder
first. If that copy fails, metadata bytes cannot be restored; file times can still
be restored. Photo-review notes contents are not backed up, and newly created
notes may remain after undo.

After Apply, metadata writes, or undo, **Last result** opens a scrollable report of
affected files, successful changes, skipped writes, collisions, failures, and undo
coverage. It is also available through Commands. A partial failure does not erase
successful changes from the result or the session journal. Failed work is not
automatically retried. Check the result and re-stage the work you want to retry.
Results and undo history last only for the current session.

## Release

Bump the version in `pyproject.toml` and add a matching `## <version>` heading to `CHANGELOG.md`. Commit that, then from the repository root:

```bash
python packaging/release.py
```

The command pushes the `v<version>` tag. GitHub Actions builds the binaries, publishes the GitHub release, and uploads that version to PyPI. The command waits until that exact version is on PyPI, then updates `Formula/rn.rb` on `main` in the Homebrew tap and pushes it. Binary builds finish on their own.

Before the first run, `brew tap gradipoo/tap` must already exist on this machine, and that checkout must be able to push to `Gradipoo/homebrew-tap`.

When tag pushes are unavailable, create a branch named `release/<version>` from
the reviewed commit, for example `release/0.1.15`. The release workflow verifies
that the branch matches the package version and changelog, then publishes PyPI
and creates the matching GitHub tag and binary release. Ordinary branch pushes
do not publish. This route still requires updating the Homebrew formula after
PyPI has the source archive and its checksum.

## License

Copyright (C) 2026 Gradipoo.

GNU General Public License v3.0. You can use, change, and share this program. If you distribute a modified version, or a program that includes this code, that program must also be under GPLv3 and you must offer the source. See [LICENSE](LICENSE).
