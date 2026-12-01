"""Apply selected terminal obligations to one prospective policy before creating a campaign."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from . import campaign, continuity, lineage
from .common import canonical_json
from .evaluator import PASSING_REASON_CODES, REASON_CODES, _compile, _evaluate_compiled
from .policy import policy_to_dict, validate_policy
from .receipt import _digest
from .workflow import bounded_artifact

_ROUTE = ("source_cohort", "source_case", "target_cohort")


def _failures(evaluation: dict) -> dict:
    return {r["rule_id"]: r["reason_code"] for r in evaluation["rule_results"] if not r["passed"]}


def build(archive: Any, selection: Any) -> dict:
    contract = lineage.deliver(archive, selection)
    terminal = archive["hops"][-1] if archive["hops"] else archive["origin"]
    plan = terminal["state"]["plan"]
    source = continuity._source(plan)
    reference = validate_policy(plan["candidate"])
    compiled = _compile(reference)
    cases: dict = {}
    for anchor in contract["anchors"]:
        key = tuple(anchor[k] for k in _ROUTE)
        if key not in cases:
            response = source[key[:2]]["response"]
            observed = _evaluate_compiled(reference.policy_id, compiled, response)
            cases[key] = {
                **dict(zip(_ROUTE, key)),
                "response": deepcopy(response),
                "expected_passed": anchor["observed"]["case_verdicts"][1],
                "expected_reasons": {},
                "reference_failures": _failures(observed),
            }
        cases[key]["expected_reasons"][anchor["rule_id"]] = anchor["observed"]["rule_reasons"][1]
    return bounded_artifact(
        {
            "qualification_version": "1.0",
            "selection_digest": _digest(selection),
            "terminal_contract": _digest(contract),
            "reference_policy": _digest(policy_to_dict(reference)),
            "cases": [cases[k] for k in sorted(cases)],
        }
    )


def _pin(pack: dict) -> dict:
    return {
        "qualification_pin_version": "1.0",
        "selection_digest": pack["selection_digest"],
        "terminal_contract": pack["terminal_contract"],
        "pack_digest": _digest(pack),
    }


def pin(archive: Any, selection: Any) -> dict:
    return _pin(build(archive, selection))


def _reason_map(values: Any, *, failures: bool) -> None:
    campaign._need(isinstance(values, dict), "Expected a mapping of rule IDs to reason codes.")
    for rule, reason in values.items():
        campaign._identifier(rule)
        valid = isinstance(reason, str) and reason in REASON_CODES
        if failures:
            campaign._need(
                valid and reason not in PASSING_REASON_CODES, "Expected a failing reference rule reason."
            )
        else:
            campaign._need(reason is None or valid, "Unknown expected terminal reason.")


def _validate(pack: Any, receipt: Any) -> None:
    bounded_artifact(pack)
    bounded_artifact(receipt)
    campaign._keys(
        pack, "qualification_version", "selection_digest", "terminal_contract", "reference_policy", "cases"
    )
    campaign._need(
        pack["qualification_version"] == "1.0"
        and all(
            campaign._hex(pack[k]) for k in ("selection_digest", "terminal_contract", "reference_policy")
        ),
        "Invalid qualification pack header.",
    )
    campaign._need(
        canonical_json(receipt) == canonical_json(_pin(pack)),
        "Qualification pack differs from its independent pin.",
    )
    cases = pack["cases"]
    campaign._need(isinstance(cases, list) and 1 <= len(cases) <= 32, "Expected 1 to 32 qualification cases.")
    seen = set()
    anchors = 0
    for row in cases:
        campaign._keys(row, *_ROUTE, "response", "expected_passed", "expected_reasons", "reference_failures")
        for k in _ROUTE:
            campaign._identifier(row[k])
        route = tuple(row[k] for k in _ROUTE)
        campaign._need(
            route not in seen and isinstance(row["response"], dict), "Invalid or duplicate routed fixture."
        )
        seen.add(route)
        reasons, failed = row["expected_reasons"], row["reference_failures"]
        _reason_map(reasons, failures=False)
        _reason_map(failed, failures=True)
        campaign._need(
            bool(reasons) and type(row["expected_passed"]) is bool and row["expected_passed"] == (not failed),
            "Terminal verdict or selected reasons are inconsistent with reference failures.",
        )
        for key, reason in reasons.items():
            expected_failure = None if reason is None or reason in PASSING_REASON_CODES else reason
            campaign._need(
                failed.get(key) == expected_failure,
                "Selected reason is inconsistent with reference failures.",
            )
        anchors += len(reasons)
    campaign._need(anchors <= 32, "Qualification pack exceeds the 32-anchor limit.")


def _check_case(row: dict, result: dict) -> dict:
    actual = {item["rule_id"]: item["reason_code"] for item in result["rule_results"]}
    route = {k: row[k] for k in _ROUTE}
    changes = []
    for key, reason in sorted(row["expected_reasons"].items()):
        if actual.get(key) != reason:
            changes.append({"rule_id": key, "expected": reason, "actual": actual.get(key)})
    before, after = row["reference_failures"], _failures(result)
    deltas = [
        {
            "rule_id": key,
            "expected": before.get(key),
            "actual": after.get(key),
            "selected": key in row["expected_reasons"],
        }
        for key in sorted(before.keys() | after.keys())
        if before.get(key) != after.get(key)
    ]
    outcome = "retained"
    if row["expected_passed"] != result["passed"]:
        outcome = "unexpected_pass" if result["passed"] else "unexpected_failure"
    return {
        **route,
        "expected_passed": row["expected_passed"],
        "actual_passed": result["passed"],
        "outcome": outcome,
        "selected_reason_changes": changes,
        "failure_changes": deltas,
        "qualifies": outcome == "retained" and not changes,
    }


def check(pack: Any, receipt: Any, policy: Any) -> dict:
    _validate(pack, receipt)
    candidate = validate_policy(policy)
    campaign._need(
        len(pack["cases"]) * len(candidate.rules) <= campaign.MAX_RULE_CASES,
        "Qualification exceeds the campaign rule-case budget.",
    )
    compiled = _compile(candidate)
    cases = []
    drift_by_rule: dict = {}
    for row in pack["cases"]:
        result = _evaluate_compiled(candidate.policy_id, compiled, row["response"])
        case = _check_case(row, result)
        cases.append(case)
        for change in case["selected_reason_changes"]:
            drift_by_rule.setdefault(change["rule_id"], []).append({k: row[k] for k in _ROUTE})
    return bounded_artifact(
        {
            "qualification_report_version": "1.0",
            "pack_digest": receipt["pack_digest"],
            "candidate_policy": _digest(policy_to_dict(candidate)),
            "reference_policy": pack["reference_policy"],
            "qualifies": all(row["qualifies"] for row in cases),
            "cases": cases,
            "affected_by_selected_rule": drift_by_rule,
        }
    )


def verify(pack: Any, receipt: Any, policy: Any, report: Any) -> dict:
    actual = check(pack, receipt, policy)
    return {
        "verified": canonical_json(bounded_artifact(report)) == canonical_json(actual),
        "recomputed_qualifies": actual["qualifies"],
        "pack_digest": actual["pack_digest"],
        "candidate_policy": actual["candidate_policy"],
    }
