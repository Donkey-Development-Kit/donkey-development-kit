"""Reject a wheel that could run code or write files at install time (#233).

Installing donkey-kit must not execute anything of ours. A wheel itself runs no
code on ``pip install``, but three things in one reach beyond the package:

* a ``.pth`` file: Python executes its ``import`` lines at every interpreter
  start, in every program that shares the environment;
* a ``<name>.data/`` directory with ``scripts``, ``data`` or ``headers``:
  files pip drops into the environment's ``bin``, prefix or include path;
* a top-level module beside the package, which would shadow another
  distribution's import name.

The wheel may hold only the ``donkey_kit`` package and its ``.dist-info``. The
check also fails on a ``setup.py`` or build-hook configuration in the project,
which would run code when an sdist is built.

    python scripts/check_wheel_install_hooks.py dist/*.whl [--project .]

Exits non-zero, naming each offending entry, on any finding.
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - 3.10 backfill
    import tomli as tomllib

_PACKAGE = "donkey_kit"


def wheel_findings(wheel: Path) -> list[str]:
    """What in ``wheel`` could act at install time; empty when nothing does."""
    findings = []
    with zipfile.ZipFile(wheel) as archive:
        for name in archive.namelist():
            top = name.split("/", 1)[0]
            if name.endswith(".pth"):
                findings.append(f"{name}: a .pth file runs at every interpreter start")
            elif top.endswith(".data"):
                findings.append(f"{name}: installed outside the package")
            elif top != _PACKAGE and not top.endswith(".dist-info"):
                findings.append(f"{name}: not part of the {_PACKAGE} package")
    return findings


def project_findings(project: Path) -> list[str]:
    """Anything in the source tree that would run code when a distribution is built."""
    findings = [
        f"{project / name}: runs code at build time"
        for name in ("setup.py", "hatch_build.py")
        if (project / name).exists()
    ]
    config = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    hatch = config.get("tool", {}).get("hatch", {}).get("build", {})
    if "hooks" in hatch or any("hooks" in target for target in hatch.get("targets", {}).values()):
        findings.append("pyproject.toml: [tool.hatch.build.hooks] runs code at build time")
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("wheels", type=Path, nargs="+", help="the built .whl (exactly one)")
    parser.add_argument("--project", type=Path, help="the source tree, to check for build hooks")
    args = parser.parse_args(argv)

    if len(args.wheels) != 1:
        print(f"error: expected exactly one wheel, got {len(args.wheels)}", file=sys.stderr)
        return 1
    findings = wheel_findings(args.wheels[0])
    if args.project is not None:
        findings += project_findings(args.project)
    for finding in findings:
        print(f"error: {finding}", file=sys.stderr)
    if not findings:
        print(f"{args.wheels[0].name}: no install-time hooks")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
