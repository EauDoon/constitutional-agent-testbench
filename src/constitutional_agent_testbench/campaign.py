"""Portable, operator-controlled policy migration campaigns. All inputs are data."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from .common import canonical_json
from .policy import validate_policy
from .receipt import _digest
from .suite import evaluate_suite, validate_suite
from .workflow import WorkflowInputError, bounded_artifact

MAX_COHORTS = 16
MAX_RULE_CASES = 8192
_HEX = re.compile(r"[a-f0-9]{64}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise WorkflowInputError(message)


def _keys(value: Any, *fields: str) -> None:
    _need(isinstance(value, dict) and set(value) == set(fields), "Unexpected campaign fields.")


def _identifier(value: Any) -> None:
    _need(isinstance(value, str) and _ID.fullmatch(value) is not None, "Invalid campaign identifier.")


def _hex(value: Any) -> bool:
    return isinstance(value, str) and _HEX.fullmatch(value) is not None


def _validate(state: Any, *, frozen: bool | None = None) -> dict:
    bounded_artifact(state)
    _keys(state, "campaign_version", "plan", "plan_digest", "runs", "reviews")
    _need(state["campaign_version"] == "1.0", "Unsupported campaign version.")
    plan, runs, reviews = state["plan"], state["runs"], state["reviews"]
    _keys(plan, "campaign_id", "baseline", "candidate", "cohorts")
    _identifier(plan["campaign_id"])
    policies = [validate_policy(plan[key]) for key in ("baseline", "candidate")]
    cohorts = plan["cohorts"]
    _need(isinstance(cohorts, dict) and len(cohorts) <= MAX_COHORTS, "Expected at most 16 cohorts.")
    total = 0
    for name, suite in cohorts.items():
        _identifier(name)
        total += len(validate_suite(suite)["cases"])
    _need(total * sum(len(p.rules) for p in policies) <= MAX_RULE_CASES,
          "Campaign exceeds the 8192 combined rule-case budget.")
    _need(isinstance(runs, dict) and set(runs) <= set(cohorts) and all(_hex(d) for d in runs.values()),
          "Invalid campaign checkpoint.")
    _need(isinstance(reviews, dict), "Invalid review index.")
    sealed = state["plan_digest"] is not None
    if sealed:
        _need(bool(cohorts) and _digest(plan) == state["plan_digest"], "Campaign plan binding failed.")
    else:
        _need(not runs and not reviews, "A draft cannot contain runs or reviews.")
    if frozen is not None:
        _need(sealed == frozen, "Operation requires a frozen campaign." if frozen else "Operation requires a draft.")
    for key, history in reviews.items():
        _need(_hex(key) and isinstance(history, list) and 1 <= len(history) <= 32, "Invalid review history.")
        previous = None
        for decision in history:
            _decision(decision)
            _need(decision["finding_id"] == key and decision["previous"] == previous,
                  "Review history binding failed.")
            previous = _digest(decision)
    return state


def create_campaign(policy: Any, candidate: Any, config: Any) -> dict:
    _keys(config, "campaign_id")
    return _validate({"campaign_version": "1.0", "plan": {
        "campaign_id": config["campaign_id"], "baseline": deepcopy(policy),
        "candidate": deepcopy(candidate), "cohorts": {}}, "plan_digest": None, "runs": {}, "reviews": {}})


def enroll_campaign(state: Any, cohort: Any, suite: Any) -> dict:
    result = deepcopy(_validate(state, frozen=False))
    _identifier(cohort)
    _need(cohort not in result["plan"]["cohorts"], "Cohort already enrolled.")
    result["plan"]["cohorts"][cohort] = validate_suite(suite)
    return _validate(result)


def freeze_campaign(state: Any) -> dict:
    result = deepcopy(_validate(state, frozen=False))
    _need(bool(result["plan"]["cohorts"]), "Enroll a cohort before freezing.")
    result["plan_digest"] = _digest(result["plan"])
    return _validate(result)


def _evidence(state: dict, name: str) -> tuple[str, list[dict]]:
    plan = state["plan"]
    suite = plan["cohorts"][name]
    before, after = (evaluate_suite(plan[key], suite)["cases"] for key in ("baseline", "candidate"))
    findings = []
    for old, new in zip(before, after, strict=True):
        left, right = old["evaluation"], new["evaluation"]
        former = {r["rule_id"]: r for r in left["rule_results"]}
        latter = {r["rule_id"]: r for r in right["rule_results"]}
        changes = [{"rule_id": key, "before": former.get(key), "after": latter.get(key)}
                   for key in sorted(former.keys() | latter.keys()) if former.get(key) != latter.get(key)]
        kinds = []
        if left["passed"] != right["passed"]:
            kinds.append("newly_passing" if right["passed"] else "newly_failing")
        if changes:
            kinds.append("rule_drift")
        if not new["matches_expectation"]:
            kinds.append("regression" if old["matches_expectation"] else "persistent_mismatch")
        elif not old["matches_expectation"]:
            kinds.append("recovery")
        if kinds:
            detail = {"cohort": name, "case_id": new["case_id"], "kinds": kinds,
                      "baseline_passed": left["passed"], "candidate_passed": right["passed"],
                      "changed_rules": changes, "assertion_mismatches": new.get("rule_assertion_mismatches", [])}
            detail["id"] = _digest([state["plan_digest"], detail])
            findings.append(detail)
    return _digest([before, after]), findings


def run_campaign(state: Any, cohort: Any) -> dict:
    result = deepcopy(_validate(state, frozen=True))
    _identifier(cohort)
    _need(cohort in result["plan"]["cohorts"], "Unknown cohort.")
    digest, _ = _evidence(result, cohort)
    _need(result["runs"].get(cohort, digest) == digest, "Checkpoint replay mismatch.")
    result["runs"][cohort] = digest
    return bounded_artifact(result)


def _queue(state: dict) -> list[dict]:
    findings = []
    for cohort, expected in sorted(state["runs"].items()):
        actual, rows = _evidence(state, cohort)
        _need(actual == expected, "Checkpoint replay mismatch.")
        findings.extend(rows)
    _need(set(state["reviews"]) <= {row["id"] for row in findings}, "Review refers to an unknown finding.")
    return findings


def campaign_findings(state: Any) -> dict:
    _validate(state, frozen=True)
    return bounded_artifact({"campaign_digest": state["plan_digest"], "findings": _queue(state),
                             "pending_cohorts": sorted(state["plan"]["cohorts"].keys() - state["runs"].keys())})


def _decision(value: Any) -> None:
    _keys(value, "finding_id", "reviewer", "disposition", "rationale", "previous")
    _identifier(value["reviewer"])
    _need(_hex(value["finding_id"]) and (value["previous"] is None or _hex(value["previous"])),
          "Invalid finding or predecessor digest.")
    _need(value["disposition"] in ("accept", "block"), "Disposition must be accept or block.")
    note = value["rationale"]
    _need(isinstance(note, str) and bool(note.strip()) and len(note) <= 500, "A 1–500 character rationale is required.")


def review_campaign(state: Any, decision: Any) -> dict:
    result = deepcopy(_validate(state, frozen=True))
    _decision(decision)
    key = decision["finding_id"]
    _need(any(row["id"] == key for row in _queue(result)), "Unknown finding in this campaign.")
    history = result["reviews"].setdefault(key, [])
    if history and history[-1] == decision:
        return result
    _need(decision["previous"] == (_digest(history[-1]) if history else None), "Stale review predecessor.")
    history.append(deepcopy(decision))
    return _validate(result)


def join_campaign(left: Any, right: Any) -> dict:
    result = deepcopy(_validate(left, frozen=True))
    _validate(right, frozen=True)
    _need(result["plan_digest"] == right["plan_digest"], "Cannot join different frozen plans.")
    for name, digest in right["runs"].items():
        _need(result["runs"].get(name, digest) == digest, "Conflicting cohort results.")
        result["runs"][name] = digest
    for key, incoming in right["reviews"].items():
        prior = result["reviews"].get(key, [])
        shared = min(len(incoming), len(prior))
        _need(incoming[:shared] == prior[:shared], "Divergent reviews require operator reconciliation.")
        if len(incoming) > len(prior):
            result["reviews"][key] = deepcopy(incoming)
    _queue(result)
    return bounded_artifact(result)


def close_campaign(state: Any) -> dict:
    queue = campaign_findings(state)
    open_ids = []
    blocked_ids = []
    reviews = []
    for row in queue["findings"]:
        history = state["reviews"].get(row["id"], [])
        if not history:
            open_ids.append(row["id"])
        else:
            reviews.append({"history": history, "last_digest": _digest(history[-1])})
            if history[-1]["disposition"] == "block":
                blocked_ids.append(row["id"])
    blockers = {"pending_cohorts": queue["pending_cohorts"], "open_findings": open_ids, "blocked_findings": blocked_ids}
    return bounded_artifact({"closeout_version": "1.0", "campaign_digest": queue["campaign_digest"],
                             "campaign_id": state["plan"]["campaign_id"], "ready": not any(blockers.values()),
                             "blockers": blockers, "runs": dict(state["runs"]), "findings": queue["findings"],
                             "reviews": deepcopy(reviews)})


def verify_campaign(frozen: Any, state: Any, closeout: Any) -> dict:
    _validate(frozen, frozen=True)
    expected = close_campaign(state)
    return {"verified": expected["campaign_digest"] == frozen["plan_digest"]
            and canonical_json(expected) == canonical_json(bounded_artifact(closeout)),
            "recomputed_ready": expected["ready"], "campaign_digest": expected["campaign_digest"]}


def compare_campaigns(left: Any, right: Any) -> dict:
    queues = [campaign_findings(state) for state in (left, right)]
    _need(not any(q["pending_cohorts"] for q in queues), "Comparison requires two fully run campaigns.")
    def index(state: dict) -> dict:
        return {(name, case["case_id"]): _digest(case) for name, suite in state["plan"]["cohorts"].items()
                for case in suite["cases"]}
    old_cases, new_cases = index(left), index(right)
    groups: dict[str, list[dict]] = {g: [] for g in ("introduced", "recurring", "resolved", "changed",
                                                      "added_cases", "removed_cases", "replaced_cases")}
    old, new = ({(r["cohort"], r["case_id"]): r for r in q["findings"]} for q in queues)
    for key in sorted(old_cases.keys() | new_cases.keys()):
        category = None
        if key not in old_cases:
            category = "added_cases"
        elif key not in new_cases:
            category = "removed_cases"
        elif old_cases[key] != new_cases[key]:
            category = "replaced_cases"
        elif key in old and key in new:
            same = all(old[key][k] == new[key][k] for k in old[key] if k != "id")
            category = "recurring" if same else "changed"
        elif key in old:
            category = "resolved"
        elif key in new:
            category = "introduced"
        if category:
            groups[category].append({"cohort": key[0], "case_id": key[1], "before": old.get(key, {}).get("id"),
                                     "after": new.get(key, {}).get("id")})
    return bounded_artifact({"before": left["plan_digest"], "after": right["plan_digest"], **groups})
