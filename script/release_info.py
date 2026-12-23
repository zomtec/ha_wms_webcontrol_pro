"""Read the version to release and its release notes from the changelog."""

import argparse
import json
import re
import sys
from pathlib import Path

LIBRARY = "pywmswebcontrolpro"
MANIFEST = "custom_components/wms_webcontrol_pro/manifest.json"
UNRELEASED = "Unreleased"
VERSION = re.compile(r"\d+\.\d+\.\d+(?P<pre>(a|b|rc|pre)\d+)?")
BLOCK_START = re.compile(r"\s*([-*+] |\d+\. |#|\||>)")


def unwrap(text: str) -> str:
    """Join wrapped lines, GitHub shows every line break of a release text."""
    lines: list[str] = []
    fenced = joinable = False
    for line in text.splitlines():
        fence = line.lstrip().startswith("```")
        plain = bool(line.strip()) and not (fenced or fence)
        if joinable and plain and not BLOCK_START.match(line):
            lines[-1] += f" {line.strip()}"
        else:
            lines.append(line)
        fenced ^= fence
        joinable = plain and not line.lstrip().startswith(("#", "|"))
    return "\n".join(lines).strip() + "\n"


def top_section(changelog: str) -> tuple[str, str]:
    """Return heading and text of the newest section."""
    parts = re.split(r"^## +(.*)$", changelog, maxsplit=2, flags=re.MULTILINE)
    if len(parts) < 3:
        raise ValueError("CHANGELOG.md has no '## <version>' section")
    return parts[1].strip(), parts[2].strip()


def library_pin(requirements: list[str]) -> str:
    """Return the pinned version of the library."""
    for requirement in requirements:
        name, _, version = requirement.partition("==")
        if name == LIBRARY and version:
            return version
    raise ValueError(f"{LIBRARY} is not pinned with '=='")


def check_versions(root: Path, changelog: str) -> str:
    """Check manifest and test requirements, return the pinned library version."""
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    newest = next(
        (
            heading
            for heading in re.findall(r"^## +(.*?)\s*$", changelog, re.MULTILINE)
            if heading != UNRELEASED
        ),
        None,
    )
    if manifest["version"] != newest:
        raise ValueError(
            f"manifest.json has version {manifest['version']}, the changelog {newest}"
        )
    pin = library_pin(manifest["requirements"])
    tested = (root / "requirements_test.txt").read_text(encoding="utf-8")
    if library_pin(tested.splitlines()) != pin:
        raise ValueError(f"requirements_test.txt does not test {LIBRARY} {pin}")
    return pin


def release_info(root: Path) -> tuple[str | None, str]:
    """Return version and notes, the version is None while unreleased."""
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    heading, text = top_section(changelog)
    if heading == UNRELEASED:
        return None, ""
    if not VERSION.fullmatch(heading):
        raise ValueError(f"'## {heading}' is neither a version nor '## {UNRELEASED}'")
    if not text:
        raise ValueError(f"The changelog section of {heading} is empty")
    return heading, unwrap(text)


def main() -> None:
    """Write the notes file and print the step outputs of the release workflow."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=Path, required=True)
    args = parser.parse_args()
    version, notes = release_info(Path.cwd())
    changelog = Path("CHANGELOG.md").read_text(encoding="utf-8")
    sys.stdout.write(f"library={check_versions(Path.cwd(), changelog)}\n")
    args.notes.write_text(notes, encoding="utf-8")
    match = VERSION.fullmatch(version or "")
    sys.stdout.write(f"version={version or ''}\n")
    sys.stdout.write(f"prerelease={'true' if match and match['pre'] else 'false'}\n")


if __name__ == "__main__":
    main()
