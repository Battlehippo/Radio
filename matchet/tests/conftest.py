"""Shared test setup."""

from pathlib import Path

import pytest
import serial


# No test opens a real serial port, apart from test_hardware.py, which asks for the NanoVNA by name
# and runs only when you ask. A test that reached the real port once sent a carriage return to
# whatever was on COM7 (a CH340 that wasn't a NanoVNA, Windows, 2026-11-17): a radio's cable there
# could have keyed it (T3). Tests that check how the port is opened put their own stand-in over this.
@pytest.fixture(autouse=True)
def no_real_serial_ports(request, monkeypatch):
    if request.module.__name__ in ("test_hardware", "test_hardware_screens"):
        return

    def refuse(self):
        raise serial.SerialException(f"tests don't open real serial ports ({self.port})")
    monkeypatch.setattr(serial.Serial, "open", refuse)


# The real home folder, noted before any test runs. No test writes there: `matchet flash` saves
# backups in Documents/Matchet/NanoVNA backups by default, and a test once left made-up "backup" data
# in the user's real folder (2026-12-13), where it could have been mistaken for a real backup and
# restored. test_hardware_dfu.py fixes its real folder at import, before this applies, on purpose.
REAL_HOME = Path.home()


@pytest.fixture(autouse=True)
def temporary_home(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("home")
    for variable in ("HOME", "USERPROFILE"):   # what Path.home() reads: macOS/Linux, Windows
        monkeypatch.setenv(variable, str(home))


# No test reaches real USB, apart from test_hardware_dfu.py (the NanoVNA in DFU mode, only when you
# ask): `matchet flash` talks to whatever answers as 0483:df11.
@pytest.fixture(autouse=True)
def no_real_usb(request, monkeypatch):
    if request.module.__name__ == "test_hardware_dfu":
        return

    def refuse(*args, **kwargs):
        raise RuntimeError("tests don't reach real USB devices")
    monkeypatch.setattr("usb.core.find", refuse)


# pytest-playwright 0.10.0 (the latest, checked 2026-11-16) supplies a base_url fixture when
# pytest-base-url isn't installed, written as a session fixture on a class instance, which pytest 10
# will refuse (PytestRemovedIn10Warning). The page tests load index.html from a file and never use
# a base URL, so this replaces it; a conftest fixture wins over a plugin's. Remove it once
# pytest-playwright fixes theirs (pyproject's filterwarnings will say if it's still needed).
@pytest.fixture(scope="session")
def base_url():
    return None
