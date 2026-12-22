"""Refresh the pip constraints files PR CI resolves from (ADR 0007 rule 3, #948).

PR CI must resolve from a committed lock, so a PR's result does not change when
an upstream package releases between the branch being cut and CI running
(docs/adr/0007-dependency-policy.md, rule 3). This script is that lock's
refresh command: it drives `uv pip compile` (dev-time only; CI itself still
installs with plain `pip install -c <constraints>`, per ADR 0007) once per
exact `(extras, dev-group, Python version)` combination a PR-gating job in
`.github/workflows/ci.yml` installs, and writes each compile straight to its
own file under `python/constraints/`.

One file per (combo, python version) — NEVER merged. An earlier version of
this script merged every combo's pins into one file per Python version,
reasoning that pip constraints only restrict a package a job actually
requests, so an unused pin is harmless. That reasoning is wrong when two
combos need the SAME package at genuinely incompatible versions: merging
took the higher version, and `openai-agents`, `google-adk`, `crewai`, and
`llama-index-llms-openai(-like)` all pin ceilings on dependencies (`websockets`,
`regex`, `openai`) that a *different* combo's own compile pushed past. A
merged constraints file does not make the install satisfiable for the combo
whose ceiling it violates — it makes it fail (confirmed: `uv pip compile`
against the old merged file raised "No solution found" for
`[openai-agents,strands]`, `[llamaindex]`, `[adk]`, and `[crewai]`). Compiling
each combo on its own and writing its own file sidesteps the whole problem:
each file is exactly the resolution `uv` found for exactly that combo, so it
is satisfiable for that combo by construction. The price is more files
(one per combo per Python version it actually runs on, not all three) and a
little duplication (two combos with identical extras get two files with
identical content) — both fine for a generated, never-hand-edited lock.

The *jobs* this script's output must stay in sync with are listed as
`_COMBOS` below, each tagged with the `ci.yml` job(s) it covers and the exact
`extras`/`dev_group` its `pip install -e ".[...]" --group dev` line uses — this
must match the job's install step byte for byte, or the file compiled here
is not the file CI needs. A job that ADR 0007 rules 1-2 require to resolve
fresh (`all-extra-resolves`, `anthropic-stacks`, `adk-stacks`) and the nightly
matrix are deliberately NOT compiled here and must never gain a
`-c constraints/...` flag.

Usage (from `python/`, needs `uv` on PATH — a dev-time tool only; see
CONTRIBUTING.md):

    python scripts/compile_constraints.py          # refresh constraints/*.txt
    python scripts/compile_constraints.py --check   # exit 1 if refreshing would change a file

The repository's `.pre-commit-config.yaml` restates two pins of the
typecheck-and-lint lock: the ruff-pre-commit `rev:` and the lint-imports hook's
`import-linter==` dependency (`tests/unit/test_noxfile.py` holds them equal).
Every refresh rewrites those two from the lock it just compiled, so a ruff or
import-linter release reaches the hooks in the same bump PR (#1206).

A refresh must not move a pin backwards. When the resolver cannot take a new
release (an upstream cap, #1858) it backtracks to older ones instead of failing,
so a write run compares every compiled lock with the committed one first. On
any downgrade it names the packages, writes nothing and exits 1, which fails
`lock-refresh.yml` before it opens a PR (#1880). `--allow-downgrade <package>`
(repeatable) lets a named package through when the downgrade is intended.

A refresh also waits (ADR 0027, #1902): `uv pip compile` gets a rolling 7-day
`--exclude-newer` cutoff, so a release enters the lock only once it is a week
old. The nightly canary resolves fresh on purpose and is not affected. A pin the
lock already holds is never lowered to meet the cutoff: when the cutoff alone
would move a committed pin backwards (a pin taken before this rule, or by
`--allow-newer`), the refresh keeps that pin and takes nothing newer of that
package. `--allow-newer <package>` (repeatable) lifts the cutoff for one
package, to take a security fix early: read its release notes first.

The auto lane (ADR 0031, #1941): `--auto-lane` writes only the moves that are safe to
merge by themselves. A pin may move when both versions are plain stable `X.Y.Z`, the
major is unchanged and 1 or more (below the calendar threshold), the package is already
in the file, and the new release has aged: 7 days for a patch, 14 for a minor. Every
other move is held back, each with the `--exclude-newer-package` time that keeps its
committed pin, and the file is recompiled until nothing it moves needs holding. A file
that adds or removes a package, does not resolve, or does not settle in a few rounds
stays as committed, and so do the tool-only locks (`release`, `lock`). Nothing is
written when no file moves. The full refresh (no flag) is the manual lane and is
unchanged.

`--check` recompiles every combo and diffs against the committed file. The
cutoff moves with the clock, so a `--check` result is only good for the day. Because
each combo is compiled on its own (never merged), a successful `--check` run
also proves every committed file is still satisfiable for its own combo: an
unsatisfiable combo makes `uv pip compile` fail outright (a hard error, not a
diff), not produce a file this script could silently accept.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from check_new_dependencies import Fetch, canonicalize, fetch_project
from classify_lock_refresh import RELEASE_TOOLCHAIN, bump_kind, sync_pre_commit_pins

_PYTHON_ROOT = Path(__file__).resolve().parents[1]
_CONSTRAINTS_DIR = _PYTHON_ROOT / "constraints"
_PRE_COMMIT = _PYTHON_ROOT.parent / ".pre-commit-config.yaml"
#: The typecheck-and-lint job's lock: the ruff and import-linter the hooks run.
_LINT_LOCK = _CONSTRAINTS_DIR / "typecheck-and-lint-py3.11.txt"
#: A release must be this old before a refresh may take it (ADR 0027 rule 5).
COOLDOWN_DAYS = 7
#: The auto lane takes a patch after the lock's cutoff and a minor after this (ADR 0031).
AUTO_PATCH_DAYS = COOLDOWN_DAYS
AUTO_MINOR_DAYS = 14
#: How many times the auto lane recompiles a file with new holds before it gives up.
_AUTO_ROUNDS = 6


@dataclass(frozen=True)
class Combo:
    """One exact install line a workflow job runs: `pip install -e ".[...]" [--group dev]`
    for a PR-gating ci.yml job, or the tool-only install of a dependency group."""

    name: str
    extras: tuple[str, ...]
    dev_group: bool
    python_versions: tuple[str, ...]
    covers: str  # which workflow job(s), for the comment header
    #: Extra requirement specifiers the job's install line adds after the
    #: extras, e.g. ``("openai<2",)`` for the `openai-1x` leg (#769).
    requirements: tuple[str, ...] = ()
    # Further dependency groups, each passed as `--group <name>` (#763).
    groups: tuple[str, ...] = ()
    # False for a tool-only lock (the `release` and `lock` groups): the compile
    # then covers just the groups, not donkey-kit's own dependencies, because
    # the job installs only those tools (`pip install -c <file> build twine`).
    project: bool = True
    # True when a job installs the file with `pip install --require-hashes -r`
    # (#2113): the compile then records every artifact's sha256 under each pin.
    hashes: bool = False

    def file_name(self, python_version: str) -> str:
        return f"{self.name}-py{python_version}.txt"


# Every PR-gating job in .github/workflows/ci.yml that installs from this
# repo's own extras/dev group, one Combo per distinct install line. `extras`
# and `dev_group` must match that job's `pip install -e ".[...]" [--group dev]`
# step EXACTLY — not a superset "to be safe": a superset can make `uv pip
# compile` select versions the job's own, narrower install would never have
# requested, which is exactly how the old merged-file design broke (see the
# module docstring).
#
# The last two combos lock tools rather than a ci.yml install line (#763): the
# release toolchain (build, twine, hatchling) and the lock's own `uv`.
#
# Deliberately NOT covered (ADR 0007 rules 1-2, resolve fresh every run):
#   all-extra-resolves, anthropic-stacks, adk-stacks, and everything in
#   nightly-matrix.yml.
_COMBOS: tuple[Combo, ...] = (
    Combo("base-only", (), True, ("3.11",), "base-only"),
    Combo("typecheck-and-lint", ("llm", "cli"), True, ("3.11",), "typecheck-and-lint"),
    Combo(
        "test",
        ("llm", "cli", "local", "otel", "a2a"),
        True,
        ("3.10", "3.11", "3.12", "3.13", "3.14"),
        "test (matrix)",
    ),
    # The openai 1.x leg (#769): the `llm` extra's floor is openai>=1.66 and
    # every other combo resolves the 2.x line, so this one adds `"openai<2"`
    # to its install line to keep the 1.x range tested.
    Combo(
        "openai-1x",
        ("llm", "cli", "local", "otel"),
        True,
        ("3.12",),
        "openai-1x",
        requirements=("openai<2",),
    ),
    Combo("benchmark", ("llm", "cli", "local", "otel"), True, ("3.11",), "benchmark"),
    Combo("quickstart", ("llm", "local", "otel"), False, ("3.11",), "quickstart"),
    Combo(
        "langgraph-demo",
        ("llm", "langgraph", "local", "otel"),
        True,
        ("3.11",),
        "langgraph-demo",
    ),
    Combo(
        "support-triage-tutorial",
        ("llm", "cli", "langgraph", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-tutorial",
        groups=("contract-langgraph",),
    ),
    Combo(
        "support-triage-openai-agents-tutorial",
        ("llm", "cli", "openai-agents", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-openai-agents-tutorial",
    ),
    Combo(
        "ship-agent-tutorial",
        ("llm", "cli", "local", "otel"),
        True,
        ("3.11",),
        "ship-agent-tutorial",
    ),
    Combo(
        "nightly-batch-tutorial",
        ("llm", "cli", "local", "otel"),
        True,
        ("3.11",),
        "nightly-batch-tutorial",
    ),
    Combo(
        "support-triage-agent-framework-tutorial",
        ("llm", "cli", "agent_framework", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-agent-framework-tutorial",
        # Compile-only cap, same as agent-framework-demo above (#2080).
        requirements=("httpx<0.29",),
    ),
    Combo(
        "design-first-agent-tutorial",
        ("a2a", "cli", "local"),
        True,
        ("3.11",),
        "design-first-agent-tutorial",
    ),
    Combo(
        "support-triage-crewai-tutorial",
        ("llm", "cli", "crewai", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-crewai-tutorial",
    ),
    Combo(
        "design-first-mcp-tutorial",
        ("llm", "cli", "langgraph", "local", "otel"),
        True,
        ("3.11",),
        "design-first-mcp-tutorial",
        groups=("contract-langgraph",),
    ),
    Combo(
        "governed-ci-tutorial",
        ("llm", "cli", "langgraph", "local", "otel"),
        True,
        ("3.11",),
        "governed-ci-tutorial",
    ),
    Combo(
        "a2a-callable-tutorial",
        ("llm", "cli", "local", "a2a"),
        True,
        ("3.11",),
        "a2a-callable-tutorial",
    ),
    Combo(
        "openai-agents-demo",
        ("llm", "openai-agents", "local", "otel"),
        True,
        ("3.11",),
        "openai-agents-demo",
    ),
    Combo(
        "support-triage-adk-tutorial",
        ("llm", "cli", "adk", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-adk-tutorial",
    ),
    Combo(
        "adk-demo",
        ("llm", "adk", "local", "otel"),
        True,
        ("3.11",),
        "adk-demo",
    ),
    Combo(
        "strands-demo",
        ("llm", "strands", "local", "otel"),
        True,
        ("3.11",),
        "strands-demo",
    ),
    Combo(
        "support-triage-strands-tutorial",
        ("llm", "cli", "strands", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-strands-tutorial",
    ),
    # The same compile-only httpx cap as agent-framework-middleware (#2080): without
    # it an uncapped resolve backtracks agent-framework-declarative (#1858).
    Combo(
        "agent-framework-demo",
        ("llm", "agent_framework", "local", "otel"),
        True,
        ("3.11",),
        "agent-framework-demo",
        requirements=("httpx<0.29",),
    ),
    # Compile-only cap (#2080, ADR 0039): agent-framework-declarative>=1.4.1
    # (latest 1.5.1) requires httpx<0.29 (#1858), so an uncapped resolve takes
    # httpx 0.29.0 and backtracks agent-framework to 1.19.0. Remove when #1858 closes.
    Combo(
        "agent-framework-middleware",
        ("llm", "agent_framework"),
        True,
        ("3.12",),
        "agent-framework-middleware",
        requirements=("httpx<0.29",),
    ),
    # One anthropic major, pinned here: 2.x, the current major an unpinned install
    # resolves to today. anthropic-stacks covers both majors (1.x on the httpx2 bridge,
    # #701, and the shared client on <1) in CI; this lock is the demo's own resolve (#2136).
    Combo(
        "anthropic-demo",
        ("llm", "anthropic", "local", "otel"),
        True,
        ("3.11",),
        "anthropic-demo",
        requirements=("anthropic>=2,<3",),
    ),
    Combo(
        "support-triage-anthropic-tutorial",
        ("llm", "cli", "anthropic", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-anthropic-tutorial",
        requirements=("anthropic>=2,<3",),
    ),
    Combo(
        "llamaindex-demo",
        ("llm", "llamaindex", "local", "otel"),
        True,
        ("3.11",),
        "llamaindex-demo",
    ),
    Combo(
        "support-triage-llamaindex-tutorial",
        ("llm", "cli", "llamaindex", "local", "otel"),
        True,
        ("3.11",),
        "support-triage-llamaindex-tutorial",
    ),
    Combo(
        "llamaindex-transport",
        ("llm", "llamaindex"),
        True,
        ("3.12",),
        "llamaindex-transport",
    ),
    Combo(
        "agents-strands-last-call",
        ("llm", "openai-agents", "strands"),
        True,
        ("3.12",),
        "agents-strands-last-call",
    ),
    # One combo per adapter-contract matrix leg: that job installs
    # `.[llm,local,$DONKEY_CONTRACT_EXTRA]` — no `cli`, no `otel` — so each
    # leg's own compile must use exactly that, not the base combo's extras —
    # plus the leg's `contract-<extra>` group, its MCP binding packages (#1318).
    Combo(
        "adapter-contract-langgraph",
        ("llm", "local", "langgraph"),
        True,
        ("3.12",),
        "adapter-contract(langgraph)",
        groups=("contract-langgraph",),
    ),
    Combo(
        "adapter-contract-adk",
        ("llm", "local", "adk"),
        True,
        ("3.12",),
        "adapter-contract(adk)",
        groups=("contract-adk",),
    ),
    Combo(
        "adapter-contract-strands",
        ("llm", "local", "strands"),
        True,
        ("3.12",),
        "adapter-contract(strands)",
        groups=("contract-strands",),
    ),
    Combo(
        "adapter-contract-agent_framework",
        ("llm", "local", "agent_framework"),
        True,
        ("3.12",),
        "adapter-contract(agent_framework)",
        groups=("contract-agent_framework",),
        # Compile-only cap, same as agent-framework-middleware above (#2080).
        requirements=("httpx<0.29",),
    ),
    Combo(
        "adapter-contract-openai-agents",
        ("llm", "local", "openai-agents"),
        True,
        ("3.12",),
        "adapter-contract(openai-agents)",
        groups=("contract-openai-agents",),
    ),
    Combo(
        "adapter-contract-anthropic",
        ("llm", "local", "anthropic"),
        True,
        ("3.12",),
        "adapter-contract(anthropic)",
        groups=("contract-anthropic",),
    ),
    Combo(
        "adapter-contract-crewai",
        ("llm", "local", "crewai"),
        True,
        ("3.12",),
        "adapter-contract(crewai)",
        groups=("contract-crewai",),
    ),
    Combo(
        "adapter-contract-llamaindex",
        ("llm", "local", "llamaindex"),
        True,
        ("3.12",),
        "adapter-contract(llamaindex)",
        groups=("contract-llamaindex",),
    ),
    # One combo per starter-templates matrix leg (#2189): that job installs
    # `.[llm,cli,local,a2a,$STARTER_EXTRA]` plus the dev group. `cli` runs the
    # `donkey` commands, `a2a` and `local` are what the generated project asks for.
    Combo(
        "starter-templates-langgraph",
        ("llm", "cli", "local", "a2a", "langgraph"),
        True,
        ("3.12",),
        "starter-templates(langgraph)",
    ),
    Combo(
        "starter-templates-openai-agents",
        ("llm", "cli", "local", "a2a", "openai-agents"),
        True,
        ("3.12",),
        "starter-templates(openai-agents)",
    ),
    Combo(
        "starter-templates-adk",
        ("llm", "cli", "local", "a2a", "adk"),
        True,
        ("3.12",),
        "starter-templates(adk)",
    ),
    # The `donkey new mcp` server starter (#2194): `[cli]` plus the generated
    # project's own `mcp>=2.0` floor (ADR 0042). The SDK's `[mcp]` extra is the
    # 1.x-compatible client binding, so the starter names its floor itself.
    Combo(
        "mcp-starter-template",
        ("cli",),
        True,
        ("3.12",),
        "mcp-starter-template",
        requirements=("mcp>=2.0",),
    ),
    Combo(
        "starter-templates-strands",
        ("llm", "cli", "local", "a2a", "strands"),
        True,
        ("3.12",),
        "starter-templates(strands)",
    ),
    Combo(
        "starter-templates-agent_framework",
        ("llm", "cli", "local", "a2a", "agent_framework"),
        True,
        ("3.12",),
        "starter-templates(agent_framework)",
        # Compile-only cap, same as agent-framework-middleware above (#2080).
        requirements=("httpx<0.29",),
    ),
    Combo(
        "starter-templates-llamaindex",
        ("llm", "cli", "local", "a2a", "llamaindex"),
        True,
        ("3.12",),
        "starter-templates(llamaindex)",
    ),
    Combo(
        "starter-templates-anthropic",
        ("llm", "cli", "local", "a2a", "anthropic"),
        True,
        ("3.12",),
        "starter-templates(anthropic)",
    ),
    # Tool-only locks (#763): no extras, no dev group, no donkey-kit deps.
    Combo(
        "release",
        (),
        False,
        ("3.11",),
        "publish-pypi.yml + publish-testpypi.yml + release-draft.yml build, base-only wheel build",
        groups=("release",),
        project=False,
        hashes=True,
    ),
    Combo(
        "lock",
        (),
        False,
        ("3.11",),
        "lock-refresh.yml",
        groups=("lock",),
        project=False,
    ),
)


def _rfc3339(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cooldown_cutoff(now: datetime, days: int = COOLDOWN_DAYS) -> datetime:
    """The newest upload time a refresh run at ``now`` may take."""
    return (now - timedelta(days=days)).replace(microsecond=0)


_HASHED_NOTE = "# Hashed (#2113): install with `pip install --require-hashes -r`, not `-c`.\n"


def _compile_one(
    combo: Combo,
    python_version: str,
    out_file: Path,
    cutoff: datetime | None = None,
    newer: Mapping[str, datetime] | None = None,
) -> str:
    """Compile exactly ``combo``'s install line for ``python_version``, write ``out_file``.

    ``cutoff`` excludes every release uploaded after it (``--exclude-newer``);
    ``newer`` maps a package to its own, later cutoff (``--exclude-newer-package``).
    Returns the rendered content (header + the compiled pins), so the caller
    can either write it or diff it against what's committed.
    """
    cmd = ["uv", "pip", "compile"]
    if combo.project:
        cmd.append(str(_PYTHON_ROOT / "pyproject.toml"))
    cmd += [
        "--python-version",
        python_version,
        "--python-platform",
        "linux",  # ci.yml and nightly-matrix.yml both run on ubuntu-latest
        "--no-annotate",
        "--no-header",  # uv's own header embeds the scratch dir's absolute path
        "-o",
        str(out_file),
    ]
    for extra in combo.extras:
        cmd.extend(["--extra", extra])
    if combo.dev_group:
        cmd.extend(["--group", "dev"])
    if combo.requirements:
        # uv takes extra requirements as another input file, after pyproject.
        extra_in = out_file.with_suffix(".in")
        extra_in.write_text("\n".join(combo.requirements) + "\n", encoding="utf-8")
        cmd.insert(4 if combo.project else 3, str(extra_in))
    if combo.hashes:
        cmd.append("--generate-hashes")
    for group in combo.groups:
        # Without a SRC_FILE, uv reads the group from ./pyproject.toml (cwd below).
        cmd.extend(["--group", group])
    if cutoff is not None:
        cmd.extend(["--exclude-newer", _rfc3339(cutoff)])
    for package, until in sorted((newer or {}).items()):
        cmd.extend(["--exclude-newer-package", f"{package}={_rfc3339(until)}"])
    # uv takes an existing output file as preferences, which would bias a recompile.
    out_file.unlink(missing_ok=True)
    try:
        subprocess.run(cmd, check=True, cwd=_PYTHON_ROOT, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        print(exc.stderr, file=sys.stderr)
        raise
    compiled = out_file.read_text(encoding="utf-8")
    header = (
        "# GENERATED FILE — do not edit by hand.\n"
        f"# Refresh with: python scripts/compile_constraints.py  "
        f"(combo={combo.name!r}, python {python_version})\n"
        # Tool-only locks serve jobs outside ci.yml too (publish-*.yml, lock-refresh.yml).
        f"# Covers {'ci.yml' if combo.project else 'workflow'} job(s): "
        f"{combo.covers}\n"
        f"{_HASHED_NOTE if combo.hashes else ''}"
        "# See scripts/compile_constraints.py and docs/adr/0007-dependency-policy.md rule 3.\n"
        "#\n"
    )
    return header + compiled


# `name==version` lines of a lock; comments and blanks are skipped.
_LOCK_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+?)(?:\s+\\)?\s*$")
# The PEP 440 shapes the locks hold. The refresh job installs only `uv`
# (combo "lock"), so `packaging` is not importable there; this stays stdlib.
_VERSION = re.compile(
    r"^(?:(?P<epoch>\d+)!)?(?P<release>\d+(?:\.\d+)*)"
    r"(?:(?P<pre>a|b|rc)(?P<pre_n>\d+))?"
    r"(?:\.post(?P<post>\d+))?"
    r"(?:\.dev(?P<dev>\d+))?(?:\+\S+)?$"
)
_PRE_RANK = {"a": 0, "b": 1, "rc": 2}


def _version_key(version: str) -> tuple[object, ...] | None:
    """Return a sortable key for ``version``, or None when it is not plain PEP 440."""
    m = _VERSION.match(version)
    if m is None:
        return None
    release = [int(part) for part in m["release"].split(".")]
    while release and release[-1] == 0:
        release.pop()  # 1.0 == 1.0.0
    if m["pre"]:
        pre = (_PRE_RANK[m["pre"]], int(m["pre_n"]))
    else:
        # A dev release with no pre tag sorts before every pre-release.
        pre = (-1, 0) if m["dev"] else (3, 0)
    post = int(m["post"]) if m["post"] else -1
    dev = int(m["dev"]) if m["dev"] else float("inf")
    return (int(m["epoch"] or 0), tuple(release), pre, post, dev)


def _pins(lock_text: str) -> dict[str, str]:
    """Map each normalised package name in ``lock_text`` to its pinned version."""
    pins: dict[str, str] = {}
    for line in lock_text.splitlines():
        m = _LOCK_PIN.match(line.strip())
        if m:
            pins[re.sub(r"[-_.]+", "-", m[1]).lower()] = m[2]
    return pins


def find_downgrades(committed: str, compiled: str) -> list[tuple[str, str, str]]:
    """Return ``(package, committed, compiled)`` for every pin ``compiled`` moves down.

    A refresh is supposed to move pins forward. When the resolver cannot take
    a new release (an upstream cap, #1858) it backtracks to older ones instead
    of failing, and that resolution would otherwise be committed as a bump
    (#1880). A pin that is new, removed or unparseable is not a downgrade.
    """
    old = _pins(committed)
    downgrades = []
    for name, new_version in sorted(_pins(compiled).items()):
        old_version = old.get(name)
        if old_version is None:
            continue
        old_key, new_key = _version_key(old_version), _version_key(new_version)
        if old_key is not None and new_key is not None and new_key < old_key:
            downgrades.append((name, old_version, new_version))
    return downgrades


def _uploaded_at(project: Mapping[str, Any], version: str) -> datetime | None:
    """When the last file of ``version`` was uploaded to PyPI, or ``None`` if it lists none.

    A release's wheels and sdist go up over several seconds, and uv admits a
    file only once its own upload is before the cutoff (#1928). The release is
    complete at its last file, so that is the time that keeps the whole release.
    """
    times = [
        datetime.fromisoformat(f["upload_time_iso_8601"].replace("Z", "+00:00"))
        for f in project.get("releases", {}).get(version, [])
    ]
    return max(times) if times else None


def held_back(
    downgrades: list[tuple[str, str, str]], cutoff: datetime, fetch: Fetch
) -> dict[str, datetime]:
    """The pins the cutoff alone would lower, each with the time that keeps it.

    A committed pin uploaded after ``cutoff`` was taken before the cooldown
    existed, or early with ``--allow-newer``. Lowering it would be a downgrade
    the refresh refuses (#1880), every night until the pin ages. The time is
    one second past the pin's upload, so uv accepts that release and nothing
    newer of the package. A downgrade of a pin older than ``cutoff`` is the
    resolver backtracking, not the cooldown, and is not held.
    """
    held: dict[str, datetime] = {}
    for package, committed, _compiled in downgrades:
        project = fetch(package)
        uploaded = _uploaded_at(project, committed) if project else None
        if uploaded is not None and uploaded >= cutoff:
            held[package] = uploaded + timedelta(seconds=1)
    return held


@dataclass
class _AutoVerdict:
    """What the auto lane found in one compiled file: pins to hold, or why it cannot settle."""

    holds: dict[str, datetime]
    blockers: list[str]


def _auto_moves(
    existing: str,
    content: str,
    now: datetime,
    uploaded: Callable[[str, str], datetime | None],
) -> _AutoVerdict:
    """Check every pin ``content`` moves against the auto lane's rule (ADR 0031).

    A move that is not a patch or a stable minor, or whose new release has not
    aged, is held at the committed pin, so a later resolve takes nothing newer of
    that package. An aged-out minor is held at the 14-day mark when that is later
    than the committed pin, so the patches and minors that did age still arrive.
    A package added or removed has no pin to hold and blocks the file.
    """
    old, new = _pins(existing), _pins(content)
    blockers = [f"{name} was removed" for name in sorted(old.keys() - new.keys())]
    blockers += [f"{name} {new[name]} was added" for name in sorted(new.keys() - old.keys())]
    holds: dict[str, datetime] = {}
    for name in sorted(old.keys() & new.keys()):
        if old[name] == new[name]:
            continue
        kind = bump_kind(old[name], new[name])
        days = {"patch": AUTO_PATCH_DAYS, "minor": AUTO_MINOR_DAYS}.get(kind or "")
        released = uploaded(name, new[name]) if days is not None else None
        if days is not None and released is not None and released <= now - timedelta(days=days):
            continue
        kept = uploaded(name, old[name])
        if kept is None:
            blockers.append(f"{name} {old[name]}: no upload time to hold it at")
            continue
        hold = kept + timedelta(seconds=1)
        if kind is not None:
            hold = max(hold, (now - timedelta(days=AUTO_MINOR_DAYS)).replace(microsecond=0))
        holds[name] = hold
    return _AutoVerdict(holds, blockers)


def auto_lane_content(
    combo: Combo,
    python_version: str,
    scratch: Path,
    existing: str,
    now: datetime,
    fetch: Fetch,
    uploads: dict[tuple[str, str], datetime | None],
) -> tuple[str | None, str]:
    """Compile ``combo`` for the auto lane: ``(content, "")``, or ``(None, why)`` to keep the file.

    ``uploads`` caches each ``(package, version)``'s upload time across files, so
    PyPI is asked once per release.
    """

    def uploaded(name: str, version: str) -> datetime | None:
        key = (name, version)
        if key not in uploads:
            project = fetch(name)
            uploads[key] = _uploaded_at(project, version) if project else None
        return uploads[key]

    cutoff = cooldown_cutoff(now)
    holds: dict[str, datetime] = {}
    for _ in range(_AUTO_ROUNDS):
        try:
            content = _compile_one(combo, python_version, scratch, cutoff, holds)
        except subprocess.CalledProcessError:
            return None, "does not resolve with its holds"
        verdict = _auto_moves(existing, content, now, uploaded)
        if verdict.blockers:
            return None, "; ".join(verdict.blockers[:3])
        if not verdict.holds:
            return content, ""
        tighter = {
            name: min(until, holds.get(name, until)) for name, until in verdict.holds.items()
        }
        if all(holds.get(name) == until for name, until in tighter.items()):
            return None, "does not settle: " + ", ".join(sorted(tighter)[:3])
        holds = {**holds, **tighter}
    return None, f"does not settle in {_AUTO_ROUNDS} rounds"


_SHOWN_PER_LOCK = 6


def _refusal_message(refused: dict[str, list[tuple[str, str, str]]]) -> str:
    """One ``::error::`` line per lock: its first downgrades, then a count of the rest."""
    lines = []
    for name, downgrades in refused.items():
        shown = ", ".join(f"{pkg} {old} -> {new}" for pkg, old, new in downgrades[:_SHOWN_PER_LOCK])
        more = len(downgrades) - _SHOWN_PER_LOCK
        suffix = f" and {more} more" if more > 0 else ""
        lines.append(f"::error::{name} would downgrade {len(downgrades)} pin(s): {shown}{suffix}")
    lines.append(
        "Nothing was written. The resolver backtracked, usually on an upstream cap "
        "(§8.4: no ceilings here). Wait for the upstream fix, or pass "
        "--allow-downgrade <package> when a downgrade is intended."
    )
    return "\n".join(lines)


def _auto_lane_file(
    combo: Combo,
    python_version: str,
    target: Path,
    scratch: Path,
    now: datetime,
    fetch: Fetch,
    uploads: dict[tuple[str, str], datetime | None],
) -> str:
    """The text the auto lane writes to ``target``: its settled compile, or what is committed."""
    existing = target.read_text(encoding="utf-8")
    if f"python/constraints/{target.name}" in RELEASE_TOOLCHAIN:
        return existing  # the release toolchain lock never moves in the auto lane (ADR 0011)
    content, why = auto_lane_content(combo, python_version, scratch, existing, now, fetch, uploads)
    if content is None:
        print(f"::notice::{target.name}: kept as committed in the auto lane: {why}")
        return existing
    return content


def main(argv: list[str], *, now: datetime | None = None, fetch: Fetch | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if refreshing would change any committed constraints/*.txt",
    )
    parser.add_argument(
        "--allow-downgrade",
        action="append",
        default=[],
        metavar="PACKAGE",
        help="let a refresh lower PACKAGE's pin (repeatable); any other downgrade fails it",
    )
    parser.add_argument(
        "--allow-newer",
        action="append",
        default=[],
        metavar="PACKAGE",
        help=f"take PACKAGE's newest release even if it is under {COOLDOWN_DAYS} days old "
        "(repeatable); for a security fix, after reading the release notes",
    )
    parser.add_argument(
        "--auto-lane",
        action="store_true",
        help="write only the pins safe to merge by themselves (ADR 0031): a patch aged "
        f"{AUTO_PATCH_DAYS} days or a stable minor aged {AUTO_MINOR_DAYS} days",
    )
    args = parser.parse_args(argv)
    if args.auto_lane and (args.check or args.allow_newer or args.allow_downgrade):
        parser.error(
            "--auto-lane cannot be combined with --check, --allow-newer or --allow-downgrade"
        )
    allowed = {re.sub(r"[-_.]+", "-", name).lower() for name in args.allow_downgrade}
    now = now or datetime.now(timezone.utc)
    fetch = fetch or fetch_project
    cutoff = cooldown_cutoff(now)
    newer = {canonicalize(name): now for name in args.allow_newer}

    _CONSTRAINTS_DIR.mkdir(exist_ok=True)
    compiled: list[tuple[Path, str]] = []
    lint_lock_text = ""
    uploads: dict[tuple[str, str], datetime | None] = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for combo in _COMBOS:
            for python_version in combo.python_versions:
                target = _CONSTRAINTS_DIR / combo.file_name(python_version)
                # Always compile to a scratch file, never straight to the
                # committed path — a --check run must not mutate it.
                scratch = tmp_dir / combo.file_name(python_version)
                if args.auto_lane:
                    if not target.is_file():
                        continue  # a new lock file is the manual lane's to add
                    kept = _auto_lane_file(
                        combo, python_version, target, scratch, now, fetch, uploads
                    )
                    if target == _LINT_LOCK:
                        lint_lock_text = kept
                    compiled.append((target, kept))
                    continue
                content = _compile_one(combo, python_version, scratch, cutoff, newer)
                existing = target.read_text(encoding="utf-8") if target.is_file() else ""
                downgrades = [d for d in find_downgrades(existing, content) if d[0] not in allowed]
                if held := held_back(downgrades, cutoff, fetch):
                    for package in sorted(held):
                        print(
                            f"::notice::{target.name}: keeping {package} "
                            f"{_pins(existing)[package]}, released after the "
                            f"{COOLDOWN_DAYS}-day cutoff; nothing newer of it is taken"
                        )
                    content = _compile_one(
                        combo, python_version, scratch, cutoff, {**held, **newer}
                    )
                if target == _LINT_LOCK:
                    lint_lock_text = content
                compiled.append((target, content))

    # Decide before writing anything: a refused refresh leaves the tree as it was.
    refused: dict[str, list[tuple[str, str, str]]] = {}
    for target, content in compiled:
        existing = target.read_text(encoding="utf-8") if target.is_file() else ""
        found = [d for d in find_downgrades(existing, content) if d[0] not in allowed]
        if found:
            refused[target.name] = found
    if refused and not args.check:
        print(_refusal_message(refused))
        return 1

    changed: list[str] = []
    for target, content in compiled:
        if args.check:
            existing = target.read_text(encoding="utf-8") if target.is_file() else ""
            if existing != content:
                changed.append(target.name)
        else:
            target.write_text(content, encoding="utf-8")
            pins = sum(
                1
                for line in content.splitlines()
                if line.strip() and not line.strip().startswith(("#", "--hash="))
            )
            print(f"wrote {target.relative_to(_PYTHON_ROOT)} ({pins} pins)")

    # The hooks follow the lint lock just compiled (written, or only diffed under --check).
    config = _PRE_COMMIT.read_text(encoding="utf-8")
    synced = sync_pre_commit_pins(config, lint_lock_text)
    if synced != config:
        if args.check:
            changed.append(_PRE_COMMIT.name)
        else:
            _PRE_COMMIT.write_text(synced, encoding="utf-8")
            print(f"wrote {_PRE_COMMIT.name} (ruff and import-linter pins from {_LINT_LOCK.name})")

    if args.check and changed:
        names = ", ".join(changed)
        print(f"::error::stale lock files, run scripts/compile_constraints.py: {names}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
