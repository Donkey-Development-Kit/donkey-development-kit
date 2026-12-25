"""One task runner that mirrors CI (#765, docs/ci.md convention 5).

Every job in ``.github/workflows/ci.yml`` (except the ``ci-ok`` aggregate) is a
session of the same name here, and the workflow's check steps call these
sessions, so the checks a PR runs and the checks you run locally are one list.

Locally, from ``python/`` (``pipx install nox``)::

    nox -l                          # list the sessions
    nox -s typecheck-and-lint test-3.11  # the quick loop: lint, types, one test leg
    nox -s typecheck-and-lint test  # the same, with the whole 3.10-3.14 test matrix
    nox                             # every session: the whole blocking CI gate
    nox -s "adapter-contract(crewai)"   # one leg of a matrix job
    nox -R -s test-3.11             # rerun in the existing venv, skipping installs

Each session that installs something builds its own virtualenv and installs
exactly what its CI job installs (``CI_INSTALLS`` below, with the job's
``-c constraints/...`` lock), so a session's result is the job's result. The
ones that install nothing (new-dependencies, commit-identities, video-sync,
docs-llms-drift, docs-site, renovate-config, workflow-lint) run git, npm, node,
stdlib-only scripts and the workflow linters on the current interpreter and
PATH instead;
docs-site's ``npm ci`` is one of its checks, in CI too. A Python that is not
on your machine is skipped, not failed, unless you pass
``--error-on-missing-interpreters``.

A few steps stay in ci.yml by design, and tests/unit/test_noxfile.py names
each: benchmark's trend alert reads the previous main run's artifact, and
workflow-lint's job downloads actionlint and zizmor, sha256-verified, for its
Linux runner (locally, put the versions that job pins on your PATH). A
``uses:`` action is never a session: pip-audit's job audits the session's pin
list with pypa/gh-action-pip-audit, so locally the session runs pip-audit
itself. dependency-review is GitHub's dependency-graph diff, with no checkout
and nothing to run locally, so its job calls no session and its session only
skips, saying so. action-self-test runs the scan-and-publish action
(``uses: ./action``), which only a runner can do, so the same holds for it, and
so for action-self-test-scope, the one-step ubuntu job that decides whether
that self-test applies to a PR (#1930).

In CI the job installs into the runner's Python itself (that is where its cache
and lock steps live) and then runs ``nox --no-venv --no-install -s <job>``: the
same commands, in the job's environment, with every ``session.install`` a no-op.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import string
import sys
import tempfile
from pathlib import Path

import nox

# The pinned version CI runs (ci.yml `NOX_VERSION`); tests/unit/test_noxfile.py
# keeps the two equal.
nox.needs_version = ">=2026.8.17"


def _drop_nox_tool_env_from_path() -> None:
    """Keep nox's own environment off ``PATH`` when it is a separate tool env.

    ``pipx run`` (with its uv backend) and ``uvx`` put the environment nox runs
    in first on ``PATH``. Under ``--no-venv`` a session's ``python`` would then
    be nox's interpreter, not the job's, and every ``python -m pytest`` would run
    without the job's install. When nox was installed into the project's own
    environment (``donkey_kit`` imports here), that environment is the one the
    sessions want, so ``PATH`` stays as it is.
    """
    if importlib.util.find_spec("donkey_kit") is not None:
        return
    scripts = "Scripts" if os.name == "nt" else "bin"
    own = {Path(sys.executable).parent.resolve(), (Path(sys.prefix) / scripts).resolve()}
    entries = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(
        entry for entry in entries if not entry or Path(entry).resolve() not in own
    )


_drop_nox_tool_env_from_path()

_PYTHON_DIR = Path(__file__).resolve().parent
_WEBSITE_DIR = _PYTHON_DIR.parent / "website"

# Each CI job's install step, verbatim (whitespace aside). tests/unit/
# test_noxfile.py fails when one drifts from ci.yml, and a key per job is what
# makes a new CI job fail until it has a session here. The $VARIABLES are the
# job's matrix env vars; `None` marks a job that installs nothing.
CI_INSTALLS: dict[str, str | None] = {
    "base-only": (
        "python -m pip install --upgrade pip && "
        "pip install -e . --group dev -c constraints/base-only-py3.11.txt"
    ),
    "all-extra-resolves": "python -m pip install --upgrade pip",
    "typecheck-and-lint": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli]" --group dev -c constraints/typecheck-and-lint-py3.11.txt'
    ),
    "new-dependencies": None,
    "commit-identities": None,
    "video-sync": None,
    "test": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,local,otel,a2a]" --group dev '
        '-c "constraints/test-py${PYTHON_VERSION}.txt"'
    ),
    "openai-1x": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,local,otel]" --group dev "openai<2" '
        "-c constraints/openai-1x-py3.12.txt"
    ),
    "anthropic-stacks": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,anthropic]" --group dev "$ANTHROPIC_SPEC"'
    ),
    "adk-stacks": (
        'python -m pip install --upgrade pip && pip install -e ".[llm,adk]" --group dev "$ADK_SPEC"'
    ),
    "agent-framework-middleware": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,agent_framework]" --group dev '
        "-c constraints/agent-framework-middleware-py3.12.txt"
    ),
    "llamaindex-transport": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,llamaindex]" --group dev '
        "-c constraints/llamaindex-transport-py3.12.txt"
    ),
    "agents-strands-last-call": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,openai-agents,strands]" --group dev '
        "-c constraints/agents-strands-last-call-py3.12.txt"
    ),
    "adapter-contract": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,local,$DONKEY_CONTRACT_EXTRA]" --group dev '
        '--group "contract-$DONKEY_CONTRACT_EXTRA" '
        '-c "constraints/adapter-contract-${DONKEY_CONTRACT_EXTRA}-py3.12.txt"'
    ),
    "starter-templates": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,local,a2a,$STARTER_EXTRA]" --group dev '
        '-c "constraints/starter-templates-${STARTER_EXTRA}-py3.12.txt"'
    ),
    "mcp-starter-template": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[cli]" --group dev "mcp>=2.0" '
        "-c constraints/mcp-starter-template-py3.12.txt"
    ),
    "benchmark": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,local,otel]" --group dev -c constraints/benchmark-py3.11.txt'
    ),
    "quickstart": 'pip install -e ".[llm,local,otel]" -c constraints/quickstart-py3.11.txt',
    "langgraph-demo": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,langgraph,local,otel]" --group dev '
        "-c constraints/langgraph-demo-py3.11.txt"
    ),
    "support-triage-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,langgraph,local,otel]" --group dev '
        "--group contract-langgraph -c constraints/support-triage-tutorial-py3.11.txt"
    ),
    "support-triage-openai-agents-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,openai-agents,local,otel]" --group dev '
        "-c constraints/support-triage-openai-agents-tutorial-py3.11.txt"
    ),
    "support-triage-llamaindex-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,llamaindex,local,otel]" --group dev '
        "-c constraints/support-triage-llamaindex-tutorial-py3.11.txt"
    ),
    "ship-agent-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,local,otel]" --group dev '
        "-c constraints/ship-agent-tutorial-py3.11.txt"
    ),
    "nightly-batch-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,local,otel]" --group dev '
        "-c constraints/nightly-batch-tutorial-py3.11.txt"
    ),
    "support-triage-adk-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,adk,local,otel]" --group dev '
        "-c constraints/support-triage-adk-tutorial-py3.11.txt"
    ),
    "support-triage-agent-framework-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,agent_framework,local,otel]" --group dev '
        "-c constraints/support-triage-agent-framework-tutorial-py3.11.txt"
    ),
    "design-first-agent-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[a2a,cli,local]" --group dev '
        "-c constraints/design-first-agent-tutorial-py3.11.txt"
    ),
    "support-triage-crewai-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,crewai,local,otel]" --group dev '
        "-c constraints/support-triage-crewai-tutorial-py3.11.txt"
    ),
    "design-first-mcp-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,langgraph,local,otel]" --group dev '
        "--group contract-langgraph -c constraints/design-first-mcp-tutorial-py3.11.txt"
    ),
    "governed-ci-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,langgraph,local,otel]" --group dev '
        "-c constraints/governed-ci-tutorial-py3.11.txt"
    ),
    "a2a-callable-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,local,a2a]" --group dev '
        "-c constraints/a2a-callable-tutorial-py3.11.txt"
    ),
    "openai-agents-demo": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,openai-agents,local,otel]" --group dev '
        "-c constraints/openai-agents-demo-py3.11.txt"
    ),
    "adk-demo": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,adk,local,otel]" --group dev '
        "-c constraints/adk-demo-py3.11.txt"
    ),
    "strands-demo": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,strands,local,otel]" --group dev '
        "-c constraints/strands-demo-py3.11.txt"
    ),
    "support-triage-strands-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,strands,local,otel]" --group dev '
        "-c constraints/support-triage-strands-tutorial-py3.11.txt"
    ),
    "agent-framework-demo": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,agent_framework,local,otel]" --group dev '
        "-c constraints/agent-framework-demo-py3.11.txt"
    ),
    "anthropic-demo": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,anthropic,local,otel]" --group dev '
        "-c constraints/anthropic-demo-py3.11.txt"
    ),
    "support-triage-anthropic-tutorial": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,cli,anthropic,local,otel]" --group dev '
        "-c constraints/support-triage-anthropic-tutorial-py3.11.txt"
    ),
    "llamaindex-demo": (
        "python -m pip install --upgrade pip && "
        'pip install -e ".[llm,llamaindex,local,otel]" --group dev '
        "-c constraints/llamaindex-demo-py3.11.txt"
    ),
    "docs-llms-drift": None,
    "docs-site": None,
    "renovate-config": None,
    "pip-audit": "python -m pip install --upgrade pip",
    "dependency-review": None,
    "workflow-lint": None,
    "action-self-test-scope": None,
    "action-self-test": None,
}

# The matrices of ci.yml's matrix jobs, in its order (test_noxfile.py checks).
# The ids are the matrix values, so CI names a leg as "<job>($VAR)". Both
# anthropic legs map to one venv directory (.nox/anthropic-stacks-anthropic-1);
# installs rerun per leg, so only -R (no reinstall) across the two is unsafe.
TEST_PYTHONS = ["3.10", "3.11", "3.12", "3.13", "3.14"]
ANTHROPIC_SPECS = ["anthropic>=1", "anthropic<1"]
ADK_SPECS = ["google-adk>=2.4", "google-adk==2.4.0"]
CONTRACT_EXTRAS = [
    "langgraph",
    "adk",
    "strands",
    "agent_framework",
    "openai-agents",
    "anthropic",
    "crewai",
    "llamaindex",
]
# pip-audit's matrix `include`: each leg's target (its id) and the spec it resolves.
AUDIT_SPECS = {"base": ".", "all": ".[all]"}
# The `donkey new agent` starters (#2189): one leg per template directory, named
# by its extra. tests/unit/test_starter_templates.py asserts this is exactly the
# set that ships, so a new starter fails until it has a leg here.
STARTER_EXTRAS = [
    "langgraph",
    "openai-agents",
    "adk",
    "strands",
    "agent_framework",
    "llamaindex",
    "anthropic",
]

# A wall-clock bound, as CI's `timeout N cmd`, that also works where coreutils'
# `timeout` does not exist (macOS): run argv[2:] under this interpreter.
_BOUNDED = (
    "import subprocess, sys; "
    "sys.exit(subprocess.run([sys.executable, *sys.argv[2:]], timeout=float(sys.argv[1]))"
    ".returncode)"
)

# #730, #1708: check the plain wheel install, not CLI contributor tooling.
_NO_PYDANTIC = """\
import importlib.metadata, sys
try:
    importlib.metadata.distribution("pydantic")
