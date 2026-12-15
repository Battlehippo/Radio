"""The page's Open file and Save file buttons (docs/plans/desktop-tools.md, part C), against the fake
Python in test_page.py. The dialogs are Python's (the window's own), so here a call just answers.

Playwright notes: expect(...) retries until it holds or times out, like Robot Framework's
"Wait Until Keyword Succeeds" built in; get_by_role finds a button by its visible name."""

from playwright.sync_api import Page, expect
from test_page import app  # noqa: F401  (the fixture: the page with the fake Python, no console errors)

OPENED = {"ok": True, "opened": "mine.s1p", "band": "40m", "can_save": True,
          "report": "Opened mine.s1p: the readings as saved, 7.000-7.300 MHz.\n40m: best match SWR 1.20\n",
          "detail": "Matching network at 7.150 MHz\n", "swr_svg": "", "smith_svg": ""}


def sweep(app):
    app.evaluate("window.__answer = Object.assign({}, window.__answer, {can_save: true})")
    app.get_by_role("button", name="Sweep").click()
    app.wait_for_function("window.__calls.length === 1")


def test_save_waits_for_a_sweep(app: Page):  # noqa: F811
    save = app.get_by_role("button", name="Save file")
    expect(save).to_be_disabled()
    sweep(app)
    expect(save).to_be_enabled()


def test_save_says_where_it_went_and_keeps_the_report(app: Page):  # noqa: F811
    sweep(app)
    app.evaluate('window.__saveSweepAnswer = {ok: true, saved: "40m-1.s1p"}')
    app.get_by_role("button", name="Save file").click()
    expect(app.locator("#status")).to_have_text("Saved 40m-1.s1p")
    expect(app.locator("#report")).to_contain_text("Best match")


def test_save_cancelled_or_failed(app: Page):  # noqa: F811
    sweep(app)
    app.get_by_role("button", name="Save file").click()
    app.wait_for_function("window.__saves === 1")
    expect(app.locator("#status")).to_have_text("")
    app.evaluate('window.__saveSweepAnswer = {ok: false, error: "Couldn\'t save x.s1p: Permission denied"}')
    app.get_by_role("button", name="Save file").click()
    expect(app.locator("#error")).to_have_text("Couldn't save x.s1p: Permission denied")
    expect(app.locator("#report")).to_contain_text("Best match")


def test_open_shows_the_file_and_sends_the_antenna_fields(app: Page):  # noqa: F811
    app.evaluate("(a) => { window.__openAnswer = a; }", OPENED)
    app.get_by_label("Target").fill("7.150")
    app.get_by_role("button", name="Open file").click()
    expect(app.locator("#report")).to_contain_text("Opened mine.s1p")
    assert app.evaluate("window.__opens")[0][0] == "7.150"
    expect(app.get_by_role("button", name="Save file")).to_be_enabled()


def test_open_cancelled_leaves_the_last_result(app: Page):  # noqa: F811
    sweep(app)
    app.get_by_role("button", name="Open file").click()
    app.wait_for_function("window.__opens.length === 1")
    expect(app.locator("#report")).to_contain_text("Best match")


def test_open_refused_says_why(app: Page):  # noqa: F811
    app.evaluate('window.__openAnswer = {ok: false, error: "Line 3: not a number"}')
    app.get_by_role("button", name="Open file").click()
    expect(app.locator("#error")).to_have_text("Line 3: not a number")
