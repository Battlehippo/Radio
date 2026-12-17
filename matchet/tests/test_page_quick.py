"""The page's quick selections and NanoVNA view (docs/plans/app-layout.md, seam 2), in Chromium and
WebKit with the fake Python from test_page.py.

Playwright notes: a group of buttons is found by its role and name, as a screen reader announces it
(get_by_role("group", name="Aircraft")), like a Robot Framework locator but checking the label too.
"""

import pytest
from playwright.sync_api import Page, expect
from test_page import app, cable_tab  # noqa: F401  (the fixture: the page with the fake Python, no console errors)


def test_a_quick_selection_sweeps_its_preset(app: Page):  # noqa: F811
    aircraft = app.get_by_role("group", name="Aircraft")
    expect(aircraft.get_by_role("button")).to_have_text(["Airband", "ADS-B"])
    aircraft.get_by_role("button", name="Airband").click()
    app.wait_for_function("window.__calls.length === 1")  # the sweep is asked for after the click returns
    assert app.evaluate("window.__calls[0]") == ["Airband", "", 101]


NOTICE = "Restricted band 108-121.94 MHz (47 CFR 15.205(a)): keep the sweep brief."


def test_the_restricted_band_notice_shows_and_clears(app: Page):  # noqa: F811
    app.evaluate(f"window.__answer = {{...window.__answer, notice: {NOTICE!r}}}")
    app.get_by_role("button", name="Airband").click()
    expect(app.get_by_role("status", name="Notice")).to_have_text(NOTICE)
    app.evaluate("window.__answer = {...window.__answer, notice: null}")
    app.get_by_role("button", name="Sweep", exact=True).click()
    expect(app.get_by_role("status", name="Notice")).to_have_text("")


# A small screen, as stock_screen.py answers: grid, four traces, text. Values are made up.
SCREEN = {"grid_x": [0, 150, 300],
          "traces": [{"label": "S11 LOGMAG 10dB/ -20.00dB", "color": "#ffff00", "points": [[0, 29], [150, 87], [300, 29]]},
                     {"label": "S21 LOGMAG 10dB/ 0.00dB", "color": "#00ffff", "points": [[0, 29], [150, 29], [300, 29]]},
                     {"label": "S11 SMITH 61.11+j0Ω", "color": "#00ff00", "points": [[266, 116], [178, 116], [266, 116]]},
                     {"label": "S21 PHASE 90°/ 90.00°", "color": "#ff00ff", "points": [[0, 87], [150, 87], [300, 87]]}],
          "marker": "M1: 7.150 000 MHz", "start": "START 7.000 000 MHz", "stop": "STOP 7.300 000 MHz"}


def with_screen(app, screen=SCREEN):
    app.evaluate(f"window.__answer = {{...window.__answer, screen: {screen!r}}}")


def test_the_nanovna_screen_shows_after_a_sweep_with_the_switch_on(app: Page):  # noqa: F811
    switch = app.get_by_role("checkbox", name="Show NanoVNA screen")
    expect(switch).not_to_be_checked()                                   # off unless saved on
    switch.check()
    app.wait_for_function("window.__viewSaved.length === 1")
    assert app.evaluate("window.__viewSaved") == [True]                  # remembered
    with_screen(app)
    app.get_by_role("button", name="Sweep", exact=True).click()
    view = app.get_by_role("figure", name="NanoVNA screen")
    expect(view).to_be_visible()
    expect(view).to_contain_text("S11 LOGMAG 10dB/ -20.00dB")
    expect(view).to_contain_text("M1: 7.150 000 MHz")
    expect(view).to_contain_text("START 7.000 000 MHz")
    assert app.evaluate("window.__views") == [True]                      # this sweep asked for the view


def test_turning_the_switch_off_hides_the_screen_without_sweeping(app: Page):  # noqa: F811
    app.get_by_role("checkbox", name="Show NanoVNA screen").check()
    with_screen(app)
    app.get_by_role("button", name="Sweep", exact=True).click()
    expect(app.get_by_role("figure", name="NanoVNA screen")).to_be_visible()
    app.get_by_role("checkbox", name="Show NanoVNA screen").uncheck()
    expect(app.get_by_role("figure", name="NanoVNA screen")).to_be_hidden()
    assert app.evaluate("window.__calls.length") == 1                    # no second sweep


def swept_with_screen(app, **changes):
    app.get_by_role("checkbox", name="Show NanoVNA screen").check()
    with_screen(app, {**SCREEN, "marker_index": 1, "last_index": 2, **changes})
    app.get_by_role("button", name="Sweep", exact=True).click()
    view = app.get_by_role("figure", name="NanoVNA screen")
    expect(view).to_be_visible()
    return view


