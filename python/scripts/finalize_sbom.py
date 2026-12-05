"""Stamp a release's version on its CycloneDX SBOM, then validate it (#2092).

``cyclonedx-py environment --pyproject pyproject.toml`` describes the project from
its metadata, but ``pyproject.toml`` declares the version dynamic (hatch reads
``__version__``), so the generated root component has no version. This script sets
it from the built wheel's own metadata and checks the result:

* the root component is ``donkey-kit`` at the wheel's version, with a ``pkg:pypi`` PURL;
* the BOM lists at least one dependency component and no ``donkey-kit`` of its own;
* the document validates against the CycloneDX JSON schema for its ``specVersion``.

    python scripts/finalize_sbom.py SBOM.json --wheel dist/donkey_kit-X.Y.Z-py3-none-any.whl

Exits 1 and lists every problem when any is found. The schema check needs
``cyclonedx-python-lib`` (a dependency of ``cyclonedx-bom``, which the release
workflows install from ``constraints/release-py3.11.txt``); the rest is standard library.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from collections.abc import Sequence
from email.parser import HeaderParser
from pathlib import Path
from typing import Any

PROJECT = "donkey-kit"


def wheel_version(wheel: Path) -> str:
    """The ``Version`` in the wheel's own ``METADATA``, not its filename."""
    with zipfile.ZipFile(wheel) as archive:
        names = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        if len(names) != 1:
            raise ValueError(f"{wheel}: expected one .dist-info/METADATA, found {len(names)}")
        raw = archive.read(names[0]).decode("utf-8")
    version = HeaderParser().parsestr(raw).get("Version")
    if not version:
        raise ValueError(f"{wheel}: METADATA has no Version")
    return str(version)


def stamp(bom: dict[str, Any], version: str) -> None:
    """Set ``version`` and the PURL on the BOM's root component, in place."""
    root = bom.setdefault("metadata", {}).setdefault("component", {})
    root["version"] = version
    root["purl"] = f"pkg:pypi/{PROJECT}@{version}"


def problems(bom: dict[str, Any], version: str) -> list[str]:
    """Everything wrong with a stamped BOM, other than the schema."""
    found: list[str] = []
    root = bom.get("metadata", {}).get("component", {})
    if root.get("name") != PROJECT:
        found.append(f"root component is {root.get('name')!r}, expected {PROJECT!r}")
    if root.get("version") != version:
        found.append(f"root component version is {root.get('version')!r}, expected {version!r}")
    components = bom.get("components") or []
    if not components:
        found.append("no dependency components: the wheel's install was not described")
    if any(c.get("name") == PROJECT for c in components):
        found.append(f"{PROJECT} is listed as its own dependency")
    return found


def schema_error(text: str, spec_version: str) -> str | None:
    """The CycloneDX JSON-schema violation in ``text``, or ``None`` when it is valid."""
    from cyclonedx.schema import OutputFormat, SchemaVersion
    from cyclonedx.validation import make_schemabased_validator

    error = make_schemabased_validator(
        OutputFormat.JSON, SchemaVersion.from_version(spec_version)
    ).validate_str(text)
    return None if error is None else str(error)


def main(argv: Sequence[str] | None = None) -> int:
    """Stamp, check and validate the SBOM; exit 1 listing every problem."""
    parser = argparse.ArgumentParser(description="Stamp and validate a CycloneDX SBOM.")
    parser.add_argument("sbom", type=Path, help="the CycloneDX JSON file, rewritten in place")
    parser.add_argument("--wheel", type=Path, required=True, help="the built wheel it describes")
    args = parser.parse_args(argv)

    version = wheel_version(args.wheel)
    bom = json.loads(args.sbom.read_text(encoding="utf-8"))
    stamp(bom, version)
    found = problems(bom, version)
    text = json.dumps(bom, indent=2) + "\n"
    error = schema_error(text, str(bom.get("specVersion")))
    if error is not None:
        found.append(f"not valid CycloneDX {bom.get('specVersion')} JSON:\n{error}")
    if found:
        print(f"::error::{args.sbom} is not a usable SBOM for {PROJECT} {version}:")
        print("\n".join(f"  - {p}" for p in found))
        return 1
    args.sbom.write_text(text, encoding="utf-8")
    print(
        f"{args.sbom}: CycloneDX {bom['specVersion']}, {PROJECT} {version}, "
        f"{len(bom['components'])} components, valid."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
