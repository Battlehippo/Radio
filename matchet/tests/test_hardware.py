"""The real NanoVNA, plugged in (what the fake link can't show: USB, timing, the real firmware).

All but one only read: the version, board, sweep settings, the last sweep's data and the calibration
status. test_a_40m_scan_puts_the_settings_back sweeps 40 m once (inside the band, the NanoVNA's tiny
signal) and checks your settings come back. They run only when you ask:

    MATCHET_HARDWARE=1 .venv/bin/pytest tests/test_hardware.py
"""

import math
import os
import re

import pytest
from serial.tools import list_ports

from matchet.device import DeviceError, NanoVNA, find_port
from matchet.scan import calibration_status, scan, scan_s21, thru_calibrated

pytestmark = pytest.mark.skipif(os.environ.get("MATCHET_HARDWARE") != "1",
                                reason="set MATCHET_HARDWARE=1 with the NanoVNA plugged in")


@pytest.fixture(scope="module")
def nano():
    device = NanoVNA.open(find_port(list_ports.comports()))
    yield device
    device.close()


def test_it_answers_with_a_version(nano):
    [version] = nano.ask("version")
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)


def test_it_is_a_nanovna(nano):
    assert any("NanoVNA" in line for line in nano.ask("info"))


def test_it_reports_its_sweep_settings(nano):
    [settings] = nano.ask("sweep")
    start, stop, points = map(int, settings.split())
    assert 0 < start < stop and points > 1


def test_asking_twice_stays_in_step(nano):
    assert nano.ask("version") == nano.ask("version")


def test_a_40m_scan_puts_the_settings_back(nano):
    before = nano.ask("sweep")
    first_frequency = nano.ask("frequencies")[0]
    readings = scan(nano, 7_000_000, 7_300_000, 11)
    assert [r.hz for r in readings] == list(range(7_000_000, 7_300_001, 30_000))
    assert nano.ask("sweep") == before
    assert nano.ask("frequencies")[0] == first_frequency  # the frequency list really came back too


def test_the_last_sweeps_data_matches_its_frequencies(nano):
    # data 0 (S11) has one "real imaginary" line per frequency, every number a plain decimal
    data, frequencies = nano.ask("data", 0), nano.ask("frequencies")
    assert len(data) == len(frequencies) > 1
    assert all(len(line.split()) == 2 and all(abs(float(v)) < 10 for v in line.split()) for line in data)


def test_cal_alone_only_reports_the_status(nano):
    # what scan.py reads to warn about an uncalibrated sweep; `cal` with no step changes nothing
    [status] = nano.ask("cal")
    assert status.strip() and status == nano.ask("cal")[0]


# The bench's calibration: the handheld's HF slot (1.7-56 MHz, 101 points; open, short, load, thru, 2026-12-16).
# Swept as a fixed range, not the unit's current one: another screen (the cable check) leaves that wider than
# any calibration, and past it nothing is corrected (SWR 1.036 at 136.7 MHz, 2026-12-16).
BENCH_RANGE = (1_700_000, 56_000_000, 101)
LOAD_SWR_LIMIT = 1.02  # return loss 40 dB; bench 2026-12-16: worst of 4 seatings 1.0004 (next-phase.md 1b)


@pytest.mark.skipif(os.environ.get("MATCHET_LOAD") != "1", reason="set MATCHET_LOAD=1 with a 50 ohm load on PORT 1")
def test_a_50_ohm_load_reads_matched_across_the_calibration(nano):
    # The load the calibration was made with reads as 50 ohms: proves the calibration applies, not that it's
    # accurate (it was taught that this load is 50 ohms).
    assert {"cal'ed", "load", "Es", "Er"} <= calibration_status(nano), "no one-port calibration in use"
    readings = scan(nano, *BENCH_RANGE)
    worst = max(readings, key=lambda r: r.swr)
    assert worst.swr < LOAD_SWR_LIMIT, f"SWR {worst.swr:.3f} at {worst.hz / 1e6:.3f} MHz with the load on PORT 1"


THRU_LOSS_LIMIT_DB = 0.1  # user 2026-12-16; bench 2026-12-16: worst of 3 sweeps 0.0048 dB (next-phase.md 1b)


@pytest.mark.skipif(os.environ.get("MATCHET_THRU") != "1", reason="set MATCHET_THRU=1 with the thru cable PORT 1 to PORT 2")
def test_the_thru_reads_no_loss_across_the_calibration(nano):
    # Like the load: the thru the calibration was made with reads as no loss, which proves the THRU step
    # applies, not that it's accurate.
    assert thru_calibrated(calibration_status(nano)), "no thru calibration (step 4) in use"
    worst = max(scan_s21(nano, *BENCH_RANGE), key=lambda t: abs(20 * math.log10(abs(t.s21))))
    loss = 20 * math.log10(abs(worst.s21))
    assert abs(loss) < THRU_LOSS_LIMIT_DB, f"{loss:+.3f} dB at {worst.hz / 1e6:.3f} MHz through the thru cable"


def test_a_second_open_is_refused_while_the_first_holds_the_port(nano):
    # QA 2026-11-16, F2: the lock is what stops two programs mixing commands on macOS/Linux.
    # Asks nothing of the NanoVNA: the second open fails before any command is sent.
    with pytest.raises(DeviceError, match="Another program is using the NanoVNA"):
        NanoVNA.open(find_port(list_ports.comports()))
