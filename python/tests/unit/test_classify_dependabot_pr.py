"""A Dependabot security PR merges itself only when it is a safe lock bump (#2083, ADR 0040).

``scripts/classify_dependabot_pr.py`` is the whole decision: the workflow only
fetches the PR, the changed files and the two lock files, and arms auto-merge when
the script exits 0. These checks hold each refusal the ADR lists, with small
hand-built locks, and the exit codes the workflow branches on.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PYTHON_ROOT / "scripts"))
import classify_dependabot_pr as cdp  # noqa: E402

_LOCK = "website/package-lock.json"
_ONLY_THE_LOCK = f"modified\t{_LOCK}\n"
_DIGEST = "sha512-" + "A" * 86 + "=="


def _entry(name: str, version: str, **extra: Any) -> dict[str, Any]:
    leaf = name.rsplit("/", 1)[-1]
    return {
        "version": version,
        "resolved": f"https://registry.npmjs.org/{name}/-/{leaf}-{version}.tgz",
        "integrity": _DIGEST,
        "license": "MIT",
        **extra,
    }


def _packages(**versions: str) -> dict[str, Any]:
    packages: dict[str, Any] = {"": {"name": "website", "dependencies": {"next": "^16.4.6"}}}
    for name, version in versions.items():
        real = name.replace("__", "/").replace("_at_", "@")
        packages[f"node_modules/{real}"] = _entry(real, version)
    return packages


def _lock(packages: dict[str, Any]) -> str:
    return json.dumps({"name": "website", "lockfileVersion": 3, "packages": packages})


def _pull(**overrides: Any) -> dict[str, Any]:
    pull: dict[str, Any] = {
        "user": {"login": "dependabot[bot]", "type": "Bot"},
        "state": "open",
        "draft": False,
        "base": {"ref": "develop", "repo": {"full_name": "org/repo"}},
        "head": {
            "ref": "dependabot/npm_and_yarn/website/dompurify-3.5.1",
            "repo": {"full_name": "org/repo"},
        },
    }
    pull.update(overrides)
    return pull


def _verdict(
    base: dict[str, Any],
    head: dict[str, Any],
    *,
    pull: dict[str, Any] | None = None,
    files: str = _ONLY_THE_LOCK,
) -> cdp.Verdict:
    return cdp.classify(pull or _pull(), files, _lock(base), _lock(head))


def _refused(verdict: cdp.Verdict, *fragments: str) -> None:
    assert not verdict.eligible
    assert verdict.bumps == []
    text = "\n".join(verdict.reasons)
    for fragment in fragments:
        assert fragment in text, text


# --- what it approves ---------------------------------------------------------


def test_a_stable_minor_bump_of_a_transitive_package_is_eligible() -> None:
    # PR #2081: dompurify 3.4.17 -> 3.5.1, lock only.
    verdict = _verdict(_packages(dompurify="3.4.17"), _packages(dompurify="3.5.1"))
    assert verdict.eligible
    assert verdict.bumps == ["dompurify 3.4.17 -> 3.5.1 (minor)"]
    assert verdict.reasons == []


def test_a_patch_bump_is_eligible_even_below_one_point_zero() -> None:
    verdict = _verdict(_packages(sharp="0.35.4"), _packages(sharp="0.35.5"))
    assert verdict.eligible
    assert verdict.bumps == ["sharp 0.35.4 -> 0.35.5 (patch)"]


def test_scoped_and_nested_packages_are_named_and_checked() -> None:
    base, head = _packages(), _packages()
    for packages, version in ((base, "1.2.3"), (head, "1.2.4")):
        packages["node_modules/@scope/pkg"] = _entry("@scope/pkg", version)
        packages["node_modules/a/node_modules/b"] = _entry("b", version)
    verdict = _verdict(base, head)
    assert verdict.eligible
    assert verdict.bumps == ["@scope/pkg 1.2.3 -> 1.2.4 (patch)", "b 1.2.3 -> 1.2.4 (patch)"]


# --- what it refuses in the lock ----------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ("3.4.17", "4.0.0", "not a patch or stable minor bump"),
        ("0.35.4", "0.36.0", "not a patch or stable minor bump"),  # a 0.x minor may break
        ("0.0.4", "0.0.5", "not a patch or stable minor bump"),
        ("3.5.1", "3.4.17", "not a patch or stable minor bump"),  # a downgrade
        ("3.4.17", "3.5.0-rc.1", "not a patch or stable minor bump"),
        ("2026.11.20", "2026.12.1", "not a patch or stable minor bump"),  # a calendar version
    ],
)
def test_only_a_patch_or_a_stable_minor_may_merge(old: str, new: str, why: str) -> None:
    _refused(_verdict(_packages(pkg=old), _packages(pkg=new)), why)


def test_one_unsafe_bump_holds_the_whole_pr() -> None:
    base = _packages(dompurify="3.4.17", next="16.4.5")
    head = _packages(dompurify="3.5.1", next="17.0.0")
    _refused(_verdict(base, head), "next: 16.4.5 -> 17.0.0")


def test_a_package_added_or_removed_is_refused() -> None:
    _refused(_verdict(_packages(a="1.0.0"), _packages(a="1.0.1", b="1.0.0")), "packages added: ")
    _refused(_verdict(_packages(a="1.0.0", b="1.0.0"), _packages(a="1.0.1")), "packages removed: ")


def test_a_changed_root_entry_is_refused() -> None:
    head = _packages(a="1.0.1")
    head[""]["dependencies"] = {"next": "^17.0.0"}
    _refused(_verdict(_packages(a="1.0.0"), head), "the root entry changed")


def test_a_bump_that_changes_anything_but_version_and_digest_is_refused() -> None:
    base, head = _packages(a="1.0.0"), _packages(a="1.0.1")
    head["node_modules/a"]["dependencies"] = {"evil": "^1.0.0"}
    _refused(_verdict(base, head), "a: changes dependencies, not only version and digest")
    head = _packages(a="1.0.1")
    head["node_modules/a"]["license"] = "GPL-3.0"
    _refused(_verdict(base, head), "a: changes license")


def test_a_digest_or_tarball_that_moves_without_a_version_is_refused() -> None:
    base, head = _packages(a="1.0.0"), _packages(a="1.0.0")
    head["node_modules/a"]["integrity"] = "sha512-" + "B" * 86 + "=="
    _refused(_verdict(base, head), "a: resolved or integrity changed without a version change")


@pytest.mark.parametrize(
    "resolved",
    [
        "https://evil.example/a/-/a-1.0.1.tgz",
        "http://registry.npmjs.org/a/-/a-1.0.1.tgz",
        "https://registry.npmjs.org.evil.example/a/-/a-1.0.1.tgz",
        "git+https://github.com/x/a.git#1.0.1",
        "https://registry.npmjs.org/a/-/a-1.0.0.tgz",  # the old tarball
        "https://registry.npmjs.org/other/-/other-1.0.1.tgz",
    ],
)
def test_the_tarball_must_be_the_registry_one_for_the_new_version(resolved: str) -> None:
    base, head = _packages(a="1.0.0"), _packages(a="1.0.1")
    head["node_modules/a"]["resolved"] = resolved
    _refused(_verdict(base, head), "a: resolved is not the registry tarball for 1.0.1")


@pytest.mark.parametrize("integrity", ["sha1-abc", "", None])
def test_the_digest_must_be_sha512(integrity: str | None) -> None:
    base, head = _packages(a="1.0.0"), _packages(a="1.0.1")
    if integrity is None:
        del head["node_modules/a"]["integrity"]
    else:
        head["node_modules/a"]["integrity"] = integrity
    _refused(_verdict(base, head), "a: integrity is not a sha512 digest")


def test_a_lock_that_changes_nothing_is_not_eligible() -> None:
    _refused(_verdict(_packages(a="1.0.0"), _packages(a="1.0.0")), "no package moved")


@pytest.mark.parametrize("text", ["not json", "[]", '{"packages": []}', '{"packages": {"x": 1}}'])
def test_a_lock_that_does_not_parse_is_not_approved(text: str) -> None:
    good = _lock(_packages(a="1.0.0"))
    verdict = cdp.classify(_pull(), _ONLY_THE_LOCK, good, text)
    _refused(verdict, "head lock")
    verdict = cdp.classify(_pull(), _ONLY_THE_LOCK, text, good)
    _refused(verdict, "base lock")


# --- what it refuses in the files ---------------------------------------------


@pytest.mark.parametrize(
    "files",
    [
        "",
        f"modified\t{_LOCK}\nmodified\twebsite/package.json\n",
        f"modified\t{_LOCK}\nmodified\t.github/workflows/ci.yml\n",
        "modified\twebsite/package.json\n",
        f"added\t{_LOCK}\n",
        f"renamed\t{_LOCK}\n",
        f"removed\t{_LOCK}\n",
        "modified\ttools/renovate-validator/package-lock.json\n",
        "modified\tpython/constraints/base-only-py3.11.txt\n",
    ],
)
def test_the_lock_must_be_the_only_file_and_edited_in_place(files: str) -> None:
    base, head = _packages(a="1.0.0"), _packages(a="1.0.1")
    _refused(_verdict(base, head, files=files), "changes more than an edit of " + _LOCK)


def test_a_file_list_that_does_not_parse_is_not_approved() -> None:
    base, head = _packages(a="1.0.0"), _packages(a="1.0.1")
    _refused(_verdict(base, head, files="website/package-lock.json\n"), "does not parse")


# --- what it refuses in the PR ------------------------------------------------


@pytest.mark.parametrize(
    ("override", "why"),
    [
        ({"user": {"login": "tommasobolis", "type": "User"}}, "not opened by dependabot[bot]"),
        ({"user": {"login": "dependabot[bot]", "type": "User"}}, "not opened by dependabot[bot]"),
        ({"user": {"login": "renovate[bot]", "type": "Bot"}}, "not opened by dependabot[bot]"),
        ({"state": "closed"}, "not an open, ready PR"),
        ({"draft": True}, "not an open, ready PR"),
        ({"base": {"ref": "main", "repo": {"full_name": "org/repo"}}}, "not 'develop'"),
        (
            {"head": {"ref": "dependabot/npm_and_yarn/website/x", "repo": {"full_name": "f/repo"}}},
            "head branch is not in this repository",
        ),
        ({"head": {"ref": "dependabot/pip/python/x", "repo": {"full_name": "org/repo"}}}, "not a"),
        ({"head": {"ref": "feature/x", "repo": {"full_name": "org/repo"}}}, "not a Dependabot"),
        ({"head": {"ref": "dependabot/npm_and_yarn/website/x", "repo": None}}, "not in this repo"),
    ],
)
def test_only_an_open_dependabot_branch_of_this_repo_into_develop_qualifies(
    override: dict[str, Any], why: str
) -> None:
    pull = _pull()
    pull.update(copy.deepcopy(override))
    _refused(_verdict(_packages(a="1.0.0"), _packages(a="1.0.1"), pull=pull), why)


def test_every_reason_is_reported_not_just_the_first() -> None:
    pull = _pull(user={"login": "x", "type": "User"})
    verdict = _verdict(
        _packages(a="1.0.0"), _packages(a="2.0.0"), pull=pull, files="modified\tother\n"
    )
    assert len(verdict.reasons) == 3


# --- the command line the workflow runs ---------------------------------------


def _write(tmp_path: Path, *, pull: dict[str, Any], files: str, base: str, head: str) -> list[str]:
    paths = {
        "pull": (tmp_path / "pull.json", json.dumps(pull)),
        "files": (tmp_path / "files.tsv", files),
        "base-lock": (tmp_path / "base.json", base),
        "head-lock": (tmp_path / "head.json", head),
    }
    argv: list[str] = []
    for flag, (path, text) in paths.items():
        path.write_text(text, encoding="utf-8")
        argv += [f"--{flag}", str(path)]
    return argv


def test_exit_0_when_eligible_and_the_bumps_are_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _write(
        tmp_path,
        pull=_pull(),
        files=_ONLY_THE_LOCK,
        base=_lock(_packages(dompurify="3.4.17")),
        head=_lock(_packages(dompurify="3.5.1")),
    )
    assert cdp.main(argv) == 0
    assert "eligible: dompurify 3.4.17 -> 3.5.1 (minor)" in capsys.readouterr().out


def test_exit_1_when_not_eligible_with_every_reason_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _write(
        tmp_path,
        pull=_pull(),
        files=_ONLY_THE_LOCK,
        base=_lock(_packages(dompurify="3.4.17")),
        head=_lock(_packages(dompurify="4.0.0")),
    )
    assert cdp.main(argv) == 1
    out = capsys.readouterr().out
    assert out.startswith("not eligible:")
    assert "dompurify: 3.4.17 -> 4.0.0" in out


def test_exit_2_when_an_input_cannot_be_read(tmp_path: Path) -> None:
    argv = _write(
        tmp_path, pull=_pull(), files=_ONLY_THE_LOCK, base=_lock(_packages()), head=_lock({})
    )
    (tmp_path / "head.json").unlink()
    assert cdp.main(argv) == 2


def test_exit_2_when_the_pull_request_json_is_not_an_object(tmp_path: Path) -> None:
    argv = _write(tmp_path, pull=_pull(), files="", base="{}", head="{}")
    (tmp_path / "pull.json").write_text("[]", encoding="utf-8")
    assert cdp.main(argv) == 2
