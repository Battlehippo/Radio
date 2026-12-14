"""Bands and presets the app sweeps. Any frequency may be swept (user, 2026-12-14).
Ham band edges: 47 CFR 97.301(a) and (b), Region 2; presets: matchet.presets."""

import pytest

from matchet.bands import band_containing, band_range


@pytest.mark.parametrize("band, low, high", [
    ("160m", 1_800_000, 2_000_000), ("80m", 3_500_000, 4_000_000), ("40m", 7_000_000, 7_300_000),
    ("30m", 10_100_000, 10_150_000), ("20m", 14_000_000, 14_350_000), ("17m", 18_068_000, 18_168_000),
    ("15m", 21_000_000, 21_450_000), ("12m", 24_890_000, 24_990_000), ("10m", 28_000_000, 29_700_000),
    ("6m", 50_000_000, 54_000_000), ("2m", 144_000_000, 148_000_000), ("1.25m", 222_000_000, 225_000_000),
    ("70cm", 420_000_000, 450_000_000), ("33cm", 902_000_000, 928_000_000), ("23cm", 1_240_000_000, 1_300_000_000),
])
def test_band_edges(band, low, high):
    assert band_range(band) == (low, high)


@pytest.mark.parametrize("band", ["11m", "", "40M", "MHz", "-5 MHz", "0 MHz"])
def test_unknown_bands(band):
    # 11 m is CB: its preset is "CB".
    with pytest.raises(ValueError, match="band"):
        band_range(band)


@pytest.mark.parametrize("name, low, high", [
    ("60m", 5_330_500, 5_406_400), ("Airband", 108_000_000, 137_000_000), ("CB", 26_965_000, 27_405_000),
    ("ADS-B", 1_057_300_000, 1_122_700_000),  # one frequency: swept 3% each side
    ("300 MHz", 291_000_000, 309_000_000),     # a frequency in no preset: 3% each side
])
def test_presets_and_any_frequency_have_a_range(name, low, high):
    assert band_range(name) == (low, high)


@pytest.mark.parametrize("hz, band", [
    (7_074_000, "40m"), (5_330_500, "60m"), (100_000_000, "FM broadcast"), (121_500_000, "Airband"),
    (915_000_000, "33cm"),  # 33 cm and LoRa 915 share 902-928 MHz: the ham band comes first
    (162_550_000, "NOAA weather"), (300_000_000, None),
])
def test_band_containing_knows_presets(hz, band):
    assert band_containing(hz) == band
