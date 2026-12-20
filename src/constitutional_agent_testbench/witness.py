"""Is a rule independently exercised by this particular regression suite?"""
from collections import defaultdict
from typing import Any

from .coverage import reachable_reason_codes
from .evaluator import PASSING_REASON_CODES
from .policy import Policy, validate_policy
from .suite import evaluate_suite, validate_suite
from .workflow import WorkflowInputError, bounded_artifact


def _index(policy: Policy | dict[str, Any], suite: Any) -> tuple[str, dict[str, Any], dict[tuple[str, ...], list[str]]]:
    current = validate_policy(policy)
    rows: dict[str, Any] = {rule.rule_id: {"isolated": [], "blocked": [], "satisfied": 0, "skipped": 0,
                                          "first_positive": None,
                                          "by_reason": {code: None for code in reachable_reason_codes(rule.kind)
                                                        if code not in PASSING_REASON_CODES}}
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
                    if bucket["by_reason"][row["reason_code"]] is None:
                        bucket["by_reason"][row["reason_code"]] = case["case_id"]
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


def _missing_witnesses(rows: dict[str, Any], selected: list[str]) -> tuple[list[str], list[str]]:
    negative = [key for key in selected if not rows[key]["isolated"]]
    positive = [key for key in selected if not rows[key]["satisfied"]]
    return negative, positive


def _check_export(rows: dict[str, Any], selected: list[str], *, require_pass: bool) -> None:
    negative, positive = _missing_witnesses(rows, selected)
    gaps = []
    if negative:
        gaps.append(f"Missing isolated failures for {', '.join(negative)}.")
    if require_pass and positive:
        gaps.append(f"Missing applicable passes for {', '.join(positive)}.")
    if gaps:
        raise WorkflowInputError(" ".join(gaps))


def _first_witnesses(row: dict[str, Any]) -> dict[str, str | None]:
    return {"isolated_negative": next(iter(row["isolated"]), None),
            "applicable_positive": row["first_positive"]}


def _reason_gaps(rows: dict[str, Any], selected: list[str]) -> dict[str, list[str]]:
    return {key: missing for key in selected
            if (missing := [code for code, case_id in rows[key]["by_reason"].items() if case_id is None])}


def witness_gate(policy: Policy | dict[str, Any], suite: Any, rules: Any, *,
                 all_failure_reasons: bool = False) -> dict[str, Any]:
    """Require an isolated negative and an applicable positive for each selected rule."""
    identifier, rows, _ = _index(policy, suite)
    selected = _selection(rules, rows)
    negative, positive = _missing_witnesses(rows, selected)
    witnesses: dict[str, Any] = {key: _first_witnesses(rows[key]) for key in selected}
    report: dict[str, Any] = {"policy_id": identifier, "ready": not negative and not positive,
                              "witnesses": witnesses, "missing_isolated_negative": negative,
                              "missing_applicable_positive": positive}
    if all_failure_reasons:
        missing = _reason_gaps(rows, selected)
        report["missing_isolated_reasons"] = missing
        report["ready"] = report["ready"] and not missing
        for key in selected:
            witnesses[key]["isolated_by_reason"] = rows[key]["by_reason"]
    return bounded_artifact(report)


def witness_subset(policy: Policy | dict[str, Any], suite: Any, rules: Any) -> dict[str, Any]:
    """Export all independent negatives for selected rules, retaining fixtures and assertions verbatim."""
    fixtures = validate_suite(suite)
    _, rows, _ = _index(policy, fixtures)
    selected = _selection(rules, rows)
    _check_export(rows, selected, require_pass=False)
    wanted = {case for key in selected for case in rows[key]["isolated"]}
    fixtures["cases"] = [case for case in fixtures["cases"] if case["case_id"] in wanted]
    return bounded_artifact(fixtures)


def witness_gate_suite(policy: Policy | dict[str, Any], suite: Any, rules: Any, *,
                       all_failure_reasons: bool = False) -> dict[str, Any]:
    """Export the first applicable pass and each required isolated failure in source order."""
    fixtures = validate_suite(suite)
    _, rows, _ = _index(policy, fixtures)
    selected = _selection(rules, rows)
    _check_export(rows, selected, require_pass=True)
    if all_failure_reasons and _reason_gaps(rows, selected):
        raise WorkflowInputError("Missing isolated failure reasons. Inspect witness-gate --all-failure-reasons.")
    wanted = set()
    for key in selected:
        row = rows[key]
        wanted.update((row["isolated"][0], row["first_positive"]))
        if all_failure_reasons:
            wanted.update(row["by_reason"].values())
    fixtures["cases"] = [case for case in fixtures["cases"] if case["case_id"] in wanted]
    return bounded_artifact(fixtures)


def witness_comparison_suite(policy: Policy | dict[str, Any], candidate: Policy | dict[str, Any],
                             suite: Any, rules: Any) -> dict[str, Any]:
    """Export the first available witnesses on both revisions for an exact gate comparison."""
    fixtures = validate_suite(suite)
    _, old, _ = _index(policy, fixtures)
    selected = _selection(rules, old)
    _, new, _ = _index(candidate, fixtures)
    wanted = set()
    for rows in (old, new):
        for key in selected:
            if key in rows:
                wanted.update(case for case in _first_witnesses(rows[key]).values() if case is not None)
    if not wanted:
        raise WorkflowInputError("No selected rule has a witness under either policy.")
    fixtures["cases"] = [case for case in fixtures["cases"] if case["case_id"] in wanted]
    return bounded_artifact(fixtures)


def compare_witness_gates(policy: Policy | dict[str, Any], candidate: Policy | dict[str, Any],
                          suite: Any, rules: Any, *, include_witnesses: bool = False) -> dict[str, Any]:
    """Compare selected rules and optionally include both sets of first witness IDs."""
    old_id, old, _ = _index(policy, suite)
    selected = _selection(rules, old)
    new_id, new, _ = _index(candidate, suite)
    removed = [key for key in selected if key not in new]
    before_negative, before_positive = _missing_witnesses(old, selected)
    retained = [key for key in selected if key in new]
    after_negative, after_positive = _missing_witnesses(new, retained)
    witness_changes = {}
    for key in retained:
        before, after = _first_witnesses(old[key]), _first_witnesses(new[key])
        if before != after:
            witness_changes[key] = {"before": before, "after": after}
    lost_negative = sorted(set(after_negative) - set(before_negative))
    lost_positive = sorted(set(after_positive) - set(before_positive))
    report: dict[str, Any] = {
        "baseline": old_id, "candidate": new_id, "selected_rules": selected,
        "baseline_ready": not before_negative and not before_positive,
        "candidate_ready": not removed and not after_negative and not after_positive,
        "removed_rules": removed, "witness_changes": witness_changes,
        "lost_isolated_negative": lost_negative, "lost_applicable_positive": lost_positive,
        "gained_isolated_negative": sorted(set(before_negative).difference(after_negative, removed)),
        "gained_applicable_positive": sorted(set(before_positive).difference(after_positive, removed)),
        "missing_isolated_negative": after_negative, "missing_applicable_positive": after_positive,
        "retained_witnesses": not removed and not lost_negative and not lost_positive,
    }
    if include_witnesses:
        report["witnesses"] = {
            key: {"before": _first_witnesses(old[key]), "after": _first_witnesses(new[key]) if key in new else None}
            for key in selected
        }
    return bounded_artifact(report)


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
