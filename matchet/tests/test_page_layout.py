"""The page's layout and look (docs/plans/ui-review.md, Desktop criteria 1, 2, 5, 6 and 8), in both browser
engines, with the same fake window.pywebview.api as test_page.py.

Playwright notes: set_viewport_size is the window's inside size; bounding_box() is where an element is
drawn, in pixels, like Robot Framework's Get BoundingBox. evaluate runs JavaScript in the page, here to read
computed styles (what the CSS ends up as).
"""

import json
import re

import pytest
from playwright.sync_api import Page, expect
from test_app_api import good_40m
from test_page import FAKE_API, PAGE

from matchet.app import Api

DEFAULT = {"width": 1085, "height": 860}  # inside the app's 1100 x 900 window (app.py)
NARROW = {"width": 480, "height": 600}    # its minimum size


def opened(page: Page, size: dict, then: str = "") -> Page:
    page.set_viewport_size(size)
    page.add_init_script(FAKE_API + then)  # `then` after the fake's own answers, to change one
    page.goto(PAGE)
    return page


def swept(page: Page, size: dict) -> Page:
    opened(page, size)
    page.get_by_role("button", name="40m", exact=True).first.click()
    expect(page.locator("#report")).not_to_be_empty()
    return page


def test_the_result_is_beside_the_tools_at_the_default_window(page: Page):
    swept(page, DEFAULT)
    tools, result = page.locator("#tools-column").bounding_box(), page.locator("#result-column").bounding_box()
    assert result["x"] >= tools["x"] + tools["width"], "the result column is right of the tools"
    headline = page.locator("#report .headline").bounding_box()
    assert headline["y"] + headline["height"] <= DEFAULT["height"], "the answer shows without scrolling"


def test_a_narrow_window_has_one_column(page: Page):
    swept(page, NARROW)
    tools, result = page.locator("#tools-column").bounding_box(), page.locator("#result-column").bounding_box()
    assert result["y"] >= tools["y"] + tools["height"], "the result is under the tools"
    assert page.evaluate("document.documentElement.scrollWidth") <= NARROW["width"], "nothing sideways"


def test_the_reports_first_line_is_the_headline(page: Page):
    swept(page, DEFAULT)
    headline = page.locator("#report .headline")
    expect(headline).to_have_count(1)
    expect(headline).to_have_text("40m: 7.000-7.300 MHz, 101 points")  # the fake's first line, once
    size = lambda sel: page.evaluate(f"parseFloat(getComputedStyle(document.querySelector('{sel}')).fontSize)")
    assert size("#report .headline") >= 1.3 * size("body")
    family = page.evaluate("getComputedStyle(document.querySelector('#report .headline')).fontFamily")
    assert "monospace" not in family


def test_an_error_leaves_no_headline(page: Page):
    opened(page, DEFAULT, 'window.__answer = {ok: false, error: "No NanoVNA found"};')
    page.get_by_role("button", name="40m", exact=True).first.click()
    expect(page.locator("#error")).to_have_text("No NanoVNA found")
    expect(page.locator("#report .headline")).to_have_count(0)


def test_disabled_buttons_are_grey_not_pale_blue(page: Page):
    opened(page, DEFAULT)
    expect(page.locator("#sweep")).to_be_enabled()
    style = lambda sel, prop: page.evaluate(f"getComputedStyle(document.querySelector('{sel}')).{prop}")
    save = "#save-sweep"  # disabled until there's a sweep to save
    expect(page.locator(save)).to_be_disabled()
    assert style(save, "opacity") == "1", "not see-through blue"
    r, g, b = map(int, re.findall(r"\d+", style(save, "backgroundColor"))[:3])
    assert max(r, g, b) - min(r, g, b) <= 16, f"grey, got rgb({r}, {g}, {b})"


def test_secondary_buttons_are_outlined(page: Page):
    opened(page, DEFAULT)
    bg = lambda sel: page.evaluate(f"getComputedStyle(document.querySelector('{sel}')).backgroundColor")
    for sel in ("#sweep", "#live", "#open-sweep"):
        expect(page.locator(sel)).to_be_enabled()  # once Python is reachable
    assert bg("#sweep") != bg("#live"), "Sweep is the filled one"
    assert bg("#open-sweep") == bg("#live"), "Open file is outlined like Live"


def test_an_empty_status_line_takes_no_room(page: Page):
    opened(page, DEFAULT)
    expect(page.locator("#status")).to_be_empty()
    assert page.locator("#status").bounding_box() is None or page.locator("#status").bounding_box()["height"] == 0


