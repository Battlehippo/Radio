"""The workflows that build and publish what people install: the app, Matchet's firmware and the web flasher
(docs/plans/web-flasher.md, security review 2026-12-15)."""

import re
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).parent.parent.parent / ".github" / "workflows"
PUBLISHING = ["matchet-release.yml", "matchet-pages.yml", "matchet-app.yml", "windows-download-check.yml"]


@pytest.mark.parametrize("name", PUBLISHING)
def test_every_outside_action_is_pinned_to_a_commit(name):
    """A version tag like @v5 can be moved by whoever controls the action (A03:2025 Software Supply Chain
    Failures); a full commit hash can't. The comment keeps the version readable for Dependabot and people."""
    for line in (WORKFLOWS / name).read_text().splitlines():
        m = re.search(r"uses:\s*(\S+)(.*)", line)
        if not m or m.group(1).startswith("./"):
            continue
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", m.group(1)), f"{name}: not pinned: {line.strip()}"
        assert re.search(r"#\s*v\d+\.\d+\.\d+", m.group(2)), f"{name}: no version comment: {line.strip()}"


def test_the_deploy_accepts_only_firmware_this_releases_workflow_built_from_its_tag():
    """Built in this repo isn't enough: by matchet-release.yml, from this release's tag (A08:2025)."""
    pages = (WORKFLOWS / "matchet-pages.yml").read_text()
    verify = next(line for line in pages.splitlines() if "gh attestation verify" in line)
    assert '--signer-workflow "$GH_REPO/.github/workflows/matchet-release.yml"' in verify
    assert '--source-ref "refs/tags/$TAG"' in verify
