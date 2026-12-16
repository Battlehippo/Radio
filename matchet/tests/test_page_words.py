"""Every term a tab shows is explained on that tab (next-phase.md 2c item 1, 2026-12-16): each tab has a
folded "Words used here", filled from glossary.py through Python, so its wording is the README's too.

The reports are the real ones (made by the app's Python with the fake NanoVNA), handed to the page's fake
Python, so a term a report starts using is caught here too.

Playwright notes: page.evaluate runs a function in the page and hands back its result, like Robot
Framework's Execute JavaScript; checkVisibility() is the browser's own answer to "can a person see this".
"""

import json

import pytest
from playwright.sync_api import Page, expect
from test_app_api import (cable_api, choke_nano, fake_cable_nano, good_40m, loss_nano, planned,  # noqa: F401
                          transformer_nano)
from test_balun import rising
from test_page import app  # noqa: F401  (the fixture: the page with the fake Python, no console errors)

from matchet.app import Api
from matchet.glossary import TERMS, terms_in

# What a person can see: shown text outside the tab list and the Words boxes, and only the chosen option
# of a menu (the others show only when it's opened).
SEEN = """() => {
  const out = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    const e = node.parentElement;
    if (!e || e.closest("[role=tablist], .words, script, style")) continue;
    const option = e.closest("option");
    if (option && !option.selected) continue;
    if (!option && !e.checkVisibility()) continue;
    if (option && !option.parentElement.checkVisibility()) continue;
    out.push(node.textContent);
  }
  return out.join(" ").replace(/\\s+/g, " ");
}"""

LISTED = """() => [...document.querySelectorAll("[role=tabpanel]:not([hidden]) .words dt")].map((dt, i) =>
  [dt.textContent, dt.nextElementSibling ? dt.nextElementSibling.textContent : ""])"""


def real(answer: dict) -> str:
    """A real answer, as the page's fake hands it over."""
    assert answer["ok"] is True, answer
    return json.dumps(answer)


def sweep(app: Page):
    app.evaluate(f"window.__answer = {real(Api(connect=lambda port: good_40m()).sweep('40m', '', 101))}")
    app.get_by_role("button", name="Sweep").click()
    expect(app.locator("#report")).to_contain_text("best match")
    app.locator("#detail summary").click()  # More detail open: its words count too


def cable(app: Page):
    app.evaluate(f"window.__cableAnswer = {real(cable_api(fake_cable_nano(planned(12.0, 0.66))).cable(True, '0.66', '', '50'))}")
    app.get_by_role("tab", name="Cable").click()
    app.get_by_label("Velocity factor").fill("0.66")
    app.locator("#cable-panel").get_by_label("No antenna connected").check()
    app.get_by_role("button", name="Check cable").click()
    expect(app.locator("#report")).to_contain_text("Cable:")


def balun(test: str, variable: str, answer: dict, button: str):
    def run(app: Page):
        app.evaluate(f"window.{variable} = {real(answer)}")
        app.get_by_role("tab", name="Balun").click()
        app.get_by_label("What to test").select_option(test)
        app.locator("#balun-panel").get_by_label("No antenna connected").check()
        app.get_by_role("button", name=button).click()
        expect(app.locator("#report")).not_to_be_empty()
    return run


def tab(name: str):
    return lambda app: app.get_by_role("tab", name=name).click()


CASES = {
    "Antenna": sweep,
    "Cable": cable,
    "Transformer": balun("Transformer", "__balunAnswer",
                         Api(connect=lambda port: transformer_nano(rising)).transformer(True, "49:1", ""), "Test transformer"),
    "Choke": balun("Choke", "__chokeAnswer", Api(connect=lambda port: choke_nano(700)).choke(True), "Test choke"),
    "Through loss": balun("Through loss", "__lossAnswer", Api(connect=lambda port: loss_nano(0.5)).loss(True, "direct", ""),
                          "Test through loss"),
    "Calibrate": tab("Calibrate"),
    "Firmware": tab("Firmware"),
}


@pytest.mark.parametrize("case", CASES)
def test_every_term_a_tab_shows_is_in_its_words(app: Page, case):  # noqa: F811
    CASES[case](app)
    seen, listed = terms_in(app.evaluate(SEEN)), dict(app.evaluate(LISTED))
    missing = [name for name in seen if name not in listed]
    assert not missing, f"{case}: shows {missing} without explaining them in Words used here"
    meanings = {t.name: t.meaning for t in TERMS}
    assert {name: meaning for name, meaning in listed.items()} == {name: meanings[name] for name in listed}, \
        "each meaning is glossary.py's, word for word"


def test_the_words_are_folded_until_opened(app: Page):  # noqa: F811
    sweep(app)
    words = app.locator("#antenna-panel .words")
    expect(words.locator("dl")).to_be_hidden()
    words.get_by_text("Words used here").click()
    expect(words.get_by_text("Standing wave ratio")).to_be_visible()
