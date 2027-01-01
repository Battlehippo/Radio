"""This repo is public: no real node's key may be in it."""
import pathlib
import re

from test_advert import SIGNED_BY_MESHCORE

PROJECT = pathlib.Path(__file__).parent.parent


def keys_in(text):
    return [found for found in re.findall(r"[0-9a-fA-F]{64,}", text) if found.lower() not in SIGNED_BY_MESHCORE.hex()]


def test_only_the_made_up_key_is_in_the_project():
    files = [p for folder in ("src", "tests", "docs") for p in (PROJECT / folder).rglob("*") if p.suffix in (".py", ".md", ".json", ".jsonl", ".html", ".txt")]
    assert len(files) > 10
    for path in [*files, PROJECT / "README.md", PROJECT / "pyproject.toml"]:
        assert not keys_in(path.read_text(encoding="utf-8")), f"{path} has something that looks like a node's key"


def test_a_key_would_be_noticed():
    assert keys_in("mine = " + "A1" * 32)
