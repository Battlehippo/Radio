"""The report page: nothing from a recording can act on it, and it never sounds surer than the findings."""
import html as markup
import re

from mesh_privacy.page import page
from test_findings import LISTENER, NODE, NODE2, advert, end, message, report, start


def text(html):
    return markup.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.split("</head>")[1])))


def test_the_first_sentence_is_the_result():
    html = page(report(start(), advert(), message(), end()))
    assert "In 3 minutes, a stranger could learn 2 things about N0CALL for certain, and guess 1 more." in text(html)


def test_only_the_first_node_is_in_the_headline():
    html = page(report(start(mine=[LISTENER, NODE, NODE2]), advert(), end()))
    headline = re.search("<h1>(.*?)</h1>", html)[1]
    assert "N0CALL" in headline and "Node 2" not in headline and "Node 2 was not heard" in text(html)


def test_a_node_that_was_not_heard_is_not_called_hidden():
    said = text(page(report(start(mine=[LISTENER, NODE2]), end())))
    assert "Node 1 was not heard in 3 minutes. That doesn't mean it is hidden" in said


def test_possible_is_explained_and_never_called_proof():
    said = text(page(report(start(), message(), end())))
    assert "about 1 node in 256" in said and "Possible" in said and "Certain" not in said.split("How to read this")[0]


def test_hostile_names_are_only_text():
    name = "<script>alert(1)</script>\"'&"
    html = page(report(start(), advert(name=name), end()))
    assert "<script" not in html and "&lt;script&gt;alert(1)" in html
    assert "default-src 'none'" in html


def test_no_keys_and_nothing_loaded_from_elsewhere():
    html = page(report(start(), advert(), message(), end()))
    for key in (NODE, LISTENER):
        assert key[:8] not in html
    assert not re.search(r"https?:|src=|url\(|@import", html)


def test_the_strip_marks_certain_possible_and_gaps():
    html = page(report(start(), advert(1010), message(1020), {"t": 1100, "gap": "start"}, {"t": 1160, "gap": "end"}, end()))
    assert [html.count(f'class="{c}"') for c in ("tick certain", "tick possible", "gap")] == [1, 1, 1]


def test_an_empty_recording_still_gives_a_page():
    assert "0 seconds" in text(page(report(start(), end(1000))))
    assert "No node to report on" in text(page(report(start(mine=[LISTENER]), end())))
