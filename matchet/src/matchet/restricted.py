"""Restricted bands: a sweep that touches one gets a notice, never a refusal (user, 2026-12-14).

A NanoVNA sweep puts a tiny signal on the air at every frequency it steps through. 47 CFR 15.205(a)
lists the bands where only spurious emissions are allowed (aviation, distress, radio astronomy...).
The user chose to sweep anything, with a notice on these, edges included. Values: 15.205(a) Table 1 (eCFR, current as of 2026-12-10;
section last amended 2026-03-27), up to the first band past the NanoVNA-H's 2.7 GHz top.
The firmware's table is generated from this one, and both are tested with tests/restricted_cases.json.
"""
from decimal import Decimal

RULE = "47 CFR 15.205(a)"

_TABLE_MHZ = """
0.090-0.110 0.495-0.505 2.1735-2.1905 4.125-4.128 4.17725-4.17775 4.20725-4.20775 6.215-6.218
6.26775-6.26825 6.31175-6.31225 8.291-8.294 8.362-8.366 8.37625-8.38675 8.41425-8.41475 12.29-12.293
12.51975-12.52025 12.57675-12.57725 13.36-13.41 16.42-16.423 16.69475-16.69525 16.80425-16.80475
25.5-25.67 37.5-38.25 73-74.6 74.8-75.2 108-121.94 123-138 149.9-150.05 156.52475-156.52525
156.7-156.9 162.0125-167.17 167.72-173.2 240-285 322-335.4 399.9-410 608-614 960-1240 1300-1427
1435-1626.5 1645.5-1646.5 1660-1710 1718.8-1722.2 2200-2300 2310-2390 2483.5-2500 2690-2900
"""


def _hz(mhz: str) -> int:
    return int(Decimal(mhz) * 1_000_000)  # exact: no float rounding at band edges


RESTRICTED_HZ = tuple((_hz(low), _hz(high)) for low, high in (b.split("-") for b in _TABLE_MHZ.split()))


def restricted_overlap(start_hz: int, stop_hz: int) -> tuple[int, int] | None:
    """The first restricted band the sweep start..stop touches (edges count), or None."""
    return next(((low, high) for low, high in RESTRICTED_HZ if start_hz <= high and stop_hz >= low), None)


def _mhz(hz: int) -> str:
    text = f"{Decimal(hz) / 1_000_000:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text  # 410 stays 410


def restricted_notice(start_hz: int, stop_hz: int) -> str | None:
    """A one-line notice if the sweep start..stop touches a restricted band, else None."""
    hit = restricted_overlap(start_hz, stop_hz)
    if hit is None:
        return None
    return f"Restricted band {_mhz(hit[0])}-{_mhz(hit[1])} MHz ({RULE}): keep the sweep brief."
