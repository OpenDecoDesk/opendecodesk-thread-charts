# Thread chart formats

What this app reads and writes. Both layouts were worked out from charts the programs themselves load;
`thread_charts/charts.py` is the implementation. Every example below is invented (brand, numbers and
names), like the charts in `tests/fixtures/`.

## Hatch `.tch`

Plain comma-separated text, one thread per line, seven fields:

```
900301,Sample Poly 40,Harbor Mist,A,158,132,104
900302,Sample POLY 40,Night Sky,C,31,44,74
```

| Field | Meaning | Notes |
|---|---|---|
| 1 | Thread number | Digits. Kept as text, never as a number, so leading zeros stay |
| 2 | Brand | Capitals can vary within one file |
| 3 | Color name | May be empty |
| 4 | Thickness code | `A` or `C`; ignored when read, written as `A` |
| 5–7 | Red, green, blue | 0–255 |

- **Reading:** a UTF-16 byte-order mark means the file is UTF-16; anything else is read as Latin-1.
  Lines end in CRLF or LF. Blank lines, and lines whose first field isn't all digits (a heading),
  are skipped.
- **Writing:** UTF-16 with a byte-order mark and CRLF line ends, as the charts Hatch already loads. The
  brand is written without a leading `00 ` (see the ELD chart name below).
- File order matters (it can match the order of the spools), so it's kept.

## ELD `.tdb` (version 1)

Binary, little-endian: a header, one record per thread, then a single zero byte. A **string** is a 2-byte
length that counts the trailing zero byte, then Latin-1 text, then a zero byte.

**Header**

| Order | Bytes | Value |
|---|---|---|
| 1 | 4 | `PTT1` |
| 2 | 5 | `01 01 00 00 00` (version 1) |
| 3 | string | Chart name |
| 4 | 4 | Number of threads, unsigned |

**Each thread**

| Order | Bytes | Value |
|---|---|---|
| 1 | 1 | `02` |
| 2 | 4 | `00 00 00 00` |
| 3 | string | Brand. The app writes the chart name here, as in the charts ELD ships |
| 4 | string | Color name (ELD's own charts use `N/A`) |
| 5 | string | Thread number |
| 6 | 8 | 3.0 as a double: `00 00 00 00 00 00 08 40` |
| 7 | 4 | `00 00 00 00` |
| 8 | 4 | Red, green, blue, then `01` |
| 9 | 11 | `00 00 00 00 00 1e 00 00 00 00 3c` |

**After the last thread:** one byte, `00`.

Fields 1, 2, 6, 7, the `01` after the color and field 9 are the same in every version-1 record. What
they mean is unknown, so they're written exactly as shown. An invented thread, 900101 in a chart named
"Sample Poly 60", RGB 12, 34, 56:

```
02 00 00 00 00 0f 00 53 61 6d 70 6c 65 20 50 6f 6c 79 20 36 30 00
04 00 4e 2f 41 00 07 00 39 30 30 31 30 31 00 00 00 00 00 00 00 08 40 00 00 00 00
0c 22 38 01 00 00 00 00 00 1e 00 00 00 00 3c
```

**The chart name** is the name ELD lists the chart under. Starting it with `00 ` puts a chart of your
own at the top of ELD's list.

### Reading version 3

Some of ELD's newer charts are version 3 (`03 03 00 00 00` in the header). The header and the records read
the same way, with two differences: record field 2 is `49 00 00 00` and field 9 is
`00 00 00 00 00 9d 00 00 b4 00 3c`. After the records comes a table of substitute threads, which hasn't
been decoded. The app reads the records and ignores everything after them. It never writes version 3:
ELD loads version 1, and that's all a chart of your own needs.
