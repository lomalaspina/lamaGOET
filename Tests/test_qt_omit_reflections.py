#!/usr/bin/env python3
"""The omit-reflections field: parsing, normalisation and round trip."""

from pathlib import Path
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lamagoet_qt.main_window import (  # noqa: E402
    _format_omit_reflections,
    _parse_omit_reflections,
)


def check_parser() -> None:
    assert _parse_omit_reflections("") == []
    assert _parse_omit_reflections("5 5 1\n0 16 -4") == [(5, 5, 1), (0, 16, -4)]
    assert _parse_omit_reflections(" 5,5,1 ; 0 16 -4 ") == [(5, 5, 1), (0, 16, -4)]
    for bad in ("5 5", "5 5 1 2", "5 5 x", "0 0 0"):
        try:
            _parse_omit_reflections(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted {bad!r}")
    assert _format_omit_reflections("5 5 1 0 16 -4") == "5 5 1\n0 16 -4"


def check_window() -> None:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("GUI part skipped: PySide6 is not installed")
        return
    from lamagoet_qt.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as directory:
        window = MainWindow(Path(directory) / "job_options.txt")
        assert window._current_values()["OMIT_REFLECTIONS"] == ""
        window.omit_reflections.setPlainText("5 5 1\n0, 16, -4")
        assert window._current_values()["OMIT_REFLECTIONS"] == "5 5 1 0 16 -4"
        window.omit_reflections.setPlainText("5 5")
        try:
            window._current_values()
        except ValueError as exc:
            assert "triples" in str(exc)
        else:
            raise AssertionError("incomplete triple accepted")
        window.close()
    app.processEvents()


if __name__ == "__main__":
    check_parser()
    check_window()
    print("omit reflections: OK")