except importlib.metadata.PackageNotFoundError:
    pass
else:
    sys.exit("pydantic is installed by the base wheel; the base install must not need it")
import donkey_kit, donkey_kit.experimental
assert "pydantic" not in sys.modules
"""

# BG §1.4, #746: load() reads the installed wheel's package data, not a checkout.
_WHEEL_FIXTURES = """\
import hashlib
import json

from donkey_kit.simulator import fixtures

assert "site-packages" in fixtures.LOCK_PATH.parts, fixtures.LOCK_PATH
for shape in fixtures.SHAPES:
    fixtures.load(shape)
assert fixtures.LOCK_PATH.exists(), fixtures.LOCK_PATH
assert fixtures.compute_manifest() == fixtures.read_lock()
before = fixtures.LOCK_PATH.read_bytes()
fixtures.write_lock()
assert fixtures.LOCK_PATH.read_bytes() == before

# #1391: MCP captures are packaged evidence, not simulator-served shapes.
mcp_lock = json.loads(fixtures.fixture_bytes("anypoint", "mcp-captures.lock"))
assert len(mcp_lock) == 19
assert not set(mcp_lock).intersection(fixtures.read_lock())
for path, digest in mcp_lock.items():
    directory, name = path.rsplit("/", 1)
    assert "sha256:" + hashlib.sha256(fixtures.fixture_bytes(directory, name)).hexdigest() == digest
assert fixtures.fixture_bytes("anypoint", "README.mcp.md")

# #1397: ingress refusals use the served lock and method-specific v1 captures.
for policy in ("azure-block", "pii", "rate"):
    for method in ("send", "stream"):
        fixture = fixtures.load(f"a2a-v1-{policy}-{method}")
        assert fixture.status == (429 if policy == "rate" else 403)
        assert (fixture.body == b"") == (policy == "rate")
