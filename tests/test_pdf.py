"""Render real PDFs, rasterize them and decode every barcode with ZXing (the decoder stock-count falls back to)."""

import pypdfium2 as pdfium
import pytest
import zxingcpp

from shelf_labels.data import Label
from shelf_labels.layouts import PAGES, load_layouts
from shelf_labels.pdf import _positions, load_font, missing_characters, render_pdf

LAYOUTS = load_layouts()
CODES = ["A-01-01", "WIDGET-0042", "12345678", "loc/R2 S3", "x", "Q^Z~_9", "AB-1234-XY07"]
FORMAT = {"code128": zxingcpp.BarcodeFormat.Code128, "qr": zxingcpp.BarcodeFormat.QRCode}


def decode(path, dpi=300):
    pages = []
    for page in pdfium.PdfDocument(path):
        found = zxingcpp.read_barcodes(page.render(scale=dpi / 72).to_pil())
        pages.append(sorted((r.text, r.format) for r in found))
    return pages


@pytest.mark.parametrize("layout", ["avery-5160", "avery-5163", "avery-l7160", "zebra-2x1", "zebra-4x2"])
@pytest.mark.parametrize("symbology", ["code128", "qr"])
def test_every_label_scans_back_to_its_code(tmp_path, layout, symbology):
    out = tmp_path / "labels.pdf"
    labels = [Label(c, "Some description that is far too long to fit on one small label") for c in CODES]
    pages = render_pdf(labels, LAYOUTS[layout], out, symbology)
    decoded = decode(out)
    assert len(decoded) == pages
    assert sorted(item for page in decoded for item in page) == sorted((c, FORMAT[symbology]) for c in CODES)


@pytest.mark.parametrize("symbology", ["code128", "qr"])
def test_font_prints_a_turkish_description(tmp_path, symbology):
    out = tmp_path / "labels.pdf"
    font = load_font("Vera.ttf")  # comes with reportlab; has Turkish letters, no Cyrillic
    render_pdf([Label("A-1", "Şeker ığüşöç Łat")], LAYOUTS["zebra-4x2"], out, symbology, font=font)
    text = pdfium.PdfDocument(out)[0].get_textpage().get_text_bounded()
    assert "Şeker ığüşöç Łat" in text
    assert decode(out) == [[("A-1", FORMAT[symbology])]]


def test_missing_characters():
    assert missing_characters("Şeker ığü şeker café “€5” ½ αβ ■") == "Şığş"
    font = load_font("Vera.ttf")
    assert missing_characters("Şeker ığü Чай", font) == "Чай"


def test_bad_font(tmp_path):
    (tmp_path / "x.ttf").write_text("not a font")
    for name in ("x.ttf", "missing.ttf"):
        with pytest.raises(ValueError, match=f"font .*{name}: "):
            load_font(tmp_path / name)


def test_sheet_spills_onto_a_second_page(tmp_path):
    out = tmp_path / "labels.pdf"
    codes = [f"BIN-{i:03}" for i in range(31)]
    assert render_pdf([Label(c) for c in codes], LAYOUTS["avery-5160"], out) == 2
    first, second = decode(out)
    assert len(first) == 30 and second == [("BIN-030", zxingcpp.BarcodeFormat.Code128)]


def test_code_too_long_for_code128_is_refused_and_no_file_is_written(tmp_path):
    out = tmp_path / "labels.pdf"
    with pytest.raises(ValueError, match="use --barcode qr"):
        render_pdf([Label("A1"), Label("X" * 40)], LAYOUTS["avery-5160"], out)
    assert not out.exists()
    render_pdf([Label("X" * 64)], LAYOUTS["avery-5160"], out, "qr")  # QR takes the longest allowed code
    assert decode(out) == [[("X" * 64, zxingcpp.BarcodeFormat.QRCode)]]


def decode_slots(path, layout, dpi=300):
    """Decode every slot on its own: ZXing merges identical codes that sit next to each other on a page."""
    k, page_h = dpi / 25.4, PAGES[layout.page][1]
    slots = []
    for page in pdfium.PdfDocument(path):
        image = page.render(scale=dpi / 72).to_pil()
        for x, y in _positions(layout):
            box = (x, page_h - y - layout.label_height, x + layout.label_width, page_h - y)
            slots.append([r.text for r in zxingcpp.read_barcodes(image.crop([round(v * k) for v in box]))])
    return slots


def test_skip_leaves_the_first_slots_empty_on_the_first_page_only(tmp_path):
    out = tmp_path / "labels.pdf"
    layout = LAYOUTS["avery-l7160"]  # 21 per sheet
    assert render_pdf([Label("A-01")] * 17 + [Label("B-02")] * 2, layout, out, skip=4) == 2
    assert decode_slots(out, layout) == [[]] * 4 + [["A-01"]] * 17 + [["B-02"]] * 2 + [[]] * 19
    assert render_pdf([Label("A-01")], layout, out, skip=20) == 1  # only the last slot is left
    assert decode_slots(out, layout) == [[]] * 20 + [["A-01"]]


@pytest.mark.parametrize(
    ("layout", "skip", "error"),
    [
        ("avery-5160", 30, "must be 0 to 29 on layout avery-5160, got 30"),
        ("avery-5160", -1, "must be 0 to 29"),
        ("zebra-2x1", 1, "is a roll layout"),
    ],
)
def test_bad_skip_writes_nothing(tmp_path, layout, skip, error):
    out = tmp_path / "labels.pdf"
    with pytest.raises(ValueError, match=error):
        render_pdf([Label("A-01")], LAYOUTS[layout], out, skip=skip)
    assert not out.exists()
