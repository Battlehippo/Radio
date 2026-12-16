"""The NanoVNA view's trace choices on the page (docs/plans/desktop-tools.md, part D), against the fake
Python in test_page.py.

Playwright notes: select_option() picks by value, like Robot Framework's "Select From List By Value";
to_have_values / to_have_value wait until the page shows it, so no sleeps."""

from playwright.sync_api import Page, expect
from test_page import FAKE_API, PAGE, app, ready  # noqa: F401
from test_page_quick import SCREEN


def with_screen(app, screen):
    # Passed as an argument: Playwright turns it into JavaScript (True -> true), where pasting repr() can't
    app.evaluate("(s) => { window.__answer = {...window.__answer, screen: s}; }", screen)

STOCK = [["S11", "LOGMAG"], ["S21", "LOGMAG"], ["S11", "SMITH"], ["S21", "PHASE"]]


def view_on(app):
    app.get_by_label("Show NanoVNA screen").check()


def channel(app, n):
    return app.get_by_label(f"Trace {n} channel")


def fmt(app, n):
    return app.get_by_label(f"Trace {n} format")


def test_the_trace_choices_show_with_the_view(app: Page):  # noqa: F811
    traces = app.get_by_role("group", name="NanoVNA traces")
    expect(traces).to_be_hidden()
    view_on(app)
    expect(traces).to_be_visible()
    for n, (ch, f) in enumerate(STOCK, 1):  # nothing saved: the stock four
        expect(channel(app, n)).to_have_value(ch)
        expect(fmt(app, n)).to_have_value(f)


def test_saved_traces_are_shown(page: Page):
    page.add_init_script(FAKE_API + 'window.__settings = {quiz: true, nanovna_view: true, traces: '
                         '[["S11", "SWR"], ["S11", "OFF"], ["S21", "SMITH"], ["S11", "|Z|"]]};')
    page.goto(PAGE)
    expect(fmt(page, 1)).to_have_value("SWR")
    expect(channel(page, 3)).to_have_value("S21")
    expect(fmt(page, 4)).to_have_value("|Z|")


def test_a_change_sends_all_four_and_redraws(app: Page):  # noqa: F811
    view_on(app)
    swr = {**SCREEN, "smith_grid": False,
           "traces": [{"label": "S11 SWR 250m/ 1.523", "color": "#ffff00", "points": [[0, 200], [150, 210], [300, 200]]}]}
    app.evaluate("(s) => { window.__tracesAnswer = {ok: true, screen: s}; }", swr)
    fmt(app, 1).select_option("SWR")
    app.wait_for_function("window.__traceCalls.length === 1")
    assert app.evaluate("window.__traceCalls")[0] == [["S11", "SWR"], *STOCK[1:]]
    expect(app.locator("#nanovna-svg")).to_contain_text("S11 SWR 250m/ 1.523")
    expect(app.locator("#nanovna-svg circle")).to_have_count(0)  # no Smith trace, no Smith grid


def test_s21_offers_only_what_s21_can_show(app: Page):  # noqa: F811
    view_on(app)
    fmt(app, 1).select_option("SWR")
    channel(app, 1).select_option("S21")
    expect(fmt(app, 1)).to_have_value("LOGMAG")  # SWR is worked from S11
    for name in ("SWR", "R", "X", "|Z|"):
        expect(fmt(app, 1).locator(f'option[value="{name}"]')).to_be_disabled()
    expect(fmt(app, 1).locator('option[value="PHASE"]')).to_be_enabled()
    assert app.evaluate("window.__traceCalls").pop()[0] == ["S21", "LOGMAG"]


def test_a_refused_choice_says_why(app: Page):  # noqa: F811
    view_on(app)
    app.evaluate('window.__tracesAnswer = {ok: false, error: "Trace 1: unknown format"}')
    fmt(app, 1).select_option("PHASE")
    expect(app.locator("#error")).to_have_text("Trace 1: unknown format")


def test_the_smith_grid_comes_with_a_smith_trace(app: Page):  # noqa: F811
    view_on(app)
    with_screen(app, {**SCREEN, "smith_grid": True})
    app.get_by_role("button", name="Sweep", exact=True).click()
    expect(app.locator("#nanovna-svg circle")).to_have_count(2)


def test_all_traces_off_still_draws_the_screen(app: Page):  # noqa: F811
    view_on(app)
    with_screen(app, {**SCREEN, "traces": [], "smith_grid": False})
    app.get_by_role("button", name="Sweep", exact=True).click()
    expect(app.locator("#nanovna-svg")).to_contain_text("M1: 7.150 000 MHz")
    expect(app.locator("#nanovna-svg .stock-marker")).to_have_count(0)


def test_live_redraws_the_nanovna_screen_on_every_pass(ready: Page):  # noqa: F811
    app = ready
    # User 2026-12-16: the live NanoVNA view is Live (repeat) with the screen on; each pass brings its own
    # screen, drawn from that pass's sweep (no capture: that locks the NanoVNA up, see upstream-capture-hang.md).
    app.evaluate("""(screen) => {
      const sweep = window.pywebview.api.sweep;
      window.pywebview.api.sweep = async (...args) => {
        await sweep(...args);
        return {...window.__answer, screen: {...screen, marker: `M1: pass ${window.__calls.length}`}};
      }; }""", SCREEN)
    view_on(app)
    app.get_by_role("button", name="Live").click()
    shown = "() => +(document.querySelector('#nanovna-screen').textContent.match(/M1: pass (\\d+)/) || [0, 0])[1]"
    app.wait_for_function(f"({shown})() >= 2")  # the fake's passes are fast: wait for a number, not one value
    first = app.evaluate(shown)
    app.wait_for_function(f"({shown})() >= {first + 2}")  # and it keeps following
    app.get_by_role("button", name="Stop").click()
    expect(app.get_by_role("button", name="Live")).to_be_enabled()
    assert all(app.evaluate("window.__views")), "every pass asked for the screen"
