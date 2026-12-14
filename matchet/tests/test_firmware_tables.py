"""The firmware's C tables are generated from the app's (firmware_tables.py); the C check itself is
tested in the firmware's CI (matchet/tests/test_tables.c) with the same cases as test_restricted.py."""

from pathlib import Path

import pytest

from matchet import firmware_tables
from matchet.firmware_tables import CASES, files, main

FIRMWARE = Path(__file__).parents[3] / "NanoVNA-D"  # ~/git/NanoVNA-D, beside ~/git/Radio


@pytest.mark.skipif(not (FIRMWARE / "matchet").is_dir(), reason="the firmware tree isn't checked out here")
def test_the_firmware_tree_has_the_current_tables():
    for name, text in files(CASES.read_bytes()).items():
        assert (FIRMWARE / name).read_text() == text, f"{name} is stale: python -m matchet.firmware_tables {FIRMWARE}"


@pytest.mark.parametrize("why", ['say "hi"', "café", "tab\there", "line\nbreak"])
def test_case_text_that_isnt_plain_ascii_is_refused(why):
    cases = ('{"cases": [{"why": %s, "start": 1, "stop": 2, "refused": null}]}' % firmware_tables.json.dumps(why))
    if why == 'say "hi"':
        assert '"say \\"hi\\""' in files(cases.encode())["matchet/tests/restricted_cases.h"]  # quotes escaped
    else:
        with pytest.raises(ValueError, match="plain printable ASCII"):
            files(cases.encode())


def test_it_writes_only_into_a_firmware_tree(tmp_path, capsys):
    assert main([str(tmp_path)]) == 2
    assert "usage" in capsys.readouterr().err and list(tmp_path.iterdir()) == []
    assert main([]) == 2


def test_it_writes_the_three_files(tmp_path):
    (tmp_path / "Makefile").write_text("")
    assert main([str(tmp_path)]) == 0
    assert sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*.[ch]")) == [
        "matchet/tables.c", "matchet/tables.h", "matchet/tests/restricted_cases.h"]