assert fixtures.fixture_bytes("anypoint/a2a_policies", "README.md")
assert fixtures.fixture_bytes("anypoint", "README.a2a.md")
"""

_DEAD = "http://127.0.0.1:9"  # a closed port: any request through it fails


def _install(session: nox.Session, job: str, **variables: str) -> None:
    """Run ``job``'s CI install step in the session's venv (a no-op in CI)."""
    template = CI_INSTALLS[job]
    if template is None:
        return
    command = string.Template(template).substitute(variables)
    for part in command.split("&&"):
        args = shlex.split(part)
        if args[:4] == ["python", "-m", "pip", "install"]:
            session.install(*args[4:])
        elif args[:2] == ["pip", "install"]:
            session.install(*args[2:])
        else:  # CI_INSTALLS holds pip installs only
            session.error(f"not a pip install step: {part!r}")


def _python_version(session: nox.Session) -> str:
    """The session interpreter's ``major.minor``.

    Under ``--no-venv`` nox ignores the ``python=`` list, so the name says
    nothing and the interpreter on PATH is asked instead.
    """
    if isinstance(session.python, str):
        return session.python
    # stderr=None: nox merges stderr into the captured output by default, so an
    # interpreter warning would turn "3.11" into something else and the 3.11
    # leg would skip coverage while staying green (#751).
    out = session.run(
        "python",
        "-c",
        "import sys; print('%d.%d' % sys.version_info[:2])",
        silent=True,
        stderr=None,
    )
    version = str(out).strip()
    if version not in TEST_PYTHONS:
        session.error(f"unexpected interpreter {version!r}, expected one of {TEST_PYTHONS}")
    return version


def _bounded(session: nox.Session, seconds: int, *args: str) -> None:
    """Run ``python *args`` and fail it after ``seconds`` of wall-clock time."""
    session.run("python", "-c", _BOUNDED, str(seconds), *args)


@nox.session(name="base-only", python="3.11")
def base_only(session: nox.Session) -> None:
    """The base package alone imports and passes the unit suite; the wheel ships fixtures."""
    _install(session, "base-only")
    session.run(
        "python",
        "-c",
        "import donkey_kit; from donkey_kit import Donkey; print(donkey_kit.__version__)",
    )
    session.run("pytest", "-q", "tests/unit")
    # The installed-wheel check runs in its own environment. The build uses the
    # locked release toolchain, as publish-*.yml does (#763): --no-isolation
    # builds with the hatchling installed here, not the newest one. It is
    # installed with run(), not install(), so it is installed in CI's
    # --no-install run too.
    with tempfile.TemporaryDirectory() as wheel_dir, tempfile.TemporaryDirectory() as venv_dir:
        toolchain = ("-c", "constraints/release-py3.11.txt", "build", "hatchling")
        if session.run("python", "-m", "pip", "install", *toolchain) is None:
            return  # --install-only
        session.run("python", "-m", "build", "--no-isolation", "--wheel", "--outdir", wheel_dir)
        wheels = sorted(Path(wheel_dir).glob("*.whl"))
        if len(wheels) != 1:
            session.error(f"expected exactly one wheel, built {wheels}")
        wheel = str(wheels[0])
        # #821: the wheel ships fixtures; none may carry a tenant identifier.
        session.run("python", "scripts/scrub_fixtures.py", "--check", wheel)
        # #233: nothing of ours runs, or lands outside the package, at install time.
        session.run("python", "scripts/check_wheel_install_hooks.py", wheel, "--project", ".")
        session.run("python", "-m", "venv", venv_dir)
        bindir = Path(venv_dir) / ("Scripts" if os.name == "nt" else "bin")
        session.run(str(bindir / "pip"), "install", wheel, external=True)
        session.run(str(bindir / "python"), "-c", _NO_PYDANTIC, external=True)
        session.run(str(bindir / "python"), "-c", _WHEEL_FIXTURES, external=True)


@nox.session(name="all-extra-resolves", python=TEST_PYTHONS)
def all_extra_resolves(session: nox.Session) -> None:
    """A current pip resolves ``donkey-kit[all]`` within five minutes (#697)."""
    _install(session, "all-extra-resolves")
    _bounded(session, 300, "-m", "pip", "install", "--dry-run", ".[all]")


@nox.session(name="typecheck-and-lint", python="3.11")
def typecheck_and_lint(session: nox.Session) -> None:
    """mypy --strict, ruff, import-linter, the repo's own checks and vulture."""
    _install(session, "typecheck-and-lint")
    session.run("mypy")
    # #721: the examples are user-facing code, so they get the same --strict
    # config, one package per invocation (each is its own program). mypy never
    # follows a framework extra (the follow_imports = "skip" override in
    # pyproject.toml, #763), installed or not, so this gives the same result in
    # a venv with every extra. LangGraph is the exception: it is not in that
    # override and is checked against the real package in langgraph-demo.
    # examples/tutorials is the same case (a LangGraph project, typed in
    # support-triage-tutorial, #2036).
    for example in sorted((_PYTHON_DIR / "examples").iterdir()):
        if (
            not example.is_dir()
            or example.name[0] in "._"
            or example.name in ("langgraph", "tutorials")
        ):
            continue
        session.run("mypy", "-p", f"examples.{example.name}")
    session.run("ruff", "check", ".")
    session.run("ruff", "format", "--check", ".")
    # #219: the scan-and-publish action's runner lives beside python/, under
    # the same config.
    session.run("mypy", "../action/run.py")
    session.run("ruff", "check", "--config", "pyproject.toml", "../action")
    session.run("ruff", "format", "--check", "--config", "pyproject.toml", "../action")
    session.run("lint-imports")  # framework-free core, §1.1
    session.run("python", "scripts/check_verification_claims.py")  # #718
    session.run("python", "scripts/check_doc_links.py")  # #785
    session.run("python", "scripts/check_doc_badges.py")  # #1482
    session.run("python", "scripts/scrub_fixtures.py", "--check")  # #821
    session.run("vulture")  # #720


@nox.session(name="new-dependencies", venv_backend="none")
def new_dependencies(session: nox.Session) -> None:
    """A direct dependency new to this branch exists on PyPI (#936).

    Stdlib-only, so it runs on the interpreter on PATH. CI passes
    ``-- --base <file>``; locally the base is origin/develop (``git fetch`` first).
    """
    if session.posargs:
        session.run("python", "scripts/check_new_dependencies.py", *session.posargs)
        return
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "base-pyproject.toml"
        # stderr=None keeps git's messages out of the captured file content.
        text = session.run(
            "git",
            "show",
            "origin/develop:python/pyproject.toml",
            silent=True,
            stderr=None,
            external=True,
        )
        if text is None:
            return  # --install-only
        base.write_text(str(text), encoding="utf-8")
        session.run("python", "scripts/check_new_dependencies.py", "--base", str(base))


@nox.session(name="commit-identities", venv_backend="none")
def commit_identities(session: nox.Session) -> None:
    """No placeholder git identity in this branch's commits (#1048).

    Stdlib-only. CI passes ``-- BASE..HEAD``; locally the range is
    ``origin/develop..HEAD``.
    """
    revisions = session.posargs or ["origin/develop..HEAD"]
    session.run("python", "scripts/check_commit_identities.py", *revisions)


@nox.session(name="video-sync", venv_backend="none")
def video_sync(session: nox.Session) -> None:
    """A changed video surface ships its new video first (the video gate).

    Stdlib-only. CI passes ``-- --base BASE_SHA --head HEAD_SHA``; locally the
    base is ``origin/develop``.
    """
    session.run(
        "python", "scripts/check_video_sync.py", *(session.posargs or ["--base", "origin/develop"])
    )


@nox.session(name="test", python=TEST_PYTHONS)
def test(session: nox.Session) -> None:
    """The default suite, the simulator boot, the offline seams, and coverage on 3.11."""
    version = _python_version(session)
    _install(session, "test", PYTHON_VERSION=version)
    # #751: coverage is measured on the 3.11 leg only; `[run] patch` in
    # pyproject.toml also measures the conformance tests' pytest subprocesses.
    coverage = version == "3.11"
    pytest = ["coverage", "run", "-m", "pytest", "-q"] if coverage else ["pytest", "-q"]
    if coverage:
        session.run("coverage", "erase")
    session.run(*pytest)
    # BG §1.4: the simulator's out-of-process boot, deselected from the default run.
    session.run(*pytest, "-m", "local_gateway")
    # #801: the offline seams stay offline behind a dead corporate proxy.
    session.run(
        "pytest",
        "-q",
        "tests/unit/test_simulate.py",
        "tests/unit/test_conformance.py",
        "tests/unit/test_conformance_plugin.py",
        "tests/unit/test_transport_proxy_mounts.py",
        env={"HTTPS_PROXY": _DEAD, "HTTP_PROXY": _DEAD, "ALL_PROXY": _DEAD},
    )
    # #747: the whole default suite stays green with a dead proxy and collector.
    session.run("pytest", "-q", env={"HTTPS_PROXY": _DEAD, "OTEL_EXPORTER_OTLP_ENDPOINT": _DEAD})
    if not coverage:
        return
    # The report prints before `fail_under` (pyproject.toml) fails it, so a miss
    # still shows the numbers. In CI it goes to the job summary.
    session.run("coverage", "combine")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary:
        session.run("coverage", "report")
        return
    with open(summary, "a", encoding="utf-8") as out:
        out.write("### Coverage (branch, python 3.11 leg)\n\n")
        out.flush()
        session.run("coverage", "report", "--format=markdown", stdout=out)


@nox.session(name="openai-1x", python="3.12")
def openai_1x(session: nox.Session) -> None:
    """The default and local_gateway suites on openai 1.x, which the `llm` floor allows (#769)."""
    _install(session, "openai-1x")
    session.run(
        "python",
        "-c",
        "import openai; assert openai.__version__.startswith('1.'), openai.__version__",
    )
    session.run("pytest", "-q")
    session.run("pytest", "-q", "-m", "local_gateway")  # BG §1.4


def _framework_tests(session: nox.Session, extra: str, *files: str) -> None:
    # #748: with the framework installed, a skip on it is a failure.
    session.env["DONKEY_CONTRACT_EXTRA"] = extra
    session.run("pytest", "-q", *files)


@nox.session(name="anthropic-stacks", python="3.12")
@nox.parametrize("spec", ANTHROPIC_SPECS, ids=ANTHROPIC_SPECS)
def anthropic_stacks(session: nox.Session, spec: str) -> None:
    """Both anthropic majors: the httpx2 bridge on >=1, the shared client on <1 (#701)."""
    _install(session, "anthropic-stacks", ANTHROPIC_SPEC=spec)
    _framework_tests(
        session,
        "anthropic",
        "tests/unit/test_anthropic_client_stacks.py",
        "tests/unit/test_anthropic_httpx2_bridge.py",
        "tests/unit/test_adapter_ergonomics.py",
        "tests/unit/test_adapter_async_last_call.py",
        "tests/unit/test_default_runtime.py",
        "tests/unit/test_shared_client_views.py",
        "tests/conformance/test_typed_refusal_bridge.py",
    )


@nox.session(name="adk-stacks", python="3.12")
@nox.parametrize("spec", ADK_SPECS, ids=ADK_SPECS)
def adk_stacks(session: nox.Session, spec: str) -> None:
    """google-adk at its floor and its newest release (#735), approvals included
    (#1235)."""
    _install(session, "adk-stacks", ADK_SPEC=spec)
    _framework_tests(
        session,
        "adk",
        "tests/unit/test_adapter_ergonomics.py",
        "tests/unit/test_framework_redirects.py",
        "tests/unit/test_adapter_async_last_call.py",
        "tests/unit/test_transport_injection.py",
        "tests/unit/test_adk_approvals.py",
        "tests/conformance/test_typed_refusal_bridge.py",
        "tests/conformance/test_approval_round_trip.py",
    )


@nox.session(name="agent-framework-middleware", python="3.12")
def agent_framework_middleware(session: nox.Session) -> None:
    """policy_middleware() on a real Agent Framework Agent (#739, #740)."""
    _install(session, "agent-framework-middleware")
    _framework_tests(
        session,
        "agent_framework",
        "tests/unit/test_agent_framework_policy_middleware.py",
        "tests/unit/test_adapter_ergonomics.py",
        "tests/unit/test_transport_injection.py",
        "tests/conformance/test_typed_refusal_bridge.py",
    )


@nox.session(name="llamaindex-transport", python="3.12")
def llamaindex_transport(session: nox.Session) -> None:
    """LlamaIndex sends through the shared client (#740)."""
    _install(session, "llamaindex-transport")
    _framework_tests(
        session,
        "llamaindex",
        "tests/unit/test_transport_injection.py",
        "tests/unit/test_adapter_ergonomics.py",
        "tests/conformance/test_typed_refusal_bridge.py",
    )


@nox.session(name="agents-strands-last-call", python="3.12")
def agents_strands_last_call(session: nox.Session) -> None:
    """donkey.last_call for the OpenAI Agents SDK and Strands (#899)."""
    _install(session, "agents-strands-last-call")
    _framework_tests(
        session,
        "openai-agents,strands",
        "tests/unit/test_adapter_async_last_call.py",
        "tests/unit/test_adapter_ergonomics.py",
        "tests/conformance/test_typed_refusal_bridge.py",
    )


@nox.session(name="adapter-contract", python="3.12")
@nox.parametrize("extra", CONTRACT_EXTRAS, ids=CONTRACT_EXTRAS)
def adapter_contract(session: nox.Session, extra: str) -> None:
    """The whole suite and the strict example smoke, one ADAPTERS extra installed (#742)."""
    _install(session, "adapter-contract", DONKEY_CONTRACT_EXTRA=extra)
    session.env["DONKEY_CONTRACT_EXTRA"] = extra
    # #748: the whole suite, not a file list, so every test that needs this
    # leg's framework runs against the real install instead of skipping.
    session.run("python", "-m", "pytest", "-q")
    # ADAPTERS keys use underscores where extras use hyphens (openai-agents).
    session.run("python", "scripts/smoke_example.py", extra.replace("-", "_"))


@nox.session(name="starter-templates", python="3.12")
@nox.parametrize("extra", STARTER_EXTRAS, ids=STARTER_EXTRAS)
def starter_templates(session: nox.Session, extra: str) -> None:
    """A `donkey new agent` starter renders, type-checks and passes its own tests
    and conformance against the simulator, with its framework installed from
    this checkout (#2189, epic #2183)."""
    _install(session, "starter-templates", STARTER_EXTRA=extra)
    session.run("python", "scripts/check_starter_templates.py", extra)


@nox.session(name="mcp-starter-template", python="3.12")
def mcp_starter_template(session: nox.Session) -> None:
    """The `donkey new mcp` server starter renders, type-checks, passes its own
    tests, scans as one MCP server and is ready to expose offline, with the MCP
    SDK at its 2.x floor or later (#2194, ADR 0042)."""
    _install(session, "mcp-starter-template")
    session.run("python", "scripts/check_starter_templates.py", "mcp")


@nox.session(name="benchmark", python="3.11")
def benchmark(session: nox.Session) -> None:
    """The request path stays inside its latency budgets (BG §1.6, #194, #234)."""
    _install(session, "benchmark")
    session.run("pytest", "-q", "-m", "benchmark", "-s")


@nox.session(name="quickstart", python="3.11")
def quickstart(session: nox.Session) -> None:
    """The gateway-free quickstart exits 0 with no credentials (#203, BG §1.4)."""
    _install(session, "quickstart")
    _bounded(session, 120, "examples/quickstart/main.py")


@nox.session(name="langgraph-demo", python="3.11")
def langgraph_demo(session: nox.Session) -> None:
    """Scenario A end to end against the simulator, then through conformance in both
    modes, in-process and against the out-of-process simulator (#199, BG §1.8)."""
    _install(session, "langgraph-demo")
    session.run("mypy", "-p", "examples.langgraph")
    _bounded(session, 120, "-m", "examples.langgraph.main")
    # `python -m pytest` puts python/ on sys.path, so `examples` imports.
    for mode in ("in-process", "server"):
        session.run(
            "python",
            "-m",
            "pytest",
            "-q",
            "--donkey-conformance",
            "--donkey-agent=examples.langgraph.main:build",
            f"--donkey-mode={mode}",
        )


@nox.session(name="support-triage-tutorial", python="3.11")
def support_triage_tutorial(session: nox.Session) -> None:
    """The support-triage tutorial's Path 1 (Local) project (#2036): every ticket is
    triaged against `donkey mock`'s pii_block scenario, the PII refusal is handled, and
    the same project passes `donkey test`. Then its Path 3 (Shipped) project: the MCP
    tool server is exercised in memory, scanned, planned for publication (dry run) and
    called through a simulated gateway catalog, all offline."""
    _install(session, "support-triage-tutorial")
    # LangGraph is installed here, so the project is typed against the real package
    # (typecheck-and-lint skips examples/tutorials, as it skips examples/langgraph).
    local = "examples/tutorials/support-triage/local"
    session.run("mypy", f"{local}/triage.py", f"{local}/test_triage.py")
    with session.chdir(local):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")
    # Path 3 needs mcp 1.x (langchain-mcp-adapters caps it), which the
    # contract-langgraph group installs; its server is FastMCP, not MCPServer.
    shipped = "examples/tutorials/support-triage/shipped"
    session.run(
        "mypy", f"{shipped}/tools.py", f"{shipped}/call_tools.py", f"{shipped}/test_tools.py"
    )
    with session.chdir(shipped):
        session.run("python", "-m", "pytest", "-q", "test_tools.py")
    # The "Support triage in LangGraph" framework tutorial (#2039): the same job with a
    # hand-built StateGraph. Its own triage.py, so mypy runs separately from Path 1's.
    graph = "examples/tutorials/support-triage/langgraph"
    session.run("mypy", f"{graph}/triage.py", f"{graph}/test_triage.py")
    with session.chdir(graph):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="support-triage-openai-agents-tutorial", python="3.11")
