"""Tests for the script behind the release workflow."""

import json
import re
from pathlib import Path

import pytest

from script.release_info import MANIFEST, check_versions, release_info, unwrap

ROOT = Path(__file__).parents[1]


def write_changelog(root: Path, text: str) -> None:
    (root / "CHANGELOG.md").write_text(f"# Changelog\n\n{text}", encoding="utf-8")


def write_versions(root: Path, version: str, pin: str, tested: str) -> None:
    manifest = root / MANIFEST
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps({"version": version, "requirements": [pin]}), encoding="utf-8"
    )
    (root / "requirements_test.txt").write_text(tested, encoding="utf-8")


def test_repository_is_releasable() -> None:
    release_info(ROOT)
    check_versions(ROOT, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


def test_release_uses_released_library() -> None:
    version, _ = release_info(ROOT)
    override = (ROOT / "requirements_test_override.txt").read_text(encoding="utf-8")

    assert version is None or not re.search("^pywmswebcontrolpro", override, re.M)


@pytest.mark.parametrize("version", ["1.2.3", "1.2.3pre1", "1.2.3rc1"])
def test_newest_section(tmp_path: Path, version: str) -> None:
    write_changelog(tmp_path, f"## {version}\n\n- New.\n\n## 1.0.0\n\n- Old.\n")

    assert release_info(tmp_path) == (version, "- New.\n")


def test_unreleased(tmp_path: Path) -> None:
    write_changelog(tmp_path, "## Unreleased\n\n- New.\n\n## 1.0.0\n\n- Old.\n")

    assert release_info(tmp_path) == (None, "")


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("", "has no"),
        ("## 1.2\n\n- New.\n", "neither a version"),
        ("## 1.2.3 - today\n\n- New.\n", "neither a version"),
        ("## 1.2.3\n", "is empty"),
    ],
)
def test_invalid_changelog(tmp_path: Path, text: str, error: str) -> None:
    write_changelog(tmp_path, text)

    with pytest.raises(ValueError, match=error):
        release_info(tmp_path)


@pytest.mark.parametrize(
    "changelog", ["## 1.2.3\n", "## Unreleased\n- New.\n## 1.2.3\n## 1.0.0\n"]
)
def test_matching_versions(tmp_path: Path, changelog: str) -> None:
    write_versions(
        tmp_path, "1.2.3", "pywmswebcontrolpro==2.0.0", "pywmswebcontrolpro==2.0.0\n"
    )

    assert check_versions(tmp_path, changelog) == "2.0.0"


@pytest.mark.parametrize(
    ("version", "pin", "tested", "error"),
    [
        (
            "1.2.2",
            "pywmswebcontrolpro==2.0.0",
            "pywmswebcontrolpro==2.0.0\n",
            "version",
        ),
        ("1.2.3", "pywmswebcontrolpro>=2.0.0", "pywmswebcontrolpro==2.0.0\n", "pinned"),
        (
            "1.2.3",
            "pywmswebcontrolpro==2.0.0",
            "pywmswebcontrolpro==1.9.0\n",
            "not test",
        ),
    ],
)
def test_mismatching_versions(
    tmp_path: Path, version: str, pin: str, tested: str, error: str
) -> None:
    write_versions(tmp_path, version, pin, tested)

    with pytest.raises(ValueError, match=error):
        check_versions(tmp_path, "## 1.2.3\n")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("- One\n  two\n- Three\n", "- One two\n- Three\n"),
        ("Added:\n\n- One\n  - Two\n    three\n", "Added:\n\n- One\n  - Two three\n"),
        ("```python\na\nb\n```\ntext\n", "```python\na\nb\n```\ntext\n"),
        ("### Title\ntext\n| a |\n| b |\n", "### Title\ntext\n| a |\n| b |\n"),
    ],
)
def test_unwrap(text: str, expected: str) -> None:
    assert unwrap(text) == expected