@pytest.mark.parametrize("tab", ["Antenna", "Cable", "Balun", "Calibrate", "Firmware"])
def test_the_ports_are_port_1_and_port_2(page: Page, tab):
    opened(page, DEFAULT)
    page.get_by_role("tab", name=tab).click()
    text = page.locator("body").inner_text()
    assert not re.search(r"\bCH[01]\b", text), "the case says PORT 1 and PORT 2"


def test_the_form_lines_up_in_two_columns(page: Page):
    opened(page, DEFAULT)
    left = lambda sel: page.locator(sel).bounding_box()["x"]
    field = left("#target")
    for sel in ("label:has(#multi)", "label:has(#through-coax)", "#coax-note"):
        assert abs(left(sel) - field) <= 1, f"{sel} starts where the fields do"
    column = page.locator("#tools-column").bounding_box()
    select = page.locator("#antenna-type").bounding_box()
    assert select["width"] < column["width"] - 140, "a drop-down is as wide as its choices, not the column"


def test_the_sweep_options_come_before_the_band_buttons_that_use_them(page: Page):
    # Review 2026-12-16: a band button sweeps at once, so its options are set first, above it
    opened(page, DEFAULT)
    top = lambda sel: page.locator(sel).first.bounding_box()["y"]
    bottom = lambda sel: top(sel) + page.locator(sel).first.bounding_box()["height"]
    for option in ("#target", "#antenna-length", "#antenna-type", "#calibrated-for"):
        assert bottom(option) <= top("#quick"), f"{option} is above the band buttons"
    assert bottom("#quick") <= top("#sweep"), "Sweep (again) is below them"


FITS = """e => { const style = getComputedStyle(e), c = document.createElement("canvas").getContext("2d");
  c.font = `${style.fontSize} ${style.fontFamily}`;
  const room = e.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  return c.measureText(e.placeholder).width <= room; }"""


@pytest.mark.parametrize("tab", ["Antenna", "Cable", "Balun"])
def test_no_hint_in_a_field_is_cut_off(page: Page, tab):
    # Review 2026-12-16: "e.g. 66ft or 20.1 r"
    opened(page, DEFAULT)
    page.get_by_role("tab", name=tab).click()
    for field in page.locator("[role=tabpanel]:not([hidden]) input[placeholder]").all():
        if field.is_visible():
            assert field.evaluate(FITS), f"{field.get_attribute('id')}'s hint fits"


def test_stacked_charts_line_up_on_one_center(page: Page):
    # Review 2026-12-16: the Smith chart, kept small, sat to the left under the full-width SWR chart
    real = Api(connect=lambda port: good_40m()).sweep("40m", "", 101)
    opened(page, DEFAULT, "window.__answer = " + json.dumps(real) + ";")
    page.get_by_role("button", name="40m", exact=True).first.click()
    swr, smith = (page.locator(sel).bounding_box() for sel in ("#swr", "#smith"))
    assert smith["y"] >= swr["y"] + swr["height"], "stacked at the default window"
    assert abs((swr["x"] + swr["width"] / 2) - (smith["x"] + smith["width"] / 2)) <= 2


def test_the_band_groups_have_no_groove_border(page: Page):
    opened(page, DEFAULT)
    group = page.locator("#quick fieldset").first
    expect(group).to_be_visible()
    assert group.evaluate("e => getComputedStyle(e).borderTopStyle") == "none"


def test_at_the_default_window_the_answer_comes_first_and_the_charts_stay_readable(page: Page):
    real = Api(connect=lambda port: good_40m()).sweep("40m", "", 101)  # real plots, from a fake NanoVNA
    opened(page, DEFAULT, "window.__answer = " + json.dumps(real) + ";")
    page.get_by_role("button", name="40m", exact=True).first.click()
    expect(page.locator("#swr svg")).to_be_visible()
    report, swr = page.locator("#report").bounding_box(), page.locator("#swr").bounding_box()
    assert report["y"] < swr["y"], "the answer above the charts"
    # The plot's text drawn on screen: its font size times how much the SVG is scaled down.
    shown = page.evaluate("""() => {
        const svg = document.querySelector('#swr svg');
        const text = svg.querySelector('text');
        const scale = svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
        return parseFloat(getComputedStyle(text).fontSize) * scale; }""")
    assert shown >= 11, f"chart labels {shown:.1f} px on screen"