def support_triage_openai_agents_tutorial(session: nox.Session) -> None:
    """The "Support triage in the OpenAI Agents SDK" framework tutorial (#2040): the
    support-triage job on an agents.Agent under Runner.run, against donkey mock."""
    _install(session, "support-triage-openai-agents-tutorial")
    project = "examples/tutorials/support-triage/openai-agents"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_triage.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="nightly-batch-tutorial", python="3.11")
def nightly_batch_tutorial(session: nox.Session) -> None:
    """The "Nightly batch" tutorial's Path 1 (Local) project (#2037): records are enriched
    against `donkey mock`'s budget scenario. The loop paces each request, waits for the
    window to reset and finishes without a 429; its pytest covers both the first run and a
    rerun that resumes from the checkpoint."""
    _install(session, "nightly-batch-tutorial")
    project = "examples/tutorials/nightly-batch"
    session.run("mypy", f"{project}/enrich.py", f"{project}/test_nightly_batch.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_nightly_batch.py")


@nox.session(name="ship-agent-tutorial", python="3.11")
def ship_agent_tutorial(session: nox.Session) -> None:
    """The "From an existing agent to an Exchange asset" tutorial project (#2047): the
    agent answers through `donkey mock`, and `donkey scan`, `donkey scaffold` (run twice,
    the second changes nothing) and `donkey publish --dry-run` run for real on a scratch
    copy of it. The real `publish` and `verify` need a sandbox org and are not run here."""
    _install(session, "ship-agent-tutorial")
    project = "examples/tutorials/ship-agent"
    session.run("mypy", f"{project}/agent.py", f"{project}/test_ship.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_ship.py")
        # The committed project is what the walkthrough ends with: it scans clean and
        # its dry-run plan needs no network (the org id is a placeholder).
        session.run("donkey", "scan", ".")
        session.run(
            "donkey",
            "publish",
            "--dry-run",
            ".",
            env={"ANYPOINT_ORG_ID": "00000000-0000-4000-8000-000000000000"},
        )


