"""Use the project version locally and the published release tag in shipped bundles."""

import os
from pathlib import Path
import re
import sys


def project_version() -> str:
    package = Path(__file__).resolve().parent
    project = package.parent.parent / "pyproject.toml"
    if package.parent.name == "src" and project.is_file():
        # Source checkouts also run on Python 3.10, before tomllib was available.
        match = re.search(r'^version\s*=\s*"([^"]+)"', project.read_text(encoding="utf-8"), re.M)
        if match:
            return match[1]
    from importlib.metadata import version
    return version("component-importer-for-kicad")


def current_version() -> str:
    if getattr(sys, "frozen", False):
        return (Path(sys._MEIPASS) / "version.txt").read_text(encoding="utf-8").strip()
    return project_version()


def build_version() -> str:
    if os.getenv("GITHUB_EVENT_NAME") == "release":
        tag = os.environ["GITHUB_REF_NAME"].removeprefix("v")
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?", tag):
            raise ValueError(f"Unexpected release tag {tag!r}")
        return tag
    return project_version()


if __name__ == "__main__":
    version = build_version()
    Path(sys.argv[1]).write_text(version, encoding="utf-8")
    print(version)
