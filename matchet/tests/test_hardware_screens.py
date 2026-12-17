"""Matchet's handheld screens on the real unit, compared pixel for pixel with the simulator (next-phase.md 1a).

Walks screens that only show things: Home, Settings, the Bands list, and back. It never taps a button that
sweeps, calibrates, saves or enters DFU, and it checks each screen before tapping on it, so a tap can't land
on the wrong button (Settings' buttons start a calibration or touch calibration). It ends on Home, as it starts.

Needs Matchet's firmware on the unit, on Home, and the simulator's screens from the same fork commit and
version (Home's title says it: "Matchet 0.1.2"; a build that isn't a release, "Matchet dev", and no version):

    make -C ~/git/NanoVNA-D/matchet sim OUT=/some/folder MATCHET_VERSION=0.1.2
    MATCHET_HARDWARE=1 MATCHET_SIM_SCREENS=/some/folder/screens .venv/bin/pytest tests/test_hardware_screens.py

A screen that differs is saved to output/hardware-check/ (what the unit showed, and a picture of the
differing pixels in magenta) and the walk stops there.
"""

import os
from pathlib import Path

import pytest
from hardware_screen import Screen, diff_picture, differences, in_palette, read_bmp, write_bmp
from serial.tools import list_ports

from matchet.device import NanoVNA, find_port

pytestmark = pytest.mark.skipif(os.environ.get("MATCHET_HARDWARE") != "1",
                                reason="set MATCHET_HARDWARE=1 with the NanoVNA plugged in")

BATTERY = (160, 0, 80, 28)  # Home's battery voltage: the unit's real one, not the simulator's
OUT = Path(__file__).parent.parent / "output" / "hardware-check"

# Where each button is, in portrait pixels (the middle of the button in the simulator's screens).
HOME_SETTINGS = (120, 283)
HOME_BANDS = (120, 56)
SETTINGS_BACK = (120, 238)  # the fourth of four: Calibrate a range, Touch calibration, Firmware update
BANDS_BACK = (40, 40)

# (what to tap, the screen it must lead to, rectangles to ignore)
WALK = [
    (HOME_SETTINGS, "settings", ()),
    (SETTINGS_BACK, "settings-home", (BATTERY,)),
    (HOME_BANDS, "presets-00", ()),
    (BANDS_BACK, "home-full-0", (BATTERY,)),
]


@pytest.fixture(scope="module")
def sims():
    folder = os.environ.get("MATCHET_SIM_SCREENS")
    if not folder:
        pytest.skip("set MATCHET_SIM_SCREENS to the simulator's screens folder (see this file's docstring)")
    path = Path(folder)
    if not (path / "settings.bmp").is_file():
        pytest.fail(f"{path} has no simulator screens (settings.bmp missing)")
    return path


@pytest.fixture(scope="module")
def screen():
    nano = NanoVNA.open(find_port(list_ports.comports()))
    yield Screen(nano)
    nano.close()


def expected(screen, sims, name):
    """The simulator's screen as the unit's `capture rle` can show it (its palette: other colors as its first).
    So button colors and the highlight aren't compared, only what's on screen and where (the simulator checks
    the colors)."""
    return in_palette(read_bmp(sims / f"{name}.bmp"), screen.palette)


def mismatch(shot, expected, name, ignore) -> str:
    """'' if the unit shows the expected screen, else what differs (with pictures saved to look at)."""
    bad = differences(shot, expected, ignore)
    if not bad:
        return ""
    OUT.mkdir(parents=True, exist_ok=True)
    write_bmp(OUT / f"{name}-unit.bmp", shot)
    write_bmp(OUT / f"{name}-diff.bmp", diff_picture(shot, expected, ignore))
    xs, ys = [x for x, _ in bad], [y for _, y in bad]
    return (f"{len(bad)} pixels differ from the simulator's {name}, inside x {min(xs)}-{max(xs)}, "
            f"y {min(ys)}-{max(ys)}; see {OUT / (name + '-diff.bmp')}")


def test_the_screens_match_the_simulator(screen, sims):
    shot = screen.capture()
    homes = [f"home-full-{i}" for i in range(6)] + ["settings-home"]
    if not any(not differences(shot, expected(screen, sims, h), (BATTERY,)) for h in homes):
        OUT.mkdir(parents=True, exist_ok=True)
        write_bmp(OUT / "start-unit.bmp", shot)
        pytest.fail(f"The unit isn't on Home (or its Home differs from the simulator's); nothing was tapped. "
                    f"Put it on Home and run again. What it showed: {OUT / 'start-unit.bmp'}")
    for tap, name, ignore in WALK:
        screen.tap(*tap)
        problem = mismatch(screen.capture(), expected(screen, sims, name), name, ignore)
        assert not problem, problem  # stop here: the next tap would land on an unchecked screen