@nox.session(name="support-triage-adk-tutorial", python="3.11")
def support_triage_adk_tutorial(session: nox.Session) -> None:
    """The "Support triage in Google ADK" framework tutorial (#2041): the support-triage
    job with an ADK LlmAgent on the shared Donkey, a governed tool and a refusal handler
    that masks and resends. Its pytest starts `donkey mock` itself; `donkey test` runs
    the conformance suite over the same build factory."""
    _install(session, "support-triage-adk-tutorial")
    project = "examples/tutorials/support-triage/adk"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_triage.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="support-triage-agent-framework-tutorial", python="3.11")
def support_triage_agent_framework_tutorial(session: nox.Session) -> None:
    """The "Support triage in Microsoft Agent Framework" tutorial (#2043): the same job as
    the LangGraph one, with an agent_framework.Agent. Every ticket is triaged against
    `donkey mock`'s pii_block scenario, the PII refusal is masked and resent, and the
    project passes `donkey test`."""
    _install(session, "support-triage-agent-framework-tutorial")
    project = "examples/tutorials/support-triage/agent-framework"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_triage.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="design-first-agent-tutorial", python="3.11")
def design_first_agent_tutorial(session: nox.Session) -> None:
    """The design-first tutorial (#2051): the A2A agent the A2D extension scaffolds, with
    its logic filled in, served by `donkey dev` behind the simulated ingress, called by a
    second agent through `donkey.a2a.send()`, and refused on cue. Plus `donkey scan` and a
    `donkey publish --dry-run` plan over the scaffold. All offline; publish, verify and
    expose against a gateway are not run here."""
    _install(session, "design-first-agent-tutorial")
    root = "examples/tutorials/design-first-agent"
    agent = f"{root}/order-support-agent-ddk"
    caller = f"{root}/second-agent"
    # Each project is checked from its own folder, as its modules import each other flat.
    for folder, files in (
        (agent, ("agent.py", "implementation.py")),
        (caller, ("concierge.py",)),
        (root, ("test_design_first_agent.py",)),
    ):
        with session.chdir(folder):
            # The test imports both projects' modules by name, as pytest does via sys.path.
            session.run(
                "mypy",
                *files,
                env={"MYPYPATH": "order-support-agent-ddk:second-agent"},
            )
    with session.chdir(root):
        session.run("python", "-m", "pytest", "-q", "test_design_first_agent.py")