def test_the_arrow_keys_move_the_marker_one_point(app: Page):  # noqa: F811
    view = swept_with_screen(app)
    app.evaluate(f"window.__markerAnswer = {{ok: true, screen: {{...{SCREEN!r}, marker: 'M1: 7.300 000 MHz', "
                 "marker_index: 2, last_index: 2}}")
    view.focus()                                     # reachable by Tab: the figure takes focus
    app.keyboard.press("ArrowRight")
    expect(view).to_contain_text("M1: 7.300 000 MHz")
    app.keyboard.press("ArrowRight")                 # already on the last point: nothing asked
    app.keyboard.press("ArrowLeft")
    app.wait_for_function("window.__markers.length === 2")
    assert app.evaluate("window.__markers") == [2, 1]


def test_a_marker_error_is_shown_and_the_screen_stays(app: Page):  # noqa: F811
    view = swept_with_screen(app)
    app.evaluate("window.__markerAnswer = {ok: false, error: 'Sweep with the NanoVNA view on first'}")
    view.focus()
    app.keyboard.press("ArrowLeft")
    expect(app.get_by_role("alert")).to_have_text("Sweep with the NanoVNA view on first")
    expect(view).to_contain_text("M1: 7.150 000 MHz")


# The three columns (docs/plans/app-layout.md): quick selections left, the result in the middle, the
# NanoVNA screen right; one column on a narrow window.
def boxes(app):
    return [app.locator(css).bounding_box() for css in ("#quick", "#report", "#nanovna-screen")]


def test_wide_the_quick_selections_result_and_screen_sit_side_by_side(app: Page):  # noqa: F811
    app.set_viewport_size({"width": 1400, "height": 900})
    swept_with_screen(app)
    quick, report, screen = boxes(app)
    assert quick["x"] + quick["width"] <= report["x"]                   # left of the result
    assert report["x"] + report["width"] <= screen["x"]                 # the screen right of it
    assert screen["y"] < report["y"] + report["height"]                 # alongside, not below


def test_narrow_they_stack_in_one_column(app: Page):  # noqa: F811
    app.set_viewport_size({"width": 700, "height": 900})
    swept_with_screen(app)
    quick, report, screen = boxes(app)
    assert quick["y"] + quick["height"] <= report["y"]
    assert report["x"] == quick["x"]


def test_in_the_tools_column_each_label_sits_left_of_its_field(app: Page):  # noqa: F811
    app.set_viewport_size({"width": 1400, "height": 900})
    expect(app.get_by_role("group", name="Ham HF")).to_be_visible()  # measure once the buttons have arrived
    for name in ["Target (MHz, optional)", "Antenna length (optional)", "Antenna type",
                 "NanoVNA calibrated for"]:
        field = app.get_by_label(name, exact=True).bounding_box()
        label = app.locator("label", has_text=name).first.bounding_box()
        assert label["x"] + label["width"] <= field["x"], name                     # left of it
        middle = lambda box: box["y"] + box["height"] / 2                          # noqa: E731
        assert abs(middle(label) - middle(field)) < 6, name                         # on its row


# --- See through the coax (docs/plans/desktop-tools.md, part A) ---------------------------------------------

def check_cable(app, coax):
    app.evaluate("(coax) => { window.__cableAnswer = Object.assign({}, window.__cableAnswer, {coax}); }", coax)
    cable_tab(app)
    app.get_by_label("Velocity factor").fill("0.66")
    app.locator("#cable-panel").get_by_label("No antenna connected").check()
    app.get_by_role("button", name="Check cable").click()


def test_see_through_the_coax_waits_for_a_usable_cable_check(app: Page):  # noqa: F811
    box = app.get_by_label("See through the coax")
    expect(box).to_be_disabled()
    expect(app.locator("#coax-note")).to_contain_text("cable check")
    check_cable(app, {"usable": True, "why": ""})
    app.get_by_role("tab", name="Antenna").click()
    expect(box).to_be_enabled()
    box.check()
    app.get_by_label("Target").fill("7.074")
    app.get_by_role("button", name="Sweep").click()
    app.wait_for_function("window.__coaxFlags.length === 1")
    assert app.evaluate("window.__coaxFlags") == [True]


def test_an_unusable_cable_check_turns_it_off_and_says_why(app: Page):  # noqa: F811
    check_cable(app, {"usable": True, "why": ""})
    app.get_by_role("tab", name="Antenna").click()
    box = app.get_by_label("See through the coax")
    box.check()
    check_cable(app, {"usable": False, "why": "The cable check found no far end"})
    app.get_by_role("tab", name="Antenna").click()
    expect(box).to_be_disabled()
    expect(box).not_to_be_checked()
    expect(app.locator("#coax-note")).to_contain_text("no far end")


@pytest.mark.parametrize("tab", ["Cable", "Balun", "Calibrate", "Firmware"])
def test_the_nanovna_screen_box_is_only_on_the_antenna_tab(app: Page, tab):
    # Only a band sweep draws the NanoVNA screen (app.py _view); elsewhere the box did nothing
    # (walk-through 2026-12-17).
    box = app.get_by_role("checkbox", name="Show NanoVNA screen")
    expect(box).to_be_visible()
    app.get_by_role("tab", name=tab).click()
    expect(box).to_be_hidden()
    expect(app.locator("#traces")).to_be_hidden()
    app.get_by_role("tab", name="Antenna").click()
    expect(box).to_be_visible()
