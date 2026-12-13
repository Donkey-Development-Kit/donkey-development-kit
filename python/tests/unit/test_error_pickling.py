"""Every ``DonkeyError`` and ``Approval`` survives pickle, ``copy`` and ``dataclasses.asdict``.

A typed refusal that cannot cross a process boundary (a worker pool, a queue, a
``multiprocessing`` result) is lost to the caller, and ``BaseException``'s default
rebuild breaks on a constructor with required keyword-only arguments (#2269).
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import pickle
from typing import Any

import pytest

import donkey_kit.core.approvals  # noqa: F401  (loads the approval errors)
from donkey_kit.core import errors, step_up
from donkey_kit.core.approval_types import Approval, ApprovalRequired


def _approval() -> Approval:
    return Approval(
        id="ap-1",
        tool="delete_user",
        arguments={"user": "u1", "options": {"hard": True, "tags": ["a", "b"]}},
        risk="high",
        correlation_id="run-1",
        requested_at=1.0,
        expires_at=2.0,
    )


def _challenge() -> step_up.GatewayAuthChallenge:
    fields = {f.name: "x" for f in dataclasses.fields(step_up.GatewayAuthChallenge)}
    return step_up.GatewayAuthChallenge(**fields)


# A value for each required constructor argument; a new one fails the test until added.
_REQUIRED: dict[str, Any] = {
    "fraction_used": 0.9,
    "reserve": 0.1,
    "requested_model": "gpt-a",
    "served_model": "gpt-b",
    "approval": _approval(),
    "challenge": _challenge(),
    "task_id": "t1",
    "context_id": "c1",
}


def _all_errors(base: type[errors.DonkeyError]) -> list[type[errors.DonkeyError]]:
    found: list[type[errors.DonkeyError]] = []
    for sub in base.__subclasses__():
        found.append(sub)
        found.extend(_all_errors(sub))
    return list(dict.fromkeys(found))


def _build(cls: type[errors.DonkeyError]) -> errors.DonkeyError:
    params = inspect.signature(cls.__init__).parameters
    required = {
        name: _REQUIRED[name]
        for name, p in params.items()
        if name not in ("self", "message")
        and p.default is p.empty
        and p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL)
    }
    ids: dict[str, Any] = {}
    if any(p.kind is p.VAR_KEYWORD for p in params.values()):
        ids = {"correlation_id": "run-1", "request_id": "req-1"}
    return cls("something happened", **ids, **required)


_CLASSES = [errors.DonkeyError, *_all_errors(errors.DonkeyError)]


@pytest.mark.parametrize("cls", _CLASSES, ids=lambda c: c.__name__)
@pytest.mark.parametrize("how", ["pickle", "deepcopy", "copy"])
def test_every_error_round_trips(cls: type[errors.DonkeyError], how: str) -> None:
    original = _build(cls)
    clone = {
        "pickle": lambda e: pickle.loads(pickle.dumps(e)),
        "deepcopy": copy.deepcopy,
        "copy": copy.copy,
    }[how](original)
    assert type(clone) is cls
    assert str(clone) == str(original)
    assert clone.correlation_id == original.correlation_id
    assert clone.request_id == original.request_id
    assert clone.remediation == original.remediation
    assert {k: v for k, v in clone.__dict__.items() if k != "approval"} == {
        k: v for k, v in original.__dict__.items() if k != "approval"
    }


def test_the_discovery_finds_the_known_hard_cases() -> None:
    names = {c.__name__ for c in _CLASSES}
    assert {"BudgetReserveReached", "ModelSubstituted", "ApprovalRequired"} <= names
    assert "GatewayAuthRequired" in names


def test_an_approval_round_trips_through_pickle_and_deepcopy() -> None:
    approval = _approval()
    assert pickle.loads(pickle.dumps(approval)) == approval
    assert copy.deepcopy(approval) == approval
    assert copy.copy(approval) == approval


def test_a_copied_approval_keeps_the_live_native_pause() -> None:
    native = object()
    approval = dataclasses.replace(_approval(), native=native)
    assert copy.deepcopy(approval).native is native
    assert pickle.loads(pickle.dumps(approval)).native is None  # not picklable in general


def test_dataclasses_asdict_works_on_an_approval() -> None:
    data = dataclasses.asdict(_approval())
    assert data["tool"] == "delete_user"
    assert data["arguments"] == {"user": "u1", "options": {"hard": True, "tags": ["a", "b"]}}


def test_an_approvals_arguments_stay_read_only_and_detached() -> None:
    approval = _approval()
    with pytest.raises(TypeError):
        approval.arguments["user"] = "u2"  # type: ignore[index]
    with pytest.raises(TypeError):
        approval.arguments.update({"x": 1})  # type: ignore[attr-defined]
    clone = copy.deepcopy(approval)
    clone.arguments["options"]["tags"].append("c")  # type: ignore[index]
    assert approval.arguments["options"]["tags"] == ["a", "b"]


def test_an_approval_required_error_carries_its_approval_across_pickle() -> None:
    error = ApprovalRequired("needs a human", approval=_approval())
    clone = pickle.loads(pickle.dumps(error))
    assert clone.approval == error.approval
    assert clone.tool == "delete_user"