@nox.session(name="support-triage-crewai-tutorial", python="3.11")
def support_triage_crewai_tutorial(session: nox.Session) -> None:
    """The support-triage tutorial in CrewAI (#2045): every ticket is triaged against
    `donkey mock`'s pii_block scenario, the PII refusal is caught at the boundary
    (CrewAI owns the transport, so no `donkey.on` handler fires), masked and resent, and
    the same project passes `donkey test` with its asserted conformance exemptions."""
    _install(session, "support-triage-crewai-tutorial")
    # crewai is installed here, so the project is typed against the real package
    # (typecheck-and-lint skips examples/tutorials, as it skips examples/crewai).
    project = "examples/tutorials/support-triage/crewai"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_triage.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="design-first-mcp-tutorial", python="3.11")
def design_first_mcp_tutorial(session: nox.Session) -> None:
    """The "From an A2D design to a governed MCP tool" tutorial (#2050): the Order Tools
    server project (a FastMCP server with `@Donkey.tool` functions) is tested in memory,
    scanned and planned for publication (dry run), then a LangGraph agent discovers its
    tool through a simulated gateway catalog and hands off when the call is refused
    (`ToolNotInProfile`, `PIIDetected`), with its model on `donkey mock`. All offline."""
    _install(session, "design-first-mcp-tutorial")
    # LangGraph and FastMCP (mcp 1.x, via the contract-langgraph group) are installed here,
    # so the project is typed against the real packages (typecheck-and-lint skips
    # examples/tutorials, as it does for support-triage).
    root = "examples/tutorials/design-first-mcp"
    server = f"{root}/order-tools-fastmcp-ddk"
    agent = f"{root}/agent"
    session.run(
        "mypy",
        f"{server}/implementation.py",
        f"{server}/server.py",
        f"{server}/test_server.py",
        f"{agent}/order_agent.py",
        f"{agent}/test_order_agent.py",
    )
    with session.chdir(server):
        session.run("python", "-m", "pytest", "-q", "test_server.py")
        session.run("donkey", "scan", ".")
    with session.chdir(agent):
        session.run("python", "-m", "pytest", "-q", "test_order_agent.py")
        session.run("donkey", "test", "--agent", "order_agent:build")


@nox.session(name="governed-ci-tutorial", python="3.11")
def governed_ci_tutorial(session: nox.Session) -> None:
    """The governed-CI tutorial's project (#2049): the PR-side commands run offline
    (`donkey test`, `donkey publish --dry-run --json`, a failing conformance case
    exits non-zero) and the workflow files a reader copies are parsed and checked.
    The merge-side `publish` and `verify` need the sandbox org and are not run."""
    _install(session, "governed-ci-tutorial")
    project = "examples/tutorials/governed-ci"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_pipeline.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_pipeline.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="a2a-callable-tutorial", python="3.11")
def a2a_callable_tutorial(session: nox.Session) -> None:
    """The "Make your agent callable by other agents" tutorial project (#2048): the
    support-triage agent served behind `donkey dev`'s simulated ingress, a second
    "router" agent calling it with `donkey.a2a.send()`, and the refusals the A2A docs
    show handled. All offline: no gateway, no credentials, no network beyond loopback."""
    _install(session, "a2a-callable-tutorial")
    project = "examples/tutorials/a2a-callable"
    files = [f"{project}/triage_agent.py", f"{project}/router.py", f"{project}/test_callable.py"]
    session.run("mypy", *files)
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_callable.py")


@nox.session(name="openai-agents-demo", python="3.11")
def openai_agents_demo(session: nox.Session) -> None:
    """The second deep adapter's Scenario A, then through conformance in both modes
    (#223, BG §1.8)."""
    _install(session, "openai-agents-demo")
    # No mypy step: agents.* is follow_imports = "skip", so typecheck-and-lint
    # already covers examples.openai_agents (unlike langgraph-demo, #721).
    _bounded(session, 120, "-m", "examples.openai_agents.main")
    for mode in ("in-process", "server"):
        session.run(
            "python",
            "-m",
            "pytest",
            "-q",
            "--donkey-conformance",
            "--donkey-agent=examples.openai_agents.main:build",
            f"--donkey-mode={mode}",
        )


