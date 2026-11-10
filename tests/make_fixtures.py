"""Writes the invented thread charts in tests/fixtures/. Every brand, number and color name here is made up:
no real thread chart (and nothing from one) is kept in this repository.

The .tdb files are built field by field from the layout in FORMATS.md, without thread_charts.charts, so the
tests check the app's writer against an independent build of the same bytes.

    python3 -m tests.make_fixtures      rewrites tests/fixtures/ (test_charts checks they're up to date)
"""

import os
import struct

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

# A chart shaped like one of ELD's own: every brand is the chart name, every color name "N/A".
V1_NAME = "Sample Poly 60"
V1_THREADS = [  # (number, rgb)
    ("900101", (12, 34, 56)),
    ("900102", (255, 255, 255)),
    ("900107", (0, 0, 0)),
    ("900110", (200, 16, 46)),
    ("009001", (101, 202, 33)),
]

# The same shape in ELD's newer version 3, with an invented block after the records where ELD keeps its
# substitute-thread table.
V3_NAME = "Sample Poly 40"
V3_THREADS = [
    ("900201", (240, 230, 140)),
    ("900202", (70, 130, 180)),
    ("900203", (219, 226, 241)),
    ("900204", (128, 0, 32)),
    ("900205", (34, 139, 34)),
    ("900206", (255, 140, 0)),
]
V3_TABLE = bytes(range(7, 250, 3)) * 3 + b"\x00\x00\x00"

# Hatch charts: (number, brand, color name, thickness, rgb). Brand capitals vary, as they do in real files.
TCH_40 = [
    ("900301", "Sample Poly 40", "Harbor Mist", "A", (158, 132, 104)),
    ("900302", "Sample POLY 40", "Night Sky", "C", (31, 44, 74)),
    ("900303", "Sample Poly 40", "", "A", (190, 190, 186)),
    ("900304", "Sample Poly 40", "Ember", "A", (210, 70, 40)),
    ("009002", "Sample Poly 40", "Fern", "A", (60, 120, 70)),
]
TCH_60 = [
    ("900401", "Sample Poly 60", "Cloud", "A", (240, 240, 236)),
    ("900402", "Sample Poly 60", "Plum Café", "A", (90, 40, 80)),   # a Latin-1 letter
    ("900403", "Sample Poly 60", "Slate", "A", (96, 104, 112)),
]
NAME_40 = "00 Sample Poly 40"   # the ELD chart each .tch becomes
NAME_60 = "00 Sample Poly 60"


def s(text):
    """A .tdb string: 2-byte length (counting the trailing zero), Latin-1 text, zero byte."""
    raw = text.encode("latin-1")
    return struct.pack("<H", len(raw) + 1) + raw + b"\x00"


def record(brand, color_name, number, rgb, field2=b"\x00\x00\x00\x00",
           field9=b"\x00\x00\x00\x00\x00\x1e\x00\x00\x00\x00\x3c"):
    return (b"\x02" + field2 + s(brand) + s(color_name) + s(number)
            + b"\x00\x00\x00\x00\x00\x00\x08\x40"      # 3.0 as a little-endian double
            + b"\x00\x00\x00\x00"
            + bytes(rgb) + b"\x01"
            + field9)


def tdb_v1(name, threads):
    """threads: (brand, color name, number, rgb)"""
    return (b"PTT1" + b"\x01\x01\x00\x00\x00" + s(name) + struct.pack("<I", len(threads))
            + b"".join(record(*t) for t in threads) + b"\x00")


def tdb_v3(name, threads, table):
    return (b"PTT1" + b"\x03\x03\x00\x00\x00" + s(name) + struct.pack("<I", len(threads))
            + b"".join(record(*t, field2=b"\x49\x00\x00\x00",
                              field9=b"\x00\x00\x00\x00\x00\x9d\x00\x00\xb4\x00\x3c") for t in threads)
            + table)


def tch(rows, encoding, newline):
    text = "".join(f"{n},{b},{c},{k},{r},{g},{bl}{newline}" for n, b, c, k, (r, g, bl) in rows)
    return text.encode(encoding)


def build():
    """{file name: bytes} for every fixture."""
    v1 = tdb_v1(V1_NAME, [(V1_NAME, "N/A", n, rgb) for n, rgb in V1_THREADS])
    # The 40 chart as a person might have saved it: plain text, LF, a heading line and a blank line,
    # which the reader skips.
    tch_40 = (b"Number,Brand,Name,Code,R,G,B\n"
              + tch(TCH_40[:2], "ascii", "\n") + b"\n" + tch(TCH_40[2:], "ascii", "\n"))
    return {
        "sample_v1.tdb": v1,
        "sample_v3.tdb": tdb_v3(V3_NAME, [(V3_NAME, "N/A", n, rgb) for n, rgb in V3_THREADS], V3_TABLE),
        "sample_40.tch": tch_40,
        "sample_60.tch": tch(TCH_60, "utf-16", "\r\n"),   # BOM and CRLF, as the app writes them
        # What the two .tch charts become saved as ELD: the chart name is every thread's brand.
        "expected_40.tdb": tdb_v1(NAME_40, [(NAME_40, c, n, rgb) for n, b, c, k, rgb in TCH_40]),
        "expected_60.tdb": tdb_v1(NAME_60, [(NAME_60, c, n, rgb) for n, b, c, k, rgb in TCH_60]),
        "bad_header.tdb": b"PTX1" + v1[4:],
        "truncated.tdb": v1[:len(v1) * 2 // 3],
    }


def main():
    os.makedirs(FIXTURES, exist_ok=True)
    for name, data in build().items():
        with open(os.path.join(FIXTURES, name), "wb") as fh:
            fh.write(data)
        print(f"{name}: {len(data)} bytes")


if __name__ == "__main__":
    main()
