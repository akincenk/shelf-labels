"""Use UTF-8 for CSV and ZPL regardless of the console encoding."""

import io
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO


@contextmanager
def csv_input(path: Path) -> Iterator[TextIO]:
    if path != Path("-"):
        with open(path, newline="", encoding="utf-8-sig") as f:
            yield f
    elif hasattr(sys.stdin, "buffer"):
        # Detach so the wrapper never closes the caller's stdin.
        stream = io.TextIOWrapper(sys.stdin.buffer, newline="", encoding="utf-8-sig")
        try:
            yield stream
        finally:
            stream.detach()
    else:
        yield io.StringIO(sys.stdin.read().removeprefix("\ufeff"), newline="")


def write_zpl(path: Path, zpl: str) -> None:
    if path != Path("-"):
        path.write_text(zpl, encoding="utf-8")
    elif hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(zpl.encode("utf-8"))
    else:
        sys.stdout.write(zpl)
