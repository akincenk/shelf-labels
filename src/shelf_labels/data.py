"""Read label rows from CSV and validate the codes that go into barcodes."""

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .streams import csv_input

MAX_CODE = 64  # stock-count and Warehouse-inventory-api accept SKU codes of 1-64 characters
MAX_COPIES = 10_000  # labels per run with a copies column; stops a price or barcode column from printing millions


@dataclass(frozen=True)
class Label:
    code: str
    text: str = ""
    source: str = field(default="", compare=False, repr=False, kw_only=True)


def check_code(code: str) -> str:
    """Codes must survive Code 128, ZPL and a phone scan unchanged: printable ASCII, no edge spaces."""
    if not 1 <= len(code) <= MAX_CODE:
        raise ValueError(f"code must be 1-{MAX_CODE} characters, got {len(code)}")
    if code != code.strip():
        raise ValueError(f"code {code!r} has leading or trailing spaces")
    bad = [c for c in code if not " " <= c <= "~"]
    if bad:
        raise ValueError(f"code {code!r} has characters outside printable ASCII: {bad[0]!r}")
    return code


def _copies(value: str) -> int:
    if not (value.isascii() and value.isdigit()):
        raise ValueError(f"copies must be a whole number, 0 or more, got {value!r}")
    return int(value)


def read_labels(
    path: Path,
    code_column: str = "sku",
    text_column: str | None = None,
    warnings: list[str] | None = None,
    copies_column: str | None = None,
) -> list[Label]:
    """Blank rows are skipped and repeated codes kept; both are reported in `warnings` if a list is given.

    With `copies_column`, each row's label is repeated that many times.
    """
    warnings = [] if warnings is None else warnings
    first_line: dict[str, int] = {}
    with csv_input(path) as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        for col in filter(None, (code_column, text_column, copies_column)):
            if col not in headers:
                raise ValueError(f"{path}: no column {col!r}; columns are: {', '.join(headers)}")
        labels = []
        for row in reader:
            # rows of empty cells, e.g. ",," at the end of a spreadsheet export
            cells = [v for k, v in row.items() if k is not None] + (row.get(None) or [])  # None = extra cells
            if not any((v or "").strip() for v in cells):
                warnings.append(f"{path}, line {reader.line_num}: blank row skipped")
                continue
            code = (row[code_column] or "").strip()
            try:
                check_code(code)
                copies = _copies((row[copies_column] or "").strip()) if copies_column else 1
            except ValueError as e:
                raise ValueError(f"{path}, line {reader.line_num}: {e}") from None
            if code in first_line:
                warnings.append(f"{path}, line {reader.line_num}: code {code!r} already on line {first_line[code]}")
            first_line.setdefault(code, reader.line_num)
            text = (row[text_column] or "").strip() if text_column else ""
            if copies_column and len(labels) + copies > MAX_COPIES:
                raise ValueError(
                    f"{path}, line {reader.line_num}: {copies} copies bring the total to {len(labels) + copies} labels;"
                    f" the limit is {MAX_COPIES} per run"
                )
            labels += [Label(code, text, source=f"{path}, line {reader.line_num}")] * copies
    if not first_line:
        raise ValueError(f"{path}: no rows")
    if not labels:
        raise ValueError(f"{path}: every row has 0 in {copies_column!r}, nothing to print")
    return labels
