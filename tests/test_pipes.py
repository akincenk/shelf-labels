import io
import sys

import pytest

from shelf_labels.cli import main


def test_zpl_pipe_matches_file_and_keeps_warnings_separate(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    csv = '\ufeff"code",name\r\nA-01,Café ^~_\r\n,\r\nA-01,Shelf B\r\n'
    source = tmp_path / "input.csv"
    source.write_bytes(csv.encode())
    output = tmp_path / "labels.zpl"
    options = ["--layout", "zebra-2x1", "--column", "code", "--text-column", "name"]
    assert main(["zpl", str(source), "-o", str(output), *options]) == 0
    capsys.readouterr()

    stream = io.StringIO(csv)
    monkeypatch.setattr(sys, "stdin", stream)
    assert main(["zpl", "-", "-o", "-", *options]) == 0
    result = capsys.readouterr()
    assert result.out == output.read_text(encoding="utf-8")
    assert "Café _5E_7E_5F" in result.out
    assert "blank row skipped" in result.err and "already on line 2" in result.err
    assert not stream.closed
    assert not (tmp_path / "-").exists()


def test_pipe_uses_utf8_even_with_an_ascii_console(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stdin = io.TextIOWrapper(io.BytesIO("sku,name\nA-01,Café\n".encode()), encoding="ascii")
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)
    assert main(["zpl", "-", "-o", "-", "--layout", "zebra-2x1", "--text-column", "name"]) == 0
    assert "Café".encode() in stdout.buffer.getvalue()
    assert not stdin.closed


def test_pdf_reads_csv_from_stdin(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("sku\nA-01\n"))
    out = tmp_path / "labels.pdf"
    assert main(["pdf", "-", "--layout", "avery-5160", "-o", str(out)]) == 0
    assert out.read_bytes().startswith(b"%PDF")


def test_pdf_rejects_stdout(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    csv = tmp_path / "input.csv"
    csv.write_text("sku\nA-01\n")
    assert main(["pdf", str(csv), "-o", "-", "--layout", "avery-5160"]) == 1
    assert "PDF" in capsys.readouterr().err
    assert not (tmp_path / "-").exists()


@pytest.mark.parametrize(
    ("csv", "options", "error"),
    [
        ("wrong\nA-01\n", [], "no column"),
        ("sku\nA-01\nA-01\n", ["--strict"], "nothing written"),
        ("sku\nA-01\n00012345678905123456\n", [], "does not fit"),
    ],
)
def test_pipe_errors_leave_stdout_empty(tmp_path, monkeypatch, capsys, csv, options, error):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "stdin", io.StringIO(csv))
    assert main(["zpl", "-", "-o", "-", "--layout", "zebra-2x1", *options]) == 1
    result = capsys.readouterr()
    assert result.out == "" and error in result.err
    assert not (tmp_path / "-").exists()
