"""The copy and save rules, kept apart from the window so they can be tested without Tk."""

import os
import re
import tempfile

from . import charts

BAD_NAME_CHARS = '\\/:*?"<>|'
MAX_LISTED = 20  # thread numbers named in one message


def _natural(text):
    """A sort key that ignores case and takes runs of digits as numbers: "9" before "10"."""
    return [int(part) if i % 2 else part.casefold() for i, part in enumerate(re.split(r"(\d+)", text.strip()))]


SORT_KEYS = {"number": lambda t: _natural(t.number), "name": lambda t: _natural(t.name), "rgb": lambda t: t.rgb}


def sort_threads(rows, column, descending=False):
    """`rows` of (index, Thread) in the order of `column`; equal ones keep their order. With no column,
    the chart's own order."""
    if column is None:
        return list(rows)
    key = SORT_KEYS[column]
    return sorted(rows, key=lambda row: key(row[1]), reverse=descending)


def list_numbers(numbers):
    """The numbers for a message, the first MAX_LISTED of them when there are more."""
    more = len(numbers) - MAX_LISTED
    return ", ".join(numbers[:MAX_LISTED]) + (f" and {more} more" if more > 0 else "")


def copy_threads(dest_threads, selected):
    """Copies `selected` onto the end of `dest_threads`, unchanged. A thread whose number (compared
    trimmed) is already in the destination is skipped, and so is a repeat within the selection (the
    first wins). Returns (the new destination list, the threads added, the numbers skipped)."""
    have = {t.number.strip() for t in dest_threads}
    added, skipped = [], []
    for t in selected:
        key = t.number.strip()
        if key in have:
            if key not in skipped:
                skipped.append(key)
            continue
        have.add(key)
        added.append(t)
    return list(dest_threads) + added, added, skipped


def check_name(name):
    """None if `name` can be a chart's file name (and, for ELD, its chart name), else the reason why not."""
    if not name.strip():
        return "Give the chart a name."
    if name != name.strip():
        return "The name can't start or end with a space."
    bad = sorted({c for c in name if c in BAD_NAME_CHARS})
    if bad:
        return "The name can't contain " + " ".join(bad) + "."
    try:
        name.encode("latin-1")
    except UnicodeEncodeError:
        return "The name can only use Latin-1 letters (no emoji or non-Latin scripts)."
    return None


def check_thread(number, name, brand, rgb, other_numbers, kind):
    """None if a thread edited by hand can be kept in the destination, else the reason why not.
    `other_numbers` are the numbers of the destination's other threads."""
    number = number.strip()
    if not number:
        return "Give the thread a number."
    if not number.isdigit():
        return "The thread number can only have digits (0–9)."
    if number in {n.strip() for n in other_numbers}:
        return f"Thread {number} is already in this chart."
    if len(rgb) != 3 or any(not isinstance(c, int) or not 0 <= c <= 255 for c in rgb):
        return "Red, green and blue must each be a whole number from 0 to 255."
    for label, value in (("name", name), ("brand", brand)):
        if "\n" in value or "\r" in value:
            return f"The {label} can't have a line break."
        if kind == charts.HATCH and "," in value:
            return f"The {label} can't have a comma (a Hatch chart can't hold one)."
        if kind == charts.ELD:
            try:
                value.encode("latin-1")
            except UnicodeEncodeError:
                return f"The {label} can only use Latin-1 letters (no emoji or non-Latin scripts)."
    return None


def parse_hex(text):
    """(r, g, b) from "#RRGGBB" or "RRGGBB" (any case), else None."""
    t = text.strip().lstrip("#")
    if len(t) != 6:
        return None
    try:
        return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def to_hex(rgb):
    return "#%02X%02X%02X" % tuple(rgb)


def save_path(folder, name, kind):
    return os.path.join(folder, name + charts.EXTENSIONS[kind])


def needs_overwrite_question(target, opened_path):
    """Ask before replacing any file other than the one that was opened."""
    if not os.path.exists(target):
        return False
    if opened_path and os.path.exists(opened_path) and os.path.samefile(target, opened_path):
        return False
    return True


def brands_differ(dest_brand, added):
    """The brands among `added` that aren't the destination's (compared ignoring case and a leading
    "00 "), for the status line: saving as ELD gives every thread the chart's name as its brand, so a
    thread from another brand or weight would lose that."""
    if not dest_brand:
        return []
    want = charts.tch_brand(dest_brand).casefold()
    out = []
    for t in added:
        b = charts.tch_brand(t.brand)
        if b and b.casefold() != want and b not in out:
            out.append(b)
    return out


def write_file(path, data):
    """Writes `data` to `path` through a temporary file in the same folder, so a failed save leaves the
    old file as it was."""
    folder = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".thread-chart-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
