"""Accessibility of the app's page (docs/plans/next-phase.md 2d), in Chromium and WebKit with the fake
Python from test_page.py.

Playwright notes: page.keyboard.press("Tab") is Robot Framework's Press Keys with TAB, sent to the page as
a person types it, so the browser moves focus by its own rules (tabindex, hidden, disabled), not ours.
"""

import pytest
from playwright.sync_api import Page

from test_page import app  # noqa: F401  (the fixture: the page with the fake Python, no console errors)

# Every control a person can use: shown and enabled, whatever its tabindex (one taken out of Tab order is
# what this catches), plus anything else made focusable on purpose (tabindex 0, the NanoVNA view).
# Unselected tabs (roving tabindex: arrow keys, tested in test_page.py) and radios past the first of a
# group (Tab enters a group once; arrow keys move inside it) are reached another way, so not by Tab.
CONTROLS = """() => {
  const shown = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
  const native = "button, input, select, textarea, a[href]", seen = new Set();
  return [...document.querySelectorAll(`${native}, [tabindex]`)]
    .filter(e => shown(e) && !e.disabled && (e.matches(native) || e.tabIndex >= 0))
    .filter(e => !(e.getAttribute("role") === "tab" && e.getAttribute("aria-selected") !== "true"))
    .filter(e => {
      if (e.type !== "radio") return true;
      if (seen.has(e.name)) return false;
      seen.add(e.name);
      return true;
    })
    .map(e => e.id || e.name || e.textContent.trim());
}"""

FOCUSED = """() => { const e = document.activeElement, s = getComputedStyle(e);
  if (e === document.body) return [null, true];  // between the last control and the first: the page itself
  return [e.type === "radio" ? e.name : e.id || e.name || e.textContent.trim(),
          s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0]; }"""


@pytest.mark.parametrize("tab", ["Antenna", "Cable", "Balun", "Calibrate", "Firmware"])
def test_every_control_is_reached_by_tab_and_shows_where_the_focus_is(app: Page, browser_name, tab):  # noqa: F811
    # 2d item 1: keyboard only. Tab goes round every control once; each shows its focus outline.
    # On a Mac (WebKit, the app's window there) plain Tab moves only between text fields unless System
    # Settings > Keyboard > Keyboard navigation is on; Option-Tab reaches everything. The page keeps to that
    # setting, so the test presses what a Mac keyboard user would. Windows' window is Chromium: plain Tab.
    key = "Alt+Tab" if browser_name == "webkit" else "Tab"
    app.get_by_role("tab", name=tab).click()
    app.get_by_role("tab", name=tab).focus()
    want = app.evaluate(CONTROLS)
    reached, no_outline = [], []
    for _ in range(len(want) + 5):
        app.keyboard.press(key)
        name, outlined = app.evaluate(FOCUSED)
        if name is None:
            continue
        if name == f"tab-{tab.lower()}":
            break  # round again to the start
        reached.append(name)
        if not outlined:
            no_outline.append(name)
    missed = [c for c in want if c not in reached and c != f"tab-{tab.lower()}"]
    assert not missed, f"{tab}: never reached by Tab: {missed}"
    assert not no_outline, f"{tab}: no focus outline on {no_outline}"
