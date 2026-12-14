"""Ham bands, and the lookups the app sweeps by: ham bands, presets (matchet.presets) or any frequency.

Any frequency may be swept (user, 2026-12-14; before, antenna sweeps stayed inside one amateur band).
A sweep touching a 47 CFR 15.205 restricted band gets a notice (matchet.restricted), never a refusal.

Band edges, ITU Region 2 (eCFR): HF from 47 CFR 97.301(b) (read 2026-11-15); 6 m and up from
97.301(a) (read 2026-11-12, for codeplug-check). 60 m is a preset (matchet.presets, 97.303(h)(3)).
Left out: 2200 m and 630 m (need prior notification, 97.303(g)); 1.25 m's 219-220 MHz (fixed digital
message forwarding only, 97.303(l)); bands above the NanoVNA-H's range.
"""
import re

BANDS = {  # name: (lowest Hz, highest Hz), both edges inside the band
    "160m": (1_800_000, 2_000_000),
    "80m": (3_500_000, 4_000_000),  # includes 75 m
    "40m": (7_000_000, 7_300_000),
    "30m": (10_100_000, 10_150_000),
    "20m": (14_000_000, 14_350_000),
    "17m": (18_068_000, 18_168_000),
    "15m": (21_000_000, 21_450_000),
    "12m": (24_890_000, 24_990_000),
    "10m": (28_000_000, 29_700_000),
    "6m": (50_000_000, 54_000_000),
    "2m": (144_000_000, 148_000_000),
    "1.25m": (222_000_000, 225_000_000),
    "70cm": (420_000_000, 450_000_000),
    "33cm": (902_000_000, 928_000_000),
    "23cm": (1_240_000_000, 1_300_000_000),
}


_ANY_MHZ = re.compile(r"([0-9]+(?:\.[0-9]+)?) MHz")


def band_range(band: str) -> tuple[int, int]:
    """Start and stop in Hz for a ham band, a preset, or "<frequency> MHz" (3% each side of it)."""
    from matchet.presets import preset, sweep_range  # presets builds on BANDS
    if band in BANDS:
        return BANDS[band]
    try:
        p = preset(band)
    except ValueError:
        p = None
    if p is not None:
        return sweep_range(p) if p.low_hz == p.high_hz else (p.low_hz, p.high_hz)
    match = _ANY_MHZ.fullmatch(band)
    hz = round(float(match.group(1)) * 1_000_000) if match else 0
    if hz <= 0:
        raise ValueError(f"Unknown band {band!r}; choose a band or preset, or a frequency in MHz")
    return hz - hz * 3 // 100, hz + hz * 3 // 100


def band_containing(hz: int) -> str | None:
    """The ham band, else the first preset, that `hz` is in; or None."""
    from matchet.presets import PRESETS
    ham = next((name for name, (low, high) in BANDS.items() if low <= hz <= high), None)
    return ham or next((p.name for p in PRESETS if p.low_hz <= hz <= p.high_hz), None)


# A calibration over the Balun tab's range (balun.START_HZ to STOP_HZ), the app's "HF wide".
WIDE = "wide"
HF_WIDE = (1_800_000, 54_000_000)


def covers(calibration: str | None, band: str) -> bool:
    """Whether a calibration (a band's name, WIDE, or None: unknown) covers all of `band`."""
    if calibration is None:
        return False
    low, high = HF_WIDE if calibration == WIDE else band_range(calibration)
    band_low, band_high = band_range(band)
    return low <= band_low and band_high <= high
