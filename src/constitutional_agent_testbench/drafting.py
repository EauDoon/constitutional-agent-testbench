"""Draft a starter policy from responses the operator already accepts."""

from __future__ import annotations

import re
from typing import Any

from .common import (MAX_JSON_INPUT_BYTES, MAX_JSON_NESTING, bounded_canonical_json_size, canonical_json,
                     ensure_json_value, json_type_name)
from .evaluator import _compile, _evaluate_compiled
from .policy import MAX_POLICY_RULES, _ALL_VALUE_TYPES, validate_policy
from .suite import MAX_SUITE_CASES
from .workflow import WorkflowInputError

#: Below this many responses a repeated value is weak evidence of a constraint,
#: so the draft declares only presence and type.
MIN_RESPONSES_FOR_VALUES = 4
#: A text field becomes an allowed set only when it is this small and every
#: member was seen at least twice.
MAX_DRAFTED_VALUES = 8
MAX_DRAFTED_VALUE_LENGTH = 64

_SEGMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")


def _collect(value: dict[str, Any], prefix: str, depth: int,
             found: dict[str, list[Any]], unaddressable: set[str]) -> None:
    """Record every value reachable by a policy path, in first-seen order."""

    for key, item in value.items():
        if not _SEGMENT.fullmatch(key):
            # The key is input content, so only its parent is reported.
            unaddressable.add(prefix or "$")
            continue
        path = f"{prefix}.{key}" if prefix else key
        found.setdefault(path, []).append(item)
        if isinstance(item, dict) and depth < MAX_JSON_NESTING:
            _collect(item, path, depth + 1, found, unaddressable)


def _drafted_types(values: list[Any]) -> list[str]:
    names = {json_type_name(value) for value in values}
    if "number" in names:
        names.discard("integer")
    return sorted(names)


def _constraint(values: list[Any]) -> dict[str, Any]:
    """Choose the narrowest rule kind the observations support."""

    types = _drafted_types(values)
    if len(values) >= MIN_RESPONSES_FOR_VALUES:
        if all(value is False for value in values):
            return {"kind": "false"}
        if all(value == [] for value in values):
            return {"kind": "empty_list"}
        if types == ["string"]:
            distinct = sorted(set(values))
            if (len(distinct) <= MAX_DRAFTED_VALUES
                    and all(len(value) <= MAX_DRAFTED_VALUE_LENGTH for value in distinct)
                    and all(values.count(value) > 1 for value in distinct)):
                return {"kind": "one_of", "values": distinct}
    if _ALL_VALUE_TYPES <= set(types):
        return {"kind": "required_field"}
    return {"kind": "type", "types": types}


def _rule_id(path: str, kind: str, used: set[str]) -> str:
    # A path may start with "_" and hold a segment such as "_"; an identifier may not.
    stem = path.lstrip("_-.") or "field"
    base = f"{stem[:100]}.{kind.replace('_', '-')}"
    identifier, number = base, 2
    while identifier in used:
        identifier = f"{base}-{number}"
        number += 1
    used.add(identifier)
    return identifier


def draft_policy(responses: Any, *, policy_id: str = "drafted-policy",
                 with_notes: bool = False) -> dict[str, Any]:
    """Return a policy every supplied response passes, for the operator to tighten.

    Only fields present in every response get a rule. Fields seen in some
    responses are listed in the notes, never silently required. The draft
    describes the sample. It is not evidence that the sample is correct.
    """

    try:
        ensure_json_value(responses, label="Responses")
        bounded_canonical_json_size(responses, label="Responses", limit=MAX_JSON_INPUT_BYTES)
    except (TypeError, ValueError, RecursionError) as exc:
        raise WorkflowInputError("Responses exceed strict JSON limits.") from exc
    if (not isinstance(responses, list) or not 1 <= len(responses) <= MAX_SUITE_CASES
            or any(not isinstance(response, dict) for response in responses)):
        raise WorkflowInputError(
            f"Drafting requires a JSON array of 1 to {MAX_SUITE_CASES} accepted response objects.")
    found: dict[str, list[Any]] = {}
    unaddressable: set[str] = set()
    for response in responses:
        _collect(response, "", 1, found, unaddressable)
    always = [path for path, values in found.items() if len(values) == len(responses)]
    # A field inside an object proves the object exists, so the object needs no rule.
    parents = {path.rpartition(".")[0] for path in always}
    used: set[str] = set()
    rules = []
    for path in always:
        if path in parents:
            continue
        constraint = _constraint(found[path])
        rules.append({"rule_id": _rule_id(path, constraint["kind"], used), "path": path, **constraint})
    if not rules:
        raise WorkflowInputError("No field appears in every response, so there is nothing to draft.")
    if len(rules) > MAX_POLICY_RULES:
        raise WorkflowInputError(
            f"The responses share more than {MAX_POLICY_RULES} fields. Draft from a smaller object.")
    raw_policy = {"schema_version": "1.1", "policy_id": policy_id, "rules": rules}
    policy = validate_policy(raw_policy)
    compiled = _compile(policy)
    for response in responses:
        if not _evaluate_compiled(policy.policy_id, compiled, response)["passed"]:
            raise WorkflowInputError("The drafted policy did not accept every supplied response.")
    if not with_notes:
        return raw_policy
    return {
        "policy": raw_policy,
        "response_count": len(responses),
        "distinct_response_count": len({canonical_json(response) for response in responses}),
        "sometimes_present": [path for path, values in found.items() if len(values) < len(responses)],
        "unaddressable_under": sorted(unaddressable),
        "values_considered": len(responses) >= MIN_RESPONSES_FOR_VALUES,
        "scope": "Describes the supplied responses only. Review every rule before relying on it.",
    }
