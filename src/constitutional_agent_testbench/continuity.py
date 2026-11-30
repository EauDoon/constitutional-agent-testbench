"""Retain named migration behavior for selected source fixtures in designated cohorts."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from . import campaign, impact, revision
from .common import TestbenchError, canonical_json
from .evaluator import evaluate_response
from .receipt import _digest
from .workflow import bounded_artifact


def _budget(plan: dict, count: int) -> None:
    size = sum(len(plan[side]["rules"]) for side in ("baseline", "candidate"))
    campaign._need(count * size <= campaign.MAX_RULE_CASES, "Selected continuity replay exceeds the rule-case budget.")


def _expectations(case: dict) -> dict:
    return {"expected_passed": case["expected_passed"], "expected_rules": case.get("expected_rules", {})}


def _fixture(case: dict) -> tuple[str, str]:
    return _digest(case["response"]), _digest(_expectations(case))


def _transition(plan: dict, case: dict, rule: str) -> dict:
    reasons, verdicts, rule_results = [], [], []
    for side in ("baseline", "candidate"):
        result = evaluate_response(plan[side], case["response"])
        row = next((r for r in result["rule_results"] if r["rule_id"] == rule), None)
        reasons.append(row["reason_code"] if row is not None else None)
        rule_results.append(row)
        verdicts.append(result["passed"])
    distinguishes = impact._distinguishes(*rule_results)
    return {"rule_reasons": reasons, "case_verdicts": verdicts, "distinguishes": distinguishes}


def _source(plan: dict) -> dict:
    return {(cohort, case["case_id"]): case for cohort, suite in plan["cohorts"].items() for case in suite["cases"]}


def _contract(pin: dict, plan: dict, request: Any) -> dict:
    campaign._keys(request, "anchors")
    anchors = request["anchors"]
    campaign._need(isinstance(anchors, list) and 1 <= len(anchors) <= 32, "Select 1 to 32 source witnesses.")
    _budget(plan, len(anchors))
    source = _source(plan)
    changed = impact._definitions(plan)[0]
    seen = set()
    required = {}
    rows = []
    for anchor in anchors:
        campaign._keys(anchor, "source_cohort", "source_case", "rule_id", "target_cohort")
        for value in anchor.values():
            campaign._identifier(value)
        cohort, case_id, rule, target = (anchor[key] for key in ("source_cohort", "source_case", "rule_id", "target_cohort"))
        key = cohort, case_id, rule, target
        campaign._need(key not in seen, "Duplicate continuity anchor.")
        seen.add(key)
        case = source.get((cohort, case_id))
        campaign._need(case is not None and rule in changed, "Select an enrolled case and a changed source rule.")
        behavior = _transition(plan, case, rule)
        campaign._need(behavior["distinguishes"], "The source case does not witness the selected rule change.")
        response, expectations = _fixture(case)
        slot = target, response
        campaign._need(required.setdefault(slot, expectations) == expectations,
                       "Selected anchors require conflicting expectations in one target cohort.")
        rows.append({**anchor, "response_digest": response, "expectations_digest": expectations,
                     "observed": behavior})
    return bounded_artifact({"continuity_contract_version": "1.0", "previous_plan": pin["plan_digest"],
                             "request": deepcopy(request), "anchors": rows})


def contract(previous_pin: Any, previous: Any, request: Any) -> dict:
    plan = revision._pinned(previous_pin, previous)
    return _contract(previous_pin, plan, request)


def _audit(previous_pin: Any, previous: Any, current_pin: Any, current: Any, binding: Any) -> tuple[dict, dict | None]:
    left = revision._pinned(previous_pin, previous)
    right = revision._pinned(current_pin, current)
    campaign._need(isinstance(binding, dict) and "request" in binding, "Expected a continuity contract.")
    expected = _contract(previous_pin, left, binding["request"])
    campaign._need(canonical_json(bounded_artifact(binding)) == canonical_json(expected),
                   "Continuity contract differs from the pinned source evidence.")
    source = _source(left)
    _budget(right, len(expected["anchors"]))
    changed = impact._definitions(right)[0]
    # Index by exact canonical response, retaining cohort and expectation identity
    # separately so a replacement fixture cannot silently move or weaken a check.
    locations: dict = {}
    for (name, case_id), case in sorted(_source(right).items()):
        response, expectations = _fixture(case)
        locations.setdefault(response, []).append((name, case_id, expectations))

    rows = []
    recover = {}
    for anchor in expected["anchors"]:
        case = source[(anchor["source_cohort"], anchor["source_case"])]
        name, rule = anchor["target_cohort"], anchor["rule_id"]
        observed = _transition(right, case, rule)
        drift = []
        if rule not in changed:
            drift.append("no_current_obligation")
        if observed["rule_reasons"] != anchor["observed"]["rule_reasons"]:
            drift.append("rule_reasons")
        if observed["case_verdicts"] != anchor["observed"]["case_verdicts"]:
            drift.append("case_verdicts")
        hits = locations.get(anchor["response_digest"], [])
        inside = [(cid, exp) for cohort, cid, exp in hits if cohort == name]
        matches = [cid for cid, exp in inside if exp == anchor["expectations_digest"]]
        if inside and len(matches) != len(inside):
            placement = "conflicting_expectations" if matches else "different_expectations"
        elif matches:
            placement = "present"
        else:
            placement = "outside_target" if hits else "missing"
        retained = not drift and placement == "present"
        can_restore = not drift and placement in ("outside_target", "missing")
        if can_restore:
            recover[(name, anchor["response_digest"], anchor["expectations_digest"])] = case
        rows.append({"source_cohort": anchor["source_cohort"], "source_case": anchor["source_case"],
                     "target_cohort": name, "rule_id": rule, "expected": anchor["observed"], "actual": observed,
                     "behavior_changes": drift, "placement": placement, "retained": retained,
                     "can_restore": can_restore, "response_match_count": len(hits),
                     "target_matches": matches[:8], "target_match_count": len(matches)})
    retained = all(r["retained"] for r in rows)
    fixture_only = not retained and all(r["retained"] or r["can_restore"] for r in rows)
    expanded, blocker = None, None
    if fixture_only:
        try:
            expanded = _expanded(current, recover)
        except TestbenchError as exc:
            blocker = exc.public_error()
    report = bounded_artifact({"continuity_audit_version": "1.0", "contract_digest": _digest(expected),
                               "previous_plan": previous_pin["plan_digest"], "current_plan": current_pin["plan_digest"],
                               "current_checkpoint": _digest(current), "anchors": rows, "retained": retained,
                               "fixture_only_gaps": fixture_only, "restore_ready": expanded is not None,
                               "restore_error": blocker})
    return report, expanded


def audit(previous_pin: Any, previous: Any, current_pin: Any, current: Any, binding: Any) -> dict:
    return _audit(previous_pin, previous, current_pin, current, binding)[0]


def verify(previous_pin: Any, previous: Any, current_pin: Any, current: Any, binding: Any, report: Any) -> dict:
    expected = audit(previous_pin, previous, current_pin, current, binding)
    return {"verified": canonical_json(expected) == canonical_json(bounded_artifact(report)),
            "recomputed_retained": expected["retained"], "contract_digest": expected["contract_digest"]}


def restore(previous_pin: Any, previous: Any, current_pin: Any, current: Any, binding: Any, report: Any) -> dict:
    expected, expanded = _audit(previous_pin, previous, current_pin, current, binding)
    campaign._need(canonical_json(expected) == canonical_json(bounded_artifact(report)),
                   "Continuity audit differs from replay of the current checkpoint.")
    if expected["retained"]:
        return deepcopy(current)
    campaign._need(expected["fixture_only_gaps"], "Resolve behavior or expectation drift before restoring fixtures.")
    campaign._need(expanded is not None, "The audited fixture recovery exceeds limits or has an ID collision.")
    return expanded


def _expanded(current: dict, copies: dict) -> dict:
    updated = deepcopy(current)
    cohorts = updated["plan"]["cohorts"]
    for (name, response, expectations), case in sorted(copies.items()):
        suite = cohorts.setdefault(name, {"suite_version": "1.1", "cases": []})
        identifier = "restore-" + _digest([name, response, expectations])
        campaign._need(all(row["case_id"] != identifier for row in suite["cases"]), "Recovery case ID already occupied.")
        copied = deepcopy(case)
        copied["case_id"] = identifier
        if "expected_rules" in copied:
            suite["suite_version"] = "1.1"
        suite["cases"].append(copied)
        updated["runs"].pop(name, None)
    updated["reviews"] = {}
    updated["plan_digest"] = _digest(updated["plan"])
    return campaign._validate(updated, frozen=True)
