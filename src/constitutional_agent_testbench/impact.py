"""Evidence for policy definition changes across a frozen campaign's completed cohorts."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from . import campaign
from .common import canonical_json
from .compare import _rule_signature
from .evaluator import REASON_NOT_APPLICABLE
from .receipt import _digest
from .suite import evaluate_suite, validate_suite
from .workflow import bounded_artifact


def _definitions(plan: dict) -> tuple[dict, list[str], bool]:
    before, after = ({r["rule_id"]: r for r in plan[key]["rules"]} for key in ("baseline", "candidate"))
    changes = {}
    representation = []
    for key in sorted(before.keys() | after.keys()):
        left, right = before.get(key), after.get(key)
        if left is None:
            action = "added"
        elif right is None:
            action = "removed"
        elif _rule_signature(left) == _rule_signature(right):
            if canonical_json(left) != canonical_json(right):
                representation.append(key)
            continue
        else:
            action = "modified"
        former, latter = left or {}, right or {}
        fields = sorted(k for k in former.keys() | latter.keys()
                        if k not in former or k not in latter or canonical_json(former[k]) != canonical_json(latter[k]))
        changes[key] = {"rule_id": key, "change": action, "fields": fields,
                        "before_digest": _digest(left) if left else None,
                        "after_digest": _digest(right) if right else None,
                        "applicable_case_count": 0, "witness_count": 0, "witnesses": []}
    shared = before.keys() & after.keys()
    reordered = [k for k in before if k in shared] != [k for k in after if k in shared]
    return changes, representation, reordered


def _distinguishes(left: dict | None, right: dict | None) -> bool:
    if left is None or right is None:
        return any(item is not None and not item["passed"] for item in (left, right))
    return left["reason_code"] != right["reason_code"]


def _observe(row: dict, left: dict | None, right: dict | None, cohort: str, case: str,
             verdict_changed: bool) -> bool:
    # For added and removed rules a missing rule cannot reject a case. A passing
    # newly added rule alone is not a witness that its new constraint can bite.
    reasons = [item["reason_code"] if item is not None else None for item in (left, right)]
    if any(reason is not None and reason != REASON_NOT_APPLICABLE for reason in reasons):
        row["applicable_case_count"] += 1
    witnessed = _distinguishes(left, right)
    if witnessed:
        row["witness_count"] += 1
        if len(row["witnesses"]) < 8:
            row["witnesses"].append({"cohort": cohort, "case_id": case, "before_reason": reasons[0],
                                     "after_reason": reasons[1], "case_verdict_changed": verdict_changed})
    return witnessed


def _measure(plan: dict, cohorts: dict, names, witness_index: dict | None = None) -> tuple[dict, list[str], bool]:
    changes, representation, reordered = _definitions(plan)
    for name in sorted(names):
        old, new = (evaluate_suite(plan[key], cohorts[name])["cases"] for key in ("baseline", "candidate"))
        for old_case, new_case in zip(old, new, strict=True):
            left, right = old_case["evaluation"], new_case["evaluation"]
            former, latter = ({r["rule_id"]: r for r in result["rule_results"]} for result in (left, right))
            for key, row in changes.items():
                case = old_case["case_id"]
                witnessed = _observe(row, former.get(key), latter.get(key), name, case, left["passed"] != right["passed"])
                if witnessed and witness_index is not None:
                    witness_index.setdefault((name, case), set()).add(key)
    return changes, representation, reordered


def _impact(state: dict) -> dict:
    plan = state["plan"]
    changes, representation, reordered = _measure(plan, plan["cohorts"], state["runs"])
    gaps = [key for key, row in changes.items() if row["witness_count"] == 0]
    pending = sorted(plan["cohorts"].keys() - state["runs"].keys())
    return bounded_artifact({"impact_version": "1.0", "campaign_digest": state["plan_digest"],
                             "pending_cohorts": pending, "rules": list(changes.values()), "unwitnessed_rules": gaps,
                             "representation_only": representation, "shared_rule_order_changed": reordered,
                             "covered": not pending and not gaps})


def campaign_impact(state: Any) -> dict:
    campaign._validate(state, frozen=True)
    campaign._queue(state)  # check every stored result against the actual policies and corpus
    return _impact(state)


def extend_campaign(state: Any, cohort: Any, suite: Any) -> dict:
    campaign._validate(state, frozen=True)
    campaign._queue(state)
    campaign._identifier(cohort)
    campaign._need(cohort not in state["plan"]["cohorts"], "Extension requires a new cohort name.")
    result = deepcopy(state)
    result["plan"]["cohorts"][cohort] = validate_suite(suite)
    result["plan_digest"] = _digest(result["plan"])
    result["reviews"] = {}  # operator decisions bind to the original scope
    return campaign._validate(result, frozen=True)


def preview_campaign(state: Any, cohort: Any, suite: Any) -> dict:
    expanded = extend_campaign(state, cohort, suite)
    before = _impact(state)
    after = _impact(campaign.run_campaign(expanded, cohort))
    addressed = sorted(set(before["unwitnessed_rules"]) - set(after["unwitnessed_rules"]))
    return bounded_artifact({"campaign_digest": state["plan_digest"], "proposed_digest": expanded["plan_digest"],
                             "newly_witnessed_rules": addressed, "remaining_rules": after["unwitnessed_rules"],
                             "pending_cohorts": after["pending_cohorts"], "adds_witness": bool(addressed),
                             "new_witnesses": [row for row in after["rules"] if row["rule_id"] in addressed]})


def close_impact(state: Any) -> dict:
    fixture_review = campaign.close_campaign(state)
    impact = _impact(state)
    return bounded_artifact({"impact_closeout_version": "1.0", "campaign_digest": state["plan_digest"],
                             "ready": fixture_review["ready"] and impact["covered"],
                             "fixture_review": fixture_review, "definition_evidence": impact})


def verify_impact(frozen: Any, state: Any, closeout: Any) -> dict:
    campaign._validate(frozen, frozen=True)
    expected = close_impact(state)
    return {"campaign_digest": expected["campaign_digest"], "recomputed_ready": expected["ready"],
            "verified": frozen["plan_digest"] == expected["campaign_digest"]
            and canonical_json(expected) == canonical_json(bounded_artifact(closeout))}
