"""Explicit migration impact over supplied fixtures, with no authority selection."""

from typing import Any

from .common import canonical_json
from .policy import Policy, policy_to_dict, validate_policy
from .suite import evaluate_suite, validate_suite


def _rule_signature(rule: dict[str, Any]) -> str:
    """Identity of a declared rule. ``one_of`` and ``type`` sets do not depend on order."""

    if rule.get("kind") == "one_of" and isinstance(rule.get("values"), list):
        ordered = dict(rule)
        ordered["values"] = sorted(rule["values"], key=canonical_json)
        return canonical_json(ordered)
    if rule.get("kind") == "type" and isinstance(rule.get("types"), list):
        ordered = dict(rule)
        ordered["types"] = sorted(rule["types"])
        return canonical_json(ordered)
    return canonical_json(rule)


def compare_policies(before: Policy | dict[str, Any], after: Policy | dict[str, Any],
                     suite: Any) -> dict[str, Any]:
    """Compare definitions and observed verdicts; neither policy overrides the other."""
    old, new = validate_policy(before), validate_policy(after)
    fixtures = validate_suite(suite)
    old_report, new_report = evaluate_suite(old, fixtures), evaluate_suite(new, fixtures)
    old_rules = {r["rule_id"]: r for r in policy_to_dict(old)["rules"]}
    new_rules = {r["rule_id"]: r for r in policy_to_dict(new)["rules"]}
    old_ids = [rule.rule_id for rule in old.rules]
    new_ids = [rule.rule_id for rule in new.rules]
    shared_ids = set(old_ids) & set(new_ids)
    changes = {"added": sorted(new_rules.keys() - old_rules.keys()),
               "removed": sorted(old_rules.keys() - new_rules.keys()),
               "modified": sorted(key for key in old_rules.keys() & new_rules.keys()
                                  if _rule_signature(old_rules[key]) != _rule_signature(new_rules[key])),
               # Added and removed rules are already listed. Reordering means the
               # shared rules changed relative order, not that the full lists differ.
               "order_changed": [rule_id for rule_id in old_ids if rule_id in shared_ids]
               != [rule_id for rule_id in new_ids if rule_id in shared_ids]}
    cases = []
    for left, right in zip(old_report["cases"], new_report["cases"], strict=True):
        a, b = left["evaluation"], right["evaluation"]
        a_rules = {r["rule_id"]: r for r in a["rule_results"]}
        b_rules = {r["rule_id"]: r for r in b["rule_results"]}
        cases.append({"case_id": left["case_id"], "before_passed": a["passed"],
                      "after_passed": b["passed"], "verdict_changed": a["passed"] != b["passed"],
                      "changed_rule_results": sorted(key for key in a_rules.keys() | b_rules.keys()
                          if a_rules.get(key) != b_rules.get(key))})
    return {"before_policy_id": old.policy_id, "after_policy_id": new.policy_id,
            "rule_changes": changes, "cases": cases, "case_count": len(cases),
            "rule_result_changed_case_count": sum(bool(c["changed_rule_results"]) for c in cases),
            "stable_verdict_changed_results": [c["case_id"] for c in cases
                                               if not c["verdict_changed"] and c["changed_rule_results"]],
            "verdict_change_count": sum(c["verdict_changed"] for c in cases),
            "newly_passing": [c["case_id"] for c in cases if not c["before_passed"] and c["after_passed"]],
            "newly_failing": [c["case_id"] for c in cases if c["before_passed"] and not c["after_passed"]],
            "before_matches_expectations": old_report["matches_expectations"],
            "after_matches_expectations": new_report["matches_expectations"],
            "comparison_scope": "supplied fixtures only; no policy recommendation"}


def _new_mismatch(change: dict[str, Any]) -> bool:
    return bool(change["new_mismatches"]) or change["verdict_change"] == "regression"


def migration_expectations(policy: Policy | dict[str, Any], candidate: Policy | dict[str, Any],
                           suite: Any, *, by_assertion: bool = False) -> dict[str, Any]:
    """Identify expectation regressions even when the overall verdict stays fixed."""
    from .workflow import bounded_artifact
    fixtures = validate_suite(suite)
    before, after = evaluate_suite(policy, fixtures), evaluate_suite(candidate, fixtures)
    changes = []
    groups: dict[str, list[str]] = {"regressions": [], "recoveries": [], "still_mismatched": [], "still_matched": []}
    for left, right in zip(before["cases"], after["cases"], strict=True):
        matched = left["matches_expectation"], right["matches_expectation"]
        category = {(True, False): "regressions", (False, True): "recoveries",
                    (False, False): "still_mismatched", (True, True): "still_matched"}[matched]
        groups[category].append(left["case_id"])
        if by_assertion:
            old = set(left.get("rule_assertion_mismatches", ()))
            new = set(right.get("rule_assertion_mismatches", ()))
            verdict = None
            if left["evaluation"]["passed"] != right["evaluation"]["passed"]:
                verdict = "recovery" if right["evaluation"]["passed"] == right["expected_passed"] else "regression"
            if old != new or verdict:
                changes.append({"case_id": left["case_id"], "new_mismatches": sorted(new - old),
                                "resolved_mismatches": sorted(old - new), "verdict_change": verdict})
    result = {"before_policy_id": before["policy_id"], "after_policy_id": after["policy_id"],
        **groups, "no_regressions": not groups["regressions"],
        "candidate_matches_expectations": after["matches_expectations"],
        "comparison_scope": "supplied expectations only; no policy recommendation"}
    if by_assertion:
        result["assertion_changes"] = changes
        result["no_new_mismatches"] = not any(_new_mismatch(row) for row in changes)
    return bounded_artifact(result)


def select_regressions(policy: Policy | dict[str, Any], candidate: Policy | dict[str, Any],
                       suite: Any, *, by_assertion: bool = False,
                       rules: list[str] | None = None) -> dict[str, Any]:
    """Select regressions for replay, optionally limited to newly mismatched named assertions."""
    from .curation import select_suite
    from .workflow import WorkflowInputError

    report = migration_expectations(policy, candidate, suite, by_assertion=by_assertion or rules is not None)
    identifiers = report["regressions"]
    if rules is not None:
        asserted = {key for case in validate_suite(suite)["cases"] for key in case.get("expected_rules", {})}
        if (not isinstance(rules, list) or not rules or any(not isinstance(k, str) or k not in asserted for k in rules)
                or len(set(rules)) != len(rules)):
            raise WorkflowInputError("Select distinct rule IDs asserted by the suite.")
        targets = set(rules)
        identifiers = [row["case_id"] for row in report["assertion_changes"]
                       if targets.intersection(row["new_mismatches"])]
    elif by_assertion:
        identifiers = [row["case_id"] for row in report["assertion_changes"] if _new_mismatch(row)]
    if not identifiers:
        raise WorkflowInputError("No regression cases to export for this migration.")
    return select_suite(suite, identifiers)
