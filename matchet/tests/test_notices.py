"""THIRD-PARTY-NOTICES.txt: every file the app bundles is covered by a license notice, or the build stops.

Uses the real installed pyserial (no license file of its own: the fallback in packaging/licenses),
pyusb (ships one) and libusb-package (carries libusb, LGPL 2.1).
"""
import os
import sys
from pathlib import Path

import pytest
import serial
import usb
import libusb_package

PACKAGING = Path(__file__).parents[1] / "packaging"
sys.path.insert(0, str(PACKAGING))  # the folder is named "packaging", so it can't be a package here
import notices  # noqa: E402

LIBUSB = next(p for p in Path(libusb_package.__file__).parent.iterdir() if p.name.startswith("libusb-1.0"))
OURS = [str(Path(__file__).parents[1] / "src")]


def collect(*srcs, **kwargs):
    kwargs.setdefault("dpkg_copyright", lambda path: None)
    return notices.collect([(Path(s).name, str(s)) for s in srcs], OURS, **kwargs)


def test_a_package_with_its_own_license_file_gets_that_text():
    found = collect(usb.__file__)
    assert list(found) == ["pyusb 1.3.1"]
    assert "Redistribution and use" in found["pyusb 1.3.1"]


def test_a_package_without_one_gets_the_checked_in_copy():
    found = collect(serial.__file__)
    assert found["pyserial 3.5"] == (PACKAGING / "licenses" / "pyserial-3.5.txt").read_text()


def test_a_package_with_no_license_anywhere_stops_the_build(tmp_path):
    with pytest.raises(LookupError, match=r"pyserial 3\.5.*pyserial-3\.5\.txt"):
        collect(serial.__file__, fallbacks=tmp_path)


def test_many_files_from_one_package_make_one_notice():
    assert list(collect(serial.__file__, Path(serial.__file__).parent / "serialutil.py")) == ["pyserial 3.5"]


def test_libusb_gets_the_lgpl_and_where_its_source_is():
    found = collect(LIBUSB)
    assert "libusb-package 1.0.30.1" in found  # the package around it (Apache 2.0)
    libusb = found["libusb (GNU LGPL 2.1)"]
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in libusb and "https://github.com/libusb/libusb" in libusb


PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"  # tests run on 3.12 and 3.15


def test_the_standard_library_is_covered_by_pythons_notice(tmp_path):
    (tmp_path / f"python-{PYTHON}.txt").write_text("PSF text")
    assert collect(os.__file__, fallbacks=tmp_path) == {f"Python {PYTHON}": "PSF text"}


def test_a_python_with_no_notice_stops_the_build(tmp_path):
    with pytest.raises(LookupError, match=rf"python-{PYTHON}\.txt"):
        collect(os.__file__, fallbacks=tmp_path)


def test_the_python_the_app_is_built_with_has_its_notice():
    # 3.12: matchet-app.yml's python-version. Its license page covers OpenSSL, libffi, expat and zlib too.
    assert "PYTHON SOFTWARE FOUNDATION LICENSE" in (PACKAGING / "licenses" / "python-3.12.txt").read_text()


def test_our_own_files_need_no_notice():
    assert collect(Path(OURS[0]) / "matchet" / "cli.py") == {}


def test_a_system_library_takes_its_debian_copyright_file(tmp_path):
    lib = tmp_path / "libgtk-3.so.0"
    lib.write_bytes(b"")
    found = collect(lib, dpkg_copyright=lambda path: ("libgtk-3-0t64", "GTK copyright text"))
    assert found == {"libgtk-3-0t64 (Debian package)": "GTK copyright text"}


def test_every_uncovered_file_is_named_at_once(tmp_path):
    a, b = tmp_path / "liba.so", tmp_path / "libb.so"
    a.write_bytes(b"")
    b.write_bytes(b"")
    with pytest.raises(LookupError) as error:
        collect(a, b)
    assert "liba.so" in str(error.value) and "libb.so" in str(error.value)


def test_entries_without_a_source_file_are_skipped():
    assert notices.collect([("base_library.zip", None), ("x", "-")], OURS, dpkg_copyright=lambda p: None) == {}


def test_the_file_starts_with_the_app_license_and_lists_each_notice(tmp_path):
    out = notices.write([("serial", serial.__file__), ("usb", usb.__file__)], OURS, tmp_path / "N.txt",
                        dpkg_copyright=lambda path: None)
    text = out.read_text()
    assert text.startswith("Matchet is under the MIT License")
    assert text.index("pyserial 3.5") < text.index("pyusb 1.3.1")  # sorted, easy to find


@pytest.mark.parametrize("name", ["icon-theme.cache", "mime.cache", "giomodule.cache"])
def test_indexes_the_system_generates_need_no_notice(tmp_path, name):
    cache = tmp_path / name
    cache.write_bytes(b"")
    assert collect(cache) == {}


def test_other_cache_files_still_need_one(tmp_path):
    cache = tmp_path / "loaders.cache.so"
    cache.write_bytes(b"")
    with pytest.raises(LookupError, match="loaders.cache.so"):
        collect(cache)


def test_dpkg_is_asked_with_the_usr_merged_path_too(tmp_path, monkeypatch):
    # Ubuntu 24.04: /lib is a link to /usr/lib, and dpkg may know a file by either path.
    asked = []

    def fake_run(command, **kwargs):
        asked.append(command[-1])
        return type("Done", (), {"returncode": 1, "stdout": ""})()

    monkeypatch.setattr(notices.subprocess, "run", fake_run)
    monkeypatch.setattr(notices.os.path, "realpath", lambda p: "/usr/lib/x86_64-linux-gnu/libz.so.1.3")
    assert notices._dpkg_copyright("/lib/x86_64-linux-gnu/libz.so.1") is None
    assert asked == ["/lib/x86_64-linux-gnu/libz.so.1", "/usr/lib/x86_64-linux-gnu/libz.so.1.3",
                     "/lib/x86_64-linux-gnu/libz.so.1.3"]
