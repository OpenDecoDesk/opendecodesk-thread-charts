# OpenDecoDesk Thread Charts

A small desktop app for building the thread charts your embroidery software picks colors from, and for
keeping the same chart in both **Hatch** (`.tch`) and **ELD** (`.tdb`) without retyping a color.
Open any chart on the left, pick threads, copy them into a new or existing chart on the right, and
save it in either format. Everything stays on your computer.

![The Thread Charts window: a source chart on the left, the chart being built on the right, Copy between them](docs/screenshot.png)

- **Left, the source:** **Browse…** for a `.tch` or `.tdb` chart, including the charts ELD comes with
  (or type a path and press Enter). **Filter** narrows the list as you type, by thread number or name.
  Select threads with Shift-click, and Cmd-click (Ctrl-click on Windows); Cmd/Ctrl+A selects every
  thread showing.
- **Sort** either list by clicking a column heading: once for ascending, again for descending, a third
  time for the chart's own order. Sorting the right-hand list only changes what you see; the chart is
  saved in its own order. Threads copied from a sorted list go over in the order they show.
- **Copy ▶** (or double-click a thread) adds the selected threads that are showing to the end of
  the chart on the right. Each one keeps its number, name and color. A thread whose number is already
  in that chart is skipped, never added twice, and the message at the bottom says which were skipped
  (the first 20, if there are more).
- **Right, the destination:**
  - **Browse…** opens a chart to add to, for example to add new cones after an order. It's saved in
    its own format.
  - **New** starts an empty chart. Pick **ELD** or **Hatch** for it.
  - **Name** is the file name, and for ELD also the name the chart is listed under. Start it with
    `00 ` to put your chart at the top of ELD's list.
  - **Edit…** (or double-click a thread, or select it and press Enter) changes one thread: its
    number, name, brand and color. Pick the color with your system's color picker (**Pick color…**),
    or type red, green and blue (0–255) or a hex value like `#C86438`; the swatch shows the result.
    The number must be digits only and not already in the chart. For a Hatch chart, the name and brand
    can't contain a comma.
  - **Remove** takes the selected threads out.
  - **Save** writes the chart. An opened chart saves in its own folder. A new one asks for a folder
    the first time. If you change the Name, it's saved under the new name and the old file is left
    as it was. It asks before replacing any other file.
- It asks before throwing away unsaved changes (on New, Browse or closing the window), and it remembers
  the last source chart, the folder and the format.

### Updates
When a released build opens, it asks GitHub whether this project has a newer release (that request is all it
sends; nothing about you or your files). If there is one, a bright orange **`Click Here to Update to <version>`**
button appears at the top right. Clicking it downloads the release, checks it against the size and SHA-256 GitHub
lists, puts it in place of the copy you're running, closes this one and starts the new one. If the destination chart has unsaved changes, it asks about them first. If the app's
folder can't be written to, the new version is saved in Downloads instead and the app tells you where. A run
from source (`dev`) doesn't check. The first release with this has to be downloaded by hand; later ones update
from the button.

**Check for updates at startup**, the tick box beside it, turns that question off (it is on unless you
untick it; ticking it again asks straight away). If an update fails, the message also says that antivirus
software may be blocking it: pause it for a moment, try again, then turn it back on, or download the new
version from the Releases page.

### Good to know
- **Saving as ELD**, every thread's brand becomes the chart's Name, the way ELD's own charts are laid
  out. If you copy threads of another brand or weight into an ELD chart, the line at the bottom
  mentions it, because that brand won't be kept.
- **Saving as Hatch** leaves a leading `00 ` off the brand, so a chart copied from your `00 …` ELD
  chart shows the plain brand in Hatch.
- ELD charts are written in version 1 of the format, which ELD loads. ELD's newer version-3 charts
  can be opened as a source; their table of substitute threads isn't read or copied.
- Names and color names must be plain Latin letters, numbers and punctuation (no emoji), and none of
  `\ / : * ? " < > |` in a Name.
