"""Presets shared by the app and the NanoVNA firmware (user, 2026-12-14): any frequency may be swept;
presets cover ham bands and the services the user named. Edges typed from the rules (eCFR, current as
of 2026-12-10) and weather.gov/nwr (read 2026-12-14), not computed."""
import pytest

from matchet.presets import PRESETS, preset, sweep_range

MHZ = 1_000_000


@pytest.mark.parametrize("name, low, high", [
    ("160m", 1.8, 2.0), ("80m", 3.5, 4.0), ("60m", 5.3305, 5.4064), ("40m", 7.0, 7.3),
    ("30m", 10.1, 10.15), ("20m", 14.0, 14.35), ("17m", 18.068, 18.168), ("15m", 21.0, 21.45),
    ("12m", 24.89, 24.99), ("10m", 28.0, 29.7), ("6m", 50.0, 54.0), ("2m", 144.0, 148.0),
    ("1.25m", 222.0, 225.0), ("70cm", 420.0, 450.0), ("33cm", 902.0, 928.0), ("23cm", 1240.0, 1300.0),
    ("LoRa 915", 902.0, 928.0),        # Meshtastic / MeshCore, US: 15.247(a)(1)
    ("Airband", 108.0, 137.0),         # 87.173: 108.000-136.975 MHz channels
    ("ADS-B", 1090.0, 1090.0),         # 87.173: 1090.000 MHz
    ("Marine VHF", 156.0, 162.025),    # 80.373: 156.000 MHz to channel 88B, 162.025 MHz
    ("NOAA weather", 162.4, 162.55),   # weather.gov/nwr: 7 channels
    ("CB", 26.965, 27.405),            # 95.963: channels 1-40
    ("MURS", 151.82, 154.6),           # 95.2763: 5 channels
    ("GMRS/FRS", 462.55, 467.725),     # 95.1763, 95.563
    ("FM broadcast", 88.0, 108.0),     # 73.201
])
def test_preset_edges(name, low, high):
    p = preset(name)
    assert (p.low_hz, p.high_hz) == (round(low * MHZ), round(high * MHZ))


def test_every_preset_has_a_group_and_a_source_and_unique_name():
    names = [p.name for p in PRESETS]
    assert len(names) == len(set(names)) == 25
    assert all(p.group and p.source for p in PRESETS)


def test_unknown_preset():
    with pytest.raises(ValueError, match="preset"):
        preset("11m")


# Sweep: the band plus half its width each side (so a dip just outside shows), at least 3% of the
# band's center each side (so narrow or single-frequency presets get a usable sweep). Matchet's choice.
def test_sweep_range_half_band_margin():
    # 10 m: width 1.7 MHz, half 0.85 MHz; 3% of 28.85 MHz is 0.8655 MHz, which wins: 27.1345-30.5655.
    assert sweep_range(preset("10m")) == (27_134_500, 30_565_500)
    # 160 m: width 0.2 MHz, half 0.1; 3% of 1.9 is 0.057: half-band wins: 1.7-2.1 MHz.
    assert sweep_range(preset("160m")) == (1_700_000, 2_100_000)


def test_sweep_range_single_frequency():
    # ADS-B: 3% of 1090 MHz is 32.7 MHz each side.
    assert sweep_range(preset("ADS-B")) == (1_057_300_000, 1_122_700_000)


def test_every_sweep_fits_the_nanovna_h():
    # NanoVNA-D: FREQUENCY_MIN 600 Hz, FREQUENCY_MAX 2.7 GHz (nanovna.h).
    assert all(600 <= sweep_range(p)[0] < sweep_range(p)[1] <= 2_700_000_000 for p in PRESETS)


@pytest.mark.parametrize("name", [p.name for p in PRESETS if p.group == "Ham"])
def test_ham_preset_sweeps_stay_out_of_restricted_bands(name):
    # Their bands touch none; the margin stops 1 kHz short of the nearest restricted band.
    from matchet.restricted import restricted_overlap
    assert restricted_overlap(*sweep_range(preset(name))) is None


def test_the_margin_stops_short_of_a_restricted_band():
    # 2 m's 3% margin would reach 152.38 MHz; 149.9-150.05 MHz is restricted, so it stops at 149.899.
    assert sweep_range(preset("2m")) == (139_620_000, 149_899_000)


def test_a_preset_inside_a_restricted_band_keeps_its_margin():
    # Airband sits in 108-121.94 and 123-138 MHz: its sweep is the plain margin, and gets a notice.
    assert sweep_range(preset("Airband")) == (93_500_000, 151_500_000)
