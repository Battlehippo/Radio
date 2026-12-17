"""Run by tests/test_window.py in its own process (pywebview needs the main thread). The app's page makes
CALLS calls to Python through pywebview's bridge, as Live does once a pass, and this prints how much the
window's web content process grew, as one JSON line (2026-12-17: 30-117 MB per 20,000 calls).

Why it grows (docs/plans/next-phase.md, 2a): pywebview hands each answer to WebKit as a new script, and
WebKit keeps every distinct script it has run. Handing it over with callAsyncJavaScript instead fixed the
script part but not the whole path, so the app lives with it (README, Known limits)."""

import json
import subprocess
import time

import webview

from matchet.app import Api, _open_window

CALLS = 20_000


def web_content_pids() -> set[int]:
    out = subprocess.run(["pgrep", "-f", "WebKit.WebContent"], capture_output=True, text=True).stdout
    return set(map(int, out.split()))


def rss_kb(pid: int) -> int:
    return int(subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.strip() or 0)


before = web_content_pids()
seen = {}


def run(window):
    time.sleep(3)  # the page and the bridge
    ours = web_content_pids() - before
    if len(ours) != 1:
        seen["error"] = f"expected one new web content process, found {len(ours)}"
        window.destroy()
        return
    pid = ours.pop()
    start = rss_kb(pid)
    window.evaluate_js(f"window.__n = 0; (async () => {{ for (let i = 0; i < {CALLS}; i++) "
                       "{ await window.pywebview.api.settings(); window.__n++; } })(); 0")
    for _ in range(600):  # up to 60 s
        time.sleep(0.1)
        if window.evaluate_js("window.__n") >= CALLS:
            break
    seen.update(calls=window.evaluate_js("window.__n"), grew_kb=rss_kb(pid) - start)
    window.destroy()


window = _open_window(Api(connect=None, ports=lambda: []), "leak probe", width=500, height=250)
webview.start(run, window)
print(json.dumps(seen), flush=True)
