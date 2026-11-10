"""Reading and writing thread charts: Hatch .tch (text) and ELD .tdb (binary). No Tk here, so the
formats can be tested on their own. FORMATS.md describes both layouts."""

import os
import struct
from dataclasses import dataclass, field

ELD, HATCH = "eld", "hatch"
EXTENSIONS = {ELD: ".tdb", HATCH: ".tch"}

TDB_MAGIC = b"PTT1"
TDB_V1 = b"\x01\x01\x00\x00\x00"
# The fixed parts of a version-1 record. Their meaning is unknown; ELD loads charts written with exactly
# these bytes, so they're written exactly as they are.
REC_START = b"\x02"
REC_FIELD2_V1 = b"\x00\x00\x00\x00"
REC_FIELD6 = struct.pack("<d", 3.0)
REC_FIELD7 = b"\x00\x00\x00\x00"
REC_COLOR_END = b"\x01"
REC_FIELD9_V1 = b"\x00\x00\x00\x00\x00\x1e\x00\x00\x00\x00\x3c"
TDB_TRAILER = b"\x00"
MAX_TEXT = 0xFFFF - 1  # a string's length field counts the trailing zero byte


class ChartError(Exception):
    """A chart that can't be read or written; the message is meant for the person using the app."""


@dataclass(frozen=True)
class Thread:
    number: str        # always text: "0123" keeps its leading zero
    name: str          # the color name; may be empty
    rgb: tuple         # (red, green, blue), each 0-255
    brand: str = ""    # as the source chart had it


@dataclass
class Chart:
    kind: str                                  # ELD or HATCH
    name: str                                  # the ELD chart name, or the Hatch file name
    threads: list = field(default_factory=list)
    path: str = ""


def kind_for_path(path):
    ext = os.path.splitext(path)[1].lower()
    for kind, e in EXTENSIONS.items():
        if ext == e:
            return kind
    raise ChartError(f"{os.path.basename(path)} isn't a thread chart (.tch or .tdb).")


def read_chart(path):
    """The chart in a .tch or .tdb file."""
    kind = kind_for_path(path)
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as e:
        raise ChartError(f"Can't open {os.path.basename(path)}: {e.strerror or e}") from e
    if kind == ELD:
        name, threads = parse_tdb(data)
    else:
        threads = parse_tch(data)
        name = os.path.splitext(os.path.basename(path))[0]
    return Chart(kind, name, threads, path)


def chart_bytes(kind, name, threads):
    """The file contents for a chart saved in `kind`'s format."""
    return tdb_bytes(name, threads) if kind == ELD else tch_bytes(threads)


# ---- Hatch .tch ----------------------------------------------------------------------------------

def _decode_tch(data):
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError as e:
            raise ChartError("This .tch file says it's UTF-16 but can't be read as UTF-16.") from e
    return data.decode("latin-1")


def parse_tch(data):
    """The threads in a .tch file, in file order. Blank lines and lines that don't start with a thread
    number (all digits) are skipped."""
    threads = []
    for n, line in enumerate(_decode_tch(data).splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split(",")
        number = fields[0].strip()
        if not number.isdigit():
            continue
        if len(fields) != 7:
            raise ChartError(f"Line {n} of the .tch file has {len(fields)} fields, not 7.")
        try:
            rgb = tuple(int(f.strip()) for f in fields[4:7])
        except ValueError:
            raise ChartError(f"Line {n} of the .tch file: the color isn't three numbers.") from None
        if any(not 0 <= c <= 255 for c in rgb):
            raise ChartError(f"Line {n} of the .tch file: a color value is outside 0–255.")
        threads.append(Thread(number, fields[2].strip(), rgb, fields[1].strip()))
    return threads


def tch_brand(brand):
    """The brand as written to a .tch: without the leading "00 " that sorts a custom ELD chart first."""
    return brand[3:] if brand.startswith("00 ") else brand


def tch_bytes(threads):
    """A .tch file: one line per thread, UTF-16 with a byte-order mark, CRLF line ends."""
    lines = []
    for t in threads:
        for label, value in (("number", t.number), ("brand", t.brand), ("name", t.name)):
            if "," in value or "\n" in value or "\r" in value:
                raise ChartError(f"Thread {t.number}: its {label} has a comma or line break, which a .tch "
                                 f"file can't hold.")
        r, g, b = t.rgb
        lines.append(f"{t.number},{tch_brand(t.brand)},{t.name},A,{r},{g},{b}\r\n")
    return "".join(lines).encode("utf-16")  # Python's "utf-16" writes the BOM, little-endian here


# ---- ELD .tdb ------------------------------------------------------------------------------------

class _Reader:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n, what):
        if self.pos + n > len(self.data):
            raise ChartError(f"The file ends early, in {what}.")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def string(self, what):
        (length,) = struct.unpack("<H", self.take(2, what))
        if length == 0:
            raise ChartError(f"Not a thread chart this app can read ({what} has no text).")
        raw = self.take(length, what)
        if raw[-1:] != b"\x00":
            raise ChartError(f"Not a thread chart this app can read ({what} doesn't end where it should).")
        return raw[:-1].decode("latin-1")


def parse_tdb(data):
    """(chart name, threads) from a .tdb file. Version 1 and version 3 records read the same way; whatever
    follows the records (version 3's substitute-thread table) is ignored."""
    if not data.startswith(TDB_MAGIC):
        raise ChartError("Not an ELD thread chart (it doesn't start with PTT1).")
    r = _Reader(data)
    r.take(4, "the header")
    r.take(5, "the header")
    name = r.string("the chart name")
    (count,) = struct.unpack("<I", r.take(4, "the header"))
    threads = []
    for i in range(1, count + 1):
        what = f"thread {i} of {count}"
        r.take(1 + 4, what)
        brand = r.string(what)
        color_name = r.string(what)
        number = r.string(what)
        r.take(8 + 4, what)
        red, green, blue, _ = r.take(4, what)
        r.take(11, what)
        threads.append(Thread(number, color_name, (red, green, blue), brand))
    return name, threads


def _tdb_string(text, what):
    try:
        raw = text.encode("latin-1")
    except UnicodeEncodeError:
        raise ChartError(f"{what} has characters an ELD chart can't hold (Latin-1 only).") from None
    if len(raw) > MAX_TEXT:
        raise ChartError(f"{what} is too long for an ELD chart.")
    return struct.pack("<H", len(raw) + 1) + raw + b"\x00"


def tdb_bytes(name, threads):
    """A version-1 .tdb file. The chart name is also every thread's brand, as in the charts ELD loads."""
    out = [TDB_MAGIC, TDB_V1, _tdb_string(name, "The chart name"), struct.pack("<I", len(threads))]
    brand = _tdb_string(name, "The chart name")
    for t in threads:
        r, g, b = t.rgb
        out += [REC_START, REC_FIELD2_V1, brand,
                _tdb_string(t.name, f"Thread {t.number}'s name"),
                _tdb_string(t.number, f"Thread number {t.number!r}"),
                REC_FIELD6, REC_FIELD7, bytes((r, g, b)), REC_COLOR_END, REC_FIELD9_V1]
    out.append(TDB_TRAILER)
    return b"".join(out)
