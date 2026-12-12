"""The Renovate config carries the dependency policy (#1903, ADR 0027).

The ``renovate-config`` job in ci.yml runs Renovate's own validator, which
checks the *shape* of ``.github/renovate.json5``: an unknown key or a wrong type
fails. It cannot tell that a wait was written as ``0 days``, that a major got
``automerge: true`` or that ``python/`` slipped out of the ignore list, and a bot
that silently merges too much, or silently stops, is the failure ADR 0027 rule 7
guards against. These checks read the file and hold it to the policy:

* a patch waits 7 days, a minor 14 and a major 30, and only a major never merges;
* an action that runs with a credential never merges itself either (#1980,
  ADR 0036), and every action a workflow hands a secret or an OIDC token is
  on that list;
* a security fix skips the wait and says nothing about merging, so it merges
  or not by its update type;
* Renovate runs only the Actions and npm managers and never reaches ``python/``;
* a merge is a squash into ``develop`` through GitHub's native auto-merge;
* the two upgrades the site cannot take stay blocked (#1088);
* the Dependabot file keeps routing security updates to ``develop``.

The file is JSON5 but kept to the JSON subset plus full-line ``//`` comments, so
the standard library reads it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO = Path(__file__).resolve().parents[3]
_GITHUB = _REPO / ".github"
_CONFIG = _GITHUB / "renovate.json5"

pytestmark = pytest.mark.skipif(not _CONFIG.is_file(), reason="not a repo checkout (no .github/)")

_DAYS = re.compile(r"^(?P<n>\d+) days?$")


def _config() -> dict[str, Any]:
    text = "\n".join(
        line
        for line in _CONFIG.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("//")
    )
    text = re.sub(r",(\s*[}\]])", r"\1", text)  # JSON5 allows a trailing comma
    data = json.loads(text)
    assert isinstance(data, dict)
    return data


def _rules() -> list[dict[str, Any]]:
    return list(_config()["packageRules"])


def _days(value: str) -> int:
    match = _DAYS.match(value)
    assert match, f"{value!r} is not 'N days'"
    return int(match["n"])


def _rule_for(update_type: str, *, manager: str | None = None) -> dict[str, Any]:
    """The merged settings every rule that matches ``update_type`` gives it, in order."""
    merged: dict[str, Any] = {}
    for rule in _rules():
        if update_type not in rule.get("matchUpdateTypes", [update_type]):
            continue
        if manager is not None and manager not in rule.get("matchManagers", [manager]):
            continue
        if "matchPackageNames" in rule:
            continue
        merged.update(rule)
    return merged


def test_the_waits_are_7_14_and_30_days_by_update_type() -> None:
    assert _days(_rule_for("patch")["minimumReleaseAge"]) == 7
    assert _days(_rule_for("digest")["minimumReleaseAge"]) == 7
    assert _days(_rule_for("minor")["minimumReleaseAge"]) == 14
    assert _days(_rule_for("major")["minimumReleaseAge"]) == 30


@pytest.mark.parametrize("update_type", ["patch", "minor", "digest"])
def test_a_bot_merges_patch_minor_and_digest(update_type: str) -> None:
    assert _rule_for(update_type)["automerge"] is True


def test_a_bot_never_merges_a_major() -> None:
    assert _rule_for("major")["automerge"] is False
    # No rule that can match a major turns merging back on.
    for rule in _rules():
        if "major" in rule.get("matchUpdateTypes", ["major"]):
            assert rule.get("automerge") is not True, rule


def test_no_wait_is_zero_and_none_is_missing() -> None:
    for rule in _rules():
        if "minimumReleaseAge" in rule:
            assert _days(rule["minimumReleaseAge"]) > 0, rule
    assert "automerge" not in _config(), "a global automerge would merge a major"


def test_a_security_fix_skips_the_wait_and_the_schedule_and_says_nothing_of_merging() -> None:
    alerts = _config()["vulnerabilityAlerts"]
    assert alerts["minimumReleaseAge"] == "1 minute"
    assert alerts["minimumReleaseAgeBehaviour"] == "timestamp-optional"
    assert alerts["schedule"] == []
    assert alerts["groupName"] is None
    # Merging follows the update type: a security major is reviewed (rule 3).
    assert "automerge" not in alerts
    assert _config()["osvVulnerabilityAlerts"] is True


def test_renovate_runs_only_actions_and_npm_and_never_reaches_python() -> None:
    config = _config()
    assert config["enabledManagers"] == ["github-actions", "npm"]
    assert "python/**" in config["ignorePaths"]
    for rule in _rules():
        assert "pip_requirements" not in rule.get("matchManagers", []), rule


def test_a_merge_is_a_squash_into_develop_through_native_auto_merge() -> None:
    config = _config()
    assert config["baseBranchPatterns"] == ["develop"]
    assert config["automergeStrategy"] == "squash"
    assert config["automergeType"] == "pr"
    assert config["platformAutomerge"] is True
    # develop's ruleset does not require up-to-date branches (docs/ci.md).
    assert config["rebaseWhen"] == "behind-base-branch"
    # A PR that has not aged is not created, rather than created pending.
    assert config["internalChecksFilter"] == "strict"
    assert "dependencies" in config["labels"]


def test_the_commit_prefixes_follow_the_dependency_commit_convention() -> None:
    prefixes = {
        manager: rule["commitMessagePrefix"]
        for rule in _rules()
        for manager in rule.get("matchManagers", [])
        if "commitMessagePrefix" in rule
    }
    assert prefixes == {"github-actions": "ci(deps):", "npm": "chore(deps):"}
    assert _config()["semanticCommits"] == "disabled"


def test_actions_are_pinned_to_a_sha_with_a_semver_comment() -> None:
    # tests/unit/test_workflow_supply_chain.py asks for `# vX.Y.Z`; this preset
    # is what keeps Renovate writing it.
    assert "helpers:pinGitHubActionDigestsToSemver" in _config()["extends"]


def test_the_two_upgrades_the_site_cannot_take_stay_blocked() -> None:
    by_name = {name: rule for rule in _rules() for name in rule.get("matchPackageNames", [])}
    assert by_name["@types/node"]["matchUpdateTypes"] == ["major"]
    assert by_name["@types/node"]["enabled"] is False
    assert by_name["typescript"]["allowedVersions"] == "<7"


def test_the_katex_pin_is_held_for_a_maintainer_but_patches_still_flow() -> None:
    # website/package.json pins katex through `overrides` (#1094). A minor or a
    # major is a maintainer's call; a patch is not blocked.
    rules = [r for r in _rules() if "katex" in r.get("matchPackageNames", [])]
    assert len(rules) == 1
    assert rules[0]["enabled"] is False
    assert set(rules[0]["matchUpdateTypes"]) == {"minor", "major"}


def test_the_ci_python_and_node_versions_are_not_dependencies() -> None:
    # Renovate reads setup-python's `python-version` and setup-node's
    # `node-version` as dependencies. Left on, a "minor" bump of the CI matrix
    # (3.11 to 3.15, node 24 to 26) would merge itself: those versions are the
    # support policy, so a maintainer moves them.
    rules = [r for r in _rules() if "uses-with" in r.get("matchDepTypes", [])]
    assert len(rules) == 1
    assert rules[0]["matchManagers"] == ["github-actions"]
    assert rules[0]["matchPackageNames"] == ["actions/node-versions", "actions/python-versions"]
    assert rules[0]["enabled"] is False
    assert "matchUpdateTypes" not in rules[0], "disable every update type, majors included"


def test_non_major_updates_are_grouped_and_a_major_is_its_own_pr() -> None:
    for manager, group in (("github-actions", "github-actions"), ("npm", "website-npm")):
        grouped = [r for r in _rules() if r.get("groupName") == group]
        assert len(grouped) == 1, group
        assert grouped[0]["matchManagers"] == [manager]
        assert "major" not in grouped[0]["matchUpdateTypes"]
    majors_grouped = [
        r for r in _rules() if "major" in r.get("matchUpdateTypes", []) and r.get("groupName")
    ]
    assert not majors_grouped


def test_the_validator_pin_is_exact_and_locked() -> None:
    validator = _REPO / "tools" / "renovate-validator"
    package = json.loads((validator / "package.json").read_text("utf-8"))
    version = package["devDependencies"]["renovate"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), "pin an exact Renovate release"
    lock = json.loads((validator / "package-lock.json").read_text("utf-8"))
    assert lock["packages"]["node_modules/renovate"]["version"] == version
    hosts = {
        entry["resolved"].split("/")[2]
        for key, entry in lock["packages"].items()
        if key and "resolved" in entry
    }
    assert hosts == {"registry.npmjs.org"}
    assert all("integrity" in e for k, e in lock["packages"].items() if k and "resolved" in e)


def test_dependabot_only_routes_security_updates_to_develop() -> None:
    # Version updates moved to Renovate; the file stays so that a Dependabot
    # security update, which is a repository setting and not a file, targets
    # develop and not the default branch.
    config = yaml.safe_load((_GITHUB / "dependabot.yml").read_text(encoding="utf-8"))
    updates = {
        (u["package-ecosystem"], u.get("directory") or tuple(u["directories"])): u
        for u in config["updates"]
    }
    assert set(updates) == {
        ("github-actions", ("/", "/action")),
        ("npm", "/website"),
        ("pip", "/python"),
    }
    for key, update in updates.items():
        assert update["target-branch"] == "develop", key
        assert update["open-pull-requests-limit"] == 0, f"{key}: Renovate owns version updates"
        assert "groups" not in update, key
        # zizmor's dependabot-cooldown audit needs a cooldown on every ecosystem,
        # even with the version updates off. It is the 7-day wait all the same.
        assert update["cooldown"] == {"default-days": 7}, key


def test_the_repository_sets_no_npm_cooldown_so_a_security_fix_is_not_held() -> None:
    # ADR 0028: a repository .npmrc with min-release-age makes Renovate drop its
    # --before flag (losing the vulnerabilityAlerts exemption) and makes npm
    # refuse a security fix younger than the cooldown. The wait lives in
    # renovate.json5; a contributor applies --min-release-age per command.
    assert not (_REPO / "website" / ".npmrc").exists()


#: The actions a bot may not merge an update of (#1980): each runs in a job
#: that holds a credential (a secret, an environment, an OIDC token), or builds what such a job
#: publishes. Keep equal to the github-actions-privileged rule in renovate.json5.
PRIVILEGED_ACTIONS = frozenset(
    {
        "actions/create-github-app-token",
        "anthropics/claude-code-action",
        "pypa/gh-action-pypi-publish",
        "actions/download-artifact",
        "actions/configure-pages",
        "actions/upload-pages-artifact",
        "actions/deploy-pages",
        "actions/checkout",
        "actions/setup-python",
        "actions/cache",
        "actions/upload-artifact",
    }
)


def _action(step: dict[str, Any]) -> str | None:
    uses = step.get("uses")
    if not isinstance(uses, str) or uses.startswith("./"):
        return None
    return "/".join(uses.split("@", 1)[0].split("/")[:2])


def _holds_credential(job: dict[str, Any]) -> bool:
    """A job that mints an OIDC token, runs in an environment, or reads a secret.

    ``secrets.GITHUB_TOKEN`` is the job's own scoped token, not a credential a
    compromised action could reuse elsewhere, so it does not count (#2260)."""
    if (job.get("permissions") or {}).get("id-token") == "write" or job.get("environment"):
        return True
    return bool(re.search(r"secrets\.(?!GITHUB_TOKEN\b)\w+", str(job)))


def _credentialed_actions() -> set[str]:
    """Every action that runs in a job holding a credential (ADR 0036 decision 1).

    The job's secrets sit in the runner process for every step after they are
    read, so an action that is not itself handed one is still exposed to it."""
    found: set[str] = set()
    for path in sorted((_GITHUB / "workflows").glob("*.yml")):
        jobs = yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs", {})
        for job in jobs.values():
            if not _holds_credential(job):
                continue
            for step in job.get("steps", []):
                action = _action(step)
                if action is not None:
                    found.add(action)
    return found


def _privileged_rule() -> dict[str, Any]:
    rules = [r for r in _rules() if r.get("groupName") == "github-actions-privileged"]
    assert len(rules) == 1
    return rules[0]


def test_a_bot_never_merges_an_action_that_runs_with_a_credential() -> None:
    rule = _privileged_rule()
    assert rule["matchManagers"] == ["github-actions"]
    assert set(rule["matchPackageNames"]) == PRIVILEGED_ACTIONS
    assert rule["automerge"] is False
    # Renovate applies rules in order, a later one winning: none after it may
    # turn merging back on for these packages.
    later = _rules()[_rules().index(rule) + 1 :]
    for other in later:
        names = set(other.get("matchPackageNames", PRIVILEGED_ACTIONS))
        if names & PRIVILEGED_ACTIONS and other.get("matchManagers", ["github-actions"]) == [
            "github-actions"
        ]:
            assert other.get("automerge") is not True, other


def test_the_privileged_group_covers_every_action_handed_a_credential() -> None:
    # A new step that passes a secret to an action, or a new action in a job
    # that mints an OIDC token, must be added to the held group too.
    missing = _credentialed_actions() - PRIVILEGED_ACTIONS
    assert not missing, f"add to github-actions-privileged in renovate.json5: {sorted(missing)}"


def test_the_privileged_group_is_not_the_major_rule() -> None:
    # A major stays its own PR (and never merges itself); the group holds the rest.
    assert "major" not in _privileged_rule()["matchUpdateTypes"]
