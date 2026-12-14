"""Band presets, shared by the app and the NanoVNA firmware (whose table is generated from this one).

Any frequency may be swept (user, 2026-12-14); presets are the ham bands plus the services the user
named. A sweep touching a 47 CFR 15.205 restricted band gets a notice (matchet.restricted), never a
refusal. Edges are the services' own, from the rules (eCFR, current as of 2026-12-10) and
weather.gov/nwr (read 2026-12-14); sweep_range() adds Matchet's margin around them.
"""
from dataclasses import dataclass

from matchet.bands import BANDS
from matchet.restricted import RESTRICTED_HZ

MHZ = 1_000_000


@dataclass(frozen=True)
class Preset:
    name: str
    group: str
    low_hz: int
    high_hz: int
    source: str


def _mhz(value: float) -> int:
    return round(value * MHZ)


_HAM = [Preset(name, "Ham", low, high, "47 CFR 97.301") for name, (low, high) in BANDS.items()]
# 60 m: the 5330.5-5406.4 kHz band of 97.303(h)(3) (a 5351.5-5366.5 kHz segment plus four channels).
_HAM.insert(2, Preset("60m", "Ham", 5_330_500, 5_406_400, "47 CFR 97.303(h)"))

PRESETS = tuple(_HAM + [
    Preset("LoRa 915", "LoRa", _mhz(902), _mhz(928), "47 CFR 15.247(a)(1); Meshtastic/MeshCore US"),
    Preset("Airband", "Aircraft", _mhz(108), _mhz(137), "47 CFR 87.173: 108.000-136.975 MHz"),
    Preset("ADS-B", "Aircraft", _mhz(1090), _mhz(1090), "47 CFR 87.173: 1090.000 MHz"),
    Preset("Marine VHF", "Marine", _mhz(156), _mhz(162.025), "47 CFR 80.373: to channel 88B"),
    Preset("NOAA weather", "Weather", _mhz(162.4), _mhz(162.55), "weather.gov/nwr: 7 channels"),
    Preset("CB", "Personal radio", _mhz(26.965), _mhz(27.405), "47 CFR 95.963"),
    Preset("MURS", "Personal radio", _mhz(151.82), _mhz(154.6), "47 CFR 95.2763"),
    Preset("GMRS/FRS", "Personal radio", _mhz(462.55), _mhz(467.725), "47 CFR 95.1763, 95.563"),
    Preset("FM broadcast", "Broadcast", _mhz(88), _mhz(108), "47 CFR 73.201"),
])


def preset(name: str) -> Preset:
    for p in PRESETS:
        if p.name == name:
            return p
    raise ValueError(f"Unknown preset {name!r}; choose one of {', '.join(p.name for p in PRESETS)}")


def sweep_range(p: Preset) -> tuple[int, int]:
    """The preset's band plus a margin each side: half the band's width, or 3% of its center if more
    (so a dip just outside the band shows, and narrow or single-frequency presets get a usable sweep).
    A band clear of restricted bands (47 CFR 15.205) keeps its margin 1 kHz short of them, so its sweep
    gets no notice; a band inside one (airband, ADS-B...) keeps the plain margin and gets the notice."""
    margin = max((p.high_hz - p.low_hz) // 2, (p.low_hz + p.high_hz) * 3 // 200)
    low, high = p.low_hz - margin, p.high_hz + margin
    if not any(r_low < p.high_hz and r_high > p.low_hz for r_low, r_high in RESTRICTED_HZ):
        for r_low, r_high in RESTRICTED_HZ:
            if r_high <= p.low_hz:
                low = max(low, r_high + 1000)
            elif r_low >= p.high_hz:
                high = min(high, r_low - 1000)
    return low, high
