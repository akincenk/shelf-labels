# shelf-labels

[![CI](https://github.com/akincenk/shelf-labels/actions/workflows/ci.yml/badge.svg)](https://github.com/akincenk/shelf-labels/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/akincenk/shelf-labels/badge)](https://scorecard.dev/viewer/?uri=github.com/akincenk/shelf-labels)

Turn a CSV of SKUs or shelf locations into barcode labels: Code 128 or QR, as a print-ready PDF for office label sheets (Avery and similar) or as ZPL for Zebra thermal printers.

It is meant for small warehouses and stockrooms that need to label bins, shelves and products without a label design program. The labels are made to be scanned by [stock-count](https://github.com/akincenk/stock-count), a phone app for cycle counts that syncs to [Warehouse-inventory-api](https://github.com/akincenk/Warehouse-inventory-api), but any Code 128 or QR scanner reads them.

## Stack

- Python 3.11+, one runtime dependency: [reportlab](https://www.reportlab.com/) for the PDF, Code 128 and QR drawing
- ZPL is written directly as text
- Layouts are TOML (read with the standard library `tomllib`)
- Tests: pytest. The PDF tests rasterize each page with pypdfium2 and decode every barcode with zxing-cpp, so a test only passes if the label actually scans back to its code.

## Install

```sh
git clone https://github.com/akincenk/shelf-labels
cd shelf-labels
python3 -m venv .venv && . .venv/bin/activate
pip install -e .            # add '.[dev]' to run the tests
```

## Use

Input is a CSV with a header row. By default the code is read from a column named `sku`:

```csv
sku,name
A-01-01,Aisle A bay 1 shelf 1
WIDGET-0042,Blue widget 40 mm
```

```sh
shelf-labels layouts
shelf-labels pdf examples/locations.csv -o labels.pdf --layout avery-5160 --text-column name
shelf-labels pdf examples/locations.csv -o labels.pdf --layout avery-l7160 --barcode qr
shelf-labels zpl examples/locations.csv -o labels.zpl --layout zebra-2x1 --text-column name
```

Options for `pdf` and `zpl`:

| Option | Meaning |
| --- | --- |
| `--layout NAME` | label geometry, see `shelf-labels layouts` |
| `--from-api URL` | read SKUs from Warehouse-inventory-api instead of a CSV (see below) |
| `--column NAME` | CSV column with the code (default `sku`) |
| `--text-column NAME` | optional column printed as a second line, cut with `...` if too long |
| `--copies-column NAME` | CSV column with the number of labels to print for each row (see below) |
| `--skip N` | `pdf` on sheet layouts: leave the first N labels empty, to use up a partly used sheet |
| `--font FILE` | `pdf`: TrueType font for the description line (see below) |
| `--barcode code128\|qr` | symbology (default `code128`) |
| `--config FILE` | TOML file with your own layouts |
| `--strict` | stop with exit 1 and write nothing if there are warnings |

Rows where every cell is empty (common at the end of a spreadsheet export) are skipped. A code that appears on more than one row is still printed each time, but each repeat is reported with both line numbers. Both cases are printed as warnings on stderr and counted in the summary line:

```text
shelf-labels: warning: stock.csv, line 49: code 'WID-0042' already on line 47
shelf-labels: warning: stock.csv, line 52: blank row skipped
wrote 50 labels on 2 page(s) to labels.pdf, 1 blank row(s) skipped, 1 duplicate code(s)
```

With `--copies-column`, each row is printed as many times as that column says, for example to label every unit of a delivery:

```sh
shelf-labels pdf examples/delivery.csv -o labels.pdf --layout avery-5160 --text-column name --copies-column qty
```

A row with `0` prints nothing. An empty cell, a negative number or anything that is not a whole number (`1.5`, `1,000`) stops the run with the line number, and so does a total of more than 10,000 labels. The option is for CSV input only.

To finish a sheet that already has labels missing, count the used ones from the top left, row by row, and pass that number:

```sh
shelf-labels pdf examples/delivery.csv -o labels.pdf --layout avery-5160 --copies-column qty --skip 7
```

Only the first page is affected. N must be smaller than the number of labels on a sheet.

Use `-` as the CSV input for either format to read UTF-8 from stdin. With `zpl -o -`, stdout carries only UTF-8 printer commands. Warnings and errors go to stderr. Validation finishes before any labels are sent. PDF output needs a file path.

```sh
shelf-labels zpl - --layout zebra-2x1 -o - < examples/locations.csv > labels.zpl
```

Send a ZPL file to a networked Zebra printer with, for example, `nc printer-host 9100 < labels.zpl`.

### Labels from Warehouse-inventory-api

Instead of a CSV, `--from-api` reads every SKU from a [Warehouse-inventory-api](https://github.com/akincenk/Warehouse-inventory-api) server (`GET /api/v1/skus`), so the labels match the database:

```sh
export INVENTORY_API_KEY=...   # the server's API_KEY; sent as X-API-Key
shelf-labels pdf --from-api https://inventory.example.com -o labels.pdf --layout avery-5160 --text-column name
```

- The address can be the server (`http://localhost:8000`) or the full `.../api/v1/skus` URL. Only http and https are accepted.
- The code is the SKU `code`; `--text-column` can be `name` or `category`. `--column` is for CSV only.
- The key is read only from `INVENTORY_API_KEY`, never from the command line, and is never printed. It is not sent over plain http except to localhost, and redirects are not followed, so the key cannot be passed on to another host.
- The API accepts SKU codes that cannot go on a label here (anything outside printable ASCII, such as `ÇİM-01`). Those are skipped with a warning that names the code; `--strict` stops instead.

When printing a PDF on label sheets, print at 100% ("actual size"), not "fit to page".

## Layouts

Built-in layouts (millimetres):

| Name | Label | Use |
| --- | --- | --- |
| `avery-5160` | 66.7 x 25.4 | US Letter sheet, 3 x 10 |
| `avery-5163` | 101.6 x 50.8 | US Letter sheet, 2 x 5 |
| `avery-l7160` | 63.5 x 38.1 | A4 sheet, 3 x 7 |
| `zebra-2x1` | 50.8 x 25.4 | thermal roll, 203 dpi |
| `zebra-4x2` | 101.6 x 50.8 | thermal roll, 203 dpi |

Add your own in a TOML file and pass it with `--config`. A table with `page` is a sheet; without `page` it is a roll label (one label per PDF page, and the size used for ZPL):

```toml
[bin-tag]
label_width = 76.2
label_height = 50.8
dpi = 300

[my-sheet]
page = "a4"        # letter or a4
columns = 2
rows = 8
label_width = 99.1
label_height = 33.9
margin_left = 4.65
margin_top = 12.9
gap_x = 2.5
gap_y = 0
```

## Descriptions in other alphabets

The PDF uses Helvetica, which covers Western European letters. Turkish, Polish, Cyrillic or Chinese names need a font that has those letters:

```sh
shelf-labels pdf stock.csv -o labels.pdf --layout avery-5160 --text-column name --font "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
```

Letters that the font does not have print as a box. Each such row is a warning, so `--strict` stops before a sheet is wasted. Only the description uses this font; codes stay plain ASCII. Fonts must be TrueType (`.ttf`), and scripts that join or reorder letters, such as Arabic or Hindi, are not supported.

ZPL sends the text as UTF-8 and the printer's own font draws it. In the Labelary viewer that font has Turkish, Polish, Greek and Cyrillic letters, but leaves Chinese out. A real printer depends on the fonts installed on it, and the tool cannot check that.

## Rules the codes follow

- 1 to 64 characters, printable ASCII, no leading or trailing spaces. This matches what stock-count and Warehouse-inventory-api accept, and avoids characters that scan differently on different devices.
- A Code 128 bar is never thinner than 0.25 mm. If codes do not fit, the tool reports every affected CSV line or API item and leaves the output file untouched. QR fits much longer codes on the same label.
- In ZPL, every field goes through `^FH`, so `^`, `~` and `_` in a code or description are printed as text and cannot act as printer commands.

## What has been checked

- PDF: every built-in layout, both symbologies, decoded back by zxing-cpp at 300 dpi in the test suite.
- ZPL: the output was rendered once with the Labelary online ZPL viewer and decoded with zxing-cpp (Code 128, QR, and a code containing `^ ~ _`). It has not been printed on a physical Zebra printer yet.
- Scanning the printed labels with stock-count on a phone has not been tested yet.

## Development

```sh
pip install -e '.[dev]'
ruff check . && ruff format --check .
pytest -q
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request, and [ROADMAP.md](ROADMAP.md) for planned work.

## License

MIT, see [LICENSE](LICENSE).
