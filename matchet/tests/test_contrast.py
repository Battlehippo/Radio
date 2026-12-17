"""The charts' colors are readable (next-phase.md 2d item 3): WCAG 2.2 contrast on the chart's background,
in the window's light and dark modes and in the saved plots.

Text needs 4.5:1 (WCAG 1.4.3); lines and dots that carry meaning need 3:1 (1.4.11). Grid lines and the
plot frame are decoration (exempt). Colorblindness: color is never the only cue (1.4.1). The 2:1 and 3:1
lines carry their own labels, the best match is the only dot, and the green and amber shading's ranges
are written in the report ("2:1 bandwidth", "3:1 bandwidth"), so no hue has to be told apart.
"""

import re
from pathlib import Path

import pytest

from matchet.plots import STYLE

CSS = (Path(__file__).parent.parent / "src" / "matchet" / "ui" / "app.css").read_text()


def luminance(hex_color: str) -> float:
    """Relative luminance, as WCAG 2.2 defines it (Understanding 1.4.3)."""
    r, g, b = (int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_contrast_formula_gives_known_answers():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)  # the classic just-too-light gray


def window_colors() -> dict[str, str]:
    """The window's one palette (user 2026-12-17: a command-line look, always dark, neon green)."""
    root = re.findall(r":root \{(.*?)\}", CSS, re.S)
    assert len(root) == 1, "one palette: no light mode"
    return dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6})", root[0]))


def test_the_window_is_always_dark():
    assert "prefers-color-scheme" not in CSS and "color-scheme: dark;" in CSS
    colors = window_colors()
    assert luminance(colors["ground"]) < 0.01 and luminance(colors["panel"]) < 0.02  # near-black
    assert colors["accent"] == "#39ff14" and colors["trace"] == colors["accent"]  # neon green (user)


TEXT = ["ink", "muted", "accent", "good", "tuner", "best"]   # prose, hints, links/headings, notes, errors
MARKS = ["trace", "good", "tuner", "best", "muted"]          # trace, lines, best dot, Smith circles, target


@pytest.mark.parametrize("ground", ["panel", "ground"])
def test_the_windows_colors_are_readable(ground):
    colors = window_colors()
    low = {f"{name} text": contrast(colors[name], colors[ground]) for name in TEXT if contrast(colors[name], colors[ground]) < 4.5}
    low |= {name: contrast(colors[name], colors[ground]) for name in MARKS if contrast(colors[name], colors[ground]) < 3}
    assert not low, f"under WCAG AA on {ground}: {low}"


def test_text_on_a_green_button_is_readable():
    colors = window_colors()
    assert contrast(colors["on-accent"], colors["accent"]) >= 4.5


def test_green_trace_and_cyan_good_are_told_apart():
    # The trace crosses the "good" shading and the 2:1 line: different hues, and labels besides (1.4.1).
    colors = window_colors()
    assert colors["good"] != colors["trace"] and colors["good"].lower() in ("#22d3ee", "#2dd4ee", "#00d8ff")


def saved(cls: str, prop: str) -> str:
    rule = re.search(rf"(?:^|[\s,]){re.escape(cls)}[\s,][^{{]*\{{([^}}]*)\}}", STYLE, re.M)
    assert rule, f"no {cls} rule in the saved plots' style"
    return re.search(rf"{prop}: (#[0-9a-f]{{3,6}});", rule.group(1)).group(1)


def full(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return "#" + ("".join(c * 2 for c in h) if len(h) == 3 else h)


def test_the_saved_plots_colors_are_readable():
    background = "#ffffff"
    text = {cls: saved(cls, "fill") for cls in ("text", ".note", ".note-3", ".target-label")}
    marks = {cls: saved(cls, "stroke") for cls in (".swr", ".edge", ".r-50", ".axis", ".two-to-one",
                                                   ".three-to-one", ".target", ".swr-before")} | {".best": saved(".best", "fill")}
    low = {c: round(contrast(full(v), background), 2) for c, v in text.items() if contrast(full(v), background) < 4.5}
    low |= {c: round(contrast(full(v), background), 2) for c, v in marks.items() if contrast(full(v), background) < 3}
    assert not low, f"saved plots: under WCAG AA on white: {low}"


def test_the_window_opens_on_the_pages_own_background(monkeypatch):
    # pywebview paints the window before the page loads; white would flash in an always-dark app.
    import sys
    import types

    from matchet.app import Api, _open_window
    made = {}
    fake = types.SimpleNamespace(create_window=lambda *a, **k: made.update(k) or types.SimpleNamespace(get_current_url=None))
    monkeypatch.setitem(sys.modules, "webview", fake)
    _open_window(Api(connect=None, ports=lambda: []), "test")
    assert made["background_color"] == window_colors()["ground"]
