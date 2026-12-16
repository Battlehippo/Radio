"""The glossary (next-phase.md 2c item 1): the README says it word for word, near the top where the terms
first show, and Python hands the page the same words."""

from pathlib import Path

from matchet.app import Api
from matchet.glossary import TERMS, readme_section, terms_in

README = (Path(__file__).parents[1] / "README.md").read_text()


def test_the_readme_has_the_words_word_for_word():
    assert readme_section() in README


def test_the_words_come_before_the_readme_uses_them_in_detail():
    assert README.index("## The words") < README.index("## Works with")


def test_every_term_finds_itself_and_its_plural():
    for t in TERMS:
        assert terms_in(t.name) == [t.name] or t.name in terms_in(t.name), t.name
    assert terms_in("two baluns and ununs, three chokes") == ["Balun", "Unun", "Choke"]
    assert terms_in("swr") == ["SWR"] and terms_in("answer swirl") == []  # whole words only


def test_python_hands_the_page_the_same_words():
    assert Api(connect=None).glossary() == [[t.name, t.meaning] for t in TERMS]
