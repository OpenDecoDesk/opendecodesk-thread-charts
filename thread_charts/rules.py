"""The copy and save rules, kept apart from the window so they can be tested without Tk."""

import os
import tempfile

from . import charts

BAD_NAME_CHARS = '\\/:*?"<>|'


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