- [FORMATS.md](FORMATS.md) describes both file layouts.

## Download
From the [Releases](../../releases) page:
- **Windows:** `OpenDecoDesk-Thread-Charts-Windows.exe` — one portable file, no install.
- **macOS (Apple Silicon):** unzip `OpenDecoDesk-Thread-Charts-macOS-AppleSilicon.zip`. The app isn't
  signed yet, so the first time, right-click it → Open. On an Intel Mac, run it from source (below).

## Run from source
Python 3.9 or newer with Tk (standard library only — nothing to `pip install`):
```bash
python3 -m thread_charts
```
On macOS, use the python.org installer or Homebrew's Python with Tk added (`brew install python-tk`; its
Tk 9 works). Not Apple's `/usr/bin/python3`: its Tk 8.5 is deprecated and draws the window wrongly on
current macOS. If Python's Tk window never appears and the command just waits (often after a run was
force-quit), macOS is showing a hidden "reopen windows?" question; turn that off for Python with
`defaults write org.python.python ApplePersistenceIgnoreState -bool YES`.

`python3 -m thread_charts --self-test` opens the real window, copies and saves a small chart in both
formats, reads them back, and exits 0 if all went well. CI runs it on each built app.

## Tests
```bash
python3 -m unittest discover -s tests -t . -v
```
- `tests/test_charts.py` — reading and writing both formats. The charts in `tests/fixtures/` are
  invented (made-up brand, numbers and names) and built byte by byte by `tests/make_fixtures.py`
  without the app's own code, so the writer is checked against an independent build. A chart read and
  written back must be the same file, byte for byte.
- `tests/test_rules_and_settings.py` — copying (no repeats), checking an edited thread, names, where a chart saves, settings.
- `tests/test_app.py` — the window and the Edit thread dialog, with the system dialogs stubbed; skipped where Tk or a display isn't
  available.
- `tests/test_local_charts.py` — checks against real charts. Charts that come with the software, or
  that hold a thread maker's colors, are never committed here. To run these checks, put the charts in
  `local-fixtures/` (git-ignored) with a `checks.json` that lists what to check (the test's docstring
  shows the format). Without it, the test is skipped.

## Making a release
Merge the changes to main, then run **Actions → CI → Run workflow** on main with **Publish a release**
ticked. CI runs the tests, builds both apps, self-tests each built app, and publishes them as a
release. The version is the date (UTC) and the day's build number: the first release on 1 November
2026 is `2026.11.01.01`, a second one that day `2026.11.01.02`. Nobody sets it by hand: the source says
`dev`, and CI works the version out from the existing tags and stamps it into the build
(`scripts/release_version.py`). The release is tagged `v<version>`; the download file names stay the
same. The version shows in the window's title bar and at the top of the window; a run from source or a
build that isn't a release says `dev`.

## Build the apps yourself
```bash
python3 -m pip install --require-hashes -r build-requirements.txt
pyinstaller --noconfirm opendecodesk-thread-charts.spec
```
A build made this way says `dev` for its version; only a release from CI carries a date version.

The app's icon (`icons/`: the OpenDecoDesk navy tile, cream hoop and orange D, here on a thread cone) is
made from its two drawings, `icons/icon-large.svg` (64 px and up) and `icons/icon-small.svg` (48 px and
under), with OpenDecoDesk's icon script: in a checkout of
[OpenDecoDesk](https://github.com/OpenDecoDesk/opendecodesk), `cd desktop && npm install`, then
`npx electron icons/make-icons.js --large=<this repo>/icons/icon-large.svg --small=<this repo>/icons/icon-small.svg --out=<this repo>/icons`.
Commit the `icon.icns`, `icon.ico` and `icon.png` it writes. The OpenDecoDesk mark at the top of the
window (`icons/mark-24.png`, and `icons/mark-48.png` for high-density screens) is the plain mark: the
OpenDecoDesk website's 32 px favicon drawn at 24 and 48 px.
