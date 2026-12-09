"""Stamp a release's version, author and lifecycle on its CycloneDX SBOM, then validate it (#2092).

``cyclonedx-py environment --pyproject pyproject.toml`` describes the project from
its metadata, but ``pyproject.toml`` declares the version dynamic (hatch reads
``__version__``), so the generated root component has no version. This script sets
it from the built wheel's own metadata and checks the result:

* the root component is ``donkey-kit`` at the wheel's version, with a ``pkg:pypi`` PURL;
* ``metadata.authors`` names the maintainers (the ``[project].authors`` of ``pyproject.toml``,
  so the generating tool alone does not stand in for the author) and ``metadata.lifecycles``
  records the ``build`` phase: the SBOM describes the wheel installed in a venv (#2167);
* the BOM lists at least one dependency component and no ``donkey-kit`` of its own;
* the document validates against the CycloneDX JSON schema for its ``specVersion``.

    python scripts/finalize_sbom.py SBOM.json --wheel dist/donkey_kit-X.Y.Z-py3-none-any.whl

``--pyproject`` defaults to the ``pyproject.toml`` beside this script's directory.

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

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - the 3.10 floor; the release workflows run 3.11
    import tomli as tomllib

PROJECT = "donkey-kit"
PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
# CycloneDX lifecycle phase: the SBOM describes the wheel installed into a venv.
LIFECYCLE_PHASE = "build"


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


def project_authors(pyproject: Path) -> list[dict[str, str]]:
    """The ``[project].authors`` of ``pyproject.toml`` as CycloneDX contacts (name, email)."""
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    contacts: list[dict[str, str]] = []
    for author in data.get("project", {}).get("authors", []):
        contact = {key: str(author[key]) for key in ("name", "email") if author.get(key)}
        if contact:
            contacts.append(contact)
    if not contacts:
        raise ValueError(f"{pyproject}: [project].authors names no one")
    return contacts


def stamp(bom: dict[str, Any], version: str, authors: list[dict[str, str]]) -> None:
    """Set the root component's version and PURL, the SBOM authors and its lifecycle, in place."""
    metadata = bom.setdefault("metadata", {})
    root = metadata.setdefault("component", {})
    root["version"] = version
    root["purl"] = f"pkg:pypi/{PROJECT}@{version}"
    metadata["authors"] = authors
    metadata["lifecycles"] = [{"phase": LIFECYCLE_PHASE}]


def problems(bom: dict[str, Any], version: str) -> list[str]:
    """Everything wrong with a stamped BOM, other than the schema."""
    found: list[str] = []
    metadata = bom.get("metadata", {})
    root = metadata.get("component", {})
    if root.get("name") != PROJECT:
        found.append(f"root component is {root.get('name')!r}, expected {PROJECT!r}")
    if root.get("version") != version:
        found.append(f"root component version is {root.get('version')!r}, expected {version!r}")
    if not any(a.get("name") for a in metadata.get("authors") or []):
        found.append("metadata.authors names no one: the SBOM has no author")
    if not metadata.get("lifecycles"):
        found.append("metadata.lifecycles is missing: the SBOM has no generation context")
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
    parser.add_argument(
        "--pyproject", type=Path, default=PYPROJECT, help="where the SBOM authors are read from"
    )
    args = parser.parse_args(argv)

    version = wheel_version(args.wheel)
    bom = json.loads(args.sbom.read_text(encoding="utf-8"))
    stamp(bom, version, project_authors(args.pyproject))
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
