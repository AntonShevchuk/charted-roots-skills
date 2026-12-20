#!/usr/bin/env python3
"""Search a local CSV/XLSX/JSON index and group rows by explicitly selected fields."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import stat
import sys
import tempfile
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

from research_common import configure_utf8_stdio, SourceError, outside_skill

# These bound this in-memory helper, not the coverage of an investigation.
MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_EXPANDED_BYTES = 128 * 1024 * 1024
MAX_ZIP_MEMBERS = 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 256
MAX_CELLS = 1_000_000
MAX_LOGICAL_TEXT = 16 * 1024 * 1024


def read_payload(path: Path) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError("the source must be a regular file")
    except BaseException:
        os.close(descriptor)
        raise
    with os.fdopen(descriptor, "rb") as source:
        payload = source.read(MAX_INPUT_BYTES + 1)
    if len(payload) > MAX_INPUT_BYTES:
        raise ValueError("the file exceeds the local helper's size limit")
    return payload


def check_row_size(rows: int, columns: int, cells: int):
    if rows > MAX_ROWS or columns > MAX_COLUMNS or cells > MAX_CELLS:
        raise ValueError("the table exceeds the row, column or cell limit")


def check_text_size(characters: int):
    if characters > MAX_LOGICAL_TEXT:
        raise ValueError("the table exceeds the logical text limit")


def check_package(payload: bytes):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        members = archive.infolist()
        if (len(members) > MAX_ZIP_MEMBERS
                or sum(item.file_size for item in members) > MAX_EXPANDED_BYTES
                or len({item.filename for item in members}) != len(members)):
            raise ValueError("the XLSX exceeds the decompression limit or contains duplicate parts")
        if any(item.flag_bits & 1 for item in members):
            raise ValueError("an encrypted XLSX is not supported")


def check_worksheet_order(payload: bytes, part: str):
    # openpyxl's streaming reader assumes ordered rows/cells and can silently
    # discard repeated or descending references. Reject those before results.
    from defusedxml.ElementTree import iterparse
    from openpyxl.utils.cell import coordinate_from_string, column_index_from_string

    row_number = 0
    column_number = 0
    with zipfile.ZipFile(io.BytesIO(payload)) as archive, archive.open(part) as source:
        for event, element in iterparse(source, events=("start", "end")):
            tag = element.tag.rsplit("}", 1)[-1]
            if event == "start" and tag == "row":
                number = int(element.get("r", row_number + 1))
                if number <= row_number:
                    raise ValueError("invalid XLSX row order")
                check_row_size(number, 0, 0)
                row_number, column_number = number, 0
            elif event == "start" and tag == "c":
                reference = element.get("r")
                if reference:
                    letters, number = coordinate_from_string(reference)
                    column = column_index_from_string(letters)
                else:
                    column, number = column_number + 1, row_number
                if number != row_number or column <= column_number:
                    raise ValueError("invalid XLSX cell order or address")
                check_row_size(number, column, 0)
                column_number = column
            if event == "end":
                element.clear()


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def drop_trailing_empty(values: list[str]) -> list[str]:
    # A trailing comma or formatted-but-empty XLSX cells are not columns.
    end = len(values)
    while end and not str(values[end - 1]).strip():
        end -= 1
    return values[:end]


def unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def read_json_table(payload: bytes, records_key: str | None):
    data = json.loads(payload.decode("utf-8-sig"), object_pairs_hook=unique_json_object)
    if records_key is not None:
        if not isinstance(data, dict) or records_key not in data:
            raise ValueError(f"no JSON array: {records_key!r}")
        data = data[records_key]
    if not isinstance(data, list):
        raise ValueError("JSON must be an array of records; for an object give --records-key")
    if len(data) > MAX_ROWS:
        raise ValueError("JSON exceeds the record limit")
    header, seen, text_size = [], set(), 0
    for index, row in enumerate(data):
        if not isinstance(row, dict):
            raise ValueError(f"JSON record {index}: expected an object")
        for key, value in row.items():
            if not key.strip():
                raise ValueError(f"JSON record {index}: empty key")
            if key != key.strip():
                raise ValueError(f"JSON record {index}: leading or trailing spaces in key {key!r}")
            if isinstance(value, (dict, list)):
                raise ValueError(f"JSON record {index}, field {key!r}: only scalar values are supported")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"JSON record {index}, field {key!r}: invalid number")
            try:
                key.encode("utf-8")
                if isinstance(value, str):
                    value.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise ValueError(f"JSON record {index}: unpaired Unicode character") from exc
            if key not in seen:
                seen.add(key)
                header.append(key)
                if len(header) > MAX_COLUMNS:
                    raise ValueError("JSON exceeds the column limit")
            text_size += len(str(value)) if value is not None else 0
            if text_size > MAX_LOGICAL_TEXT:
                raise ValueError("JSON exceeds the text limit")
    if not header:
        raise ValueError("empty JSON or records without fields")
    if len(data) * len(header) > MAX_CELLS:
        raise ValueError("JSON exceeds the cell limit")
    # A sparse input still expands every header into each output row.
    text_size += len(data) * sum(len(key) for key in header)
    if text_size > MAX_LOGICAL_TEXT:
        raise ValueError("JSON exceeds the text limit")
    rows = [(i + 1, ["" if row.get(key) is None else str(row[key]) for key in header])
            for i, row in enumerate(data)]
    return header, rows, None


def read_table(path: Path, payload: bytes, sheet: str | None, records_key: str | None = None):
    suffix = path.suffix.lower()
    if suffix != ".json" and records_key is not None:
        raise ValueError("--records-key applies only to JSON")
    if suffix == ".json":
        if sheet is not None:
            raise ValueError("--sheet applies to XLSX only")
        return read_json_table(payload, records_key)
    if suffix == ".csv":
        if sheet is not None:
            raise ValueError("--sheet applies to XLSX only")
        with io.StringIO(payload.decode("utf-8-sig"), newline="") as source:
            reader = csv.reader(source, strict=True)
            header = next(reader, None)
            if header is None:
                raise ValueError("empty CSV")
            result = []
            cells = len(header)
            check_row_size(1, len(header), cells)
            header_text = sum(len(value) for value in header)
            text_size = header_text
            check_text_size(text_size)
            while True:
                start = reader.line_num + 1
                try:
                    row = next(reader)
                except StopIteration:
                    break
                cells += max(len(header), len(row))
                check_row_size(len(result) + 2, len(row), cells)
                text_size += header_text + sum(len(value) for value in row)
                check_text_size(text_size)
                result.append((start, row))
        return header, result, None
    if suffix != ".xlsx":
        raise ValueError("CSV, XLSX and JSON are supported")
    check_package(payload)
    try:
        import openpyxl
        from defusedxml.common import DefusedXmlException
        from openpyxl.utils.exceptions import InvalidFileException, CellCoordinatesException
    except ImportError as exc:
        raise ValueError("XLSX needs openpyxl and defusedxml; CSV works without them") from exc
    if not openpyxl.DEFUSEDXML:
        raise ValueError("XLSX requires defusedxml protection to be enabled")
    book = None
    try:
        book = openpyxl.load_workbook(io.BytesIO(payload), read_only=True,
                                      data_only=False, keep_links=False, keep_vba=False)
        if sheet is None and len(book.sheetnames) != 1:
            raise ValueError("give --sheet: the workbook has several sheets")
        name = sheet if sheet is not None else book.sheetnames[0]
        if name not in book.sheetnames:
            raise ValueError(f"sheet {name!r} not found")
        if not hasattr(book[name], "iter_rows"):
            raise ValueError("choose a worksheet, not a chart sheet")
        part = getattr(book[name], "_worksheet_path", None)
        if not isinstance(part, str):
            raise ValueError("unsupported streaming XLSX sheet")
        check_worksheet_order(payload, part)
        # Do not trust a producer's dimensions: they can hide cells or invent
        # millions of empty rows. Bound the actual stream, preserving row gaps.
        book[name].reset_dimensions()
        rows = book[name].iter_rows()
        header_row = next(rows, None)
        if header_row is None:
            raise ValueError("empty sheet")
        check_row_size(1, len(header_row), len(header_row))
        if any(cell.data_type == "f" for cell in header_row):
            raise ValueError("formula in row 1: save a copy with values")
        header_text = sum(len(str(cell.value)) for cell in header_row if cell.value is not None)
        text_size = header_text
        check_text_size(text_size)
        header = [str(cell.value).strip() if cell.value is not None else "" for cell in header_row]
        result = []
        cells = len(header)
        for number, row in enumerate(rows, start=2):
            cells += max(len(header), len(row))
            check_row_size(number, len(row), cells)
            # Count every decoded occurrence, including shared strings, and
            # the header keys repeated in each eventual row dictionary.
            text_size += header_text + sum(len(str(cell.value)) for cell in row if cell.value is not None)
            check_text_size(text_size)
            if any(cell.data_type == "f" for cell in row):
                raise ValueError(f"formula in row {number}: save a copy with values")
            result.append((number, ["" if cell.value is None else str(cell.value) for cell in row]))
        return header, result, name
    except (ET.ParseError, SyntaxError, DefusedXmlException, InvalidFileException, CellCoordinatesException,
            KeyError, TypeError, IndexError, OverflowError, NotImplementedError) as exc:
        raise ValueError("invalid or unsupported XLSX") from exc
    finally:
        if book is not None:
            book.close()


def analyze(path: Path, sheet: str | None, name_columns: list[str], variants: list[str], group_columns: list[str], contains: bool = False, records_key: str | None = None):
    is_json = path.suffix.lower() == ".json"
    payload = read_payload(path)
    header, source_rows, sheet = read_table(path, payload, sheet, records_key)
    header = [name.strip() for name in drop_trailing_empty(header)]
    if any(not name for name in header) or len(set(header)) != len(header):
        raise ValueError("headers must be non-empty and unique")
    columns = name_columns + group_columns
    if len(set(name_columns)) != len(name_columns) or len(set(group_columns)) != len(group_columns):
        raise ValueError("a column is repeated")
    missing = [name for name in columns if name not in header]
    if missing:
        raise ValueError("missing columns: " + ", ".join(missing))
    terms = list(dict.fromkeys(normalize(v) for v in variants))
    if not terms or "" in terms:
        raise ValueError("give non-empty search variants")
    rows = []
    examined = 0
    empty_search_fields = {column: 0 for column in name_columns}
    for number, values in source_rows:
        if not is_json:
            values = drop_trailing_empty(values)
            if not values:
                continue
        examined += 1
        if len(values) > len(header):
            raise ValueError(f"row {number}: more fields than headers")
        values += [""] * (len(header) - len(values))
        data = dict(zip(header, values))
        search_values = {column: normalize(data[column]) for column in empty_search_fields}
        for column, value in search_values.items():
            if not value:
                empty_search_fields[column] += 1
        found = []
        matched_columns = set()
        for term in terms:
            matches = [column for column, value in search_values.items()
                       if (term in value if contains else term == value)]
            if matches:
                found.append(term)
                matched_columns.update(matches)
        if not found and not group_columns:
            continue
        key = tuple(normalize(data[column]) for column in group_columns)
        entry = {"row": number, "values": data, "matched_variants": found,
                 "matched_columns": [column for column in search_values if column in matched_columns], "key": key}
        if is_json:
            entry["record_index"] = number - 1
        rows.append(entry)
    buckets = defaultdict(list)
    ungrouped = []
    for row in rows:
        key = row.pop("key")
        if group_columns and all(key):
            buckets[key].append(row)
        elif row["matched_variants"]:
            ungrouped.append(row)
    groups = [{"key": dict(zip(group_columns, key)), "rows": entries}
              for key, entries in buckets.items() if any(r["matched_variants"] for r in entries)]
    result = {
        "source": {"file": str(path), "sha256": hashlib.sha256(payload).hexdigest(), "sheet": sheet},
        "search": {"columns": name_columns, "variants": variants, "mode": "contains" if contains else "exact", "group_by": group_columns},
        "rows_examined": examined, "groups": groups, "ungrouped_matches": ungrouped,
        "notice": "Groups are field matches, not established identities or kinship. Check the original records and the coverage.",
    }
    if is_json:
        result["source"]["records_key"] = records_key
        result["empty_search_fields"] = empty_search_fields
    return result


def write_new_result(path: Path, encoded: bytes):
    # Reuse the case-output boundary, but not the replacing writer: results
    # must never replace an existing source, output or dangling symlink.
    outside_skill(path)
    destination = path.expanduser().absolute()
    destination = destination.parent.resolve() / destination.name
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".table-", delete=False) as pending:
            temporary = Path(pending.name)
            pending.write(encoded)
            pending.flush()
            os.fsync(pending.fileno())
        os.link(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--sheet", help="XLSX sheet name")
    parser.add_argument("--records-key", help="key of the records array in a JSON object; not needed for a root array")
    parser.add_argument("--name-column", action="append", required=True, help="column to search; repeatable")
    parser.add_argument("--variant", action="append", required=True, help="spelling variant; repeatable")
    parser.add_argument("--group-by", action="append", default=[], help="field to group by; repeatable")
    parser.add_argument("--contains", action="store_true", help="match a substring instead of the whole field")
    parser.add_argument("--out", type=Path, help="new JSON file; existing files are never overwritten")
    args = parser.parse_args(argv)
    try:
        result = analyze(args.file, args.sheet, args.name_column, args.variant, args.group_by, args.contains, args.records_key)
        encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            write_new_result(args.out, encoded.encode("utf-8"))
        else:
            print(encoded, end="")
    except (OSError, ValueError, SourceError, csv.Error, zipfile.BadZipFile, RecursionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    configure_utf8_stdio()
    raise SystemExit(main())