@nox.session(name="adk-demo", python="3.11")
def adk_demo(session: nox.Session) -> None:
    """The third deep adapter's Scenario A, then through conformance in both modes
    (#1959, BG §1.8)."""
    _install(session, "adk-demo")
    # No mypy step: google.adk.* is follow_imports = "skip", so typecheck-and-lint
    # already covers examples.adk (unlike langgraph-demo, #721).
    _bounded(session, 120, "-m", "examples.adk.main")
    for mode in ("in-process", "server"):
        session.run(
            "python",
            "-m",
            "pytest",
            "-q",
            "--donkey-conformance",
            "--donkey-agent=examples.adk.main:build",
            f"--donkey-mode={mode}",
        )


@nox.session(name="strands-demo", python="3.11")
def strands_demo(session: nox.Session) -> None:
    """The fourth deep adapter's Scenario A, then through conformance in both modes
    (#1960, BG §1.8)."""
    _install(session, "strands-demo")
    # No mypy step: strands.* is follow_imports = "skip", so typecheck-and-lint
    # already covers examples.strands (unlike langgraph-demo, #721).
    _bounded(session, 120, "-m", "examples.strands.main")
    for mode in ("in-process", "server"):
        session.run(
            "python",
            "-m",
            "pytest",
            "-q",
            "--donkey-conformance",
            "--donkey-agent=examples.strands.main:build",
            f"--donkey-mode={mode}",
        )


@nox.session(name="support-triage-strands-tutorial", python="3.11")
def support_triage_strands_tutorial(session: nox.Session) -> None:
    """The "Support triage in Strands" framework tutorial (#2042): the support-triage job
    with a native strands.Agent, its PII refusal masked and resent by a handler, run against
    `donkey mock`, then through `donkey test`."""
    _install(session, "support-triage-strands-tutorial")
    # Its own session, so a Strands change never blocks the LangGraph tutorial's.
    project = "examples/tutorials/support-triage/strands"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_triage.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="agent-framework-demo", python="3.11")
def agent_framework_demo(session: nox.Session) -> None:
    """The fifth deep adapter's Scenario A, then through conformance in both modes
    (#2135, BG §1.8)."""
    _install(session, "agent-framework-demo")
    # No mypy step: agent_framework.* is follow_imports = "skip", so typecheck-and-lint
    # already covers examples.agent_framework (unlike langgraph-demo, #721).
    _bounded(session, 120, "-m", "examples.agent_framework.main")
    for mode in ("in-process", "server"):
        session.run(
            "python",
            "-m",
            "pytest",
            "-q",
            "--donkey-conformance",
            "--donkey-agent=examples.agent_framework.main:build",
            f"--donkey-mode={mode}",
        )


@nox.session(name="anthropic-demo", python="3.11")
def anthropic_demo(session: nox.Session) -> None:
    """The sixth deep adapter's Scenario A, then through conformance in both modes
    (#2136, BG §1.8). The constraints lock pins one anthropic major (2.x, the current
    one); the anthropic-stacks job covers both majors (#701)."""
    _install(session, "anthropic-demo")
    # No mypy step: the anthropic example is typed against the SDK, and
    # typecheck-and-lint already covers examples.anthropic (unlike langgraph-demo, #721).
    _bounded(session, 120, "-m", "examples.anthropic.main")
    for mode in ("in-process", "server"):
        session.run(
            "python",
            "-m",
            "pytest",
            "-q",
            "--donkey-conformance",
            "--donkey-agent=examples.anthropic.main:build",
            f"--donkey-mode={mode}",
        )


@nox.session(name="support-triage-anthropic-tutorial", python="3.11")
def support_triage_anthropic_tutorial(session: nox.Session) -> None:
    """The "Support triage in the Anthropic SDK" framework tutorial (#2044): the same
    job as the LangGraph one, with a native AsyncAnthropic client and a small tool-use
    loop. Its pytest runs every ticket against `donkey mock`'s pii_block scenario and
    the same project passes `donkey test`, all offline."""
    _install(session, "support-triage-anthropic-tutorial")
    # The anthropic SDK is installed here, so the project is typed against the real
    # package (typecheck-and-lint skips examples/tutorials).
    project = "examples/tutorials/support-triage/anthropic"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_triage.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="llamaindex-demo", python="3.11")
def llamaindex_demo(session: nox.Session) -> None:
    """The seventh deep adapter's Scenario A, then through conformance in both modes
    (#2137, BG §1.8)."""
    _install(session, "llamaindex-demo")
    # No mypy step: the llamaindex example is typed against the SDK, and
    # typecheck-and-lint already covers examples.llamaindex (unlike langgraph-demo, #721).
    _bounded(session, 120, "-m", "examples.llamaindex.main")
    for mode in ("in-process", "server"):
        session.run(
            "python",
            "-m",
            "pytest",
            "-q",
            "--donkey-conformance",
            "--donkey-agent=examples.llamaindex.main:build",
            f"--donkey-mode={mode}",
        )


@nox.session(name="support-triage-llamaindex-tutorial", python="3.11")
def support_triage_llamaindex_tutorial(session: nox.Session) -> None:
    """The "Support triage in LlamaIndex" framework tutorial (#2046): the support-triage job
    on a FunctionAgent over the governed OpenAILike. Its pytest starts `donkey mock` and
    asserts four drafted replies and one masked one, then the same `build` factory passes
    `donkey test`, all offline."""
    _install(session, "support-triage-llamaindex-tutorial")
    # typecheck-and-lint skips examples/tutorials, so the project is typed here.
    project = "examples/tutorials/support-triage/llamaindex"
    session.run("mypy", f"{project}/triage.py", f"{project}/test_triage.py")
    with session.chdir(project):
        session.run("python", "-m", "pytest", "-q", "test_triage.py")
        session.run("donkey", "test", "--agent", "triage:build")


@nox.session(name="docs-llms-drift", venv_backend="none")
def docs_llms_drift(session: nox.Session) -> None:
    """The website's unit tests pass and the committed llms artifacts are current (#205)."""
    session.chdir(_WEBSITE_DIR)
    session.run("npm", "test", external=True)
    session.run("node", "scripts/generate-llms.mjs", external=True)
    stale = session.run(
        "git", "status", "--porcelain", "public", silent=True, stderr=None, external=True
    )
    if stale is None:
        return  # --install-only
    if str(stale).strip():
        # A line starting with ::error:: is an annotation on the CI run.
        print(
            "::error::llms artifacts are out of date. "
            "Run 'npm run generate:llms' in website/ and commit the result."
        )
        print(stale, end="")
        session.run("git", "--no-pager", "diff", "--", "public", external=True)
        session.error("llms artifacts are out of date")
    session.log("llms artifacts are up to date.")


# The project-prefix base path the site deploys under (docs-site, #759).
_DOCS_BASE_PATH = "/donkey-development-kit"
# Unset for a command: only the docs-site build needs the GitHub token.
_NO_GITHUB_TOKEN: dict[str, str | None] = {"GITHUB_TOKEN": None}


