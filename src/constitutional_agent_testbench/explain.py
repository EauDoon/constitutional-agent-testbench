"""Value-free path and type diagnostics layered on the unchanged evaluator."""

from typing import Any

from .common import json_type_name
from .evaluator import (REASON_NOT_APPLICABLE, _compile, _compile_rule, _evaluate_compiled,
                        _evaluate_compiled_rule)
from .policy import Policy, Rule, validate_policy

#: ``explain`` lists at most this many failing array positions and counts the rest.
MAX_FAILED_ITEMS = 20

_NUMBER_TYPES = ["integer", "number"]
_LENGTH_TYPES = ["array", "object", "string"]


def _expected_types(rule: Rule) -> list[str] | None:
    """Observed-type names that can satisfy the rule, derived from the policy only.

    ``number`` brings in ``integer``, so ``observed_type in expected_types`` is a
    necessary condition for a pass. ``None`` means any type (``required_field``).
    """

    if rule.kind == "equals":
        return [json_type_name(rule.value)]
    if rule.kind == "one_of":
        return sorted({json_type_name(value) for value in rule.values})
    if rule.kind == "false":
        return ["boolean"]
    if rule.kind == "empty_list":
        return ["array"]
    if rule.kind == "type":
        return sorted(set(rule.types) | ({"integer"} if "number" in rule.types else set()))
    if rule.kind == "range":
        return list(_NUMBER_TYPES)
    if rule.kind == "length":
        return list(_LENGTH_TYPES)
    if rule.kind == "each":
        return ["array"]
    return None


def _violated_bound(rule: Rule, observed: Any) -> str | None:
    """Name the bound a failed range or length rule crossed, without its value."""

    if rule.kind == "range" and json_type_name(observed) in _NUMBER_TYPES:
        measured = observed
    elif rule.kind == "length" and json_type_name(observed) in _LENGTH_TYPES:
        measured = len(observed)
    else:
        return None
    if rule.minimum is not None and measured < rule.minimum:
        return "minimum"
    return "maximum"


def _resolve(response: Any, path: str) -> tuple[dict[str, Any], Any]:
    """Walk a path and say where it stopped, without copying what was there."""

    current = response
    traversed: list[str] = []
    for segment in path.split("."):
        if not isinstance(current, dict):
            return {"resolution": "parent_not_object", "at": ".".join(traversed)}, None
        traversed.append(segment)
        if segment not in current:
            return {"resolution": "member_absent", "at": ".".join(traversed)}, None
        current = current[segment]
    return {"resolution": "resolved", "observed_type": json_type_name(current)}, current


def _failed_items(rule: Rule, observed: Any) -> list[int] | None:
    """Zero-based positions of the array items that broke an ``each`` rule."""

    if rule.item is None or not isinstance(observed, list):
        return None
    compiled = _compile_rule(rule.item)
    return [index for index, element in enumerate(observed)
            if not _evaluate_compiled_rule(compiled, {"value": element})["passed"]]


def explain_response(policy: Policy | dict[str, Any], response: Any) -> dict[str, Any]:
    """Explain traversal and type failures without copying response or policy values."""
    current = validate_policy(policy)
    result = _evaluate_compiled(current.policy_id, _compile(current), response)
    explanations = []
    for rule, item in zip(current.rules, result["rule_results"], strict=True):
        found, current_value = _resolve(response, item["path"])
        detail: dict[str, Any] = {"rule_id": item["rule_id"], "reason_code": item["reason_code"],
                                  "path": item["path"], "expected_types": _expected_types(rule),
                                  **found}
        if found["resolution"] == "resolved" and not item["passed"]:
            bound = _violated_bound(rule, current_value)
            if bound is not None:
                detail["violated_bound"] = bound
            if rule.kind == "each":
                failed_items = _failed_items(rule, current_value)
                if failed_items is not None:
                    detail["failed_item_count"] = len(failed_items)
                    detail["failed_items"] = failed_items[:MAX_FAILED_ITEMS]
        if rule.when:
            # Schema 1.2: say whether the guard held, never which value it saw.
            detail["guard_met"] = item["reason_code"] != REASON_NOT_APPLICABLE
        if rule.kind == "compare":
            # FIELD_MISSING may mean either side, so the second path is resolved too.
            other, _ = _resolve(response, rule.other_path or "")
            detail["other_path"] = rule.other_path
            detail["other_resolution"] = other["resolution"]
            if "at" in other:
                detail["other_at"] = other["at"]
            else:
                detail["other_observed_type"] = other["observed_type"]
        explanations.append(detail)
    return {"evaluation": result, "explanations": explanations,
            "values_included": False}
