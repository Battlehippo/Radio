"""The page's Keep as reference and Clear reference buttons (docs/plans/multiband-and-compare.md, part B),
against the fake Python in test_page.py. Python does the comparing; the page asks and shows."""

import re

from playwright.sync_api import Page, expect
from test_page import app  # noqa: F401  (the fixture: the page with the fake Python, no console errors)
from test_page_files import sweep


def test_keep_waits_for_a_sweep(app: Page):  # noqa: F811
    keep = app.get_by_role("button", name="Keep as reference")
    expect(keep).to_be_disabled()
    expect(app.get_by_role("button", name="Clear reference")).to_be_hidden()
    sweep(app)
    expect(keep).to_be_enabled()


def test_keep_says_what_was_kept_and_offers_clear(app: Page):  # noqa: F811
    sweep(app)
    app.get_by_role("button", name="Keep as reference").click()
    expect(app.locator("#status")).to_have_text(re.compile(r"Kept this 40m sweep as the reference"))
    clear = app.get_by_role("button", name="Clear reference")
    expect(clear).to_be_visible()
    assert app.evaluate("window.__keeps") == 1
    clear.click()
    expect(clear).to_be_hidden()
    expect(app.locator("#status")).to_have_text(re.compile("Reference cleared"))
    assert app.evaluate("window.__clears") == 1


def test_a_sweep_that_drops_the_reference_hides_clear(app: Page):  # noqa: F811
    sweep(app)
    app.get_by_role("button", name="Keep as reference").click()
    expect(app.get_by_role("button", name="Clear reference")).to_be_visible()
    app.evaluate('window.__answer = Object.assign({}, window.__answer, {band: "20m", reference: null})')
    app.get_by_role("button", name="Sweep").click()
    expect(app.get_by_role("button", name="Clear reference")).to_be_hidden()


def test_keep_works_during_live(app: Page):  # noqa: F811
    # Keep the pass on screen, trim, and watch the next passes against it
    sweep(app)
    app.get_by_role("button", name="Live").click()
    app.wait_for_function("window.__calls.length >= 3")
    keep = app.get_by_role("button", name="Keep as reference")
    expect(keep).to_be_enabled()
    keep.click()
    expect(app.get_by_role("button", name="Clear reference")).to_be_visible()
    app.get_by_role("button", name="Stop").click()


def test_a_refused_keep_shows_the_error(app: Page):  # noqa: F811
    sweep(app)
    app.evaluate('window.__keepAnswer = {ok: false, error: "Sweep a band first"}')
    app.get_by_role("button", name="Keep as reference").click()
    expect(app.locator("#error")).to_have_text("Sweep a band first")
    expect(app.get_by_role("button", name="Clear reference")).to_be_hidden()
