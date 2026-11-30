"""Review intentional critical-witness changes before issuing a native successor."""
from __future__ import annotations

from typing import Any

from . import campaign, continuity
from .common import canonical_json
from .evaluator import REASON_CODES
from .receipt import _digest
from .workflow import bounded_artifact

_FIELDS = ("source_cohort", "source_case", "rule_id", "target_cohort")


def _anchor_key(anchor: dict) -> tuple[str, ...]:
    return tuple(anchor[key] for key in _FIELDS)


def _amendments(intent: Any, audit: dict) -> dict:
    bounded_artifact(intent)
    campaign._keys(intent, "predecessor_digest", "current_plan", "operator", "amendments")
    campaign._need(intent["predecessor_digest"] == audit["contract_digest"] and
                   intent["current_plan"] == audit["current_plan"], "Intent differs from the contract or current plan.")
    campaign._identifier(intent["operator"])
    rows = intent["amendments"]
    campaign._need(isinstance(rows, list) and len(rows) <= 32, "Supply at most 32 explicit amendments.")
    available = {_anchor_key(row) for row in audit["anchors"]}
    index = {}
    for row in rows:
        campaign._keys(row, "anchor", "rule_reasons", "case_verdicts", "rationale")
        anchor = row["anchor"]
        campaign._keys(anchor, *_FIELDS)
        for value in anchor.values():
            campaign._identifier(value)
        key = _anchor_key(anchor)
        campaign._need(key in available and key not in index, "Amendments must select distinct predecessor anchors.")
        reasons, verdicts = row["rule_reasons"], row["case_verdicts"]
        campaign._need(isinstance(reasons, list) and len(reasons) == 2 and all(
            r is None or isinstance(r, str) and r in REASON_CODES for r in reasons),
            "Declare both ordered rule reasons, with null only for an absent rule.")
        campaign._need(isinstance(verdicts, list) and len(verdicts) == 2 and all(type(v) is bool for v in verdicts),
                       "Declare two boolean whole-case verdicts.")
        note = row["rationale"]
        campaign._need(isinstance(note, str) and bool(note.strip()) and len(note) <= 500, "Record a bounded rationale.")
        index[key] = row
    return index


def _successors(binding: dict, audit: dict, plan: dict) -> dict:
    """Assign distinct equivalent target IDs, preferring retained names even past the audit sample."""
    groups: dict = {}
    for anchor, row in zip(binding["anchors"], audit["anchors"], strict=True):
        if row["placement"] == "present":
            slot = (anchor["target_cohort"], anchor["response_digest"], anchor["expectations_digest"], anchor["rule_id"])
            groups.setdefault(slot, []).append(_anchor_key(anchor))
    cases: dict = {}
    for (name, case_id), case in continuity._source(plan).items():
        cases.setdefault((name, *continuity._fixture(case)), set()).add(case_id)
    successors = {}
    for (name, response, expectations, rule), anchors in groups.items():
        available = set(cases[(name, response, expectations)])
        pending = []
        assigned = {}
        for key in sorted(anchors):
            if key[1] in available:
                assigned[key] = key[1]
                available.remove(key[1])
            else:
                pending.append(key)
        assigned.update(zip(pending, sorted(available)))
        for key, destination in assigned.items():
            successors[key] = {"source_cohort": name, "source_case": destination, "rule_id": rule, "target_cohort": name}
    return successors


def _assess(previous_pin: Any, previous: Any, current_pin: Any, current: Any,
            binding: Any, intent: Any) -> tuple[dict, dict | None]:
    audit = continuity.audit(previous_pin, previous, current_pin, current, binding)
    amendments = _amendments(intent, audit)
    decisions = []
    selection = []
    successors = _successors(binding, audit, current_pin["plan"])
    for row in audit["anchors"]:
        key = _anchor_key(row)
        amendment = amendments.get(key)
        actual = row["actual"]
        issues = []
        if row["placement"] != "present":
            issues.append(row["placement"])
        if not actual["distinguishes"] or "no_current_obligation" in row["behavior_changes"]:
            issues.append("current_rule_unwitnessed")
        if amendment is None:
            if row["behavior_changes"]:
                issues.append("change_undeclared")
        elif not row["behavior_changes"]:
            issues.append("amendment_without_change")
        elif any(actual[field] != amendment[field] for field in ("rule_reasons", "case_verdicts")):
            issues.append("declared_transition_mismatch")

        successor = successors.get(key)
        if successor is not None:
            selection.append(successor)
        elif row["placement"] == "present":
            issues.append("successor_anchor_collision")
        decisions.append({"predecessor": dict(zip(_FIELDS, key)), "successor": successor,
                          "previous_behavior": row["expected"], "current_behavior": actual,
                          "rationale": amendment["rationale"] if amendment else None, "issues": issues})
    next_contract = None
    if all(not row["issues"] for row in decisions):
        next_contract = continuity._contract(current_pin, current_pin["plan"], {"anchors": selection})
    report = bounded_artifact({"succession_version": "1.0", "predecessor_digest": audit["contract_digest"],
                               "previous_plan": audit["previous_plan"], "current_plan": audit["current_plan"],
                               "current_checkpoint": audit["current_checkpoint"], "intent_digest": _digest(intent),
                               "operator": intent["operator"], "anchors": decisions,
                               "ready": next_contract is not None,
                               "successor_digest": _digest(next_contract) if next_contract is not None else None})
    return report, next_contract


def review(previous_pin: Any, previous: Any, current_pin: Any, current: Any, binding: Any, intent: Any) -> dict:
    return _assess(previous_pin, previous, current_pin, current, binding, intent)[0]


def issue(previous_pin: Any, previous: Any, current_pin: Any, current: Any,
          binding: Any, intent: Any, report: Any) -> dict:
    replay, successor = _assess(previous_pin, previous, current_pin, current, binding, intent)
    campaign._need(canonical_json(bounded_artifact(report)) == canonical_json(replay),
                   "Succession review differs from replay.")
    campaign._need(successor is not None, "Resolve all succession issues before issuing a contract.")
    return successor


def verify(previous_pin: Any, previous: Any, current_pin: Any, current: Any,
           binding: Any, intent: Any, report: Any, successor: Any) -> dict:
    replay, expected = _assess(previous_pin, previous, current_pin, current, binding, intent)
    return {"verified": expected is not None and canonical_json(bounded_artifact(report)) == canonical_json(replay)
            and canonical_json(bounded_artifact(successor)) == canonical_json(expected),
            "recomputed_ready": replay["ready"], "successor_digest": replay["successor_digest"]}
