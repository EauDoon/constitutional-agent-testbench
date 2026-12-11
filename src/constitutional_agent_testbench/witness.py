"""Is a rule independently exercised by this particular regression suite?"""
from collections import defaultdict
from typing import Any

from .policy import Policy, validate_policy
from .suite import evaluate_suite, validate_suite
from .workflow import WorkflowInputError, bounded_artifact


def _index(policy: Policy | dict[str, Any], suite: Any) -> tuple[str, dict[str, Any], dict[tuple[str, ...], list[str]]]:
    current = validate_policy(policy)
    rows: dict[str, Any] = {rule.rule_id: {"isolated": [], "blocked": [], "satisfied": 0, "skipped": 0,
                                          "first_positive": None}
                            for rule in current.rules}
    cohorts: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for case in evaluate_suite(current, suite)["cases"]:
        results = case["evaluation"]["rule_results"]
        failed = tuple(sorted(row["rule_id"] for row in results if not row["passed"]))
        cohorts[failed].append(case["case_id"])
        for row in results:
            bucket = rows[row["rule_id"]]
            if row["passed"]:
                bucket["skipped" if row["reason_code"] == "RULE_NOT_APPLICABLE" else "satisfied"] += 1
                if row["reason_code"] != "RULE_NOT_APPLICABLE" and bucket["first_positive"] is None:
                    bucket["first_positive"] = case["case_id"]
            else:
                bucket["blocked"].append(case["case_id"])
                if len(failed) == 1:
                    bucket["isolated"].append(case["case_id"])
    return current.policy_id, rows, cohorts


def witness_map(policy: Policy | dict[str, Any], suite: Any) -> dict[str, Any]:
    """Report independent witnesses, masking, guard exercise and shared failure signatures."""
    identifier, rows, cohorts = _index(policy, suite)
    signatures: dict[tuple[str, ...], list[str]] = defaultdict(list)
    rules = []
    for key, row in sorted(rows.items()):
        if row["blocked"]:
            signatures[tuple(row["blocked"])].append(key)
        rules.append({"rule_id": key, "isolated_count": len(row["isolated"]),
                      "first_isolated_case": next(iter(row["isolated"]), None),
                      "cofailure_count": len(row["blocked"]) - len(row["isolated"]),
                      "observed_failure": bool(row["blocked"]), "satisfied_count": row["satisfied"],
                      "guard_skip_count": row["skipped"]})
    return bounded_artifact({"policy_id": identifier, "rules": rules,
        "never_applicable": sorted(key for key, row in rows.items() if not row["blocked"] and not row["satisfied"]),
        "never_failed": sorted(key for key, row in rows.items() if not row["blocked"]),
        "only_failed_together": sorted(key for key, row in rows.items() if row["blocked"] and not row["isolated"]),
        "identical_nonempty_failure_sets": sorted(ids for ids in signatures.values() if len(ids) > 1),
        "failure_cohorts": [{"failed_rule_ids": list(ids), "case_ids": cases} for ids, cases in sorted(cohorts.items())],
        "scope": "Observed fixture verdicts, independent of expected labels. Shared failures do not prove rules equivalent."})


def _selection(selected: Any, rows: dict[str, Any]) -> list[str]:
    if (not isinstance(selected, list) or not 1 <= len(selected) <= len(rows)
            or any(not isinstance(key, str) or key not in rows for key in selected)
            or len(set(selected)) != len(selected)):
        raise WorkflowInputError("Select one or more distinct declared rule identifiers.")
    return sorted(selected)


def witness_gate(policy: Policy | dict[str, Any], suite: Any, rules: Any) -> dict[str, Any]:
    """Require an isolated negative and an applicable positive for each selected rule."""
    identifier, rows, _ = _index(policy, suite)
    selected = _selection(rules, rows)
    negative = [key for key in selected if not rows[key]["isolated"]]
    positive = [key for key in selected if not rows[key]["satisfied"]]
    witnesses = {key: {"isolated_negative": next(iter(rows[key]["isolated"]), None),
                       "applicable_positive": rows[key]["first_positive"]} for key in selected}
    return bounded_artifact({"policy_id": identifier, "ready": not negative and not positive, "witnesses": witnesses,
                             "missing_isolated_negative": negative, "missing_applicable_positive": positive})


def witness_subset(policy: Policy | dict[str, Any], suite: Any, rules: Any) -> dict[str, Any]:
    """Export all independent negatives for selected rules, retaining fixtures and assertions verbatim."""
    fixtures = validate_suite(suite)
    _, rows, _ = _index(policy, fixtures)
    selected = _selection(rules, rows)
    wanted = {case for key in selected for case in rows[key]["isolated"]}
    if any(not rows[key]["isolated"] for key in selected):
        raise WorkflowInputError("Every selected rule needs an isolated failure before exporting a witness suite.")
    fixtures["cases"] = [case for case in fixtures["cases"] if case["case_id"] in wanted]
    return bounded_artifact(fixtures)


def witness_gate_suite(policy: Policy | dict[str, Any], suite: Any, rules: Any) -> dict[str, Any]:
    """Export the first isolated negative and first applicable positive for each selected rule."""
    fixtures = validate_suite(suite)
    _, rows, _ = _index(policy, fixtures)
    wanted = set()
    for key in _selection(rules, rows):
        row = rows[key]
        if not row["isolated"] or row["first_positive"] is None:
            raise WorkflowInputError(f"Rule {key} needs both an isolated failure and an applicable pass.")
        wanted.update((row["isolated"][0], row["first_positive"]))
    fixtures["cases"] = [case for case in fixtures["cases"] if case["case_id"] in wanted]
    return bounded_artifact(fixtures)


def compare_witnesses(policy: Policy | dict[str, Any], candidate: Policy | dict[str, Any], suite: Any) -> dict[str, Any]:
    """Compare which fixtures still independently exercise each shared rule after a revision."""
    old_id, old, _ = _index(policy, suite)
    new_id, new, _ = _index(candidate, suite)
    rows = []
    for key in sorted(old.keys() & new.keys()):
        left, right = set(old[key]["isolated"]), set(new[key]["isolated"])
        if left != right:
            rows.append({"rule_id": key, "lost": sorted(left - right), "gained": sorted(right - left),
                         "lost_last_witness": bool(left) and not right})
    removed = sorted(old.keys() - new.keys())
    return bounded_artifact({"baseline": old_id, "candidate": new_id, "changes": rows, "removed_rules": removed,
        "added_rules": sorted(new.keys() - old.keys()), "retained_isolation": not removed
        and not any(row["lost_last_witness"] for row in rows),
        "scope": "Observed isolation only. Rule IDs are matched by name, not semantic equivalence."})
