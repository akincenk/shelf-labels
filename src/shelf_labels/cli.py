"""shelf-labels command line."""

import argparse
import sys
from pathlib import Path

from . import __version__
from .api import KEY_ENV, fetch_labels
from .barcodes import SYMBOLOGIES
from .data import read_labels
from .layouts import load_layouts
from .pdf import FONT, load_font, missing_characters, render_pdf
from .streams import write_zpl
from .zpl import render_zpl


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="shelf-labels", description="Turn a CSV of SKUs or locations into labels.")
    p.add_argument("--version", action="version", version=f"shelf-labels {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    ls = sub.add_parser("layouts", help="list the available label layouts")
    ls.add_argument("--config", type=Path, help="TOML file with extra layouts")

    for name, what in (("pdf", "print-ready PDF"), ("zpl", "ZPL for Zebra printers")):
        s = sub.add_parser(name, help=f"write labels as {what}")
        s.add_argument("csv", type=Path, nargs="?", help="CSV file with a header row, or - for stdin")
        s.add_argument(
            "--from-api",
            metavar="URL",
            help=f"read SKUs from a Warehouse-inventory-api server instead of a CSV (key from {KEY_ENV})",
        )
        output_help = "file to write, or - for stdout" if name == "zpl" else "PDF file to write"
        s.add_argument("-o", "--output", type=Path, required=True, help=output_help)
        if name == "pdf":
            s.add_argument(
                "--skip", type=int, default=0, metavar="N", help="leave the first N labels of the first sheet empty"
            )
            s.add_argument(
                "--font",
                type=Path,
                metavar="FILE",
                help="TrueType font (.ttf) for the --text-column line, e.g. for ş or 茶",
            )
        s.add_argument("--layout", required=True, help="layout name (see: shelf-labels layouts)")
        s.add_argument("--config", type=Path, help="TOML file with extra layouts")
        s.add_argument("--column", help="CSV column holding the code (default: sku)")
        s.add_argument("--text-column", help="optional column printed under the code, e.g. name")
        s.add_argument(
            "--copies-column", metavar="COLUMN", help="CSV column with the number of labels to print per row"
        )
        s.add_argument("--barcode", choices=SYMBOLOGIES, default="code128")
        s.add_argument(
            "--strict",
            action="store_true",
            help="treat warnings (duplicate codes, blank rows, skipped codes) as errors",
        )
    return p


def run(argv: list[str] | None = None) -> str | None:
    args = _parser().parse_args(argv)
    layouts = load_layouts(args.config)
    if args.command == "layouts":
        return "\n".join(
            f"{lay.name:14} {lay.label_width:g} x {lay.label_height:g} mm, "
            + (f"{lay.page} sheet of {lay.per_page}" if lay.page else f"roll, {lay.dpi} dpi")
            for lay in layouts.values()
        )
    if args.layout not in layouts:
        raise ValueError(f"unknown layout {args.layout!r}; available: {', '.join(layouts)}")
    layout = layouts[args.layout]
    warnings: list[str] = []
    if (args.csv is None) == (args.from_api is None):
        raise ValueError("give either a CSV file or --from-api URL")
    if args.command == "pdf" and args.output == Path("-"):
        raise ValueError("PDF output needs a file path; only ZPL supports stdout")
    if args.from_api:
        if args.column:
            raise ValueError("--column is for CSV input; --from-api always uses the SKU code")
        if args.copies_column:
            raise ValueError("--copies-column is for CSV input; the API has no quantity per SKU")
        labels = fetch_labels(args.from_api, args.text_column, warnings)
    else:
        labels = read_labels(args.csv, args.column or "sku", args.text_column, warnings, args.copies_column)
    font, unprintable = FONT, 0
    if args.command == "pdf":
        if args.font:
            font = load_font(args.font)
        for label in dict.fromkeys(labels):
            if missing := missing_characters(label.text, font):
                where = f"{label.source}: " if label.source else ""
                hint = f"{args.font} does not have them" if args.font else "choose a font that has them with --font"
                warnings.append(f"{where}no way to print {' '.join(missing)} in {label.text!r}; {hint}")
                unprintable += 1
    for w in warnings:
        print(f"shelf-labels: {'error' if args.strict else 'warning'}: {w}", file=sys.stderr)
    if warnings and args.strict:
        raise ValueError(f"{len(warnings)} warning(s) and --strict given, nothing written")
    skipped = sum(w.endswith("blank row skipped") for w in warnings)
    unusable = sum(w.endswith("; skipped") for w in warnings)
    dupes = len(warnings) - skipped - unusable - unprintable
    note = "".join(
        f", {n} {what}"
        for n, what in (
            (skipped, "blank row(s) skipped"),
            (unusable, "code(s) skipped"),
            (dupes, "duplicate code(s)"),
            (unprintable, "description(s) with missing characters"),
        )
        if n
    )
    if args.command == "pdf":
        pages = render_pdf(labels, layout, args.output, args.barcode, args.skip, font)
        return f"wrote {len(labels)} labels on {pages} page(s) to {args.output}{note}"
    write_zpl(args.output, render_zpl(labels, layout, args.barcode))
    if args.output == Path("-"):
        return None
    return f"wrote {len(labels)} labels to {args.output}{note}"


def main(argv: list[str] | None = None) -> int:
    try:
        summary = run(argv)
        if summary is not None:
            print(summary)
    except (ValueError, OSError) as e:
        print(f"shelf-labels: error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
