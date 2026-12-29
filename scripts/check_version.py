"""Version must agree everywhere, changelogs must be identical."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def grab(path, pattern):
    match = re.search(pattern, (ROOT / path).read_text(), re.MULTILINE)
    return match.group(1) if match else None


versions = {
    "huely/config.yaml": grab("huely/config.yaml", r'^version:\s*"?([^"\n]+)"?'),
    "huely/pyproject.toml": grab("huely/pyproject.toml", r'^version = "([^"]+)"'),
    "huely/Dockerfile": grab("huely/Dockerfile", r'io\.hass\.version="([^"]+)"'),
    "huely/frontend/package.json": grab(
        "huely/frontend/package.json", r'"version": "([^"]+)"'
    ),
    "CHANGELOG.md": grab("CHANGELOG.md", r"^## ([0-9.]+)"),
    "huely/CHANGELOG.md": grab("huely/CHANGELOG.md", r"^## ([0-9.]+)"),
}
unique = set(versions.values())
ok = len(unique) == 1 and None not in unique
if (ROOT / "CHANGELOG.md").read_text() != (ROOT / "huely/CHANGELOG.md").read_text():
    print("CHANGELOG.md and huely/CHANGELOG.md differ")
    ok = False
for path, version in versions.items():
    print(f"{path}: {version}")
sys.exit(0 if ok else 1)
