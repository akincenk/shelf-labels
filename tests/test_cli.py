import pytest

from shelf_labels.cli import main


def test_pdf_and_zpl_end_to_end(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    csv.write_text("sku,name\nA-01,Shelf A\nB-02,Shelf B\n")
    assert (
        main(["pdf", str(csv), "-o", str(tmp_path / "l.pdf"), "--layout", "avery-5160", "--text-column", "name"]) == 0
    )
    assert (tmp_path / "l.pdf").read_bytes().startswith(b"%PDF")
    assert main(["zpl", str(csv), "-o", str(tmp_path / "l.zpl"), "--layout", "zebra-2x1", "--barcode", "qr"]) == 0
    assert (tmp_path / "l.zpl").read_text().count("^XA") == 2
    assert "wrote 2 labels" in capsys.readouterr().out


def test_errors_are_one_line_and_exit_1(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    csv.write_text("sku\nA\n")
    assert main(["pdf", str(csv), "-o", str(tmp_path / "x.pdf"), "--layout", "nope"]) == 1
    assert "unknown layout 'nope'" in capsys.readouterr().err
    assert main(["pdf", str(tmp_path / "missing.csv"), "-o", "x.pdf", "--layout", "avery-5160"]) == 1
    assert "No such file" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["pdf", "zpl"])
def test_all_oversized_codes_report_original_lines(command, tmp_path, capsys):
    csv = tmp_path / "stock.csv"
    code = "X" * 40
    csv.write_text(f"sku,name\nA-01,Small\n{code},Large\n,\n{code},Another\n")
    out = tmp_path / f"labels.{command}"
    out.write_bytes(b"previous output")
    assert main([command, str(csv), "-o", str(out), "--layout", "zebra-2x1", "--text-column", "name"]) == 1
    cap = capsys.readouterr()
    errors = [line for line in cap.err.splitlines() if "does not fit" in line]
    assert len(errors) == 2
    for line, error in zip((3, 5), errors):
        assert f"{csv}, line {line}: {code!r} does not fit as code128" in error
        assert "use --barcode qr" in error
    assert cap.out == ""
    assert out.read_bytes() == b"previous output"


@pytest.mark.parametrize("command", ["pdf", "zpl"])
def test_qr_fit_error_names_csv_line(command, tmp_path, capsys):
    config = tmp_path / "tiny.toml"
    config.write_text("[tiny]\nlabel_width = 10\nlabel_height = 10\n")
    csv = tmp_path / "stock.csv"
    csv.write_text("sku\nA-01\n")
    out = tmp_path / f"labels.{command}"
    args = [command, str(csv), "-o", str(out), "--config", str(config), "--layout", "tiny", "--barcode", "qr"]
    assert main(args) == 1
    assert f"{csv}, line 2: 'A-01' does not fit as qr" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("command", ["pdf", "zpl"])
def test_height_error_identifies_row_with_extra_text(command, tmp_path, capsys):
    config = tmp_path / "short.toml"
    config.write_text("[short]\nlabel_width = 50\nlabel_height = 14\n")
    csv = tmp_path / "stock.csv"
    csv.write_text("sku,name\nA-01,\nA-02,Shelf\n")
    out = tmp_path / f"labels.{command}"
    args = [command, str(csv), "-o", str(out), "--config", str(config), "--layout", "short", "--text-column", "name"]
    assert main(args) == 1
    assert f"{csv}, line 3: label is too short" in capsys.readouterr().err
    assert not out.exists()


def test_layouts_lists_builtins(capsys):
    assert main(["layouts"]) == 0
    assert "avery-5160" in capsys.readouterr().out


def test_warnings_summary_and_strict(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    csv.write_text("sku,name\nA-01,x\nA-01,y\n,\n")
    out = tmp_path / "l.pdf"
    assert main(["pdf", str(csv), "-o", str(out), "--layout", "avery-5160"]) == 0
    cap = capsys.readouterr()
    assert "warning: " in cap.err and "line 3: code 'A-01' already on line 2" in cap.err
    assert "wrote 2 labels on 1 page(s)" in cap.out
    assert cap.out.strip().endswith(", 1 blank row(s) skipped, 1 duplicate code(s)")
    out.unlink()
    assert main(["zpl", str(csv), "-o", str(out), "--layout", "zebra-2x1", "--strict"]) == 1
    assert "2 warning(s) and --strict given, nothing written" in capsys.readouterr().err
    assert not out.exists()
    csv.write_text("sku\nA-01\n")
    assert main(["zpl", str(csv), "-o", str(out), "--layout", "zebra-2x1", "--strict"]) == 0
    assert capsys.readouterr().out.strip() == f"wrote 1 labels to {out}"


@pytest.mark.parametrize("command", ["pdf", "zpl"])
def test_copies_column(command, tmp_path, capsys):
    csv = tmp_path / "in.csv"
    csv.write_text("sku,qty\nA-01,3\nB-02,1\n")
    out = tmp_path / "labels"
    args = [command, str(csv), "-o", str(out), "--layout", "zebra-2x1", "--copies-column", "qty"]
    assert main(args) == 0
    assert "wrote 4 labels" in capsys.readouterr().out
    if command == "zpl":
        assert out.read_text().count("^FDA-01^FS") == 6  # barcode and text line on each of 3 labels
    csv.write_text(f"sku,qty\n{'X' * 40},3\n")
    assert main(args) == 1
    assert capsys.readouterr().err.count("does not fit") == 1  # one message per row, not per copy


def test_copies_column_is_refused_with_from_api(tmp_path, capsys):
    out = tmp_path / "l.pdf"
    args = ["pdf", "--from-api", "http://localhost:1", "-o", str(out), "--layout", "avery-5160"]
    assert main([*args, "--copies-column", "qty"]) == 1
    assert "--copies-column is for CSV input" in capsys.readouterr().err


def test_skip_moves_labels_onto_a_second_page(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    csv.write_text("sku\nA-01\nB-02\n")
    args = ["pdf", str(csv), "-o", str(tmp_path / "l.pdf"), "--layout", "avery-5160", "--skip"]
    assert main([*args, "29"]) == 0
    assert "wrote 2 labels on 2 page(s)" in capsys.readouterr().out
    assert main([*args, "30"]) == 1
    assert "must be 0 to 29" in capsys.readouterr().err


def test_description_the_font_cannot_print_is_a_warning(tmp_path, capsys):
    csv, out = tmp_path / "in.csv", tmp_path / "out.pdf"
    csv.write_text("sku,name,qty\nA-1,Şeker,2\nA-2,Чай,1\nA-3,Salt,1\n", encoding="utf-8")
    base = [
        "pdf",
        str(csv),
        "-o",
        str(out),
        "--layout",
        "avery-5160",
        "--text-column",
        "name",
        "--copies-column",
        "qty",
    ]
    assert main(base) == 0
    cap = capsys.readouterr()
    assert cap.err.count("warning: ") == 2  # once per row, not per copy
    assert "line 2: no way to print Ş in 'Şeker'; choose a font that has them with --font" in cap.err
    assert cap.out.endswith(", 2 description(s) with missing characters\n")

    out.unlink()
    assert main([*base, "--font", "Vera.ttf", "--strict"]) == 1
    assert "line 3: no way to print Ч а й in 'Чай'; Vera.ttf does not have them" in capsys.readouterr().err
    assert not out.exists()

    csv.write_text("sku,name,qty\nA-1,Şeker,2\n", encoding="utf-8")
    assert main([*base, "--font", "Vera.ttf", "--strict"]) == 0
    assert "warning" not in capsys.readouterr().err
