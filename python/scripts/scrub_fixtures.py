"""Scrub tenant identifiers from tracked files, and reject any that remain (#821).

Live captures carry the capturing tenant's organisation, environment and asset
UUIDs, its gateway and identity-provider hostnames, and the upstream provider's
account ids. Some fixtures ship in the wheel, and PyPI releases are immutable,
so none of that may be committed. The capture procedure is: capture, run this
script, then relock (``python -m donkey_kit.simulator.fixtures --relock``).
See CONTRIBUTING.md, "Fixture-driven tests".

Rewritten, deterministically (the same real value always maps to the same
placeholder, and a placeholder is left alone, so a re-run is a no-op):

* every UUID not in ``ALLOWED_UUIDS`` →
  ``00000000-0000-4000-8000-<12 hex of its sha256>``;
* a tenant hostname (``<name>-<suffix>.….cloudhub.io`` / ``….herokuapp.com``) →
  ``<name>.example.invalid``;
* an upstream provider account header value (``openai-organization``,
  ``openai-project``, ``anthropic-workspace-id``) → a same-length
  ``<prefix>example<hex>`` placeholder;
* a numeric Anypoint API-instance id (see below) → an 8-digit ``90dddddd``
  placeholder, so the replaced text is still a valid JSON number and the same
  length.

An API-instance id is a standalone 8-digit number starting with ``2``
(``(?<![0-9A-Za-z.=+-])2\\d{7}(?![0-9A-Za-z+])``, not a UUID segment), the digits
of ``api-instance-<digits>`` (the ``x-envoy-decorator-operation`` header value),
or the digits of ``instance_<digits>``. It maps the capturing tenant's layout,
and a published artifact can't be corrected. A date or a build number that
matches is written with a separator, or rewritten the same way.

Bytes are preserved apart from the replacements (CRLF, no trailing newline), so
byte-exact captures stay byte-exact.

    python scripts/scrub_fixtures.py [PATH ...]           # rewrite in place
    python scripts/scrub_fixtures.py --check [PATH ...]   # CI: exit 1 on any finding

``PATH`` is a file, a directory, or a built wheel or sdist; it defaults to every file
git tracks in this checkout. ``--check`` also rejects any ``.cloudhub.io`` or
``.herokuapp.com`` host, whatever its shape. A finding prints only the first
eight characters of the value.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Iterable, Iterator
from pathlib import Path

_DEFAULT_ROOT = Path(__file__).resolve().parents[2]

#: UUIDs that are public, not tenant data. Add one only with a reason.
ALLOWED_UUIDS = frozenset(
    {
        # MuleSoft's public Exchange organisation: the groupId of every stock
        # policy asset, published in the policy docs.
        "68ef9520-24e9-4cf2-b2f5-620025690913",
    }
)

_PLACEHOLDER_PREFIX = "00000000-0000-4000-8000-"
_UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
# <name>-<random suffix>[.<label>...].cloudhub.io — the shape CloudHub and Heroku
# give a deployed app; the suffix is what identifies the tenant's deployment.
_TENANT_HOST = re.compile(
    r"\b(?P<name>[a-z][a-z0-9-]*?)-[a-z0-9]{6,12}(?:\.[a-z0-9-]+)*\.(?:cloudhub\.io|herokuapp\.com)\b",
    re.IGNORECASE,
)
# --check only: any host on those platforms, whatever its shape.
_PLATFORM_HOST = re.compile(
    r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:cloudhub\.io|herokuapp\.com)\b", re.I
)
# An API-instance id: the digits of ``api-instance-<id>`` / ``instance_<id>`` (any
# length), or a standalone 8-digit number starting with 2 (ids are 8 digits today).
# A neighbouring letter, digit, ``.``, ``-``, ``=`` or ``+`` rules out a version, a
# date suffix (``claude-haiku-4-5-<date>``), a pin (``pkg==<n>``) or a bot account
# id (``<n>+name``); a following ``-xxxx-`` rules out the head of a UUID.
_INSTANCE_ID = re.compile(
    r"(?P<lead>(?<![A-Za-z0-9])(?:api-instance-|instance_))(?P<tagged>\d{6,10})(?![A-Za-z0-9])"
    r"|(?<![0-9A-Za-z.=+-])(?P<bare>2\d{7})(?![0-9A-Za-z+])(?!-[0-9a-fA-F]{4}-)"
)
_PLACEHOLDER_INSTANCE_ID = re.compile(r"90\d{4,8}")
_PLACEHOLDER_HOST = re.compile(r"\.example\.invalid\b", re.I)
_PROVIDER_HEADER = re.compile(
    r"(?im)^(?P<name>openai-organization|openai-project|anthropic-workspace-id):[ \t]*"
    r"(?P<prefix>[a-z]+[-_])(?P<rest>[A-Za-z0-9]+)"
)
_PROVIDER_PLACEHOLDER = "example"


def _digest(value: str) -> str:
    return hashlib.sha256(value.lower().encode()).hexdigest()


def is_placeholder_uuid(value: str) -> bool:
    """True for a UUID this script wrote (or one in ``ALLOWED_UUIDS``)."""
    v = value.lower()
    return v.startswith(_PLACEHOLDER_PREFIX) or v in ALLOWED_UUIDS


def _uuid(match: re.Match[str]) -> str:
    value = match.group(0)
    if is_placeholder_uuid(value):
        return value
    return _PLACEHOLDER_PREFIX + _digest(value)[:12]


def is_placeholder_instance_id(value: str) -> bool:
    """True for an instance id this script wrote."""
    return _PLACEHOLDER_INSTANCE_ID.fullmatch(value) is not None


def _instance_id(match: re.Match[str]) -> str:
    value = match.group("tagged") or match.group("bare")
    lead = match.group("lead") or ""
    if is_placeholder_instance_id(value):
        return match.group(0)
    # Same length as the original, so a fixed-width layout is unchanged.
    fill = "90" + "".join(str(int(c, 16) % 10) for c in _digest(value))
    return lead + fill[: len(value)]


def _host(match: re.Match[str]) -> str:
    return f"{match.group('name').lower()}.example.invalid"


def _provider(match: re.Match[str]) -> str:
    rest = match.group("rest")
    if rest.startswith(_PROVIDER_PLACEHOLDER):
        return match.group(0)
    fill = (_PROVIDER_PLACEHOLDER + _digest(rest))[: len(rest)]
    return match.group(0)[: match.start("rest") - match.start(0)] + fill


def scrub_text(text: str) -> str:
    """``text`` with every tenant identifier replaced by its placeholder."""
    text = _UUID.sub(_uuid, text)
    text = _TENANT_HOST.sub(_host, text)
    text = _INSTANCE_ID.sub(_instance_id, text)
    return _PROVIDER_HEADER.sub(_provider, text)


def find_in_text(text: str) -> Iterator[tuple[int, str, str]]:
    """Every remaining tenant identifier as ``(line, kind, first 8 chars)``."""

    def line(pos: int) -> int:
        return text.count("\n", 0, pos) + 1

    for m in _UUID.finditer(text):
        if not is_placeholder_uuid(m.group(0)):
            yield line(m.start()), "uuid", m.group(0)[:8]
    for m in _PLATFORM_HOST.finditer(text):
        if not _PLACEHOLDER_HOST.search(m.group(0)):
            yield line(m.start()), "platform host", m.group(0)[:8]
    for m in _INSTANCE_ID.finditer(text):
        value = m.group("tagged") or m.group("bare")
        if not is_placeholder_instance_id(value):
            yield line(m.start()), "api-instance id", value[:2]
    for m in _PROVIDER_HEADER.finditer(text):
        if not m.group("rest").startswith(_PROVIDER_PLACEHOLDER):
            yield line(m.start()), f"{m.group('name').lower()} value", m.group("rest")[:8]


def _decode(data: bytes) -> str | None:
    if b"\0" in data:
        return None  # binary
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def tracked_files(root: Path) -> list[Path]:
    """Every regular file git tracks under ``root``."""
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True, text=True
    ).stdout
    return [root / p for p in out.split("\0") if p and (root / p).is_file()]


def _expand(paths: Iterable[Path]) -> Iterator[Path]:
    for path in paths:
        if path.is_dir():
            yield from sorted(p for p in path.rglob("*") if p.is_file())
        else:
            yield path


def _is_dist(path: Path) -> bool:
    return path.suffix == ".whl" or path.name.endswith(".tar.gz")


def _members(path: Path) -> Iterator[tuple[str, str]]:
    """``(display name, text)`` for each text file at ``path`` (a wheel or sdist is opened)."""
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as wheel:
            for name in wheel.namelist():
                text = _decode(wheel.read(name))
                if text is not None:
                    yield f"{path}!{name}", text
        return
    if path.name.endswith(".tar.gz"):
        with tarfile.open(path) as sdist:
            for member in sdist.getmembers():
                stream = sdist.extractfile(member) if member.isfile() else None
                text = _decode(stream.read()) if stream else None
                if text is not None:
                    yield f"{path}!{member.name}", text
        return
    text = _decode(path.read_bytes())
    if text is not None:
        yield str(path), text


def check(paths: Iterable[Path]) -> list[str]:
    """Every finding as ``path:line: kind: value-prefix…``."""
    return [
        f"{name}:{lineno}: {kind}: {prefix}…"
        for path in _expand(paths)
        for name, text in _members(path)
        for lineno, kind, prefix in find_in_text(text)
    ]


def scrub(paths: Iterable[Path]) -> list[Path]:
    """Rewrite each file in place; returns the files that changed."""
    changed: list[Path] = []
    for path in _expand(paths):
        if _is_dist(path):
            raise SystemExit(f"{path}: a built distribution can only be checked, not scrubbed")
        text = _decode(path.read_bytes())
        if text is None:
            continue
        new = scrub_text(text)
        if new != text:
            path.write_bytes(new.encode("utf-8"))
            changed.append(path)
    return changed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--check", action="store_true", help="report, don't rewrite; exit 1 on any finding"
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="files, directories, wheels or sdists (default: tracked files)",
    )
    args = parser.parse_args(argv)
    paths = args.paths or tracked_files(_DEFAULT_ROOT)

    if args.check:
        found = check(paths)
        if not found:
            return 0
        print(
            f"{len(found)} tenant identifier(s) found. Run python/scripts/scrub_fixtures.py, "
            "then relock (python -m donkey_kit.simulator.fixtures --relock):",
            file=sys.stderr,
        )
        for entry in found:
            print(f"  {entry}", file=sys.stderr)
        return 1

    changed = scrub(paths)
    for path in changed:
        print(f"scrubbed {path}")
    if changed:
        print("now relock: python -m donkey_kit.simulator.fixtures --relock")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