@nox.session(name="docs-site", venv_backend="none")
def docs_site(session: nox.Session) -> None:
    """The docs site type-checks, lints, builds and has no dead internal link (#759).

    Runs ``npm ci`` first, as the job does, so it replaces ``website/node_modules``.
    The build's prebuild regenerates ``data/roadmap.json`` from the GitHub API
    (``GITHUB_TOKEN`` if set) and keeps the committed snapshot if it can't reach it.
    """
    session.chdir(_WEBSITE_DIR)
    session.run("npm", "ci", env=_NO_GITHUB_TOKEN, external=True)
    session.run("npm", "run", "typecheck", env=_NO_GITHUB_TOKEN, external=True)
    session.run("npm", "run", "lint", env=_NO_GITHUB_TOKEN, external=True)
    # The static export with the project-prefix base path, as preview:pages builds it.
    session.run("npm", "run", "build", env={"DOCS_BASE_PATH": _DOCS_BASE_PATH}, external=True)
    # Internal links and anchors in out/.
    session.run(
        "npm",
        "run",
        "check:links",
        env={"DOCS_BASE_PATH": _DOCS_BASE_PATH, **_NO_GITHUB_TOKEN},
        external=True,
    )


# The directory that pins the Renovate release whose validator checks the config.
# Outside .github/: zizmor audits every file under .github/, and the validator's
# node_modules carries other projects' workflow files.
_RENOVATE_VALIDATOR_DIR = _PYTHON_DIR.parent / "tools" / "renovate-validator"


@nox.session(name="renovate-config", venv_backend="none")
def renovate_config(session: nox.Session) -> None:
    """``.github/renovate.json5`` is a valid Renovate config (#1903, ADR 0027).

    Installs the Renovate release pinned in ``tools/renovate-validator``
    from its lockfile (``npm ci --ignore-scripts``: integrity-checked, and no
    install script runs), then runs ``renovate-config-validator --strict
    --no-global`` over the config. The validator checks the shape of the file,
    not what it means: tests/unit/test_renovate_config.py asserts the policy.
    ``--ignore-scripts`` skips RE2's native build, so the validator warns that
    it falls back to JavaScript regular expressions; the result is the same.
    """
    session.chdir(_RENOVATE_VALIDATOR_DIR)
    session.run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", external=True)
    session.run(
        "npx",
        "--no-install",
        "renovate-config-validator",
        "--strict",
        "--no-global",
        "../../.github/renovate.json5",
        external=True,
    )


@nox.session(name="pip-audit", python="3.12")
@nox.parametrize("target", list(AUDIT_SPECS), ids=list(AUDIT_SPECS))
def pip_audit(session: nox.Session, target: str) -> None:
    """No known vulnerability in a fresh resolve of the base install or ``[all]`` (#757).

    Fresh, not locked: the question is what ``pip install donkey-kit`` pulls in
    today. pip only resolves (``--dry-run --report``), so nothing is installed,
    and the pinned set minus donkey-kit itself is audited with ``--no-deps``.
    CI passes ``-- <file>``: the session writes the pin list there, and the
    job's pypa/gh-action-pip-audit step audits it. Without a path the session
    audits the list itself, with the pip-audit range that action installs.
    """
    _install(session, "pip-audit")
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "resolve.json"
        _bounded(
            session,
            300,
            *("-m", "pip", "install", "--dry-run", "--ignore-installed", "--quiet"),
            *("--report", str(report), AUDIT_SPECS[target]),
        )
        if not report.is_file():
            return  # --install-only
        resolved = json.loads(report.read_text(encoding="utf-8"))["install"]
        pins = "".join(
            f"{dist['metadata']['name']}=={dist['metadata']['version']}\n"
            for dist in resolved
            if dist["metadata"]["name"] != "donkey-kit"
        )
        print(pins, end="")
        requirements = Path(session.posargs[0]) if session.posargs else Path(tmp) / "pins.txt"
        requirements.write_text(pins, encoding="utf-8")
        if session.posargs:
            return  # CI: the pip-audit action audits the list
        session.install("pip-audit~=2.0,>=2.5.6")
        session.run("pip-audit", "--requirement", str(requirements), "--no-deps")


@nox.session(name="dependency-review", venv_backend="none")
def dependency_review(session: nox.Session) -> None:
    """GitHub-only: a PR's new dependencies, for known vulnerabilities and licences (#757).

    The job runs actions/dependency-review-action on the dependency graph diff
    GitHub keeps between a PR's base and head. It has no checkout, so it calls
    no session, and there is nothing to run locally. The session exists so
    every ci.yml job has one; ``nox`` lists it and skips it.
    """
    session.skip("GitHub-only: dependency-review reads the PR's dependency graph diff on GitHub")


@nox.session(name="workflow-lint", venv_backend="none")
def workflow_lint(session: nox.Session) -> None:
    """actionlint over .github/, and zizmor over .github/ and the action (#757, #219).

    Runs the tools on PATH: in CI, the copies the job fetched and verified by
    sha256; locally, install the ``ACTIONLINT_VERSION`` and ``ZIZMOR_VERSION``
    the workflow-lint job pins. zizmor's online audits read ``GH_TOKEN`` if set;
    actionlint (and the shellcheck it runs) never gets it.
    """
    session.chdir(_PYTHON_DIR.parent)
    session.run("actionlint", "-color", env={"GH_TOKEN": None}, external=True)
    session.run("zizmor", "--format=github", ".github/", "action/", external=True)


@nox.session(name="action-self-test-scope", venv_backend="none")
def action_self_test_scope(session: nox.Session) -> None:
    """Runner-only: whether a PR touches what the action self-test covers (#1930).

    The job reads the PR's merge commit (``HEAD^1`` against ``HEAD``) and sets the
    output that gates ``action-self-test``, so that a PR that leaves the action
    alone never requests a macOS or Windows runner. There is no PR locally. The
    session exists so every ci.yml job has one; ``nox`` lists it and skips it.
    """
    session.skip("Runner-only: action-self-test-scope reads the PR's merge commit")


@nox.session(name="action-self-test", venv_backend="none")
def action_self_test(session: nox.Session) -> None:
    """Runner-only: the scan-and-publish action, dry-run against its fixture (#219, #1442).

    The job runs the composite action from the checkout (``uses: ./action``) on
    Linux, macOS and Windows, which only a GitHub runner can do, so it calls no
    session. Locally, ``test-3.11`` runs tests/unit/test_action.py over
    ``action/run.py``. The session exists so every ci.yml job has one; ``nox``
    lists it and skips it.
    """
    session.skip("Runner-only: action-self-test runs the composite action with `uses: ./action`")
